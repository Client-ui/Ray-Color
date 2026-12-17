"""Screen stretch: show the middle of the screen enlarged by different amounts horizontally and
vertically, without changing the display resolution.

It uses the Windows Magnification API (the one behind the built-in Magnifier): a click-through,
always-on-top host window holds a magnifier control whose source rectangle is the centre of the
screen and whose transform scales x and y independently. Our own windows are excluded from the
capture, so the crosshair stays crisp and unstretched.

Limits (by design of Windows, not something an app can change):
  * Games in exclusive fullscreen bypass it. Use windowed or borderless fullscreen.
  * It is a picture. The mouse still works on the real, unstretched desktop.
"""

import ctypes
import tkinter as tk
from ctypes import wintypes

from .core import STRETCH_RANGE, clamp


class MagTransform(ctypes.Structure):
    _fields_ = [("matrix", (ctypes.c_float * 3) * 3)]


class ScreenStretch:
    """Controller. api is the WinAPI object (only .user is used). Safe to call from Tk's thread."""

    WS_CHILD, WS_VISIBLE = 0x40000000, 0x10000000
    EX = 0x80000 | 0x20 | 0x80 | 0x08000000  # layered, transparent, toolwindow, noactivate
    FRAME_MS = 16

    def __init__(self, root, api):
        self.root, self.api = root, api
        self.host = self.mag = None
        self.lib = None
        self.after_id = None
        self.rect = None           # (left, top, width, height) of the monitor
        self.factor = (1.0, 1.0)
        self.exclude = []
        self.error = ""

    @property
    def running(self):
        return self.host is not None

    def _load(self):
        if self.lib is not None:
            return True
        try:
            lib = ctypes.WinDLL("Magnification.dll", use_last_error=True)
            lib.MagInitialize.restype = wintypes.BOOL
            lib.MagUninitialize.restype = wintypes.BOOL
            lib.MagSetWindowSource.argtypes = [wintypes.HWND, wintypes.RECT]
            lib.MagSetWindowSource.restype = wintypes.BOOL
            lib.MagSetWindowTransform.argtypes = [wintypes.HWND, ctypes.POINTER(MagTransform)]
            lib.MagSetWindowTransform.restype = wintypes.BOOL
            lib.MagSetWindowFilterList.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_int,
                                                   ctypes.POINTER(wintypes.HWND)]
            lib.MagSetWindowFilterList.restype = wintypes.BOOL
            if not lib.MagInitialize():
                self.error = "Windows would not start the magnification service."
                return False
            self.lib = lib
            return True
        except (OSError, AttributeError) as exc:
            self.error = f"Magnification API unavailable ({exc})."
            return False

    def start(self, rect, sx, sy, exclude_ids=()):
        """rect = (left, top, width, height) of the monitor to stretch. exclude_ids: Tk window
        ids (winfo_id) of windows that must not be stretched, like the crosshair overlay."""
        self.stop()
        self.error = ""
        if not self._load():
            return False
        user = self.api.user
        left, top, width, height = rect
        self.rect = rect
        self.set_factor(sx, sy)
        host = tk.Toplevel(self.root)
        host.withdraw()
        host.overrideredirect(True)
        host.configure(bg="#000000")
        host.attributes("-topmost", True)
        host.geometry(f"{width}x{height}+{left}+{top}")
        host.update_idletasks()
        try:
            hwnd = user.GetAncestor(host.winfo_id(), 2)
            style = user.GetWindowLongW(hwnd, -20)
            user.SetWindowLongW(hwnd, -20, style | self.EX)
            user.SetLayeredWindowAttributes(hwnd, 0, 255, 0x2)
            host.deiconify()
            host.update_idletasks()
            user.SetWindowPos(hwnd, wintypes.HWND(-1), left, top, width, height, 0x0010)
            user.CreateWindowExW.restype = wintypes.HWND
            user.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                             wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                             ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                             wintypes.HINSTANCE, wintypes.LPVOID]
            mag = user.CreateWindowExW(0, "Magnifier", "RayColorStretch", self.WS_CHILD | self.WS_VISIBLE,
                                       0, 0, width, height, hwnd, None, None, None)
        except (OSError, AttributeError) as exc:
            host.destroy()
            self.error = f"Could not create the stretch window ({exc})."
            return False
        if not mag:
            host.destroy()
            self.error = "Windows would not create the magnifier window."
            return False
        self.host, self.mag, self.hwnd = host, mag, hwnd
        self.exclude = [hwnd] + [user.GetAncestor(i, 2) for i in exclude_ids if i]
        self._apply_filter()
        self._apply_transform()
        self._tick()
        return True

    def set_factor(self, sx, sy):
        self.factor = (clamp(sx, *STRETCH_RANGE) / 100.0, clamp(sy, *STRETCH_RANGE) / 100.0)
        if self.running:
            self._apply_transform()

    def source_rect(self):
        """The part of the screen that is shown: centred, 1/factor of the monitor size."""
        left, top, width, height = self.rect
        sw, sh = int(round(width / self.factor[0])), int(round(height / self.factor[1]))
        return left + (width - sw) // 2, top + (height - sh) // 2, sw, sh

    def _apply_transform(self):
        transform = MagTransform()
        transform.matrix[0][0], transform.matrix[1][1], transform.matrix[2][2] = (
            self.factor[0], self.factor[1], 1.0)
        self.lib.MagSetWindowTransform(self.mag, ctypes.byref(transform))

    def _apply_filter(self):
        ids = (wintypes.HWND * max(1, len(self.exclude)))(*self.exclude)
        self.lib.MagSetWindowFilterList(self.mag, 0, len(self.exclude), ids)  # MW_FILTERMODE_EXCLUDE

    def refresh_exclusions(self, exclude_ids):
        if self.running:
            self.exclude = [self.hwnd] + [self.api.user.GetAncestor(i, 2) for i in exclude_ids if i]
            self._apply_filter()

    def _tick(self):
        if not self.running:
            return
        left, top, width, height = self.source_rect()
        rect = wintypes.RECT(left, top, left + width, top + height)
        self.lib.MagSetWindowSource(self.mag, rect)
        self.api.user.InvalidateRect(self.mag, None, False)
        self.after_id = self.root.after(self.FRAME_MS, self._tick)

    def raise_host(self):
        if self.running:
            self.api.user.SetWindowPos(self.hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    def stop(self):
        if self.after_id:
            try:
                self.root.after_cancel(self.after_id)
            except tk.TclError:
                pass
            self.after_id = None
        if self.host is not None:
            try:
                self.host.destroy()
            except tk.TclError:
                pass
        self.host = self.mag = None
