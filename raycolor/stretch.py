"""Screen stretch: show the middle of the screen enlarged by different amounts horizontally and
vertically, without changing the display resolution.

It uses the Windows Magnification API (the one behind the built-in Magnifier): a click-through,
always-on-top host window holds a magnifier control whose source rectangle is the centre of the
screen and whose transform scales x and y independently. Our own windows (the crosshair and this
app) are excluded from the capture, so they stay crisp and unstretched.

The host window is a plain native window created through ctypes, exactly like Microsoft's
Magnification sample. An earlier version used a Tk window as the host; Tk repaints its own black
client area over child windows, which is what produced a black screen.

If the picture still comes out black on some PC (a driver, a remote session or a hybrid GPU can
cause that), a self-check notices and switches to "compatibility mode": the same stretch drawn
with plain GDI, with our own windows hidden from the capture through SetWindowDisplayAffinity
(Windows 10 version 2004 or newer). It uses a little more CPU than the Magnification API.

Every Windows call is checked. If anything fails, the stretch is torn down and the reason is
reported instead of leaving a black overlay on the screen.

Limits (by design of Windows, not something an app can change):
  * Games in exclusive fullscreen bypass it. Use windowed or borderless fullscreen.
  * It is a picture. The mouse still works on the real, unstretched desktop.
"""

import ctypes
import tkinter as tk
from ctypes import wintypes

from .core import STRETCH_RANGE, clamp

WS_POPUP, WS_CHILD, WS_VISIBLE = 0x80000000, 0x40000000, 0x10000000
WS_EX_TOPMOST, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = 0x8, 0x20, 0x80
WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x80000, 0x08000000
LWA_ALPHA = 0x2
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
GA_ROOT = 2
WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0, 0x11
SRCCOPY, CAPTUREBLT, COLORONCOLOR = 0x00CC0020, 0x40000000, 3
BLACK_CHECK_MS = 700          # when the self-check looks at the result
MAX_FAILED_FRAMES = 30        # about half a second of failed updates, then we stop

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class MagTransform(ctypes.Structure):
    _fields_ = [("matrix", (ctypes.c_float * 3) * 3)]


class WndClassEx(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HANDLE),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HANDLE),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HANDLE)]


class _Native:
    """Private ctypes bindings with exact signatures (kept apart from the app's WinAPI object so
    nothing else is affected)."""

    CLASS_NAME = "RayColorStretchHost"

    def __init__(self):
        user = ctypes.WinDLL("user32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        W, I, U, B = wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.BOOL

        def declare(fn, restype, *argtypes):
            fn.restype, fn.argtypes = restype, list(argtypes)

        declare(kernel.GetModuleHandleW, wintypes.HINSTANCE, wintypes.LPCWSTR)
        declare(user.DefWindowProcW, LRESULT, W, U, wintypes.WPARAM, wintypes.LPARAM)
        declare(user.RegisterClassExW, wintypes.ATOM, ctypes.POINTER(WndClassEx))
        declare(user.LoadCursorW, wintypes.HANDLE, wintypes.HINSTANCE, ctypes.c_void_p)
        declare(user.CreateWindowExW, W, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                wintypes.DWORD, I, I, I, I, W, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)
        declare(user.DestroyWindow, B, W)
        declare(user.ShowWindow, B, W, I)
        declare(user.SetLayeredWindowAttributes, B, W, wintypes.DWORD, wintypes.BYTE, wintypes.DWORD)
        declare(user.SetWindowPos, B, W, W, I, I, I, I, U)
        declare(user.InvalidateRect, B, W, ctypes.c_void_p, B)
        declare(user.GetAncestor, W, W, U)
        declare(user.GetDC, wintypes.HDC, W)
        declare(user.ReleaseDC, I, W, wintypes.HDC)
        declare(user.SetWindowDisplayAffinity, B, W, wintypes.DWORD)
        gdi = ctypes.WinDLL("gdi32", use_last_error=True)
        D, O = wintypes.HDC, wintypes.HGDIOBJ
        declare(gdi.StretchBlt, B, D, I, I, I, I, D, I, I, I, I, wintypes.DWORD)
        declare(gdi.SetStretchBltMode, I, D, I)
        declare(gdi.CreateCompatibleDC, D, D)
        declare(gdi.CreateCompatibleBitmap, wintypes.HBITMAP, D, I, I)
        declare(gdi.SelectObject, O, D, O)
        declare(gdi.GetPixel, wintypes.DWORD, D, I, I)
        declare(gdi.DeleteObject, B, O)
        declare(gdi.DeleteDC, B, D)
        self.gdi = gdi
        self.user, self.kernel = user, kernel
        self.instance = kernel.GetModuleHandleW(None)

        # The window procedure must stay referenced for as long as the class exists.
        self._proc = WNDPROC(lambda hwnd, msg, wparam, lparam:
                             user.DefWindowProcW(hwnd, msg, wparam, lparam))
        wc = WndClassEx()
        wc.cbSize = ctypes.sizeof(WndClassEx)
        wc.lpfnWndProc = self._proc
        wc.hInstance = self.instance
        wc.hCursor = user.LoadCursorW(None, ctypes.c_void_p(32512))   # IDC_ARROW
        wc.lpszClassName = self.CLASS_NAME
        if not user.RegisterClassExW(ctypes.byref(wc)) and ctypes.get_last_error() != 1410:
            raise OSError(f"RegisterClassEx failed ({ctypes.get_last_error()})")   # 1410: exists

    def error(self):
        return ctypes.get_last_error()


_native = None


def native():
    global _native
    if _native is None:
        _native = _Native()
    return _native


class ScreenStretch:
    """Controller. `api` is the app's WinAPI object (kept for compatibility). Call from Tk's
    thread only: the host window's messages are pumped by Tk's event loop."""

    FRAME_MS = 16

    def __init__(self, root, api, on_fail=None, on_fallback=None):
        self.root, self.api = root, api
        self.on_fallback = on_fallback   # called when the self-check switched to compatibility mode
        self.compat = False
        self.check_id = None
        self.affinity = []
        self.on_fail = on_fail     # called (with the message) if a running stretch has to stop
        self.hwnd = self.mag = None
        self.lib = None
        self.after_id = None
        self.rect = None           # (left, top, width, height) of the monitor
        self.factor = (1.0, 1.0)
        self.exclude = []
        self.error = ""
        self._failed = 0

    @property
    def running(self):
        return self.hwnd is not None

    # ------------------------------------------------------------------ setup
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

    def _root_of(self, tk_id):
        try:
            return native().user.GetAncestor(tk_id, GA_ROOT) or None
        except (OSError, tk.TclError):
            return None

    def start(self, rect, sx, sy, exclude_ids=(), compat=False):
        """rect = (left, top, width, height) of the monitor to stretch. exclude_ids: Tk window
        ids (winfo_id) of windows that must not be stretched, like the crosshair overlay."""
        self.stop()
        self.error = ""
        if not self._load():
            return False
        try:
            nat = native()
        except OSError as exc:
            self.error = f"Could not prepare the stretch window ({exc})."
            return False
        user = nat.user
        left, top, width, height = (int(v) for v in rect)
        self.rect = (left, top, width, height)
        self.factor = (clamp(sx, *STRETCH_RANGE) / 100.0, clamp(sy, *STRETCH_RANGE) / 100.0)

        self.compat = bool(compat)
        host = user.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            nat.CLASS_NAME, "Ray Color stretch", WS_POPUP, left, top, width, height,
            None, None, nat.instance, None)
        if not host:
            self.error = f"Windows would not create the stretch window (error {nat.error()})."
            return False
        if not user.SetLayeredWindowAttributes(host, 0, 255, LWA_ALPHA):
            self.error = f"Could not make the stretch window layered (error {nat.error()})."
            user.DestroyWindow(host)
            return False
        if self.compat:
            roots = [h for h in (self._root_of(i) for i in exclude_ids if i) if h]
            return self._start_compat(host, left, top, width, height, roots)
        mag = user.CreateWindowExW(0, "Magnifier", "RayColorStretch", WS_CHILD | WS_VISIBLE,
                                   0, 0, width, height, host, None, nat.instance, None)
        if not mag:
            self.error = f"Windows would not create the magnifier (error {nat.error()})."
            user.DestroyWindow(host)
            return False
        self.hwnd, self.mag = host, mag
        self._failed = 0
        self.exclude = [host] + [h for h in (self._root_of(i) for i in exclude_ids if i) if h]

        # The host has no background brush, so until the magnifier paints it is invisible. If any
        # call fails we tear it down at once, so a failure can never leave a blank overlay.
        user.SetWindowPos(host, HWND_TOPMOST, left, top, width, height, SWP_NOACTIVATE)
        user.ShowWindow(host, SW_SHOWNOACTIVATE)
        problem = self._apply_filter() or self._apply_transform() or self._apply_source()
        if problem:
            self.error = problem
            self.stop()
            return False
        self._tick()
        self.check_id = self.root.after(BLACK_CHECK_MS, self._check_black)
        return True

    # ------------------------------------------------------------------ compatibility mode
    def _start_compat(self, host, left, top, width, height, roots):
        """roots: top-level handles of our own windows that must stay out of the picture."""
        nat = native()
        user = nat.user
        self.hwnd, self.mag = host, None
        self._failed = 0
        self.exclude = list(roots)
        user.SetWindowPos(host, HWND_TOPMOST, left, top, width, height, SWP_NOACTIVATE)
        # the host must not appear in its own capture, or the picture would feed back into itself
        if not user.SetWindowDisplayAffinity(host, WDA_EXCLUDEFROMCAPTURE):
            self.error = ("Compatibility mode needs Windows 10 version 2004 or newer "
                          f"(error {nat.error()}).")
            self.stop()
            return False
        self.affinity = [host]
        self._hide_ours_from_capture()
        user.ShowWindow(host, SW_SHOWNOACTIVATE)
        if not self._draw_compat():
            self.error = f"Windows would not copy the screen (error {nat.error()})."
            self.stop()
            return False
        self.after_id = self.root.after(self.FRAME_MS, self._tick_compat)
        return True

    def _hide_ours_from_capture(self):
        """Our app and crosshair are drawn on top of the picture, so they are left out of it."""
        user = native().user
        for hwnd in self.exclude:
            if hwnd not in self.affinity and user.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE):
                self.affinity.append(hwnd)

    def _draw_compat(self):
        nat = native()
        left, top, width, height = self.source_rect()
        dst_w, dst_h = self.rect[2], self.rect[3]
        screen = nat.user.GetDC(None)
        target = nat.user.GetDC(self.hwnd)
        if not screen or not target:
            if screen:
                nat.user.ReleaseDC(None, screen)
            if target:
                nat.user.ReleaseDC(self.hwnd, target)
            return False
        try:
            nat.gdi.SetStretchBltMode(target, COLORONCOLOR)
            return bool(nat.gdi.StretchBlt(target, 0, 0, dst_w, dst_h, screen, left, top, width,
                                           height, SRCCOPY | CAPTUREBLT))
        finally:
            nat.user.ReleaseDC(None, screen)
            nat.user.ReleaseDC(self.hwnd, target)

    def _tick_compat(self):
        if not self.running:
            return
        if self._draw_compat():
            self._failed = 0
        else:
            self._failed += 1
            if self._failed >= MAX_FAILED_FRAMES:
                self._fail(f"Windows stopped copying the screen (error {native().error()}).")
                return
        self.after_id = self.root.after(self.FRAME_MS, self._tick_compat)

    # ------------------------------------------------------------------ black-screen self-check
    def looks_black(self):
        """Sample what is really on screen over the stretch. True when it is all black."""
        nat = native()
        left, top, width, height = self.rect
        screen = nat.user.GetDC(None)
        if not screen:
            return False
        small = nat.gdi.CreateCompatibleDC(screen)
        bitmap = nat.gdi.CreateCompatibleBitmap(screen, 32, 18)
        if not small or not bitmap:
            if bitmap:
                nat.gdi.DeleteObject(bitmap)
            if small:
                nat.gdi.DeleteDC(small)
            nat.user.ReleaseDC(None, screen)
            return False
        old = nat.gdi.SelectObject(small, bitmap)
        try:
            nat.gdi.SetStretchBltMode(small, COLORONCOLOR)
            if not nat.gdi.StretchBlt(small, 0, 0, 32, 18, screen, left, top, width, height,
                                      SRCCOPY | CAPTUREBLT):
                return False
            for x in range(0, 32, 3):
                for y in range(0, 18, 3):
                    pixel = nat.gdi.GetPixel(small, x, y)
                    if pixel != 0xFFFFFFFF and pixel & 0xFFFFFF > 0x050505:   # CLR_INVALID = failed
                        return False
            return True
        finally:
            nat.gdi.SelectObject(small, old)
            nat.gdi.DeleteObject(bitmap)
            nat.gdi.DeleteDC(small)
            nat.user.ReleaseDC(None, screen)

    def _check_black(self):
        self.check_id = None
        if not self.running or self.compat:
            return
        try:
            black = self.looks_black()
        except OSError:
            return
        if not black:
            return
        rect, factor, exclude = self.rect, self.factor, list(self.exclude[1:])
        self.stop()
        if self._restart_compat(rect, factor, exclude):
            if self.on_fallback:
                self.on_fallback("The stretch came out black, so Ray Color switched to compatibility mode.")
        else:
            self._fail(self.error or "The stretch came out black and compatibility mode failed too.")

    def _restart_compat(self, rect, factor, roots):
        nat = native()
        user = nat.user
        left, top, width, height = rect
        self.rect, self.factor, self.compat = rect, factor, True
        host = user.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            nat.CLASS_NAME, "Ray Color stretch", WS_POPUP, left, top, width, height,
            None, None, nat.instance, None)
        if not host:
            self.error = f"Windows would not create the stretch window (error {nat.error()})."
            return False
        if not user.SetLayeredWindowAttributes(host, 0, 255, LWA_ALPHA):
            user.DestroyWindow(host)
            self.error = f"Could not make the stretch window layered (error {nat.error()})."
            return False
        return self._start_compat(host, left, top, width, height, roots)

    # ------------------------------------------------------------------ updates
    def set_factor(self, sx, sy):
        self.factor = (clamp(sx, *STRETCH_RANGE) / 100.0, clamp(sy, *STRETCH_RANGE) / 100.0)
        if self.running and not self.compat:
            problem = self._apply_transform() or self._apply_source()
            if problem:
                self._fail(problem)

    def source_rect(self):
        """The part of the screen that is shown: centred, 1/factor of the monitor size."""
        left, top, width, height = self.rect
        sw = max(1, int(round(width / self.factor[0])))
        sh = max(1, int(round(height / self.factor[1])))
        return left + (width - sw) // 2, top + (height - sh) // 2, sw, sh

    def _apply_transform(self):
        transform = MagTransform()
        transform.matrix[0][0], transform.matrix[1][1], transform.matrix[2][2] = (
            self.factor[0], self.factor[1], 1.0)
        if not self.lib.MagSetWindowTransform(self.mag, ctypes.byref(transform)):
            return f"Windows refused the stretch amount (error {native().error()})."
        return ""

    def _apply_source(self):
        left, top, width, height = self.source_rect()
        if not self.lib.MagSetWindowSource(self.mag, wintypes.RECT(left, top, left + width, top + height)):
            return f"Windows could not read the screen (error {native().error()})."
        return ""

    def _apply_filter(self):
        ids = (wintypes.HWND * max(1, len(self.exclude)))(*self.exclude)
        # MW_FILTERMODE_EXCLUDE = 0: these windows are left out of the picture
        if not self.lib.MagSetWindowFilterList(self.mag, 0, len(self.exclude), ids):
            return f"Windows refused the exclusion list (error {native().error()})."
        return ""

    def refresh_exclusions(self, exclude_ids):
        """Call when the crosshair overlay is created or destroyed."""
        if not self.running:
            return
        roots = [h for h in (self._root_of(i) for i in exclude_ids if i) if h]
        if self.compat:
            self.exclude = roots
            self._hide_ours_from_capture()
        else:
            self.exclude = [self.hwnd] + roots
            self._apply_filter()

    def _tick(self):
        if not self.running:
            return
        problem = self._apply_source()
        if problem:
            self._failed += 1
            if self._failed >= MAX_FAILED_FRAMES:
                self._fail(problem)
                return
        else:
            self._failed = 0
            native().user.InvalidateRect(self.mag, None, False)
        self.after_id = self.root.after(self.FRAME_MS, self._tick)

    def raise_host(self):
        """Re-assert topmost, so a borderless game that also asks for topmost cannot cover us."""
        if self.running:
            native().user.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                       SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    # ------------------------------------------------------------------ teardown
    def _fail(self, message):
        self.error = message
        self.stop()
        if self.on_fail:
            self.on_fail(message)

    def stop(self):
        if self.check_id:
            try:
                self.root.after_cancel(self.check_id)
            except tk.TclError:
                pass
            self.check_id = None
        if self.affinity:
            try:
                user = native().user
                for hwnd in self.affinity:
                    if hwnd != self.hwnd:
                        user.SetWindowDisplayAffinity(hwnd, WDA_NONE)   # show up in captures again
            except OSError:
                pass
            self.affinity = []
        if self.after_id:
            try:
                self.root.after_cancel(self.after_id)
            except tk.TclError:
                pass
            self.after_id = None
        if self.hwnd is not None:
            try:
                native().user.ShowWindow(self.hwnd, SW_HIDE)
                native().user.DestroyWindow(self.hwnd)    # also destroys the magnifier child
            except OSError:
                pass
        self.hwnd = self.mag = None
        self.exclude = []
