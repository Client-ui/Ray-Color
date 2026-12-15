"""Ray Color - a Windows-only desktop comfort utility.

Crosshair overlay, display-mode switcher and gamma-ramp color controls.
It uses only documented Windows desktop APIs (user32 / gdi32) through ctypes.
It never opens, reads, hooks, injects into or modifies any other process or file
belonging to a game, and it never generates keyboard or mouse input.

Python 3.9+ with tkinter. No third-party packages.
"""

import atexit
import ctypes
import json
import math
import os
import queue
import re
import sys
import threading
import tkinter as tk
from ctypes import wintypes
from pathlib import Path
from tkinter import colorchooser, messagebox

APP_NAME = "Ray Color"
if getattr(sys, "frozen", False):  # installed build: keep settings in the user's profile
    APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / APP_NAME
    APP_DIR.mkdir(parents=True, exist_ok=True)
else:
    APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "ray_color_config.json"
RECOVERY_PATH = APP_DIR / "ray_color_recovery.json"

# Theme
BG, PANEL, FIELD = "#130D1E", "#1D142E", "#2A1D42"
PURPLE, PURPLE_HI = "#7C3AED", "#9333EA"
ORANGE, ORANGE_HI = "#F97316", "#FB923C"
TEXT, MUTED = "#F8FAFC", "#C4B5FD"
FONT = "Segoe UI"
OVERLAY_KEY = "#010203"  # this exact color is rendered fully transparent

DISCLAIMER = (
    "Safety note: Ray Color never touches game processes or files, but strict anti-cheat "
    "systems can still flag external overlays and display utilities, and some games or "
    "tournaments forbid them. Your monitor's and GPU's built-in tools are the zero-risk choice."
)

SHAPES = ("Cross", "Dot", "Circle", "Cross + Dot")
SWATCHES = (
    ("#F97316", "Orange"), ("#FB923C", "Light orange"), ("#9333EA", "Purple"),
    ("#C084FC", "Lavender"), ("#00FF00", "Green"), ("#00FFFF", "Cyan"),
    ("#FFFF00", "Yellow"), ("#FF00FF", "Magenta"), ("#FF0000", "Red"), ("#FFFFFF", "White"),
)
RES_PRESETS = ((1920, 1080), (1440, 1080), (1280, 960), (1680, 1050), (1280, 1024))

COLOR_DEFAULTS = {"gamma": 1.0, "brightness": 0, "contrast": 100, "warmth": 0}
COLOR_PRESETS = {
    "Default": COLOR_DEFAULTS,
    "Eye Comfort / Warm": {"gamma": 1.0, "brightness": -3, "contrast": 96, "warmth": 55},
    "High Clarity / Vibrant": {"gamma": 1.12, "brightness": 0, "contrast": 110, "warmth": 0},
}
COLOR_RANGES = {  # key: (label, minimum, maximum, step)
    "gamma": ("Gamma", 0.70, 1.50, 0.01),
    "brightness": ("Brightness", -25, 25, 1),
    "contrast": ("Contrast %", 80, 125, 1),
    "warmth": ("Warmth (color temperature) %", 0, 100, 1),
}
CROSS_RANGES = {
    "size": ("Size (px)", 2, 60, 1),
    "thickness": ("Line thickness (px)", 1, 10, 1),
    "gap": ("Center gap (px)", 0, 30, 1),
    "opacity": ("Opacity %", 10, 100, 1),
}
DEFAULT_CONFIG = {
    "crosshair": {"shape": "Cross", "size": 8, "thickness": 2, "gap": 4,
                  "opacity": 100, "outline": True, "color": ORANGE},
    "resolution": {"width": 1440, "height": 1080, "confirm": True, "notes": ""},
    "color": dict(COLOR_DEFAULTS, apply_on_start=False),
}


# ---------------------------------------------------------------- pure helpers

def clamp(value, low, high):
    return max(low, min(high, value))


def merge_config(data):
    """Return DEFAULT_CONFIG overlaid with every valid value found in data."""
    result = json.loads(json.dumps(DEFAULT_CONFIG))
    if not isinstance(data, dict):
        return result
    for section, defaults in result.items():
        saved = data.get(section)
        if not isinstance(saved, dict):
            continue
        for key, default in defaults.items():
            value = saved.get(key, default)
            if isinstance(default, bool):
                valid = isinstance(value, bool)
            elif isinstance(default, (int, float)):
                valid = (isinstance(value, (int, float)) and not isinstance(value, bool)
                         and math.isfinite(value))
            else:
                valid = isinstance(value, str)
            if valid:
                defaults[key] = value
    cross = result["crosshair"]
    for key, (_, low, high, _step) in CROSS_RANGES.items():
        cross[key] = int(clamp(cross[key], low, high))
    if cross["shape"] not in SHAPES:
        cross["shape"] = "Cross"
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", cross["color"]):
        cross["color"] = ORANGE
    for key, (_, low, high, step) in COLOR_RANGES.items():
        value = clamp(result["color"][key], low, high)
        result["color"][key] = round(value, 2) if step < 1 else int(round(value))
    for key in ("width", "height"):
        result["resolution"][key] = int(clamp(result["resolution"][key], 320, 16384))
    return result


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def write_json(path, data):
    temp = Path(str(path) + ".tmp")
    try:
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        os.replace(temp, path)
        return True
    except OSError:
        return False


def aspect_text(width, height):
    ratio = width / height
    known = (("5:4", 5 / 4), ("4:3", 4 / 3), ("3:2", 3 / 2), ("16:10", 16 / 10),
             ("16:9", 16 / 9), ("21:9", 64 / 27), ("21:9", 43 / 18), ("32:9", 32 / 9))
    for name, value in known:
        if abs(ratio - value) / value < 0.005:
            return f"{name}  ({ratio:.3f})"
    divisor = math.gcd(width, height)
    return f"{width // divisor}:{height // divisor}  ({ratio:.3f})"


def build_ramp(original, gamma, brightness, contrast, warmth):
    """Build a 3x256 gamma ramp layered on top of the original (calibrated) ramp."""
    warm = warmth / 100.0
    scales = (1.0, 1.0 - 0.15 * warm, 1.0 - 0.40 * warm)
    ramp = []
    for channel, scale in zip(original, scales):
        values, previous = [], 0
        for i in range(256):
            y = (i / 255.0) ** (1.0 / gamma)
            y = (y - 0.5) * (contrast / 100.0) + 0.5 + brightness / 200.0
            position = clamp(y, 0.0, 1.0) * 255.0
            low = int(position)
            high = min(low + 1, 255)
            base = channel[low] + (channel[high] - channel[low]) * (position - low)
            previous = max(previous, int(round(clamp(base * scale, 0, 65535))))
            values.append(previous)
        ramp.append(values)
    return ramp


def linear_ramp():
    return [[i * 257 for i in range(256)] for _ in range(3)]


def valid_ramp(ramp):
    return (isinstance(ramp, list) and len(ramp) == 3 and all(
        isinstance(c, list) and len(c) == 256
        and all(isinstance(v, int) and 0 <= v <= 65535 for v in c) for c in ramp))


def draw_crosshair(canvas, center, cfg):
    """Draw the crosshair described by cfg around (center, center)."""
    color = cfg["color"]
    if color.lower() == OVERLAY_KEY:
        color = "#020304"  # keep it from becoming invisible
    size, thick, gap = cfg["size"], cfg["thickness"], cfg["gap"]
    shape, outline = cfg["shape"], cfg["outline"]
    low = center - thick // 2
    high = low + thick

    def box(x1, y1, x2, y2):
        if outline:
            canvas.create_rectangle(x1 - 1, y1 - 1, x2 + 1, y2 + 1, fill="#000000", width=0)
        return (x1, y1, x2, y2)

    fills = []
    if shape in ("Cross", "Cross + Dot"):
        fills.append(box(center - gap - size, low, center - gap, high))
        fills.append(box(center + gap, low, center + gap + size, high))
        fills.append(box(low, center - gap - size, high, center - gap))
        fills.append(box(low, center + gap, high, center + gap + size))
    if shape == "Cross + Dot":
        fills.append(box(low, low, high, high))
    for coords in fills:  # fills go last so outlines never cover them
        canvas.create_rectangle(*coords, fill=color, width=0)

    if shape == "Dot":
        r = max(1.0, size / 2.0)
        if outline:
            canvas.create_oval(center - r - 1, center - r - 1, center + r + 1, center + r + 1,
                               fill="#000000", outline="#000000")
        canvas.create_oval(center - r, center - r, center + r, center + r,
                           fill=color, outline=color)
    elif shape == "Circle":
        r = size + gap
        bounds = (center - r, center - r, center + r, center + r)
        if outline:
            canvas.create_oval(*bounds, outline="#000000", width=thick + 2)
        canvas.create_oval(*bounds, outline=color, width=thick)


# ---------------------------------------------------------------- Windows API

class DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", ctypes.c_uint16 * 32),
        ("dmSpecVersion", wintypes.WORD), ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmPositionX", ctypes.c_int32), ("dmPositionY", ctypes.c_int32),
        ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD),
        ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short), ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", ctypes.c_uint16 * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD), ("dmDisplayFrequency", wintypes.DWORD),
        ("dmICMMethod", wintypes.DWORD), ("dmICMIntent", wintypes.DWORD),
        ("dmMediaType", wintypes.DWORD), ("dmDitherType", wintypes.DWORD),
        ("dmReserved1", wintypes.DWORD), ("dmReserved2", wintypes.DWORD),
        ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD),
    ]


GammaRamp = (wintypes.WORD * 256) * 3


class WinAPI:
    """Every operating-system call Ray Color makes lives in this class."""

    ENUM_CURRENT, ENUM_REGISTRY = 0xFFFFFFFF, 0xFFFFFFFE
    CDS_TEST = 0x00000002
    DM_BITS, DM_WIDTH, DM_HEIGHT, DM_FREQ = 0x40000, 0x80000, 0x100000, 0x400000
    GWL_EXSTYLE = -20
    CLICK_THROUGH = 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000  # layered, transparent,
    #                                                                    toolwindow, noactivate
    WM_HOTKEY, WM_QUIT = 0x0312, 0x0012

    def __init__(self):
        user = ctypes.WinDLL("user32", use_last_error=True)
        gdi = ctypes.WinDLL("gdi32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.user, self.gdi, self.kernel = user, gdi, kernel

        def sig(func, result, *args):
            func.restype, func.argtypes = result, list(args)

        H, B, D, I, U = (wintypes.HANDLE, wintypes.BOOL, wintypes.DWORD,
                         ctypes.c_int, wintypes.UINT)
        W = wintypes.HWND
        sig(user.EnumDisplaySettingsW, B, wintypes.LPCWSTR, D, ctypes.POINTER(DEVMODEW))
        sig(user.ChangeDisplaySettingsW, wintypes.LONG, ctypes.POINTER(DEVMODEW), D)
        sig(user.GetSystemMetrics, I, I)
        sig(user.GetDC, H, W)
        sig(user.ReleaseDC, I, W, H)
        sig(user.GetAncestor, W, W, U)
        sig(user.GetWindowLongW, wintypes.LONG, W, I)
        sig(user.SetWindowLongW, wintypes.LONG, W, I, wintypes.LONG)
        sig(user.SetLayeredWindowAttributes, B, W, D, wintypes.BYTE, D)
        sig(user.SetWindowPos, B, W, W, I, I, I, I, U)
        sig(user.GetForegroundWindow, W)
        sig(user.SetForegroundWindow, B, W)
        sig(user.RegisterHotKey, B, W, I, U, U)
        sig(user.UnregisterHotKey, B, W, I)
        sig(user.GetMessageW, B, ctypes.POINTER(wintypes.MSG), W, U, U)
        sig(user.PeekMessageW, B, ctypes.POINTER(wintypes.MSG), W, U, U, U)
        sig(user.PostThreadMessageW, B, D, U, wintypes.WPARAM, wintypes.LPARAM)
        sig(gdi.GetDeviceGammaRamp, B, H, ctypes.c_void_p)
        sig(gdi.SetDeviceGammaRamp, B, H, ctypes.c_void_p)
        sig(kernel.CreateMutexW, H, ctypes.c_void_p, B, wintypes.LPCWSTR)
        sig(kernel.GetCurrentThreadId, D)
        self._mutex = None
        self._hotkey_thread = None
        self._hotkey_thread_id = 0

    @staticmethod
    def enable_dpi_awareness():
        """Use real pixels so the overlay is exactly centered on scaled displays."""
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
        except (OSError, AttributeError):
            ctypes.WinDLL("user32").SetProcessDPIAware()

    def single_instance(self):
        self._mutex = self.kernel.CreateMutexW(None, False, "Local\\RayColorSingleInstance")
        return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS

    def screen_size(self):
        return self.user.GetSystemMetrics(0), self.user.GetSystemMetrics(1)

    # Display modes (primary monitor)
    def _mode(self, index):
        mode = DEVMODEW()
        mode.dmSize = ctypes.sizeof(DEVMODEW)
        if self.user.EnumDisplaySettingsW(None, index, ctypes.byref(mode)):
            return mode
        return None

    def current_mode(self):
        mode = self._mode(self.ENUM_CURRENT)
        if mode is None:
            return None
        return mode.dmPelsWidth, mode.dmPelsHeight, mode.dmDisplayFrequency

    def native_mode(self):
        """The mode saved in Windows display settings."""
        mode = self._mode(self.ENUM_REGISTRY)
        if mode is None:
            return None
        return mode.dmPelsWidth, mode.dmPelsHeight, mode.dmDisplayFrequency

    def set_mode(self, width, height):
        """Test, then apply a mode. The change is temporary (not written to the registry)."""
        matches, index = [], 0
        while True:
            mode = self._mode(index)
            if mode is None:
                break
            if (mode.dmPelsWidth, mode.dmPelsHeight, mode.dmBitsPerPel) == (width, height, 32):
                matches.append(mode)
            index += 1
        if not matches:
            return False, (f"{width}x{height} is not offered by your display driver. Create it as "
                           "a custom resolution in your GPU software first, then try again.")
        native = self.native_mode()
        limit = native[2] if native else 0
        within = [m for m in matches if m.dmDisplayFrequency <= limit]
        best = max(within or matches, key=lambda m: m.dmDisplayFrequency)
        best.dmFields = self.DM_BITS | self.DM_WIDTH | self.DM_HEIGHT | self.DM_FREQ
        result = self.user.ChangeDisplaySettingsW(ctypes.byref(best), self.CDS_TEST)
        if result == 0:
            result = self.user.ChangeDisplaySettingsW(ctypes.byref(best), 0)
        if result != 0:
            return False, f"Windows rejected {width}x{height} (code {result}). Nothing was saved."
        return True, f"Now using {width}x{height} at {best.dmDisplayFrequency} Hz."

    def restore_mode(self):
        return self.user.ChangeDisplaySettingsW(None, 0) == 0

    # Gamma ramp (primary display)
    def get_ramp(self):
        dc = self.user.GetDC(None)
        if not dc:
            return None
        try:
            ramp = GammaRamp()
            if not self.gdi.GetDeviceGammaRamp(dc, ctypes.byref(ramp)):
                return None
            return [list(channel) for channel in ramp]
        finally:
            self.user.ReleaseDC(None, dc)

    def set_ramp(self, values):
        dc = self.user.GetDC(None)
        if not dc:
            return False
        try:
            ramp = GammaRamp()
            for c in range(3):
                ramp[c][:] = values[c]
            return bool(self.gdi.SetDeviceGammaRamp(dc, ctypes.byref(ramp)))
        finally:
            self.user.ReleaseDC(None, dc)

    # Overlay window
    def make_overlay(self, child_id, x, y, size, key_color, opacity):
        """Make our own Tk overlay click-through, color-keyed and topmost."""
        hwnd = self.user.GetAncestor(child_id, 2)  # GA_ROOT
        style = self.user.GetWindowLongW(hwnd, self.GWL_EXSTYLE)
        if style & self.CLICK_THROUGH != self.CLICK_THROUGH:
            self.user.SetWindowLongW(hwnd, self.GWL_EXSTYLE, style | self.CLICK_THROUGH)
        r, g, b = (int(key_color[i:i + 2], 16) for i in (1, 3, 5))
        colorref = r | (g << 8) | (b << 16)
        alpha = int(round(255 * opacity / 100))
        self.user.SetLayeredWindowAttributes(hwnd, colorref, alpha, 0x1 | 0x2)
        # HWND_TOPMOST, SWP_NOACTIVATE
        self.user.SetWindowPos(hwnd, wintypes.HWND(-1), x, y, size, size, 0x0010)

    def foreground_window(self):
        return self.user.GetForegroundWindow()

    def focus_window(self, hwnd):
        if hwnd:
            self.user.SetForegroundWindow(hwnd)

    # Global hotkeys: RegisterHotKey is the standard shortcut API, not a keyboard hook.
    def start_hotkeys(self, bindings, events):
        """bindings: {id: (virtual_key, name)}. Returns the names that failed."""
        ready, failed = threading.Event(), []

        def pump():
            msg = wintypes.MSG()
            self.user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # create the queue
            self._hotkey_thread_id = self.kernel.GetCurrentThreadId()
            for ident, (key, name) in bindings.items():
                # MOD_ALT | MOD_CONTROL | MOD_NOREPEAT
                if not self.user.RegisterHotKey(None, ident, 0x1 | 0x2 | 0x4000, key):
                    failed.append(name)
            ready.set()
            while self.user.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == self.WM_HOTKEY:
                    events.put(int(msg.wParam))
            for ident in bindings:
                self.user.UnregisterHotKey(None, ident)

        self._hotkey_thread = threading.Thread(target=pump, daemon=True)
        self._hotkey_thread.start()
        ready.wait(2)
        return failed

    def stop_hotkeys(self):
        if self._hotkey_thread and self._hotkey_thread.is_alive():
            self.user.PostThreadMessageW(self._hotkey_thread_id, self.WM_QUIT, 0, 0)
            self._hotkey_thread.join(1)


# ---------------------------------------------------------------- widgets

def label(parent, text, size=10, color=TEXT, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w", justify="left",
                    font=(FONT, size, "bold" if bold else "normal"), **kw)


def button(parent, text, command, primary=False, **kw):
    base, hover = (ORANGE, ORANGE_HI) if primary else (FIELD, PURPLE)
    widget = tk.Button(parent, text=text, command=command, bg=base, activebackground=hover,
                       fg=BG if primary else TEXT, activeforeground=BG if primary else TEXT,
                       relief="flat", bd=0, padx=14, pady=6, cursor="hand2",
                       font=(FONT, 10, "bold" if primary else "normal"), **kw)
    widget.base_color = base
    widget.bind("<Enter>", lambda _e: widget.configure(bg=hover))
    widget.bind("<Leave>", lambda _e: widget.configure(bg=widget.base_color))
    return widget


def card(parent, title):
    outer = tk.Frame(parent, bg=PANEL, highlightthickness=1, highlightbackground=PURPLE,
                     highlightcolor=PURPLE)
    outer.pack(fill="x", padx=14, pady=7)
    label(outer, title, 12, ORANGE_HI, True).pack(fill="x", padx=14, pady=(10, 4))
    body = tk.Frame(outer, bg=PANEL)
    body.pack(fill="x", padx=14, pady=(0, 12))
    return body


class Slider(tk.Frame):
    """Orange slider. on_change fires only for user input, never for set()."""

    def __init__(self, parent, text, low, high, step, value, on_change, scale=1.0):
        super().__init__(parent, bg=parent["bg"])
        self.low, self.high, self.step, self.on_change = low, high, step, on_change
        self.pad = int(9 * scale)
        top = tk.Frame(self, bg=self["bg"])
        top.pack(fill="x")
        label(top, text, 10, MUTED).pack(side="left")
        self.readout = label(top, "", 10, TEXT, True)
        self.readout.pack(side="right")
        self.canvas = tk.Canvas(self, height=self.pad * 2 + 4, bg=self["bg"],
                                highlightthickness=0, takefocus=1, cursor="hand2")
        self.canvas.pack(fill="x")
        self.canvas.bind("<Configure>", lambda _e: self.redraw())
        self.canvas.bind("<Button-1>", self._click)
        self.canvas.bind("<B1-Motion>", self._click)
        self.canvas.bind("<Left>", lambda _e: self._user(self.value - self.step))
        self.canvas.bind("<Right>", lambda _e: self._user(self.value + self.step))
        self.canvas.bind("<FocusIn>", lambda _e: self.redraw())
        self.canvas.bind("<FocusOut>", lambda _e: self.redraw())
        self.set(value)

    def set(self, value):
        value = clamp(value, self.low, self.high)
        value = round(round(value / self.step) * self.step, 2)
        self.value = value if self.step < 1 else int(value)
        self.readout.configure(text=f"{self.value:.2f}" if self.step < 1 else str(self.value))
        self.redraw()

    def redraw(self):
        c = self.canvas
        c.delete("all")
        width, mid = max(c.winfo_width(), 40), self.pad + 2
        x = self.pad + (width - 2 * self.pad) * (self.value - self.low) / (self.high - self.low)
        c.create_line(self.pad, mid, width - self.pad, mid, fill=FIELD, width=6, capstyle="round")
        c.create_line(self.pad, mid, x, mid, fill=ORANGE, width=6, capstyle="round")
        ring = TEXT if c.focus_displayof() == c else PURPLE_HI
        r = self.pad - 1
        c.create_oval(x - r, mid - r, x + r, mid + r, fill=ORANGE_HI, outline=ring, width=2)

    def _click(self, event):
        self.canvas.focus_set()
        span = max(self.canvas.winfo_width() - 2 * self.pad, 1)
        fraction = clamp((event.x - self.pad) / span, 0.0, 1.0)
        self._user(self.low + fraction * (self.high - self.low))

    def _user(self, value):
        before = self.value
        self.set(value)
        if self.value != before:
            self.on_change(self.value)


class ScrollPage(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        bar = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.body = tk.Frame(self.canvas, bg=BG)
        window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))

    def scroll(self, event):
        if self.body.winfo_reqheight() > self.canvas.winfo_height():
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")


# ---------------------------------------------------------------- application

class RayColorApp:
    HOTKEYS = {1: (ord("X"), "Ctrl+Alt+X"), 2: (ord("R"), "Ctrl+Alt+R"),
               3: (ord("N"), "Ctrl+Alt+N")}

    def __init__(self, root, api):
        self.root, self.api = root, api
        self.config = merge_config(read_json(CONFIG_PATH))
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self.overlay = None
        self.overlay_canvas = None
        self.crosshair_on = False
        self.resolution_changed = False
        self.colors_changed = False
        self.confirm_window = None
        self.closed = False
        self.save_job = self.color_job = self.confirm_job = None
        self.events = queue.Queue()

        self._load_original_ramp()
        self._build_ui()

        failed = api.start_hotkeys(self.HOTKEYS, self.events)
        root.bind("<F8>", lambda _e: self.toggle_crosshair())
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind_all("<MouseWheel>", self._wheel)
        atexit.register(self.cleanup)
        if failed:
            self.status("Hotkey already used by another app: " + ", ".join(failed))
        if self.config["color"]["apply_on_start"]:
            self.apply_colors()
        self._poll_events()
        self._keep_overlay()

    # ----- layout
    def px(self, value):
        return int(value * self.scale)

    def _build_ui(self):
        root = self.root
        root.title(APP_NAME)
        root.configure(bg=BG)
        screen_w, screen_h = self.api.screen_size()
        width = min(self.px(680), screen_w - 40)
        height = min(self.px(740), screen_h - 90)
        root.geometry(f"{width}x{height}")
        root.minsize(min(self.px(520), width), min(self.px(420), height))

        header = tk.Frame(root, bg=PANEL)
        header.pack(fill="x")
        label(header, APP_NAME, 22, TEXT, True).pack(side="left", padx=16, pady=8)
        label(header, "desktop comfort utility", 10, MUTED).pack(side="left", pady=(14, 8))
        tk.Frame(root, bg=PURPLE_HI, height=3).pack(fill="x")

        tabs = tk.Frame(root, bg=BG)
        tabs.pack(fill="x", padx=14, pady=(10, 2))

        # Footer is packed before the pages so it can never be squeezed off screen.
        footer = tk.Frame(root, bg=PANEL)
        footer.pack(side="bottom", fill="x")
        self.status_label = label(footer, "Ready.", 9, ORANGE_HI)
        self.status_label.pack(fill="x", padx=14, pady=(6, 2))
        note = label(footer, DISCLAIMER, 8, MUTED)
        note.pack(fill="x", padx=14, pady=(0, 8))
        for widget in (self.status_label, note):
            widget.bind("<Configure>", lambda e: e.widget.configure(wraplength=e.width - 4))

        holder = tk.Frame(root, bg=BG)
        holder.pack(fill="both", expand=True)
        self.pages, self.tab_buttons = {}, {}
        builders = (("Crosshair", self._build_crosshair),
                    ("Resolution", self._build_resolution),
                    ("Display Colors", self._build_colors))
        for name, builder in builders:
            page = ScrollPage(holder)
            page.place(relwidth=1, relheight=1)
            builder(page.body)
            self.pages[name] = page
            tab = button(tabs, name, lambda n=name: self.show_page(n))
            tab.pack(side="left", padx=(0, 6))
            self.tab_buttons[name] = tab
        self.show_page("Crosshair")

    def show_page(self, name):
        self.current_page = self.pages[name]
        self.current_page.tkraise()
        for key, tab in self.tab_buttons.items():
            tab.base_color = PURPLE if key == name else FIELD
            tab.configure(bg=tab.base_color)

    def _wheel(self, event):
        if str(event.widget).startswith(str(self.current_page)):
            self.current_page.scroll(event)

    def status(self, message):
        self.status_label.configure(text=message)

    def _check(self, parent, text, variable, command):
        return tk.Checkbutton(parent, text=text, variable=variable, command=command,
                              bg=parent["bg"], fg=TEXT, activebackground=parent["bg"],
                              activeforeground=ORANGE_HI, selectcolor=FIELD,
                              highlightthickness=0, font=(FONT, 10), anchor="w")

    def schedule_save(self):
        if self.save_job:
            self.root.after_cancel(self.save_job)
        self.save_job = self.root.after(500, self.save)

    def save(self):
        self.save_job = None
        self.config["resolution"]["notes"] = self.notes.get("1.0", "end-1c")
        if not write_json(CONFIG_PATH, self.config):
            self.status(f"Could not save settings to {CONFIG_PATH}")

    # ----- crosshair
    def _build_crosshair(self, page):
        cfg = self.config["crosshair"]
        body = card(page, "Crosshair overlay")
        self.toggle_button = button(body, "Turn crosshair ON", self.toggle_crosshair, True)
        self.toggle_button.pack(fill="x")
        label(body, "Hotkeys: Ctrl+Alt+X anywhere, F8 in this window. Visible over desktop, "
                    "windowed and borderless apps, not exclusive fullscreen.", 9, MUTED,
              wraplength=self.px(560)).pack(fill="x", pady=(6, 0))

        body = card(page, "Shape and preview")
        self.preview = tk.Canvas(body, width=self.px(180), height=self.px(160), bg=BG,
                                 highlightthickness=1, highlightbackground=FIELD)
        self.preview.pack(side="right", padx=(10, 0))
        self.shape_var = tk.StringVar(value=cfg["shape"])
        for shape in SHAPES:
            tk.Radiobutton(body, text=shape, value=shape, variable=self.shape_var,
                           command=lambda: self.set_cross("shape", self.shape_var.get()),
                           bg=PANEL, fg=TEXT, activebackground=PANEL, activeforeground=ORANGE_HI,
                           selectcolor=FIELD, highlightthickness=0, anchor="w",
                           font=(FONT, 10)).pack(fill="x")
        self.outline_var = tk.BooleanVar(value=cfg["outline"])
        self._check(body, "Black outline", self.outline_var,
                    lambda: self.set_cross("outline", self.outline_var.get())).pack(fill="x",
                                                                                   pady=(8, 0))

        body = card(page, "Dimensions")
        for key, (text, low, high, step) in CROSS_RANGES.items():
            Slider(body, text, low, high, step, cfg[key],
                   lambda value, k=key: self.set_cross(k, value), self.scale).pack(fill="x", pady=3)

        body = card(page, "Color")
        grid = tk.Frame(body, bg=PANEL)
        grid.pack(fill="x")
        for index, (color, name) in enumerate(SWATCHES):
            swatch = tk.Button(grid, text=name, bg=color, activebackground=color,
                               fg="#FFFFFF" if color in ("#9333EA", "#FF0000") else "#000000",
                               relief="flat", bd=0, cursor="hand2", font=(FONT, 9), pady=4,
                               command=lambda c=color: self.set_cross("color", c))
            swatch.grid(row=index // 5, column=index % 5, sticky="ew", padx=2, pady=2)
        for column in range(5):
            grid.columnconfigure(column, weight=1, uniform="swatch")
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=(8, 0))
        button(row, "Custom color...", self.pick_color).pack(side="left")
        self.color_chip = tk.Label(row, width=12, font=(FONT, 9, "bold"))
        self.color_chip.pack(side="left", padx=10, fill="y")
        self.refresh_preview()

    def set_cross(self, key, value):
        self.config["crosshair"][key] = value
        self.refresh_preview()
        self.draw_overlay()
        self.schedule_save()

    def pick_color(self):
        _rgb, hex_color = colorchooser.askcolor(self.config["crosshair"]["color"],
                                                parent=self.root, title="Crosshair color")
        if hex_color:
            self.set_cross("color", str(hex_color).upper())

    def refresh_preview(self):
        cfg = self.config["crosshair"]
        self.preview.delete("all")
        center_x, center_y = self.px(90), self.px(80)
        draw_crosshair(self.preview, 0, cfg)
        self.preview.move("all", center_x, center_y)
        if hasattr(self, "color_chip"):
            self.color_chip.configure(text=cfg["color"].upper(), bg=cfg["color"], fg="#000000"
                                      if cfg["color"].upper() != "#000000" else "#FFFFFF")

    def toggle_crosshair(self):
        self.crosshair_on = not self.crosshair_on
        if self.crosshair_on:
            previous = self.api.foreground_window()
            if self.overlay is None:
                self.overlay = tk.Toplevel(self.root)
                self.overlay.withdraw()
                self.overlay.overrideredirect(True)
                self.overlay.configure(bg=OVERLAY_KEY)
                self.overlay.attributes("-topmost", True)
                self.overlay_canvas = tk.Canvas(self.overlay, bg=OVERLAY_KEY,
                                                highlightthickness=0, bd=0)
                self.overlay_canvas.pack(fill="both", expand=True)
            self.overlay.deiconify()
            self.overlay.update_idletasks()
            self.draw_overlay()
            self.api.focus_window(previous)  # never steal focus from the app in front
        elif self.overlay is not None:
            self.overlay.withdraw()
        text = "Turn crosshair OFF" if self.crosshair_on else "Turn crosshair ON"
        self.toggle_button.configure(text=text)
        self.status(f"Crosshair {'on' if self.crosshair_on else 'off'}.")

    def overlay_geometry(self):
        cfg = self.config["crosshair"]
        size = 2 * (cfg["size"] + cfg["gap"] + cfg["thickness"] + 4)
        width, height = self.api.screen_size()
        return size, width // 2 - size // 2, height // 2 - size // 2

    def draw_overlay(self):
        if self.overlay is None:
            return
        size, x, y = self.overlay_geometry()
        self.overlay_canvas.delete("all")
        draw_crosshair(self.overlay_canvas, size // 2, self.config["crosshair"])
        self.overlay.geometry(f"{size}x{size}+{x}+{y}")
        if self.overlay.state() == "normal":  # style only once the real window exists
            self._style_overlay()

    def _style_overlay(self):
        size, x, y = self.overlay_geometry()
        self.api.make_overlay(self.overlay_canvas.winfo_id(), x, y, size, OVERLAY_KEY,
                              self.config["crosshair"]["opacity"])

    def _keep_overlay(self):
        """Stay centered and on top, including after a resolution change."""
        if self.crosshair_on and self.overlay is not None:
            self._style_overlay()
        self.root.after(1000, self._keep_overlay)

    # ----- resolution
    def _build_resolution(self, page):
        cfg = self.config["resolution"]
        body = card(page, "Display mode (primary monitor)")
        self.mode_label = label(body, "", 10, MUTED)
        self.mode_label.pack(fill="x")
        button(body, "Revert to Native Resolution", self.revert_resolution, True).pack(
            fill="x", pady=(8, 0))
        label(body, "Emergency hotkey: Ctrl+Alt+N. Changes are temporary and are also undone "
                    "when you exit Ray Color.", 9, MUTED, wraplength=self.px(560)).pack(
            fill="x", pady=(6, 0))

        body = card(page, "Choose a resolution")
        presets = tk.Frame(body, bg=PANEL)
        presets.pack(fill="x")
        for index, (w, h) in enumerate(RES_PRESETS):
            text = f"{w}x{h}  {aspect_text(w, h).split()[0]}"
            button(presets, text, lambda a=w, b=h: self.select_resolution(a, b)).grid(
                row=index // 3, column=index % 3, sticky="ew", padx=2, pady=2)
        for column in range(3):
            presets.columnconfigure(column, weight=1, uniform="preset")

        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=(10, 4))
        self.width_var = tk.StringVar(value=str(cfg["width"]))
        self.height_var = tk.StringVar(value=str(cfg["height"]))
        for text, variable in (("Width", self.width_var), ("Height", self.height_var)):
            label(row, text, 10, MUTED).pack(side="left", padx=(0, 4))
            tk.Entry(row, textvariable=variable, width=7, bg=FIELD, fg=TEXT,
                     insertbackground=ORANGE, relief="flat", font=(FONT, 11),
                     highlightthickness=1, highlightbackground=PURPLE,
                     highlightcolor=ORANGE).pack(side="left", padx=(0, 12), ipady=3)
        self.aspect_label = label(body, "", 11, ORANGE_HI, True)
        self.aspect_label.pack(fill="x", pady=4)
        self.width_var.trace_add("write", lambda *_a: self.update_aspect())
        self.height_var.trace_add("write", lambda *_a: self.update_aspect())
        self.confirm_var = tk.BooleanVar(value=cfg["confirm"])
        self._check(body, "Auto-revert after 10 seconds unless I confirm (recommended)",
                    self.confirm_var, self.set_confirm).pack(fill="x")
        button(body, "Test and Apply", self.apply_resolution, True).pack(fill="x", pady=(8, 0))

        body = card(page, "Stretched look: set GPU scaling (no game files touched)")
        tips = (
            "NVIDIA: NVIDIA App > System > Displays (or Control Panel > Adjust desktop size and "
            "position). Scaling mode: Full-screen. Perform scaling on: GPU.",
            "AMD: AMD Software: Adrenalin Edition > display settings. Turn GPU Scaling on, "
            "Scaling Mode: Full panel.",
            "Intel: Intel Graphics Software > Display. Scaling Mode: GPU Scaling, then choose "
            "Stretched.",
            "Menu names change between driver versions. Some laptops and games ignore GPU "
            "scaling; some games also need the same resolution selected in their video menu.",
        )
        for tip in tips:
            label(body, tip, 9, TEXT, wraplength=self.px(560)).pack(fill="x", pady=2)

        body = card(page, "My notes")
        self.notes = tk.Text(body, height=4, bg=FIELD, fg=TEXT, insertbackground=ORANGE,
                             relief="flat", wrap="word", font=(FONT, 10))
        self.notes.insert("1.0", cfg["notes"])
        self.notes.pack(fill="x")
        self.notes.bind("<KeyRelease>", lambda _e: self.schedule_save())
        self.update_aspect()
        self.refresh_mode_label()

    def set_confirm(self):
        self.config["resolution"]["confirm"] = self.confirm_var.get()
        self.schedule_save()

    def select_resolution(self, width, height):
        self.width_var.set(str(width))
        self.height_var.set(str(height))

    def entered_resolution(self):
        try:
            width, height = int(self.width_var.get()), int(self.height_var.get())
        except ValueError:
            return None
        if 320 <= width <= 16384 and 200 <= height <= 16384:
            return width, height
        return None

    def update_aspect(self):
        size = self.entered_resolution()
        if size is None:
            self.aspect_label.configure(text="Enter a valid width and height.")
            return
        self.aspect_label.configure(text=f"Aspect ratio: {aspect_text(*size)}")
        self.config["resolution"]["width"], self.config["resolution"]["height"] = size
        if hasattr(self, "notes"):
            self.schedule_save()

    def refresh_mode_label(self):
        current, native = self.api.current_mode(), self.api.native_mode()
        parts = []
        if current:
            parts.append(f"Current: {current[0]}x{current[1]} @ {current[2]} Hz")
        if native:
            parts.append(f"Native (Windows setting): {native[0]}x{native[1]} @ {native[2]} Hz")
        self.mode_label.configure(text="\n".join(parts) or "Display information unavailable.")

    def apply_resolution(self):
        size = self.entered_resolution()
        if size is None:
            self.status("Enter a valid width and height first.")
            return
        if self.confirm_window is not None:
            return
        ok, message = self.api.set_mode(*size)
        self.status(message)
        if ok:
            self.resolution_changed = True
            self.root.after(600, self.refresh_mode_label)
            if self.confirm_var.get():
                self.ask_keep_resolution()

    def ask_keep_resolution(self):
        window = self.confirm_window = tk.Toplevel(self.root)
        window.title("Keep this resolution?")
        window.configure(bg=PANEL, highlightthickness=2, highlightbackground=ORANGE)
        window.resizable(False, False)
        window.attributes("-topmost", True)
        message = label(window, "", 12, TEXT, True)
        message.pack(padx=24, pady=(20, 12))
        row = tk.Frame(window, bg=PANEL)
        row.pack(pady=(0, 18))
        button(row, "Keep", self.keep_resolution).pack(side="left", padx=6)
        revert = button(row, "Revert now", self.revert_resolution, True)
        revert.pack(side="left", padx=6)
        window.protocol("WM_DELETE_WINDOW", self.revert_resolution)
        window.bind("<Escape>", lambda _e: self.revert_resolution())
        window.bind("<Return>", lambda _e: self.revert_resolution())

        def countdown(seconds):
            if seconds <= 0:
                self.revert_resolution()
                return
            message.configure(text=f"Keep this resolution?\nReverting in {seconds} seconds.")
            self.confirm_job = self.root.after(1000, countdown, seconds - 1)

        def place():
            if self.confirm_window is not window:
                return
            screen_w, screen_h = self.api.screen_size()
            window.geometry(f"+{(screen_w - window.winfo_reqwidth()) // 2}"
                            f"+{(screen_h - window.winfo_reqheight()) // 2}")
            window.lift()
            revert.focus_force()
            try:
                window.grab_set()
            except tk.TclError:
                pass

        countdown(10)
        self.root.after(500, place)

    def close_confirm(self):
        if self.confirm_job:
            self.root.after_cancel(self.confirm_job)
            self.confirm_job = None
        if self.confirm_window is not None:
            self.confirm_window.destroy()
            self.confirm_window = None

    def keep_resolution(self):
        self.close_confirm()
        self.status("Resolution kept until you revert or exit Ray Color.")

    def revert_resolution(self):
        self.close_confirm()
        if self.api.restore_mode():
            self.resolution_changed = False
            self.status("Native resolution restored.")
        else:
            self.status("Could not restore automatically. Use Windows Settings > System > Display.")
        self.root.after(600, self.refresh_mode_label)

    # ----- colors
    def _load_original_ramp(self):
        """Remember the untouched ramp; recover it if the last session ended abruptly."""
        saved = read_json(RECOVERY_PATH)
        self.recovered = False
        if valid_ramp(saved):
            self.original_ramp = saved
            if self.api.set_ramp(saved):
                self.recovered = True
                self._remove_recovery()
            else:
                self.colors_changed = True  # retry on reset and on exit
        else:
            self.original_ramp = self.api.get_ramp()

    def _build_colors(self, page):
        cfg = self.config["color"]
        body = card(page, "Reset")
        button(body, "Reset Display Colors", self.reset_colors, True).pack(fill="x")
        label(body, "Emergency hotkey: Ctrl+Alt+R. Original colors also return when you exit.",
              9, MUTED).pack(fill="x", pady=(6, 0))

        body = card(page, "Presets")
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x")
        for column, name in enumerate(COLOR_PRESETS):
            button(row, name, lambda n=name: self.use_preset(n)).grid(row=0, column=column,
                                                                      sticky="ew", padx=2)
            row.columnconfigure(column, weight=1)

        body = card(page, "Fine tuning (primary display)")
        self.color_sliders = {}
        for key, (text, low, high, step) in COLOR_RANGES.items():
            slider = Slider(body, text, low, high, step, cfg[key],
                            lambda value, k=key: self.set_color(k, value), self.scale)
            slider.pack(fill="x", pady=3)
            self.color_sliders[key] = slider
        button(body, "Apply current sliders", self.apply_colors).pack(fill="x", pady=(8, 4))
        self.startup_var = tk.BooleanVar(value=cfg["apply_on_start"])
        self._check(body, "Apply my saved colors when Ray Color starts", self.startup_var,
                    self.set_apply_on_start).pack(fill="x")
        label(body, "HDR, Night light, f.lux or your GPU software can override these. Windows "
                    "may refuse extreme combinations. Brightness here adjusts the image, not the "
                    "monitor backlight.", 9, MUTED, wraplength=self.px(560)).pack(fill="x",
                                                                                 pady=(6, 0))
        if self.recovered:
            self.status("Restored display colors left over from the previous session.")

    def set_apply_on_start(self):
        self.config["color"]["apply_on_start"] = self.startup_var.get()
        self.schedule_save()

    def set_color(self, key, value):
        self.config["color"][key] = value
        if self.color_job is None:  # throttle while dragging
            self.color_job = self.root.after(30, self.apply_colors)
        self.schedule_save()

    def use_preset(self, name):
        for key, value in COLOR_PRESETS[name].items():
            self.config["color"][key] = value
            self.color_sliders[key].set(value)
        self.schedule_save()
        if name == "Default":
            self.restore_colors()
        else:
            self.apply_colors()

    def apply_colors(self):
        if self.color_job:
            self.root.after_cancel(self.color_job)
            self.color_job = None
        values = {key: self.config["color"][key] for key in COLOR_DEFAULTS}
        if values == COLOR_DEFAULTS:
            self.restore_colors()
            return
        if self.original_ramp is None:
            self.status("This display does not allow gamma adjustment (common with HDR or "
                        "remote desktop).")
            return
        # Written before the first change so a crash can be undone on next launch.
        if not self.colors_changed and not write_json(RECOVERY_PATH, self.original_ramp):
            self.status("Cannot write the recovery file, so colors were left unchanged.")
            return
        if self.api.set_ramp(build_ramp(self.original_ramp, **values)):
            self.colors_changed = True
            self.status("Display colors applied.")
        else:
            if not self.colors_changed:
                self._remove_recovery()
            self.status("Windows refused those values. Try settings closer to default.")

    def _remove_recovery(self):
        try:
            RECOVERY_PATH.unlink()
        except OSError:
            pass

    def restore_colors(self):
        if self.color_job:
            self.root.after_cancel(self.color_job)
            self.color_job = None
        if not self.colors_changed:
            self.status("Display colors are at their original values.")
            return True
        if self.api.set_ramp(self.original_ramp):
            self.colors_changed = False
            self._remove_recovery()
            self.status("Original display colors restored.")
            return True
        self.status("Could not restore colors. Restarting Windows will reset them.")
        return False

    def reset_colors(self):
        for key, value in COLOR_DEFAULTS.items():
            self.config["color"][key] = value
            self.color_sliders[key].set(value)
        self.schedule_save()
        if self.colors_changed:
            self.restore_colors()
        elif self.api.set_ramp(self.original_ramp or linear_ramp()):
            self.status("Original display colors restored.")
        else:
            self.status("Windows did not accept the reset. Restarting Windows will reset colors.")

    # ----- lifecycle
    def _poll_events(self):
        actions = {1: self.toggle_crosshair, 2: self.reset_colors, 3: self.revert_resolution}
        while True:
            try:
                ident = self.events.get_nowait()
            except queue.Empty:
                break
            actions[ident]()
        self.root.after(50, self._poll_events)

    def cleanup(self):
        """Undo every system change. Safe to call more than once."""
        if self.closed:
            return
        self.closed = True
        if self.colors_changed and self.api.set_ramp(self.original_ramp):
            self.colors_changed = False
            self._remove_recovery()
        if self.resolution_changed and self.api.restore_mode():
            self.resolution_changed = False
        self.api.stop_hotkeys()

    def close(self):
        try:
            self.save()
        finally:
            self.cleanup()
            self.root.destroy()


def main():
    if sys.platform != "win32":
        print(f"{APP_NAME} runs on Windows only.")
        return 1
    WinAPI.enable_dpi_awareness()  # must happen before the first window exists
    api = WinAPI()
    root = tk.Tk()
    if not api.single_instance():
        root.withdraw()
        messagebox.showinfo(APP_NAME, "Ray Color is already running.")
        root.destroy()
        return 0
    app = RayColorApp(root, api)
    try:
        root.mainloop()
    finally:
        app.cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main())
