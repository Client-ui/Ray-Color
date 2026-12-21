"""Game boost: a few real, reversible Windows settings that help games run more smoothly, plus a
live CPU / memory readout and a list of heavy background apps you can close.

What it does, and what it does not:
  * Switches Windows to the High performance power plan (and deletes the plan again if it had to
    create one). This is the setting that helps most, mainly on laptops and Balanced desktops.
  * Turns Windows Game Mode on.
  * Optionally raises the priority of a game that is in your game rules (opt in; it touches the
    game's own process, which some anti-cheat systems may not like).
  * Closes background apps only when you press Close, and asks them to quit politely.
It cannot raise FPS beyond what your hardware can do, and it does not read or write game memory.

Everything it changes is recorded in a small marker file, so if Ray Color is ever killed the next
launch puts your settings back.
"""

import ctypes
import os
import re
import subprocess
import sys
from ctypes import wintypes

from . import tweaks
from .core import write_json, read_json

HIGH_PERFORMANCE = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
GAMEBAR_KEY = r"Software\Microsoft\GameBar"
GAME_MODE_VALUE = "AutoGameModeEnabled"
GUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")
HIGH_PRIORITY_CLASS = 0x80
PROCESS_SET_QUERY = 0x0200 | 0x1000   # SET_INFORMATION | QUERY_LIMITED_INFORMATION
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Never offered for closing: Windows itself, drivers, this app, and anything that watches games.
PROTECTED = {
    "system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe",
    "lsass.exe", "svchost.exe", "dwm.exe", "explorer.exe", "fontdrvhost.exe", "sihost.exe",
    "ctfmon.exe", "taskhostw.exe", "runtimebroker.exe", "searchhost.exe", "searchapp.exe",
    "startmenuexperiencehost.exe", "shellexperiencehost.exe", "textinputhost.exe", "audiodg.exe",
    "conhost.exe", "securityhealthsystray.exe", "spoolsv.exe", "wudfhost.exe", "dllhost.exe",
    "python.exe", "pythonw.exe", "ray color.exe", "raycolor.exe", "ray_color.exe",
    "nvcontainer.exe", "nvdisplay.container.exe", "nvidia overlay.exe", "radeonsoftware.exe",
    "amdrssrcext.exe", "cncmd.exe", "igfxem.exe", "msedgewebview2.exe",
}
PROTECTED_PARTS = ("anticheat", "battleye", "beservice", "easyanticheat", "vgc", "faceit", "eac",
                   "nvidia", "amd", "intel", "realtek", "microsoft", "windows", "defender")


def run(args, timeout=15):
    """Run a console program without a window. Returns (exit code, output)."""
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                              creationflags=NO_WINDOW, errors="replace")
        return done.returncode, (done.stdout or "") + (done.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)


def is_protected(exe):
    name = exe.lower()
    return name in PROTECTED or any(part in name for part in PROTECTED_PARTS)


def parse_tasklist(text):
    """tasklist /FO CSV /NH output -> [(exe, pid, session, kilobytes)]."""
    import csv
    import io
    rows = []
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 5:
            continue
        digits = re.sub(r"\D", "", row[4])
        try:
            rows.append((row[0], int(row[1]), row[2], int(digits or 0)))
        except ValueError:
            continue
    return rows


def heavy_apps(limit=8, keep=()):
    """The biggest memory users among normal desktop programs, grouped by program name.
    Returns [(exe, process count, megabytes)], largest first. keep: names never offered."""
    code, text = run(["tasklist", "/FO", "CSV", "/NH"], timeout=20)
    if code != 0:
        return []
    skip = {k.lower() for k in keep}
    groups = {}
    for exe, _pid, session, kilobytes in parse_tasklist(text):
        if session.lower() != "console" or is_protected(exe) or exe.lower() in skip:
            continue
        count, total = groups.get(exe, (0, 0))
        groups[exe] = (count + 1, total + kilobytes)
    ranked = sorted(groups.items(), key=lambda item: item[1][1], reverse=True)
    return [(exe, count, round(total / 1024)) for exe, (count, total) in ranked[:limit]]


def close_app(exe):
    """Ask every process with this name to close (no force). Returns (ok, message)."""
    if is_protected(exe) or not re.fullmatch(r"[\w .+()-]{1,64}\.exe", exe):
        return False, "That program is protected."
    code, text = run(["taskkill", "/IM", exe])
    if code == 0:
        return True, f"Asked {exe} to close."
    return False, f"{exe} did not close (it may need to be closed by hand)."


# ---------------------------------------------------------------- Windows settings
def active_plan():
    code, text = run(["powercfg", "/getactivescheme"])
    found = GUID.search(text) if code == 0 else None
    return found.group(0).lower() if found else None


def set_plan(guid):
    return run(["powercfg", "/setactive", guid])[0] == 0


def make_plan():
    """Create a High performance plan when Windows hides it. Returns its GUID or None."""
    code, text = run(["powercfg", "/duplicatescheme", HIGH_PERFORMANCE])
    found = GUID.search(text) if code == 0 else None
    return found.group(0).lower() if found else None


def delete_plan(guid):
    run(["powercfg", "/delete", guid])


def game_mode_get():
    """1, 0, or None when the value is not set."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, GAMEBAR_KEY) as key:
            return int(winreg.QueryValueEx(key, GAME_MODE_VALUE)[0])
    except (OSError, ImportError, ValueError):
        return None


def game_mode_set(value):
    """Write 1 or 0; None removes the value. Returns True on success."""
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, GAMEBAR_KEY) as key:
            if value is None:
                try:
                    winreg.DeleteValue(key, GAME_MODE_VALUE)
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(key, GAME_MODE_VALUE, 0, winreg.REG_DWORD, int(value))
        return True
    except (OSError, ImportError):
        return False


def _kernel():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.GetPriorityClass.restype = wintypes.DWORD
    kernel.GetPriorityClass.argtypes = [wintypes.HANDLE]
    kernel.SetPriorityClass.restype = wintypes.BOOL
    kernel.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    return kernel


def priority_get(pid):
    """Current priority class of a process, or None if it cannot be read."""
    try:
        kernel = _kernel()
        handle = kernel.OpenProcess(PROCESS_SET_QUERY, False, pid)
        if not handle:
            return None
        try:
            return kernel.GetPriorityClass(handle) or None
        finally:
            kernel.CloseHandle(handle)
    except (OSError, AttributeError):
        return None


def priority_set(pid, value):
    try:
        kernel = _kernel()
        handle = kernel.OpenProcess(PROCESS_SET_QUERY, False, pid)
        if not handle:
            return False
        try:
            return bool(kernel.SetPriorityClass(handle, value))
        finally:
            kernel.CloseHandle(handle)
    except (OSError, AttributeError):
        return False


# ---------------------------------------------------------------- live load
class LoadMeter:
    """CPU and memory use of the whole machine, from two cheap kernel calls."""

    def __init__(self):
        self.previous = None

    def _times(self):
        idle, kernel_t, user_t = (wintypes.FILETIME() for _ in range(3))
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel_t),
                                              ctypes.byref(user_t))
        value = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime
        return value(idle), value(kernel_t) + value(user_t)

    def cpu_percent(self):
        """Use since the previous call (0 on the first call)."""
        try:
            idle, total = self._times()
        except (OSError, AttributeError):
            return 0
        last, self.previous = self.previous, (idle, total)
        if not last or total <= last[1]:
            return 0
        busy = (total - last[1]) - (idle - last[0])
        return max(0, min(100, round(100 * busy / (total - last[1]))))

    @staticmethod
    def memory():
        """(percent used, used gigabytes, total gigabytes)."""
        class Status(ctypes.Structure):
            _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD),
                        ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                        ("page_total", ctypes.c_ulonglong), ("page_avail", ctypes.c_ulonglong),
                        ("virt_total", ctypes.c_ulonglong), ("virt_avail", ctypes.c_ulonglong),
                        ("ext", ctypes.c_ulonglong)]
        try:
            status = Status()
            status.length = ctypes.sizeof(Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        except (OSError, AttributeError):
            return 0, 0.0, 0.0
        gib = 1024 ** 3
        return int(status.load), (status.total - status.avail) / gib, status.total / gib


# ---------------------------------------------------------------- the boost itself
class GameBoost:
    """Applies the chosen settings and puts every one of them back in stop()."""

    def __init__(self, marker_path):
        self.marker_path = marker_path
        self.active = False
        self.applied = []          # human-readable list of what is on
        self.problems = []         # what Windows would not do
        self._plan_before = None
        self._plan_made = None
        self._mode_before = "unset"
        self._priorities = {}      # pid -> (exe, previous priority class)

    # -- start / stop
    def start(self, options):
        """options: {'power_plan', 'game_mode', 'priority'} booleans. Returns True if anything
        was applied."""
        if self.active:
            self.stop()
        self.applied, self.problems = [], []
        if options.get("power_plan"):
            self._apply_plan()
        if options.get("game_mode"):
            self._apply_game_mode()
        tweaks.apply(self.marker_path, options, self.applied, self.problems)
        self.active = True
        if options.get("priority"):
            self.applied.append("Game priority (for games in your game rules)")
        self._write_marker()
        return bool(self.applied)

    def stop(self):
        tweaks.restore(self.marker_path)
        for pid, (_exe, previous) in list(self._priorities.items()):
            priority_set(pid, previous)
        self._priorities.clear()
        if self._plan_before:
            set_plan(self._plan_before)
        if self._plan_made:
            delete_plan(self._plan_made)
        if self._mode_before != "unset":
            game_mode_set(self._mode_before)
        self._plan_before = self._plan_made = None
        self._mode_before = "unset"
        self.active = False
        self.applied = []
        self._clear_marker()

    def _apply_plan(self):
        current = active_plan()
        if current == HIGH_PERFORMANCE:
            self.applied.append("High performance power plan (already on)")
            return
        if current is None:
            self.problems.append("Could not read the current power plan.")
            return
        target = HIGH_PERFORMANCE
        if not set_plan(target):
            target = make_plan()
            if not target or not set_plan(target):
                if target:
                    delete_plan(target)
                self.problems.append("Windows would not switch to High performance.")
                return
            self._plan_made = target
        self._plan_before = current
        self.applied.append("High performance power plan")

    def _apply_game_mode(self):
        before = game_mode_get()
        if before == 1:
            self.applied.append("Game Mode (already on)")
        elif game_mode_set(1):
            self._mode_before = before
            self.applied.append("Game Mode")
        else:
            self.problems.append("Could not turn on Game Mode.")

    # -- priority (only for the exe names the caller allows)
    def raise_priority(self, pid, exe):
        if not self.active or pid in self._priorities or not pid:
            return False
        previous = priority_get(pid)
        if previous is None or previous == HIGH_PRIORITY_CLASS:
            return False
        if not priority_set(pid, HIGH_PRIORITY_CLASS):
            return False
        self._priorities[pid] = (exe, previous)
        return True

    @property
    def prioritized(self):
        return sorted({exe for exe, _p in self._priorities.values()})

    # -- crash recovery
    def _write_marker(self):
        if self._plan_before or self._plan_made or self._mode_before != "unset":
            write_json(self.marker_path, {
                "plan_before": self._plan_before, "plan_made": self._plan_made,
                "game_mode": None if self._mode_before == "unset" else self._mode_before,
                "game_mode_changed": self._mode_before != "unset"})

    def _clear_marker(self):
        try:
            os.remove(self.marker_path)
        except OSError:
            pass

    def recover(self):
        """Undo a boost that was left on because Ray Color was killed. True if it did something."""
        restored = tweaks.restore(self.marker_path)
        data = read_json(self.marker_path)
        if not isinstance(data, dict) or not data:
            return restored
        before, made = data.get("plan_before"), data.get("plan_made")
        if isinstance(before, str) and GUID.fullmatch(before):
            set_plan(before)
        if isinstance(made, str) and GUID.fullmatch(made):
            delete_plan(made)
        if data.get("game_mode_changed"):
            mode = data.get("game_mode")
            game_mode_set(mode if mode in (0, 1) else None)
        self._clear_marker()
        return True
