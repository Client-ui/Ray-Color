"""Ray Color - a Windows-only desktop comfort utility.

Crosshair overlay, display-mode and scaling switcher, gamma-ramp color controls and
digital vibrance. It uses only Windows desktop APIs (user32 / gdi32 / the Magnification
API) plus NVIDIA's own driver library (NVAPI) for digital vibrance when one is installed.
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
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes
from pathlib import Path
from tkinter import colorchooser, messagebox

APP_NAME = "Ray Color"
APP_ID = "RayColor.DesktopUtility"  # taskbar identity, so the icon is ours and not Python's
if getattr(sys, "frozen", False):  # installed build: keep settings in the user's profile
    APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / APP_NAME
    APP_DIR.mkdir(parents=True, exist_ok=True)
else:
    APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "ray_color_config.json"
RECOVERY_PATH = APP_DIR / "ray_color_recovery.json"
VIBRANCE_RECOVERY_PATH = APP_DIR / "ray_color_vibrance_recovery.json"
DISPLAY_MARKER_PATH = APP_DIR / "ray_color_display_marker.json"


def resource_path(name):
    """Bundled asset (PyInstaller unpacks data next to the exe; from source it is ./assets)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / name


# Theme
BG, PANEL, FIELD, RAISED, BORDER = "#130D1E", "#1D142E", "#2A1D42", "#37275A", "#3A2A5C"
PURPLE, PURPLE_HI = "#7C3AED", "#9333EA"
ORANGE, ORANGE_HI = "#F97316", "#FB923C"
TEXT, MUTED, DIM = "#F8FAFC", "#C4B5FD", "#A090C8"
OK, WARN, ERROR = "#4ADE80", "#FBBF24", "#F87171"
STATUS_COLORS = {"info": MUTED, "ok": OK, "warn": WARN, "error": ERROR}
FONT, FONT_SEMI = "Segoe UI", "Segoe UI Semibold"
OVERLAY_KEY = "#010203"  # this exact color is rendered fully transparent

DISCLAIMER = (
    "Safety note: Ray Color never touches game processes or files, but strict anti-cheat "
    "systems can still flag external overlays and display utilities, and some games or "
    "tournaments forbid them. Your monitor's and GPU's built-in tools are the zero-risk choice."
)

SHAPES = ("Cross", "Dot", "Circle", "Cross + Dot", "T-Shape", "Circle + Dot", "Square", "X")
SWATCHES = (
    ("#F97316", "Orange"), ("#FB923C", "Light orange"), ("#9333EA", "Purple"),
    ("#C084FC", "Lavender"), ("#00FF00", "Green"), ("#00FFFF", "Cyan"),
    ("#FFFF00", "Yellow"), ("#FF00FF", "Magenta"), ("#FF0000", "Red"), ("#FFFFFF", "White"),
)
PREVIEW_BGS = {  # name: (background, grid, center lines)
    "Dark": ("#0D0817", "#171027", "#241A3A"),
    "Gray": ("#6E6E73", "#78787D", "#8A8A90"),
    "Bright": ("#E9E7EF", "#DDDAE7", "#CCC8DA"),
}
RES_PRESETS = ((1920, 1080), (1440, 1080), (1280, 960), (1680, 1050), (1280, 1024))

VIBRANCE_DEFAULT = 50  # percent; 50 is "no change" for the software fallback
COLOR_DEFAULTS = {"gamma": 1.0, "brightness": 0, "contrast": 100, "warmth": 0}
COLOR_PRESETS = {  # "vibrance": None means "your starting vibrance"
    "Default": {"gamma": 1.0, "brightness": 0, "contrast": 100, "warmth": 0, "vibrance": None},
    "Eye Comfort": {"gamma": 1.0, "brightness": -3, "contrast": 96, "warmth": 55, "vibrance": 45},
    "Night": {"gamma": 1.0, "brightness": -8, "contrast": 94, "warmth": 80, "vibrance": 40},
    "Reading": {"gamma": 1.05, "brightness": -2, "contrast": 100, "warmth": 35, "vibrance": 45},
    "High Clarity": {"gamma": 1.12, "brightness": 0, "contrast": 110, "warmth": 0, "vibrance": 60},
    "FPS Competitive": {"gamma": 1.25, "brightness": 4, "contrast": 108, "warmth": 0,
                        "vibrance": 70},
    "Vivid": {"gamma": 1.05, "brightness": 0, "contrast": 108, "warmth": 0, "vibrance": 75},
    "Cinema": {"gamma": 0.92, "brightness": -3, "contrast": 112, "warmth": 12, "vibrance": 58},
    "Muted": {"gamma": 1.0, "brightness": 0, "contrast": 96, "warmth": 0, "vibrance": 25},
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
CROSS_ADVANCED = {
    "dot": ("Center dot size (px)", 1, 20, 1),
    "outline_width": ("Outline width (px)", 1, 4, 1),
    "offset_x": ("Move left / right (px)", -300, 300, 1),
    "offset_y": ("Move up / down (px)", -300, 300, 1),
}
CROSS_ALL = dict(CROSS_RANGES, **CROSS_ADVANCED)
CROSS_PRESETS = {  # quick styles: each one overrides only these keys
    "Classic": {"shape": "Cross", "size": 8, "thickness": 2, "gap": 4, "color": "#F97316"},
    "Tight": {"shape": "Cross", "size": 5, "thickness": 1, "gap": 3, "color": "#00FFFF"},
    "Dot": {"shape": "Dot", "size": 4, "thickness": 2, "gap": 0, "color": "#00FF00"},
    "Ring": {"shape": "Circle", "size": 6, "thickness": 2, "gap": 2, "color": "#FFFFFF"},
    "Ring + Dot": {"shape": "Circle + Dot", "size": 8, "thickness": 2, "gap": 2, "dot": 3,
                   "color": "#C084FC"},
    "T-Shape": {"shape": "T-Shape", "size": 7, "thickness": 2, "gap": 3, "color": "#FFFF00"},
    "Big & Bold": {"shape": "Cross + Dot", "size": 14, "thickness": 3, "gap": 6, "dot": 4,
                   "color": "#FF00FF"},
    "X Mark": {"shape": "X", "size": 6, "thickness": 2, "gap": 3, "color": "#FF0000"},
}
DEFAULT_CONFIG = {
    "crosshair": {"shape": "Cross", "size": 8, "thickness": 2, "gap": 4,
                  "opacity": 100, "outline": True, "color": ORANGE, "enabled": False,
                  "dot": 2, "outline_width": 1, "offset_x": 0, "offset_y": 0, "monitor": 0},
    "resolution": {"width": 1440, "height": 1080, "confirm": True, "notes": ""},
    "color": dict(COLOR_DEFAULTS, vibrance=VIBRANCE_DEFAULT, apply_on_start=True),
    "ui": {"animations": True},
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
    for key, (_, low, high, _step) in CROSS_ALL.items():
        cross[key] = int(clamp(cross[key], low, high))
    cross["monitor"] = int(clamp(cross["monitor"], 0, 15))
    if cross["shape"] not in SHAPES:
        cross["shape"] = "Cross"
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", cross["color"]):
        cross["color"] = ORANGE
    for key, (_, low, high, step) in COLOR_RANGES.items():
        value = clamp(result["color"][key], low, high)
        result["color"][key] = round(value, 2) if step < 1 else int(round(value))
    result["color"]["vibrance"] = int(round(clamp(result["color"]["vibrance"], 0, 100)))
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


def stretch_factor(width, height, native_width, native_height):
    """How much wider (>1) or narrower (<1) the picture looks when width x height is
    stretched to fill a native_width x native_height panel (vertical stays 1.0)."""
    return (native_width / native_height) / (width / height)


def stretch_text(width, height, native):
    """One plain-language line describing what stretching does to this resolution."""
    if not native:
        return ""
    factor = stretch_factor(width, height, native[0], native[1])
    if abs(factor - 1.0) < 0.01:
        return "Same shape as your screen, so stretching changes nothing at this size."
    if factor > 1:
        return (f"{width}x{height} on a {native[0]}x{native[1]} screen: stretched, everything "
                f"looks {factor:.2f}x wider.")
    return (f"{width}x{height} on a {native[0]}x{native[1]} screen: stretched, everything "
            f"looks {1 / factor:.2f}x taller.")


def percent_to_saturation(percent):
    """Software-vibrance mapping: 0% = 0.25x, 50% = unchanged, 100% = 2x saturation."""
    p = clamp(percent, 0, 100)
    return 0.25 + 0.75 * p / 50.0 if p <= 50 else 1.0 + (p - 50) / 50.0


def saturation_matrix(saturation):
    """5x5 row-major color matrix (row vector [R G B A 1] times matrix) that scales
    saturation around Rec.709 luma. This is the layout MAGCOLOREFFECT expects."""
    lum = (0.2126, 0.7152, 0.0722)
    matrix = [[0.0] * 5 for _ in range(5)]
    for i in range(3):
        for j in range(3):
            matrix[i][j] = (1.0 - saturation) * lum[i] + (saturation if i == j else 0.0)
    matrix[3][3] = matrix[4][4] = 1.0
    return [v for row in matrix for v in row]


def level_from_percent(percent, low, high):
    return int(round(low + (high - low) * clamp(percent, 0, 100) / 100.0))


def percent_from_level(level, low, high):
    if high <= low:
        return VIBRANCE_DEFAULT
    return int(round(clamp(100.0 * (level - low) / (high - low), 0, 100)))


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
    size, thick, gap, dot = cfg["size"], cfg["thickness"], cfg["gap"], cfg["dot"]
    shape, outline, ow = cfg["shape"], cfg["outline"], cfg["outline_width"]
    low = center - thick // 2
    high = low + thick

    def box(x1, y1, x2, y2):
        if outline:
            canvas.create_rectangle(x1 - ow, y1 - ow, x2 + ow, y2 + ow, fill="#000000", width=0)
        return (x1, y1, x2, y2)

    fills = []
    if shape in ("Cross", "Cross + Dot", "T-Shape"):
        fills.append(box(center - gap - size, low, center - gap, high))   # left
        fills.append(box(center + gap, low, center + gap + size, high))   # right
        fills.append(box(low, center + gap, high, center + gap + size))   # bottom
        if shape != "T-Shape":                                            # T has no top arm
            fills.append(box(low, center - gap - size, high, center - gap))
    if shape in ("Cross + Dot", "Circle + Dot"):
        start = center - dot // 2
        fills.append(box(start, start, start + dot, start + dot))
    for coords in fills:  # fills go last so outlines never cover them
        canvas.create_rectangle(*coords, fill=color, width=0)

    if shape == "Dot":
        r = max(1.0, size / 2.0)
        if outline:
            canvas.create_oval(center - r - ow, center - r - ow, center + r + ow, center + r + ow,
                               fill="#000000", outline="#000000")
        canvas.create_oval(center - r, center - r, center + r, center + r,
                           fill=color, outline=color)
    elif shape in ("Circle", "Circle + Dot"):
        r = size + gap
        bounds = (center - r, center - r, center + r, center + r)
        if outline:
            canvas.create_oval(*bounds, outline="#000000", width=thick + 2 * ow)
        canvas.create_oval(*bounds, outline=color, width=thick)
        if shape == "Circle + Dot":  # dot drawn again so the ring outline cannot cover it
            start = center - dot // 2
            canvas.create_rectangle(start, start, start + dot, start + dot, fill=color, width=0)
    elif shape == "Square":
        r = size + gap
        bounds = (center - r, center - r, center + r, center + r)
        if outline:
            canvas.create_rectangle(*bounds, outline="#000000", width=thick + 2 * ow)
        canvas.create_rectangle(*bounds, outline=color, width=thick)
    elif shape == "X":
        near, far = gap, gap + size
        arms = [(center + sx * near, center + sy * near, center + sx * far, center + sy * far)
                for sx in (-1, 1) for sy in (-1, 1)]
        if outline:
            for arm in arms:
                canvas.create_line(*arm, fill="#000000", width=thick + 2 * ow, capstyle="round")
        for arm in arms:
            canvas.create_line(*arm, fill=color, width=thick, capstyle="round")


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

# Display Configuration (CCD) structures, laid out exactly like wingdi.h. Fixed-width
# ctypes types are used on purpose: the sizes (72 and 64 bytes) are checked by the tests.
u32, i32 = ctypes.c_uint32, ctypes.c_int32


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", u32), ("HighPart", i32)]


class DisplaySource(ctypes.Structure):
    _fields_ = [("adapterId", LUID), ("id", u32), ("modeInfoIdx", u32), ("statusFlags", u32)]


class Rational(ctypes.Structure):
    _fields_ = [("Numerator", u32), ("Denominator", u32)]


class DisplayTarget(ctypes.Structure):
    _fields_ = [("adapterId", LUID), ("id", u32), ("modeInfoIdx", u32),
                ("outputTechnology", u32), ("rotation", u32), ("scaling", u32),
                ("refreshRate", Rational), ("scanLineOrdering", u32),
                ("targetAvailable", i32), ("statusFlags", u32)]


class DisplayPath(ctypes.Structure):
    _fields_ = [("sourceInfo", DisplaySource), ("targetInfo", DisplayTarget), ("flags", u32)]


class DisplayMode(ctypes.Structure):
    """infoType 1 = source mode: width, height, pixelFormat, position(x, y) at data[0:20]."""
    _fields_ = [("infoType", u32), ("id", u32), ("adapterId", LUID), ("data", ctypes.c_ubyte * 48)]


class DvcInfoEx(ctypes.Structure):  # NV_DISPLAY_DVC_INFO_EX
    _fields_ = [("version", u32), ("currentLevel", i32), ("minLevel", i32),
                ("maxLevel", i32), ("defaultLevel", i32)]


class MonitorInfoEx(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                ("szDevice", ctypes.c_wchar * 32)]


def declare(func, result, *args):
    func.restype, func.argtypes = result, list(args)


class DisplayConfigError(Exception):
    def __init__(self, code, message=None):
        super().__init__(message or ScalingControl.explain(code))
        self.code = code


class ScalingControl:
    """Display scaling (stretched / aspect ratio / centered) through the Windows
    Display Configuration API (QueryDisplayConfig / SetDisplayConfig).

    Note: there is no DC_STRETCHED flag; the real setting is the 'scaling' field of the
    display path (DISPLAYCONFIG_SCALING_STRETCHED = 3). Changes are applied without
    SDC_SAVE_TO_DATABASE, so they are temporary, and original is restored on exit."""

    IDENTITY, CENTERED, STRETCHED, ASPECT, CUSTOM = 1, 2, 3, 4, 5
    NAMES = {1: "Native 1:1", 2: "Centered", 3: "Stretched", 4: "Aspect ratio", 5: "Custom"}
    QDC_ONLY_ACTIVE_PATHS = 0x2
    SDC_VALIDATE, SDC_APPLY, SDC_USE_SUPPLIED, SDC_ALLOW_CHANGES = 0x40, 0x80, 0x20, 0x400
    INSUFFICIENT_BUFFER = 122

    def __init__(self, user):
        self.user = user
        declare(user.GetDisplayConfigBufferSizes, ctypes.c_long, u32,
                ctypes.POINTER(u32), ctypes.POINTER(u32))
        declare(user.QueryDisplayConfig, ctypes.c_long, u32, ctypes.POINTER(u32),
                ctypes.POINTER(DisplayPath), ctypes.POINTER(u32),
                ctypes.POINTER(DisplayMode), ctypes.c_void_p)
        declare(user.SetDisplayConfig, ctypes.c_long, u32, ctypes.POINTER(DisplayPath),
                u32, ctypes.POINTER(DisplayMode), u32)
        self.original = None   # scaling Windows had when Ray Color first looked
        self.changed = False   # True while we are away from original

    @staticmethod
    def explain(code):
        reasons = {
            5: "Windows denied access (this does not work over remote desktop).",
            31: "The graphics driver reported a failure.",
            50: "The graphics driver does not allow changing scaling this way.",
            87: "The graphics driver rejected that scaling mode.",
            1610: "The driver cannot use that scaling mode with the current display setup.",
        }
        return reasons.get(code, f"Windows returned error {code}.")

    def _query(self):
        for _ in range(3):  # the topology can change between the two calls
            n_paths, n_modes = u32(), u32()
            rc = self.user.GetDisplayConfigBufferSizes(
                self.QDC_ONLY_ACTIVE_PATHS, ctypes.byref(n_paths), ctypes.byref(n_modes))
            if rc:
                raise DisplayConfigError(rc)
            paths = (DisplayPath * max(n_paths.value, 1))()
            modes = (DisplayMode * max(n_modes.value, 1))()
            rc = self.user.QueryDisplayConfig(
                self.QDC_ONLY_ACTIVE_PATHS, ctypes.byref(n_paths), paths,
                ctypes.byref(n_modes), modes, None)
            if rc == self.INSUFFICIENT_BUFFER:
                continue
            if rc:
                raise DisplayConfigError(rc)
            return paths, modes, n_paths.value, n_modes.value, self._primary(paths, modes,
                                                                               n_paths.value,
                                                                               n_modes.value)
        raise DisplayConfigError(self.INSUFFICIENT_BUFFER)

    @staticmethod
    def _primary(paths, modes, n_paths, n_modes):
        """Index of the primary monitor's path: the one whose desktop position is (0, 0)."""
        if n_paths == 1:
            return 0
        for index in range(n_paths):
            mode_index = paths[index].sourceInfo.modeInfoIdx
            if mode_index < n_modes and modes[mode_index].infoType == 1:
                x, y = struct.unpack_from("<ii", bytes(modes[mode_index].data), 12)
                if (x, y) == (0, 0):
                    return index
        raise DisplayConfigError(0, "Could not tell which monitor is the primary one.")

    def current(self):
        """(scaling value, None) or (None, reason)."""
        try:
            paths, _modes, _n, _m, index = self._query()
        except DisplayConfigError as exc:
            return None, str(exc)
        value = paths[index].targetInfo.scaling
        if self.original is None:
            self.original = value
        return value, None

    def restore_target(self):
        """What the 'stretch off' switch means: Windows' original mode, never stretched."""
        if self.original in (None, self.STRETCHED):
            return self.ASPECT
        return self.original

    def put_back(self):
        """Return to exactly what Windows had when Ray Color started (if we changed it)."""
        if self.changed and self.original is not None:
            return self.apply(self.original)
        return True, ""

    def apply(self, wanted):
        """Set the primary display's scaling. Returns (ok, message); never raises."""
        name = self.NAMES.get(wanted, str(wanted))
        try:
            paths, modes, n_paths, n_modes, index = self._query()
            before = paths[index].targetInfo.scaling
            if self.original is None:
                self.original = before
            if before == wanted:
                self.changed = before != self.original
                return True, f"Scaling is already {name}."
            paths[index].targetInfo.scaling = wanted
            flags = self.SDC_USE_SUPPLIED | self.SDC_ALLOW_CHANGES
            for step in (self.SDC_VALIDATE, self.SDC_APPLY):  # test first, then apply
                rc = self.user.SetDisplayConfig(n_paths, paths, n_modes, modes, flags | step)
                if rc:
                    raise DisplayConfigError(rc)
            after, error = self.current()
        except DisplayConfigError as exc:
            return False, f"Could not set {name} scaling. {exc}"
        except OSError as exc:
            return False, f"Could not set {name} scaling ({exc})."
        if after != wanted:
            kept = self.NAMES.get(after, "its own mode")
            return False, (f"Windows accepted the change but the driver kept {kept} scaling. "
                           "Set it in your GPU control panel instead.")
        self.changed = after != self.original
        return True, f"Scaling is now {name}."


class VibranceControl:
    """Digital vibrance with a safe fallback chain:

    1. NVIDIA GPUs: NVAPI's Digital Vibrance Control (the same setting as the NVIDIA
       control panel), loaded from the driver's own nvapi64.dll.
    2. Anything else: Windows' built-in Magnification color effect, a software saturation
       matrix. It affects the desktop and windowed/borderless games, not exclusive
       fullscreen, and Windows removes it automatically if Ray Color exits.
    3. Neither works: backend stays None and the UI explains why.
    Every call is wrapped so a driver quirk becomes a status message, never a crash."""

    NVIDIA, WINDOWS = "nvidia", "windows"
    ID_INITIALIZE, ID_UNLOAD = 0x0150E828, 0xD22BDD7E
    ID_ENUM_DISPLAY, ID_ASSOCIATED_DISPLAY = 0x9ABDD40D, 0x35C29134
    ID_GET_DVC_EX, ID_SET_DVC_EX = 0x0E45002D, 0x4A82C2B1

    def __init__(self, primary_monitor_name):
        self.primary_monitor_name = primary_monitor_name
        self.backend = None
        self.notice = "Not checked yet."
        self.original_level = None  # NVIDIA level at launch (restored on exit)
        self.baseline = VIBRANCE_DEFAULT
        self.reasons = []
        self._nv = None
        self._mag = None

    # ----- detection
    def probe(self):
        reasons = []
        for name, attempt in (("NVIDIA", self._probe_nvidia), ("Windows", self._probe_windows)):
            try:
                attempt()
                return self.backend
            except Exception as exc:  # any driver/DLL problem simply means "not available"
                reasons.append(f"{name}: {exc}")
        self.backend = None
        self.reasons = reasons  # technical detail, kept for debugging; not shown to users
        self.notice = ("Digital vibrance is not available here: no NVIDIA driver control was "
                       "found and Windows did not allow a software color effect. Your GPU "
                       "control panel may still offer a vibrance or saturation setting.")
        return None

    def _probe_nvidia(self):
        bits = ctypes.sizeof(ctypes.c_void_p) * 8
        dll = ctypes.CDLL("nvapi64.dll" if bits == 64 else "nvapi.dll")
        query = dll.nvapi_QueryInterface
        declare(query, ctypes.c_void_p, u32)

        def function(ident, *args):
            address = query(ident)
            if not address:
                raise OSError("driver does not offer this function")
            return ctypes.CFUNCTYPE(ctypes.c_int, *args)(address)

        if function(self.ID_INITIALIZE)() != 0:
            raise OSError("NVAPI would not start (no NVIDIA display driver?)")
        unload = function(self.ID_UNLOAD)
        try:
            handle = ctypes.c_void_p()
            name = self.primary_monitor_name()
            status = -1
            if name:
                status = function(self.ID_ASSOCIATED_DISPLAY, ctypes.c_char_p,
                                  ctypes.POINTER(ctypes.c_void_p))(
                    name.encode("ascii", "ignore"), ctypes.byref(handle))
            if status != 0:  # fall back to the first NVIDIA-driven display
                status = function(self.ID_ENUM_DISPLAY, u32, ctypes.POINTER(ctypes.c_void_p))(
                    0, ctypes.byref(handle))
            if status != 0 or not handle.value:
                raise OSError("the primary display is not driven by an NVIDIA GPU")
            get_info = function(self.ID_GET_DVC_EX, ctypes.c_void_p, u32, ctypes.c_void_p)
            set_info = function(self.ID_SET_DVC_EX, ctypes.c_void_p, u32, ctypes.c_void_p)
            info = DvcInfoEx(version=ctypes.sizeof(DvcInfoEx) | 0x10000)
            if get_info(handle, 0, ctypes.byref(info)) != 0 or info.maxLevel <= info.minLevel:
                raise OSError("the driver does not expose digital vibrance for this display")
        except Exception:
            unload()
            raise
        self._nv = (handle, set_info, unload, info.minLevel, info.maxLevel, info.defaultLevel)
        self.original_level = info.currentLevel
        self.baseline = percent_from_level(info.currentLevel, info.minLevel, info.maxLevel)
        self.backend = self.NVIDIA
        self.notice = ("Using NVIDIA Digital Vibrance, the same setting as the NVIDIA control "
                       "panel. It also applies to exclusive fullscreen games.")

    def _probe_windows(self):
        mag = ctypes.WinDLL("magnification.dll", use_last_error=True)
        declare(mag.MagInitialize, wintypes.BOOL)
        declare(mag.MagUninitialize, wintypes.BOOL)
        declare(mag.MagSetFullscreenColorEffect, wintypes.BOOL, ctypes.c_void_p)
        if not mag.MagInitialize():
            raise OSError("Windows color effects are unavailable")
        self._mag = mag
        ok, message = self._set_saturation(1.0)  # prove it works before offering the slider
        if not ok:
            mag.MagUninitialize()
            self._mag = None
            raise OSError(message)
        self.baseline = VIBRANCE_DEFAULT
        self.backend = self.WINDOWS
        self.notice = ("No NVIDIA driver control found, so a Windows software saturation effect "
                       "is used. It covers the desktop and windowed or borderless games, not "
                       "exclusive fullscreen, and affects every monitor.")

    # ----- control
    def _set_saturation(self, saturation):
        values = (ctypes.c_float * 25)(*saturation_matrix(saturation))
        if self._mag.MagSetFullscreenColorEffect(ctypes.byref(values)):
            return True, ""
        return False, f"Windows refused the color effect (error {ctypes.get_last_error()})"

    @property
    def level_range(self):
        """(lowest, highest) NVIDIA level, or (0, 100) when not on NVIDIA."""
        return (self._nv[3], self._nv[4]) if self._nv else (0, 100)

    def _set_nvidia_level(self, level):
        handle, set_info = self._nv[0], self._nv[1]
        info = DvcInfoEx(version=ctypes.sizeof(DvcInfoEx) | 0x10000, currentLevel=level)
        status = set_info(handle, 0, ctypes.byref(info))
        if status != 0:
            return False, f"The NVIDIA driver refused that value (NVAPI {status})."
        return True, ""

    def set_percent(self, percent, exact_level=None):
        """Returns (ok, message). exact_level (NVIDIA only) bypasses percent rounding."""
        try:
            if self.backend == self.NVIDIA:
                level = (exact_level if exact_level is not None
                         else level_from_percent(percent, *self.level_range))
                ok, message = self._set_nvidia_level(level)
                if not ok:
                    return False, message
            elif self.backend == self.WINDOWS:
                ok, message = self._set_saturation(percent_to_saturation(percent))
                if not ok:
                    return False, message + "."
            else:
                return False, self.notice
        except Exception as exc:
            return False, f"Digital vibrance failed ({exc})."
        return True, f"Digital vibrance {int(percent)}%."

    def restore(self):
        """Put vibrance back to what it was when Ray Color started."""
        return self.set_percent(self.baseline, exact_level=self.original_level)

    def close(self):
        """Release driver resources. Call restore() first if a change is active."""
        try:
            if self.backend == self.NVIDIA and self._nv:
                self._nv[2]()
            elif self.backend == self.WINDOWS and self._mag:
                self._mag.MagUninitialize()
        except Exception:
            pass
        self.backend = self._nv = self._mag = None


class WinAPI:
    """Every operating-system call Ray Color makes lives in this module."""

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

        H, B, D, I, U = (wintypes.HANDLE, wintypes.BOOL, wintypes.DWORD,
                         ctypes.c_int, wintypes.UINT)
        W = wintypes.HWND
        declare(user.EnumDisplaySettingsW, B, wintypes.LPCWSTR, D, ctypes.POINTER(DEVMODEW))
        declare(user.ChangeDisplaySettingsW, wintypes.LONG, ctypes.POINTER(DEVMODEW), D)
        declare(user.GetSystemMetrics, I, I)
        declare(user.GetDC, H, W)
        declare(user.ReleaseDC, I, W, H)
        declare(user.GetAncestor, W, W, U)
        declare(user.GetWindowLongW, wintypes.LONG, W, I)
        declare(user.SetWindowLongW, wintypes.LONG, W, I, wintypes.LONG)
        declare(user.SetLayeredWindowAttributes, B, W, D, wintypes.BYTE, D)
        declare(user.SetWindowPos, B, W, W, I, I, I, I, U)
        declare(user.GetForegroundWindow, W)
        declare(user.SetForegroundWindow, B, W)
        declare(user.RegisterHotKey, B, W, I, U, U)
        declare(user.UnregisterHotKey, B, W, I)
        declare(user.GetMessageW, B, ctypes.POINTER(wintypes.MSG), W, U, U)
        declare(user.PeekMessageW, B, ctypes.POINTER(wintypes.MSG), W, U, U, U)
        declare(user.PostThreadMessageW, B, D, U, wintypes.WPARAM, wintypes.LPARAM)
        declare(user.MonitorFromPoint, H, wintypes.POINT, D)
        declare(user.GetMonitorInfoW, B, H, ctypes.POINTER(MonitorInfoEx))
        declare(gdi.GetDeviceGammaRamp, B, H, ctypes.c_void_p)
        declare(gdi.SetDeviceGammaRamp, B, H, ctypes.c_void_p)
        declare(kernel.CreateMutexW, H, ctypes.c_void_p, B, wintypes.LPCWSTR)
        declare(kernel.GetCurrentThreadId, D)
        self._mutex = None
        self._hotkey_thread = None
        self._hotkey_thread_id = 0
        self.scaling = ScalingControl(user)
        self.vibrance = VibranceControl(self.primary_monitor_name)

    @staticmethod
    def enable_dpi_awareness():
        """Use real pixels so the overlay is exactly centered on scaled displays."""
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
        except (OSError, AttributeError):
            ctypes.WinDLL("user32").SetProcessDPIAware()

    @staticmethod
    def set_app_id(app_id):
        """Give the process its own taskbar identity so our icon is shown and grouped."""
        try:
            shell = ctypes.WinDLL("shell32")
            declare(shell.SetCurrentProcessExplicitAppUserModelID, ctypes.c_long,
                    wintypes.LPCWSTR)
            shell.SetCurrentProcessExplicitAppUserModelID(app_id)
        except (OSError, AttributeError):
            pass

    def single_instance(self):
        self._mutex = self.kernel.CreateMutexW(None, False, "Local\\RayColorSingleInstance")
        return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS

    def screen_size(self):
        return self.user.GetSystemMetrics(0), self.user.GetSystemMetrics(1)

    def animations_enabled(self):
        """False when the user turned off Windows animation effects (accessibility setting)."""
        try:
            flag = ctypes.c_int(1)
            if self.user.SystemParametersInfoW(0x1042, 0, ctypes.byref(flag), 0):  # CLIENTAREAANIMATION
                return bool(flag.value)
        except (OSError, AttributeError):
            pass
        return True

    def primary_monitor_name(self):
        """GDI name of the primary monitor, such as \\\\.\\DISPLAY1 (empty if unknown)."""
        monitor = self.user.MonitorFromPoint(wintypes.POINT(0, 0), 1)  # MONITOR_DEFAULTTOPRIMARY
        info = MonitorInfoEx()
        info.cbSize = ctypes.sizeof(MonitorInfoEx)
        if monitor and self.user.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return info.szDevice
        return ""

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
        layered = self.user.SetLayeredWindowAttributes(hwnd, colorref, alpha, 0x1 | 0x2)
        # HWND_TOPMOST, SWP_NOACTIVATE
        placed = self.user.SetWindowPos(hwnd, wintypes.HWND(-1), x, y, size, size, 0x0010)
        return bool(layered and placed)

    def monitors(self):
        """[(x, y, width, height, is_primary)] with the primary monitor first."""
        found = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HANDLE,
                                           ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

        def collect(handle, _dc, _rect, _data):
            info = MonitorInfoEx()
            info.cbSize = ctypes.sizeof(MonitorInfoEx)
            if self.user.GetMonitorInfoW(handle, ctypes.byref(info)):
                r = info.rcMonitor
                found.append((r.left, r.top, r.right - r.left, r.bottom - r.top,
                              bool(info.dwFlags & 1)))
            return True

        try:
            declare(self.user.EnumDisplayMonitors, wintypes.BOOL, wintypes.HANDLE,
                    ctypes.c_void_p, callback_type, wintypes.LPARAM)
            callback = callback_type(collect)
            self.user.EnumDisplayMonitors(None, None, callback, 0)
        except (OSError, AttributeError):
            found = []
        if not found:
            width, height = self.screen_size()
            return [(0, 0, width, height, True)]
        return sorted(found, key=lambda m: (not m[4], m[0], m[1]))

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

    def create_tray(self, icon_path, tip, on_show, on_exit):
        """Put an icon in the notification area. Returns False if Windows refuses."""
        self._tray = TrayIcon(on_show, on_exit)
        return self._tray.create(icon_path, tip)

    def remove_tray(self):
        if getattr(self, "_tray", None):
            self._tray.remove()


class NotifyIconData(ctypes.Structure):  # NOTIFYICONDATAW
    _fields_ = [("cbSize", u32), ("hWnd", ctypes.c_void_p), ("uID", u32), ("uFlags", u32),
                ("uCallbackMessage", u32), ("hIcon", ctypes.c_void_p),
                ("szTip", ctypes.c_wchar * 128), ("dwState", u32), ("dwStateMask", u32),
                ("szInfo", ctypes.c_wchar * 256), ("uVersion", u32),
                ("szInfoTitle", ctypes.c_wchar * 64), ("dwInfoFlags", u32),
                ("guidItem", ctypes.c_ubyte * 16), ("hBalloonIcon", ctypes.c_void_p)]


class WndClass(ctypes.Structure):  # WNDCLASSW
    _fields_ = [("style", u32), ("lpfnWndProc", ctypes.c_void_p), ("cbClsExtra", i32),
                ("cbWndExtra", i32), ("hInstance", ctypes.c_void_p), ("hIcon", ctypes.c_void_p),
                ("hCursor", ctypes.c_void_p), ("hbrBackground", ctypes.c_void_p),
                ("lpszMenuName", ctypes.c_wchar_p), ("lpszClassName", ctypes.c_wchar_p)]


class TrayIcon:
    """Notification-area icon: click to show the window, right-click for Show / Exit.
    Events are only reported through callbacks; nothing here touches other programs."""

    CALLBACK = 0x8001  # WM_APP + 1

    def __init__(self, on_show, on_exit):
        self.on_show, self.on_exit = on_show, on_exit
        self.hwnd = self.icon = self.nid = self.user = self.shell = None
        self._proc = None

    def create(self, icon_path, tip):
        """Returns True when the icon is in the tray. Never raises."""
        try:
            user = self.user = ctypes.WinDLL("user32", use_last_error=True)
            shell = self.shell = ctypes.WinDLL("shell32", use_last_error=True)
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            V, S = ctypes.c_void_p, ctypes.c_size_t
            declare(user.DefWindowProcW, ctypes.c_ssize_t, V, u32, S, ctypes.c_ssize_t)
            declare(user.RegisterClassW, wintypes.WORD, ctypes.POINTER(WndClass))
            declare(user.CreateWindowExW, V, u32, ctypes.c_wchar_p, ctypes.c_wchar_p, u32,
                    i32, i32, i32, i32, V, V, V, V)
            declare(user.DestroyWindow, wintypes.BOOL, V)
            declare(user.LoadImageW, V, V, ctypes.c_wchar_p, u32, i32, i32, u32)
            declare(user.DestroyIcon, wintypes.BOOL, V)
            declare(user.CreatePopupMenu, V)
            declare(user.AppendMenuW, wintypes.BOOL, V, u32, S, ctypes.c_wchar_p)
            declare(user.TrackPopupMenu, i32, V, u32, i32, i32, i32, V, V)
            declare(user.DestroyMenu, wintypes.BOOL, V)
            declare(user.GetCursorPos, wintypes.BOOL, ctypes.POINTER(wintypes.POINT))
            declare(user.SetForegroundWindow, wintypes.BOOL, V)
            declare(user.PostMessageW, wintypes.BOOL, V, u32, S, ctypes.c_ssize_t)
            declare(user.RegisterWindowMessageW, u32, ctypes.c_wchar_p)
            declare(user.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
            declare(kernel.GetModuleHandleW, V, ctypes.c_wchar_p)
            declare(shell.Shell_NotifyIconW, wintypes.BOOL, u32, ctypes.POINTER(NotifyIconData))
            proc_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, V, u32, S, ctypes.c_ssize_t)
            self._proc = proc_type(self._wndproc)  # keep a reference or it is freed
            instance = kernel.GetModuleHandleW(None)
            cls = WndClass()
            cls.lpfnWndProc = ctypes.cast(self._proc, V).value
            cls.hInstance = instance
            cls.lpszClassName = "RayColorTrayWindow"
            user.RegisterClassW(ctypes.byref(cls))  # fine if it already exists
            self.hwnd = user.CreateWindowExW(0, "RayColorTrayWindow", "Ray Color tray",
                                             0x80000000, 0, 0, 0, 0, None, None, instance, None)
            if not self.hwnd:
                return False
            self.taskbar_created = user.RegisterWindowMessageW("TaskbarCreated")
            size = user.GetSystemMetrics(49)  # SM_CXSMICON
            self.icon = user.LoadImageW(None, icon_path, 1, size, size, 0x10)  # from file
            self.nid = NotifyIconData()
            self.nid.cbSize = ctypes.sizeof(NotifyIconData)
            self.nid.hWnd, self.nid.uID = self.hwnd, 1
            self.nid.uFlags = 0x1 | 0x2 | 0x4  # message, icon, tip
            self.nid.uCallbackMessage = self.CALLBACK
            self.nid.hIcon = self.icon
            self.nid.szTip = tip
            return bool(self._add())
        except Exception:
            self.hwnd = None
            return False

    def _add(self):
        return self.shell.Shell_NotifyIconW(0, ctypes.byref(self.nid))  # NIM_ADD

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == self.CALLBACK:
                event = lparam & 0xFFFF
                if event in (0x202, 0x203):      # left click / double click
                    self.on_show()
                elif event == 0x205:             # right click
                    self._menu()
                return 0
            if msg == getattr(self, "taskbar_created", -1):  # Explorer restarted
                self._add()
        except Exception:
            pass
        return self.user.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _menu(self):
        user = self.user
        point = wintypes.POINT()
        user.GetCursorPos(ctypes.byref(point))
        menu = user.CreatePopupMenu()
        user.AppendMenuW(menu, 0, 1, "Show Ray Color")
        user.AppendMenuW(menu, 0x800, 0, None)  # separator
        user.AppendMenuW(menu, 0, 2, "Exit and undo changes")
        user.SetForegroundWindow(self.hwnd)  # required so the menu closes on outside click
        chosen = user.TrackPopupMenu(menu, 0x100 | 0x2, point.x, point.y, 0, self.hwnd, None)
        user.PostMessageW(self.hwnd, 0, 0, 0)
        user.DestroyMenu(menu)
        if chosen == 1:
            self.on_show()
        elif chosen == 2:
            self.on_exit()

    def remove(self):
        try:
            if self.hwnd and self.nid is not None:
                self.shell.Shell_NotifyIconW(2, ctypes.byref(self.nid))  # NIM_DELETE
            if self.icon:
                self.user.DestroyIcon(self.icon)
            if self.hwnd:
                self.user.DestroyWindow(self.hwnd)
        except Exception:
            pass
        self.hwnd = self.icon = None


def restore_leftovers(api):
    """Undo whatever a Ray Color session left behind (used after a forced kill).
    Reads the same recovery files the app writes before it changes anything."""
    ramp = read_json(RECOVERY_PATH)
    if valid_ramp(ramp) and api.set_ramp(ramp):
        try:
            RECOVERY_PATH.unlink()
        except OSError:
            pass
    saved = read_json(VIBRANCE_RECOVERY_PATH)
    if isinstance(saved, dict):
        level = saved.get("nvidia_level")
        if isinstance(level, int) and not isinstance(level, bool):
            if api.vibrance.probe() == VibranceControl.NVIDIA:
                percent = percent_from_level(level, *api.vibrance.level_range)
                ok, _msg = api.vibrance.set_percent(percent, exact_level=level)
                if not ok:
                    return
            api.vibrance.close()
        try:
            VIBRANCE_RECOVERY_PATH.unlink()
        except OSError:
            pass
    marker = read_json(DISPLAY_MARKER_PATH)
    if isinstance(marker, dict):
        if marker.get("mode"):
            api.restore_mode()
        original = marker.get("scaling")
        if isinstance(original, int) and not isinstance(original, bool):
            api.scaling.current()
            api.scaling.original, api.scaling.changed = original, True
            api.scaling.apply(original)
        try:
            DISPLAY_MARKER_PATH.unlink()
        except OSError:
            pass


def run_watchdog(pid):
    """Tiny helper process: waits for the main app to die, then undoes leftovers. When the
    app exits normally it has already cleaned up, so this finds nothing and just ends."""
    api = WinAPI()
    kernel = api.kernel
    declare(kernel.OpenProcess, ctypes.c_void_p, u32, wintypes.BOOL, u32)
    declare(kernel.WaitForSingleObject, u32, ctypes.c_void_p, u32)
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return 1
    kernel.WaitForSingleObject(handle, 0xFFFFFFFF)
    time.sleep(0.5)
    restore_leftovers(api)
    return 0


def start_watchdog():
    """Launch the helper detached from this process. Best effort; failure is harmless."""
    command = [sys.executable]
    if not getattr(sys, "frozen", False):
        command.append(str(Path(__file__).resolve()))
    command += ["--watchdog", str(os.getpid())]
    for flags in (0x8 | 0x200 | 0x01000000, 0x8 | 0x200):  # detached, own group, breakaway
        try:
            subprocess.Popen(command, creationflags=flags, close_fds=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return True
        except OSError:
            continue
    return False


# ---------------------------------------------------------------- widgets

_SCALE = 1.0


def init_scale(root):
    """Remember the display scale so every size below can follow Windows DPI scaling."""
    global _SCALE
    _SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)


def px(value):
    return int(round(value * _SCALE))


def label(parent, text, size=10, color=TEXT, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w", justify="left",
                    font=(FONT_SEMI if bold else FONT, size), **kw)


def note(parent, text, color=DIM, size=9, **kw):
    """Wrapping label. It re-wraps to its own width, so pack it with fill='x'."""
    widget = label(parent, text, size, color, **kw)
    widget.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(e.width - 2, 60)))
    return widget


def badge(parent, text, color=MUTED):
    return tk.Label(parent, text=text, bg=FIELD, fg=color, font=(FONT_SEMI, 8),
                    padx=px(8), pady=px(2))


ANIMATIONS = True


def set_animations(flag):
    global ANIMATIONS
    ANIMATIONS = bool(flag)


def ease_out(t):
    return 1 - (1 - t) ** 3


def ease_back(t):
    """Eases out with a small overshoot, for a springy feel."""
    c1 = 1.70158
    return 1 + (c1 + 1) * (t - 1) ** 3 + c1 * (t - 1) ** 2


def linear(t):
    return t


def mix(first, second, t):
    """Blend two #RRGGBB colors; t=0 gives first, t=1 gives second."""
    t = clamp(t, 0.0, 1.0)
    a = [int(first[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(second[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def is_hex(color):
    return isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color) is not None


def animate(widget, key, duration, update, done=None, ease=ease_out):
    """Run update(progress) about every 15 ms for duration ms. A new animation with the same
    key on the same widget replaces the old one. With animations off it jumps to the end."""
    jobs = widget.__dict__.setdefault("_anim_jobs", {})
    old = jobs.pop(key, None)
    if old is not None:
        try:
            widget.after_cancel(old)
        except tk.TclError:
            pass
    if not ANIMATIONS or duration <= 0:
        update(1.0)
        if done:
            done()
        return
    start = time.perf_counter()

    def frame():
        t = min(1.0, (time.perf_counter() - start) * 1000.0 / duration)
        try:
            update(ease(t))
        except tk.TclError:  # the widget was destroyed mid-animation
            jobs.pop(key, None)
            return
        if t < 1.0:
            jobs[key] = widget.after(15, frame)
        else:
            jobs.pop(key, None)
            if done:
                done()

    frame()


def fade_bg(widget, target, duration=130):
    try:
        begin = widget.cget("bg")
    except tk.TclError:
        return
    if not is_hex(begin):
        widget.configure(bg=target)
        return
    animate(widget, "bg", duration, lambda t: widget.configure(bg=mix(begin, target, t)))


def style_button(widget, primary=False, selected=False):
    if primary:
        base, hover, fg, border, ring = ORANGE, ORANGE_HI, BG, ORANGE, TEXT
    elif selected:
        base, hover, fg, border, ring = PURPLE, PURPLE_HI, TEXT, PURPLE_HI, ORANGE_HI
    else:
        base, hover, fg, border, ring = FIELD, RAISED, TEXT, BORDER, ORANGE_HI
    widget.base_color, widget.hover_color = base, hover
    widget.configure(bg=base, fg=fg, activebackground=hover, activeforeground=fg,
                     highlightbackground=border, highlightcolor=ring)


def restyle(widget, **kw):
    """style_button, but the background fades from its current color."""
    previous = widget.cget("bg")
    style_button(widget, **kw)
    if (ANIMATIONS and widget.winfo_viewable() and is_hex(previous)
            and previous.upper() != widget.base_color.upper()):
        widget.configure(bg=previous)
        fade_bg(widget, widget.base_color, 170)


def button(parent, text, command, primary=False, **kw):
    widget = tk.Button(parent, text=text, command=command, relief="flat", bd=0,
                       padx=px(14), pady=px(7), cursor="hand2", highlightthickness=1,
                       disabledforeground=DIM, font=(FONT_SEMI if primary else FONT, 10), **kw)
    style_button(widget, primary)
    widget.bind("<Enter>", lambda _e: str(widget["state"]) != "disabled"
                and fade_bg(widget, widget.hover_color, 110))
    widget.bind("<Leave>", lambda _e: fade_bg(widget, widget.base_color, 170))
    return widget


def card(parent, title, hint=None, collapsed=None):
    """A bordered section. Returns its body frame; body.header holds the title row.
    collapsed=True/False makes it expandable (starting closed/open) via a Show/Hide button."""
    outer = tk.Frame(parent, bg=PANEL, highlightthickness=1, highlightbackground=BORDER,
                     highlightcolor=BORDER)
    outer.pack(fill="x", padx=px(16), pady=(0, px(12)))
    header = tk.Frame(outer, bg=PANEL)
    header.pack(fill="x", padx=px(16), pady=(px(14), px(14) if collapsed is not None else 0))
    label(header, title, 11, TEXT, True).pack(side="left")
    if hint:
        note(outer, hint).pack(fill="x", padx=px(16), pady=(px(2), 0))
    body = tk.Frame(outer, bg=PANEL)
    options = dict(fill="x", padx=px(16), pady=(px(10), px(16)))
    body.pack(**options)
    body.header = header
    if collapsed is not None:
        toggle = tk.Button(header, relief="flat", bd=0, bg=FIELD, fg=MUTED, cursor="hand2",
                           activebackground=RAISED, activeforeground=TEXT, padx=px(10),
                           pady=px(2), font=(FONT_SEMI, 9), highlightthickness=1,
                           highlightbackground=BORDER, highlightcolor=ORANGE_HI)

        def flip(show=None):
            show = (not body.winfo_manager()) if show is None else show
            if show:
                body.pack(**options)
            else:
                body.pack_forget()
            toggle.configure(text="Hide" if show else "Show")

        toggle.configure(command=flip)
        toggle.pack(side="right")
        flip(not collapsed)
    return body


class LogoMark(tk.Canvas):
    """The app icon, redrawn with canvas primitives so it stays sharp at any DPI."""

    def __init__(self, parent):
        size = px(38)
        super().__init__(parent, width=size, height=size, bg=parent["bg"], highlightthickness=0)
        c, ring, tick = size / 2, size * 0.25, size * 0.38
        self.create_rectangle(1, 1, size - 1, size - 1, fill="#2A1A4C", outline=PURPLE_HI)
        self.create_oval(c - ring, c - ring, c + ring, c + ring, outline=ORANGE_HI,
                         width=max(2, px(2)))
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            self.create_line(c + dx * size * 0.10, c + dy * size * 0.10, c + dx * tick,
                             c + dy * tick, fill=ORANGE_HI, width=max(2, px(2)))
        dot = max(1.5, size * 0.045)
        self.create_oval(c - dot, c - dot, c + dot, c + dot, fill=ORANGE_HI, outline="")


class GradientBar(tk.Canvas):
    """Thin purple-to-orange accent line."""

    def __init__(self, parent, height=2):
        super().__init__(parent, height=px(height), bg=BG, highlightthickness=0)
        self.bind("<Configure>", lambda _e: self.redraw())

    def redraw(self):
        self.delete("all")
        width, height = max(self.winfo_width(), 2), int(self["height"])
        steps = min(width, 160)
        for i in range(steps):
            self.create_rectangle(i * width / steps, 0, (i + 1) * width / steps + 1, height,
                                  fill=mix(PURPLE_HI, ORANGE, i / max(steps - 1, 1)), width=0)


class Switch(tk.Frame):
    """On/off toggle with a caption. Bound to a tk.BooleanVar; command fires on user clicks.
    The knob slides with a small spring and the track color fades."""

    def __init__(self, parent, text, variable, command=None, hint=None):
        super().__init__(parent, bg=parent["bg"])
        self.variable, self.command, self.enabled = variable, command, True
        self.pos = 1.0 if variable.get() else 0.0
        self.w, self.h = px(40), px(22)
        self.canvas = tk.Canvas(self, width=self.w, height=self.h, bg=self["bg"], bd=0,
                                highlightthickness=2, highlightbackground=self["bg"],
                                highlightcolor=ORANGE_HI, takefocus=1, cursor="hand2")
        self.canvas.pack(side="left")
        words = tk.Frame(self, bg=self["bg"])
        words.pack(side="left", fill="x", expand=True, padx=(px(10), 0))
        self.caption = label(words, text, 10, TEXT)
        self.caption.pack(fill="x")
        if hint:
            note(words, hint).pack(fill="x")
        for widget in (self.canvas, self.caption):
            widget.bind("<Button-1>", self._toggle)
        self.canvas.bind("<space>", self._toggle)
        self.canvas.bind("<Return>", self._toggle)
        variable.trace_add("write", lambda *_a: self._sync())
        self.redraw()

    def _sync(self):
        target = 1.0 if self.variable.get() else 0.0
        start = self.pos

        def step(t):
            self.pos = start + (target - start) * t
            self.redraw()

        animate(self.canvas, "pos", 200, step, ease=ease_back)

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.canvas.configure(cursor="hand2" if enabled else "arrow",
                              takefocus=1 if enabled else 0)
        self.caption.configure(fg=TEXT if enabled else DIM)
        self.redraw()

    def _toggle(self, _event=None):
        if not self.enabled:
            return "break"
        self.canvas.focus_set()
        self.variable.set(not self.variable.get())
        if self.command:
            self.command()
        return "break"

    def redraw(self):
        c, p = self.canvas, clamp(self.pos, 0.0, 1.0)
        c.delete("all")
        on_color = ORANGE if self.enabled else DIM
        track = mix(FIELD if self.enabled else PANEL, on_color, p)
        edge = mix(BORDER, on_color, p)
        o = 3  # canvas highlight ring takes 2px; keep the pill inside it
        w, h = self.w, self.h
        c.create_oval(o, o, h - 1, h - 1, fill=track, outline=edge)
        c.create_oval(w - h + 1, o, w - 1, h - 1, fill=track, outline=edge)
        c.create_rectangle(h / 2, o, w - h / 2 + 1, h - 1, fill=track, outline=track)
        c.create_line(h / 2, o, w - h / 2, o, fill=edge)
        c.create_line(h / 2, h - 1, w - h / 2, h - 1, fill=edge)
        r = (h - 1 - o) / 2 - px(3)
        cx = (h / 2 + 1) + ((w - h / 2 - 1) - (h / 2 + 1)) * self.pos
        cy = (h - 1 + o) / 2
        c.create_oval(cx - r, cy - r, cx + r, cy + r, outline="",
                      fill=mix(MUTED if self.enabled else DIM, BG, p))


class Segmented(tk.Frame):
    """A row (or grid) of mutually exclusive options; the selection color fades."""

    def __init__(self, parent, options, value, command, columns=None):
        super().__init__(parent, bg=BORDER, padx=1, pady=1)
        columns = columns or len(options)
        self.command, self.value, self.buttons = command, value, {}
        for column, option in enumerate(options):
            widget = tk.Button(self, text=option, relief="flat", bd=0, padx=px(10),
                               pady=px(7), cursor="hand2", highlightthickness=1,
                               font=(FONT, 10), command=lambda o=option: self._pick(o))
            row, col = divmod(column, columns)
            widget.grid(row=row, column=col, sticky="ew",
                        padx=(0 if col == 0 else 1, 0), pady=(0 if row == 0 else 1, 0))
            self.columnconfigure(col, weight=1, uniform="segment")
            widget.bind("<Enter>", lambda _e, w=widget: fade_bg(w, w.hover_color, 110))
            widget.bind("<Leave>", lambda _e, w=widget: fade_bg(w, w.base_color, 170))
            self.buttons[option] = widget
        self.set(value)

    def set(self, value):
        self.value = value
        for option, widget in self.buttons.items():
            restyle(widget, selected=option == value)
            widget.configure(highlightbackground=widget.base_color,
                             font=(FONT_SEMI if option == value else FONT, 10))

    def _pick(self, option):
        self.set(option)
        self.command(option)


class Slider(tk.Frame):
    """Orange slider with a value pill. on_change fires only for user input, never for set().

    default: draws a small notch and lets a double-click reset the value.
    fmt: turns the value into the text shown in the pill.
    set(value, animate=True) glides the knob there; the knob grows when hovered or dragged."""

    def __init__(self, parent, text, low, high, step, value, on_change, fmt=None, default=None):
        super().__init__(parent, bg=parent["bg"])
        self.low, self.high, self.step, self.on_change = low, high, step, on_change
        self.default, self.enabled = default, True
        self.fmt = fmt or ((lambda v: f"{v:.2f}") if step < 1 else str)
        self.pad = px(10)
        self.hot, self.inside, self.dragging = 0.0, False, False
        top = tk.Frame(self, bg=self["bg"])
        top.pack(fill="x")
        self.caption = label(top, text, 10, MUTED)
        self.caption.pack(side="left")
        self.readout = tk.Label(top, bg=FIELD, fg=ORANGE_HI, font=(FONT_SEMI, 10), width=6,
                                padx=px(6), pady=px(1))
        self.readout.pack(side="right")
        self.canvas = tk.Canvas(self, height=px(34), bg=self["bg"], highlightthickness=0,
                                takefocus=1, cursor="hand2")
        self.canvas.pack(fill="x", pady=(px(2), 0))
        c = self.canvas
        c.bind("<Configure>", lambda _e: self.redraw())
        c.bind("<Button-1>", self._press)
        c.bind("<B1-Motion>", self._click)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<Double-Button-1>", self._reset)
        c.bind("<Enter>", lambda _e: self._hover(True))
        c.bind("<Leave>", lambda _e: self._hover(False))
        c.bind("<FocusIn>", lambda _e: self.redraw())
        c.bind("<FocusOut>", lambda _e: self.redraw())
        for key, delta in (("<Left>", -1), ("<Down>", -1), ("<Right>", 1), ("<Up>", 1),
                           ("<Prior>", 10), ("<Next>", -10)):
            c.bind(key, lambda _e, d=delta: self._user(self.value + d * self.step))
        c.bind("<Home>", lambda _e: self._user(self.low))
        c.bind("<End>", lambda _e: self._user(self.high))
        self.value = self._quantize(value)
        self.shown = float(self.value)
        self.readout.configure(text=self.fmt(self.value))

    def _quantize(self, value):
        value = clamp(value, self.low, self.high)
        value = round(round(value / self.step) * self.step, 2)
        return value if self.step < 1 else int(value)

    def set(self, value, animate=False):
        self.value = self._quantize(value)
        if animate:
            start, target = self.shown, float(self.value)

            def step(t):
                self.shown = start + (target - start) * t
                self.readout.configure(text=self.fmt(self._quantize(self.shown)))
                self.redraw()

            animate_fn = globals()["animate"]
            animate_fn(self.canvas, "glide", 260, step)
        else:
            self.shown = float(self.value)
            self.readout.configure(text=self.fmt(self.value))
            self.redraw()

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.caption.configure(fg=MUTED if enabled else DIM)
        self.readout.configure(fg=ORANGE_HI if enabled else DIM)
        self.canvas.configure(cursor="hand2" if enabled else "arrow", takefocus=1 if enabled else 0)
        self.redraw()

    def _hover(self, inside):
        self.inside = inside
        self._grow(1.0 if inside or self.dragging else 0.0)

    def _grow(self, target):
        start = self.hot

        def step(t):
            self.hot = start + (target - start) * t
            self.redraw()

        animate(self.canvas, "hot", 140, step)

    def _x(self, value, width):
        return self.pad + (width - 2 * self.pad) * (value - self.low) / (self.high - self.low)

    def redraw(self):
        c = self.canvas
        c.delete("all")
        width = max(c.winfo_width(), px(60))
        mid = px(14)
        track, x = px(4), self._x(self.shown, width)
        live = self.enabled
        c.create_line(self.pad, mid, width - self.pad, mid, fill="#44326B", width=track,
                      capstyle="round")
        c.create_line(self.pad, mid, x, mid, fill=ORANGE if live else DIM, width=track,
                      capstyle="round")
        if self.default is not None:  # small notch under the track marks the starting value
            tick = self._x(self.default, width)
            c.create_line(tick, mid + px(7), tick, mid + px(12), fill=MUTED, width=2)
        r = px(8) + px(2) * self.hot
        if live:
            focused = c.focus_displayof() == c
            halo = PURPLE_HI if focused else mix(self["bg"], PURPLE_HI, self.hot)
            if focused or self.hot > 0.02:
                c.create_oval(x - r - px(4), mid - r - px(4), x + r + px(4), mid + r + px(4),
                              outline=halo, width=2)
        c.create_oval(x - r, mid - r, x + r, mid + r, fill=TEXT if live else MUTED,
                      outline=ORANGE if live else BORDER, width=px(2))

    def _press(self, event):
        self.dragging = True
        self._grow(1.0)
        self._click(event)

    def _release(self, _event):
        self.dragging = False
        self._grow(1.0 if self.inside else 0.0)

    def _click(self, event):
        if not self.enabled:
            return
        self.canvas.focus_set()
        span = max(self.canvas.winfo_width() - 2 * self.pad, 1)
        fraction = clamp((event.x - self.pad) / span, 0.0, 1.0)
        self._user(self.low + fraction * (self.high - self.low))

    def _reset(self, _event):
        if self.enabled and self.default is not None:
            self._user(self.default, animate=True)

    def _user(self, value, animate=False):
        if not self.enabled:
            return
        before = self.value
        self.set(value, animate=animate)
        if self.value != before:
            self.on_change(self.value)


class ThinScrollbar(tk.Canvas):
    """Slim dark scrollbar (the native one ignores the theme)."""

    def __init__(self, parent, command):
        super().__init__(parent, width=px(10), bg=BG, highlightthickness=0, bd=0)
        self.command, self.first, self.last, self.grab = command, 0.0, 1.0, 0
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._drag)

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.redraw()

    def _thumb(self):
        height = max(self.winfo_height(), 1)
        top, bottom = self.first * height, self.last * height
        if bottom - top < px(28):
            bottom = top + px(28)
        return top, bottom, height

    def redraw(self):
        self.delete("all")
        if self.last - self.first >= 0.999:
            return
        top, bottom, _height = self._thumb()
        x = self.winfo_width() / 2
        self.create_line(x, top + px(3), x, bottom - px(3), fill="#4A3873", width=px(4),
                         capstyle="round")

    def _press(self, event):
        top, bottom, height = self._thumb()
        if top <= event.y <= bottom:
            self.grab = event.y - top
        else:  # jump so the thumb centers on the click
            self.grab = (bottom - top) / 2
            self._drag(event)

    def _drag(self, event):
        _top, _bottom, height = self._thumb()
        self.command("moveto", clamp((event.y - self.grab) / height, 0.0, 1.0))


class ScrollPage(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, yscrollincrement=px(30))
        bar = ThinScrollbar(self, self.canvas.yview)
        self.body = tk.Frame(self.canvas, bg=BG)
        window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))
        tk.Frame(self.body, bg=BG, height=px(14)).pack()  # top breathing room

    def scroll(self, event):
        if self.body.winfo_reqheight() > self.canvas.winfo_height():
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")


class ScalingDiagram(tk.Canvas):
    """Two mini screens: the picture with black bars versus stretched to fill the panel."""

    def __init__(self, parent):
        super().__init__(parent, height=px(112), bg=parent["bg"], highlightthickness=0)
        self.image_aspect, self.screen_aspect, self.stretched = 4 / 3, 16 / 9, False
        self.bind("<Configure>", lambda _e: self.redraw())

    def show(self, image_aspect, screen_aspect, stretched):
        self.image_aspect, self.screen_aspect, self.stretched = image_aspect, screen_aspect, stretched
        self.redraw()

    def redraw(self):
        self.delete("all")
        total = self.winfo_width()
        if total < px(120):
            return
        half = (total - px(20)) // 2
        screen_h = min(px(88), int(half / self.screen_aspect))
        screen_w = int(screen_h * self.screen_aspect)
        panels = (("Native 1:1 / aspect kept", False), ("Stretched", True))
        for index, (title, stretch) in enumerate(panels):
            left = index * (half + px(20)) + (half - screen_w) // 2
            active = stretch == self.stretched
            edge = ORANGE if active else BORDER
            self.create_rectangle(left, 0, left + screen_w, screen_h, fill="#0A0612",
                                  outline=edge, width=2 if active else 1)
            fit_w = min(screen_w - 2, int(screen_h * self.image_aspect))
            image_w = screen_w - 2 if stretch else fit_w
            x0 = left + (screen_w - image_w) // 2
            self.create_rectangle(x0, 2, x0 + image_w, screen_h - 1, fill="#3A2370", outline="")
            cx, cy, r = x0 + image_w / 2, screen_h / 2, screen_h * 0.28
            rx = r * (image_w / fit_w) if stretch else r  # a circle becomes an ellipse
            self.create_oval(cx - rx, cy - r, cx + rx, cy + r, fill=ORANGE_HI, outline="")
            self.create_text(left + screen_w / 2, screen_h + px(14), text=title,
                             fill=TEXT if active else DIM, font=(FONT_SEMI if active else FONT, 9))


# ---------------------------------------------------------------- application

class RayColorApp:
    HOTKEYS = {1: (ord("X"), "Ctrl+Alt+X"), 2: (ord("R"), "Ctrl+Alt+R"),
               3: (ord("N"), "Ctrl+Alt+N")}

    def __init__(self, root, api):
        self.root, self.api = root, api
        self.config = merge_config(read_json(CONFIG_PATH))
        init_scale(root)
        self.overlay = None
        self.overlay_canvas = None
        self.crosshair_on = False
        self.resolution_changed = False
        self.colors_changed = False
        self.vibrance_changed = False
        self.confirm_window = None
        self.closed = False
        self.native_size = None
        self.save_job = self.color_job = self.confirm_job = self.vibrance_job = None
        self.events = queue.Queue()
        self.tray_ok = False

        self._apply_animation_pref()
        self._load_original_ramp()
        self._probe_vibrance()
        self._build_ui()

        failed = api.start_hotkeys(self.HOTKEYS, self.events)
        root.bind("<F8>", lambda _e: self.toggle_crosshair())
        for number, name in enumerate(self.pages, 1):
            root.bind(f"<Control-Key-{number}>", lambda _e, n=name: self.show_page(n))
        root.protocol("WM_DELETE_WINDOW", self.hide_window)  # X = keep running in background
        root.bind_all("<MouseWheel>", self._wheel)
        atexit.register(self.cleanup)
        if failed:
            self.status("Hotkey already used by another app: " + ", ".join(failed), "warn")
        if self.config["color"]["apply_on_start"]:
            self.apply_colors()
            self.apply_vibrance()
        if self.config["crosshair"]["enabled"]:
            self.toggle_crosshair()  # restore last session's crosshair
        self.tray_ok = api.create_tray(str(resource_path("ray_color.ico")), APP_NAME,
                                       lambda: self.events.put(10), lambda: self.events.put(11))
        self._poll_events()
        self._keep_overlay()

    # ----- layout
    def _set_icon(self):
        try:  # window, title bar, taskbar and Alt+Tab; also inherited by dialogs
            self.root.iconbitmap(default=str(resource_path("ray_color.ico")))
        except tk.TclError:
            pass  # a missing icon must never stop the app

    def _build_ui(self):
        root = self.root
        root.title(APP_NAME)
        root.configure(bg=BG)
        self._set_icon()
        screen_w, screen_h = self.api.screen_size()
        width = min(px(720), screen_w - 40)
        height = min(px(820), screen_h - 90)
        root.geometry(f"{width}x{height}")
        root.minsize(min(px(560), width), min(px(460), height))

        header = tk.Frame(root, bg=PANEL)
        header.pack(fill="x")
        LogoMark(header).pack(side="left", padx=(px(18), px(12)), pady=px(12))
        titles = tk.Frame(header, bg=PANEL)
        titles.pack(side="left", pady=px(10))
        button(header, "Quit", self.quit_app).pack(side="right", padx=(px(6), px(16)))
        button(header, "Reset all", self.reset_all).pack(side="right", padx=px(6))
        self.header_toggle = button(header, "Crosshair: OFF", self.toggle_crosshair)
        self.header_toggle.pack(side="right", padx=px(6))
        label(titles, APP_NAME, 18, TEXT, True).pack(anchor="w")
        label(titles, "Crosshair, resolution and display color utility", 9, DIM).pack(anchor="w")
        GradientBar(root).pack(fill="x")

        tabs = self.tabs = tk.Frame(root, bg=BG)
        tabs.pack(fill="x", padx=px(10), pady=(px(6), 0))
        self.tab_indicator = tk.Frame(tabs, bg=ORANGE, height=px(3))
        tk.Frame(root, bg=BORDER, height=1).pack(fill="x")

        # Footer is packed before the pages so it can never be squeezed off screen.
        footer = tk.Frame(root, bg=PANEL)
        footer.pack(side="bottom", fill="x")
        tk.Frame(footer, bg=BORDER, height=1).pack(fill="x")
        line = tk.Frame(footer, bg=PANEL)
        line.pack(fill="x", padx=px(16), pady=(px(8), px(2)))
        self.status_dot = tk.Canvas(line, width=px(10), height=px(10), bg=PANEL,
                                    highlightthickness=0)
        self.status_dot.pack(side="left", padx=(0, px(8)), pady=(px(3), 0), anchor="n")
        self.status_label = note(line, "Ready.", TEXT, 10)
        self.status_label.pack(side="left", fill="x", expand=True)
        self.anim_var = tk.BooleanVar(value=self.config["ui"]["animations"])
        Switch(line, "Animations", self.anim_var, self.set_animations_pref).pack(side="right")
        note(footer, DISCLAIMER, DIM, 8).pack(fill="x", padx=px(16), pady=(0, px(8)))
        self.status_level = "info"
        self.status("Ready.")

        holder = tk.Frame(root, bg=BG)
        holder.pack(fill="both", expand=True)
        self.pages, self.tab_buttons, self.tab_lines, self.tab_cells = {}, {}, {}, {}
        self.current_page = None
        builders = (("Crosshair", self._build_crosshair),
                    ("Resolution", self._build_resolution),
                    ("Display Colors", self._build_colors))
        for name, builder in builders:
            page = ScrollPage(holder)
            page.place(relwidth=1, relheight=1)
            builder(page.body)
            self.pages[name] = page
            cell = tk.Frame(tabs, bg=BG)
            cell.pack(side="left", padx=(0, px(4)))
            self.tab_cells[name] = cell
            tab = tk.Button(cell, text=name, command=lambda n=name: self.show_page(n),
                            relief="flat", bd=0, bg=BG, activebackground=BG, fg=MUTED,
                            activeforeground=TEXT, padx=px(14), pady=(px(8)), cursor="hand2",
                            highlightthickness=1, highlightbackground=BG,
                            highlightcolor=ORANGE_HI, font=(FONT_SEMI, 10))
            tab.pack(pady=(0, px(3)))
            underline = None
            tab.bind("<Enter>", lambda _e, n=name: self.tab_buttons[n].configure(fg=TEXT))
            tab.bind("<Leave>", lambda _e, n=name: self._tab_color(n))
            self.tab_buttons[name], self.tab_lines[name] = tab, underline
        self.root.update_idletasks()
        self.show_page("Crosshair", animate=False)
        self._fade_in()

    def set_animations_pref(self):
        self.config["ui"]["animations"] = self.anim_var.get()
        self._apply_animation_pref()
        self.schedule_save()

    def _apply_animation_pref(self):
        system = getattr(self.api, "animations_enabled", lambda: True)()
        set_animations(self.config["ui"]["animations"] and system)

    def _fade_in(self):
        """Fade the window in from transparent; always ends fully opaque."""
        try:
            self.root.attributes("-alpha", 0.0 if ANIMATIONS else 1.0)
        except tk.TclError:
            return

        def step(t):
            self.root.attributes("-alpha", t)

        def finish():
            try:
                self.root.attributes("-alpha", 1.0)
            except tk.TclError:
                pass

        animate(self.root, "fade", 260, step, done=finish)
        self.root.after(900, finish)  # safety net

    def _move_indicator(self, name, animate_it=True):
        cell = self.tab_cells[name]
        x, w = cell.winfo_x(), cell.winfo_width()
        ind = self.tab_indicator
        ind.lift()
        if not ind.winfo_ismapped() or not animate_it:
            ind.place(x=x, rely=1.0, anchor="sw", width=w, height=px(3))
            return
        x0, w0 = ind.winfo_x(), ind.winfo_width()
        animate(ind, "move", 260, lambda t: ind.place(
            x=round(x0 + (x - x0) * t), rely=1.0, anchor="sw",
            width=round(w0 + (w - w0) * t), height=px(3)), ease=ease_back)

    def _tab_color(self, name):
        active = self.pages[name] is self.current_page
        self.tab_buttons[name].configure(fg=TEXT if active else MUTED)

    def show_page(self, name, animate=True):
        new, old = self.pages[name], self.current_page
        self.current_page = new
        order = list(self.pages)
        old_name = next((k for k, v in self.pages.items() if v is old), name)
        new.tkraise()
        if animate and old is not None and old is not new and ANIMATIONS:
            direction = 1 if order.index(name) > order.index(old_name) else -1
            offset = px(28) * direction

            def slide(t):
                new.place_configure(x=round(offset * (1 - t)))

            def settle():
                new.place_configure(x=0)

            animate_fn = globals()["animate"]
            animate_fn(new, "slide", 230, slide, done=settle)
        self._move_indicator(name, animate)
        for key in self.pages:
            self._tab_color(key)

    def _wheel(self, event):
        if str(event.widget).startswith(str(self.current_page)):
            self.current_page.scroll(event)

    def status(self, message, level="info"):
        self.status_label.configure(text=message)
        before = STATUS_COLORS[getattr(self, "status_level", "info")]
        after = STATUS_COLORS[level]
        self.status_level = level
        dot, size = self.status_dot, px(10)

        def draw(t):
            dot.delete("all")
            # an expanding ring that fades away, around a dot that tweens to its new color
            if t < 1.0:
                grow = size / 2 * (0.4 + 0.6 * t) + 0.5
                c = size / 2
                dot.create_oval(c - grow, c - grow, c + grow, c + grow, width=1,
                                outline=mix(after, PANEL, t))
            r = size / 2 - 1.5
            c = size / 2
            dot.create_oval(c - r, c - r, c + r, c + r, fill=mix(before, after, t), outline="")
            if level in ("warn", "error"):
                self.status_label.configure(fg=mix(after, TEXT, t))
            else:
                self.status_label.configure(fg=TEXT)

        animate(dot, "pulse", 500, draw)

    def schedule_save(self):
        if self.save_job:
            self.root.after_cancel(self.save_job)
        self.save_job = self.root.after(500, self.save)

    def save(self):
        self.save_job = None
        self.config["resolution"]["notes"] = self.notes.get("1.0", "end-1c")
        if not write_json(CONFIG_PATH, self.config):
            self.status(f"Could not save settings to {CONFIG_PATH}", "warn")

    # ----- crosshair
    def _build_crosshair(self, page):
        cfg = self.config["crosshair"]
        self.cross_sliders = {}
        self.preview_bg = "Dark"

        body = card(page, "Crosshair")
        self.overlay_badge = badge(body.header, "OFF")
        self.overlay_badge.pack(side="right")
        self.toggle_button = button(body, "Turn crosshair ON", self.toggle_crosshair, True)
        self.toggle_button.pack(fill="x")
        note(body, "Shortcut: Ctrl+Alt+X from anywhere (F8 in this window). Shows over the "
                   "desktop and windowed or borderless games.").pack(fill="x", pady=(px(8), 0))

        body = card(page, "Preview")
        self.preview = tk.Canvas(body, height=px(150), bg=PREVIEW_BGS["Dark"][0],
                                 highlightthickness=1, highlightbackground=BORDER)
        self.preview.pack(fill="x")
        self.preview.bind("<Configure>", lambda _e: self.refresh_preview())
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=(px(10), 0))
        label(row, "Preview on", 9, DIM).pack(side="left", padx=(0, px(10)))
        Segmented(row, tuple(PREVIEW_BGS), self.preview_bg, self.set_preview_bg).pack(side="left")

        body = card(page, "Quick styles", "Start from a look, then tweak it below.")
        grid = tk.Frame(body, bg=PANEL)
        grid.pack(fill="x")
        for index, name in enumerate(CROSS_PRESETS):
            button(grid, name, lambda n=name: self.use_cross_preset(n)).grid(
                row=index // 4, column=index % 4, sticky="ew", padx=px(3), pady=px(3))
        for column in range(4):
            grid.columnconfigure(column, weight=1, uniform="cross_preset")

        body = card(page, "Shape")
        self.shape_control = Segmented(body, SHAPES, cfg["shape"],
                                       lambda value: self.set_cross("shape", value), columns=4)
        self.shape_control.pack(fill="x")
        self.outline_var = tk.BooleanVar(value=cfg["outline"])
        Switch(body, "Black outline", self.outline_var,
               lambda: self.set_cross("outline", self.outline_var.get()),
               "Keeps the crosshair readable on bright scenes.").pack(fill="x", pady=(px(12), 0))

        body = card(page, "Size and look", "Double-click a slider to reset it.")
        for key, (text, low, high, step) in CROSS_RANGES.items():
            slider = Slider(body, text, low, high, step, cfg[key],
                            lambda value, k=key: self.set_cross(k, value),
                            default=DEFAULT_CONFIG["crosshair"][key])
            slider.pack(fill="x", pady=px(4))
            self.cross_sliders[key] = slider

        body = card(page, "Color")
        grid = tk.Frame(body, bg=PANEL)
        grid.pack(fill="x")
        self.swatch_buttons = {}
        for index, (color, name) in enumerate(SWATCHES):
            chip = tk.Button(grid, text=" ", bg=color, activebackground=color, relief="flat",
                             bd=0, cursor="hand2", pady=px(7), highlightthickness=2,
                             highlightbackground=PANEL, highlightcolor=ORANGE_HI,
                             command=lambda c=color, n=name: self.pick_swatch(c, n))
            chip.grid(row=index // 5, column=index % 5, sticky="ew", padx=px(3), pady=px(3))
            self.swatch_buttons[color] = chip
        for column in range(5):
            grid.columnconfigure(column, weight=1, uniform="swatch")
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=(px(10), 0))
        button(row, "Custom color...", self.pick_color).pack(side="left")
        self.color_chip = tk.Label(row, width=12, font=(FONT_SEMI, 9), pady=px(5))
        self.color_chip.pack(side="left", padx=px(12), fill="y")

        body = card(page, "Advanced: position and details", collapsed=True)
        monitors = self.api.monitors()
        if len(monitors) > 1:
            label(body, "Show the crosshair on", 10, MUTED).pack(fill="x", pady=(0, px(4)))
            names = tuple(f"Monitor {i + 1}" + (" (main)" if m[4] else "")
                          for i, m in enumerate(monitors))
            self.monitor_control = Segmented(
                body, names, names[min(cfg["monitor"], len(names) - 1)],
                lambda value, n=names: self.set_cross("monitor", n.index(value)), columns=3)
            self.monitor_control.pack(fill="x", pady=(0, px(8)))
        else:
            note(body, "One monitor detected. A second monitor will add a chooser here.").pack(
                fill="x", pady=(0, px(8)))
        for key, (text, low, high, step) in CROSS_ADVANCED.items():
            slider = Slider(body, text, low, high, step, cfg[key],
                            lambda value, k=key: self.set_cross(k, value),
                            default=DEFAULT_CONFIG["crosshair"][key])
            slider.pack(fill="x", pady=px(4))
            self.cross_sliders[key] = slider
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=(px(8), 0))
        button(row, "Locate crosshair", self.locate_crosshair).pack(side="left")
        button(row, "Re-center", self.recenter_crosshair).pack(side="left", padx=px(8))
        note(body, "Locate flashes a big ring exactly where the crosshair is drawn.").pack(
            fill="x", pady=(px(8), 0))

        body = card(page, "Crosshair not showing?", collapsed=True)
        for tip in (
            "Click Locate crosshair above. If the ring appears on your desktop but not in the "
            "game, the game is drawing over overlays.",
            "Exclusive fullscreen hides every overlay. Switch the game to Borderless or "
            "Windowed. Windows 'Fullscreen optimizations' can also hide overlays: right-click "
            "the game's exe > Properties > Compatibility.",
            "Game on another monitor? Pick that monitor under Advanced.",
            "Game running as administrator? Run Ray Color as administrator too, or Windows "
            "may block the shortcuts.",
            "Shortcut does nothing? Another app may own Ctrl+Alt+X; the status bar says so at "
            "launch. The Crosshair button always works.",
        ):
            note(body, "\u2022  " + tip, TEXT).pack(fill="x", pady=px(2))
        self.refresh_preview()

    def set_preview_bg(self, name):
        self.preview_bg = name
        self.refresh_preview()

    def set_cross(self, key, value):
        self.config["crosshair"][key] = value
        self.refresh_preview()
        self.draw_overlay()
        self.schedule_save()

    def use_cross_preset(self, name):
        cfg = self.config["crosshair"]
        cfg.update(CROSS_PRESETS[name])
        for key, slider in self.cross_sliders.items():
            slider.set(cfg[key], animate=True)
        self.shape_control.set(cfg["shape"])
        self.refresh_preview()
        self.draw_overlay()
        self.schedule_save()
        self.status(f"Crosshair style: {name}.", "ok")

    def recenter_crosshair(self):
        for key in ("offset_x", "offset_y"):
            self.config["crosshair"][key] = 0
            self.cross_sliders[key].set(0, animate=True)
        self.draw_overlay()
        self.schedule_save()
        self.status("Crosshair re-centered.", "ok")

    def pick_swatch(self, color, name):
        self.set_cross("color", color)
        self.status(f"Crosshair color: {name}.", "ok")

    def pick_color(self):
        _rgb, hex_color = colorchooser.askcolor(self.config["crosshair"]["color"],
                                                parent=self.root, title="Crosshair color")
        if hex_color:
            self.set_cross("color", str(hex_color).upper())

    def refresh_preview(self):
        cfg = self.config["crosshair"]
        canvas = self.preview
        background, grid_color, axis_color = PREVIEW_BGS[self.preview_bg]
        canvas.configure(bg=background)
        canvas.delete("all")
        width, height = max(canvas.winfo_width(), px(100)), max(canvas.winfo_height(), px(100))
        grid = px(22)
        for x in range(0, width, grid):
            canvas.create_line(x, 0, x, height, fill=grid_color, tags="grid")
        for y in range(0, height, grid):
            canvas.create_line(0, y, width, y, fill=grid_color, tags="grid")
        canvas.create_line(width // 2, 0, width // 2, height, fill=axis_color, tags="grid")
        canvas.create_line(0, height // 2, width, height // 2, fill=axis_color, tags="grid")
        draw_crosshair(canvas, 0, cfg)
        for item in canvas.find_all():
            if "grid" not in canvas.gettags(item):
                canvas.move(item, width // 2, height // 2)
        if hasattr(self, "color_chip"):
            color = cfg["color"]
            self.color_chip.configure(text=color.upper(), bg=color, fg="#000000"
                                      if color.upper() != "#000000" else "#FFFFFF")
            for swatch, chip in self.swatch_buttons.items():
                chip.configure(highlightbackground=TEXT if swatch.lower() == color.lower()
                               else PANEL)

    def _ensure_overlay(self):
        if self.overlay is None:
            self.overlay = tk.Toplevel(self.root)
            self.overlay.withdraw()
            self.overlay.overrideredirect(True)
            self.overlay.configure(bg=OVERLAY_KEY)
            self.overlay.attributes("-topmost", True)
            self.overlay_canvas = tk.Canvas(self.overlay, bg=OVERLAY_KEY,
                                            highlightthickness=0, bd=0)
            self.overlay_canvas.pack(fill="both", expand=True)
            self.overlay.update_idletasks()  # create the real window while it is still hidden

    def toggle_crosshair(self):
        self.crosshair_on = not self.crosshair_on
        if self.crosshair_on:
            previous = self.api.foreground_window()
            self._ensure_overlay()
            self.draw_overlay()                 # click-through + transparent BEFORE it is shown,
            self.overlay.deiconify()            # so it can never grab focus or flash a black box
            self.overlay.update_idletasks()
            ok = self._style_overlay()
            self.api.focus_window(previous)     # never steal focus from the app in front
            if not ok:
                self.status("Windows would not make the crosshair click-through. Open "
                            "'Crosshair not showing?' below for fixes.", "warn")
        elif self.overlay is not None:
            self.overlay.withdraw()
        self.config["crosshair"]["enabled"] = self.crosshair_on
        self.schedule_save()
        on = self.crosshair_on
        self.toggle_button.configure(text="Turn crosshair OFF" if on else "Turn crosshair ON")
        self.header_toggle.configure(text="Crosshair: ON" if on else "Crosshair: OFF")
        restyle(self.header_toggle, primary=on)
        self.overlay_badge.configure(text="ON" if on else "OFF", fg=OK if on else MUTED)
        if on or not self.status_label["text"].startswith("Windows would not"):
            self.status(f"Crosshair {'on' if on else 'off'}.", "ok" if on else "info")

    def overlay_geometry(self):
        cfg = self.config["crosshair"]
        size = 2 * (cfg["size"] + cfg["gap"] + cfg["thickness"] + cfg["outline_width"] + 4)
        monitors = self.api.monitors()
        left, top, width, height = monitors[min(cfg["monitor"], len(monitors) - 1)][:4]
        return (size, left + width // 2 - size // 2 + cfg["offset_x"],
                top + height // 2 - size // 2 + cfg["offset_y"])

    def draw_overlay(self):
        if self.overlay is None:
            return
        size, x, y = self.overlay_geometry()
        self.overlay_canvas.delete("all")
        draw_crosshair(self.overlay_canvas, size // 2, self.config["crosshair"])
        self.overlay.geometry(f"{size}x{size}+{x}+{y}")
        self._style_overlay()

    def _style_overlay(self):
        size, x, y = self.overlay_geometry()
        return self.api.make_overlay(self.overlay_canvas.winfo_id(), x, y, size, OVERLAY_KEY,
                                     self.config["crosshair"]["opacity"])

    def _keep_overlay(self):
        """Stay in place and on top, including after resolution or monitor changes."""
        if self.crosshair_on and self.overlay is not None:
            self._style_overlay()
        self.root.after(1000, self._keep_overlay)

    def locate_crosshair(self):
        """Flash a large ring at the crosshair's exact position for a moment."""
        size0, x0, y0 = self.overlay_geometry()
        size = px(240)
        window = tk.Toplevel(self.root)
        window.withdraw()
        window.overrideredirect(True)
        window.configure(bg=OVERLAY_KEY)
        window.attributes("-topmost", True)
        canvas = tk.Canvas(window, bg=OVERLAY_KEY, highlightthickness=0, bd=0)
        canvas.pack(fill="both", expand=True)
        mid, ring = size // 2, size // 2 - px(8)
        canvas.create_oval(mid - ring, mid - ring, mid + ring, mid + ring, outline="#000000",
                           width=px(10))
        canvas.create_oval(mid - ring, mid - ring, mid + ring, mid + ring, outline=ORANGE_HI,
                           width=px(6))
        window.geometry(f"{size}x{size}+{x0 + size0 // 2 - mid}+{y0 + size0 // 2 - mid}")
        window.update_idletasks()
        self.api.make_overlay(canvas.winfo_id(), x0 + size0 // 2 - mid, y0 + size0 // 2 - mid,
                              size, OVERLAY_KEY, 100)
        window.deiconify()
        self.api.make_overlay(canvas.winfo_id(), x0 + size0 // 2 - mid, y0 + size0 // 2 - mid,
                              size, OVERLAY_KEY, 100)
        self.root.after(1600, window.destroy)
        self.status("Flashing a ring where the crosshair is. Nothing visible? Check the monitor "
                    "choice under Advanced.", "info")

    # ----- resolution
    def _build_resolution(self, page):
        cfg = self.config["resolution"]
        body = card(page, "Display mode", "Primary monitor. Changes are temporary and are also "
                                          "undone when you exit Ray Color.")
        stats = tk.Frame(body, bg=PANEL)
        stats.pack(fill="x")
        values = []
        for column, title in enumerate(("CURRENT", "NATIVE (Windows setting)")):
            cell = tk.Frame(stats, bg=PANEL)
            cell.grid(row=0, column=column, sticky="w", padx=(0, px(28)))
            label(cell, title, 8, DIM, True).pack(fill="x")
            value = label(cell, "", 11, TEXT, True)
            value.pack(fill="x")
            values.append(value)
        self.current_value, self.native_value = values
        button(body, "Revert to Native Resolution", self.revert_resolution, True).pack(
            fill="x", pady=(px(12), 0))
        note(body, "Emergency hotkey: Ctrl+Alt+N (works even if the screen looks wrong). "
                   "It also puts scaling back.").pack(fill="x", pady=(px(8), 0))

        body = card(page, "Choose a resolution")
        presets = tk.Frame(body, bg=PANEL)
        presets.pack(fill="x")
        self.preset_buttons = {}
        for index, (w, h) in enumerate(RES_PRESETS):
            text = f"{w}x{h}  {aspect_text(w, h).split()[0]}"
            widget = button(presets, text, lambda a=w, b=h: self.select_resolution(a, b))
            widget.grid(row=index // 3, column=index % 3, sticky="ew", padx=px(3), pady=px(3))
            self.preset_buttons[(w, h)] = widget
        for column in range(3):
            presets.columnconfigure(column, weight=1, uniform="preset")

        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=(px(12), px(4)))
        self.width_var = tk.StringVar(value=str(cfg["width"]))
        self.height_var = tk.StringVar(value=str(cfg["height"]))
        for index, (text, variable) in enumerate((("Width", self.width_var),
                                                  ("Height", self.height_var))):
            if index:
                label(row, "x", 11, DIM).pack(side="left", padx=(0, px(10)))
            label(row, text, 10, MUTED).pack(side="left", padx=(0, px(6)))
            tk.Entry(row, textvariable=variable, width=7, bg=FIELD, fg=TEXT,
                     insertbackground=ORANGE, relief="flat", font=(FONT, 11),
                     highlightthickness=1, highlightbackground=BORDER,
                     highlightcolor=ORANGE).pack(side="left", padx=(0, px(10)), ipady=px(4))
        self.aspect_label = label(body, "", 11, ORANGE_HI, True)
        self.aspect_label.pack(fill="x", pady=(px(4), px(8)))
        self.width_var.trace_add("write", lambda *_a: self.update_aspect())
        self.height_var.trace_add("write", lambda *_a: self.update_aspect())
        self.confirm_var = tk.BooleanVar(value=cfg["confirm"])
        Switch(body, "Auto-revert after 10 seconds unless I confirm", self.confirm_var,
               self.set_confirm, "Recommended: a wrong mode can never leave you stuck.").pack(
            fill="x")
        button(body, "Test and Apply", self.apply_resolution, True).pack(fill="x",
                                                                         pady=(px(12), 0))

        body = card(page, "Stretched scaling",
                    "Fill the whole screen with a lower or 4:3 resolution instead of black bars.")
        self.stretch_badge = badge(body.header, "CHECKING")
        self.stretch_badge.pack(side="right")
        self.stretch_var = tk.BooleanVar(value=False)
        self.stretch_switch = Switch(body, "Stretch the image to fill the screen",
                                     self.stretch_var, self.toggle_stretch,
                                     "Applied right away and again after every resolution change.")
        self.stretch_switch.pack(fill="x")
        self.diagram = ScalingDiagram(body)
        self.diagram.pack(fill="x", pady=(px(14), 0))
        self.stretch_info = note(body, "", ORANGE_HI, 10)
        self.stretch_info.pack(fill="x", pady=(px(6), 0))
        note(body, "How it works: at your screen's native resolution every pixel is shown 1:1. "
                   "At a different shape, Windows has to fill the panel somehow. With aspect "
                   "ratio (or 1:1 centered) the picture keeps its proportions and black bars "
                   "appear. With stretched, your display or GPU scaler widens the picture to the "
                   "full panel, so everything looks wider and targets look bigger. Only a "
                   "Windows display setting changes; no game file or process is touched.").pack(
            fill="x", pady=(px(8), 0))
        self.scaling_status = note(body, "", MUTED)
        self.scaling_status.pack(fill="x", pady=(px(8), 0))

        body = card(page, "If your driver blocks stretching",
                    "Some GPU drivers and laptops lock scaling. Set it in your GPU software "
                    "instead; Ray Color will not fight it.")
        tips = (
            "NVIDIA: NVIDIA App > System > Displays (or Control Panel > Adjust desktop size and "
            "position). Scaling mode: Full-screen. Perform scaling on: GPU.",
            "AMD: AMD Software: Adrenalin Edition > display settings. Turn GPU Scaling on, "
            "Scaling Mode: Full panel.",
            "Intel: Intel Graphics Software > Display. Scaling Mode: GPU Scaling, then choose "
            "Stretched.",
            "Menu names change between driver versions. Some games also need the same "
            "resolution selected in their own video menu.",
        )
        for tip in tips:
            note(body, tip, TEXT).pack(fill="x", pady=px(2))

        body = card(page, "My notes")
        self.notes = tk.Text(body, height=4, bg=FIELD, fg=TEXT, insertbackground=ORANGE,
                             relief="flat", wrap="word", font=(FONT, 10), padx=px(8),
                             pady=px(6), highlightthickness=1, highlightbackground=BORDER,
                             highlightcolor=ORANGE)
        self.notes.insert("1.0", cfg["notes"])
        self.notes.pack(fill="x")
        self.notes.bind("<KeyRelease>", lambda _e: self.schedule_save())
        self.update_aspect()
        self.refresh_mode_label()
        self.refresh_scaling()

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
        for preset, widget in self.preset_buttons.items():
            restyle(widget, selected=preset == size)
        if size is None:
            self.aspect_label.configure(text="Enter a valid width and height.")
            self.stretch_info.configure(text="")
            return
        self.aspect_label.configure(text=f"Aspect ratio: {aspect_text(*size)}")
        self.config["resolution"]["width"], self.config["resolution"]["height"] = size
        self.refresh_diagram()
        if hasattr(self, "notes"):
            self.schedule_save()

    def refresh_diagram(self):
        size = self.entered_resolution()
        if size is None:
            return
        native = self.native_size or self.api.screen_size()
        self.diagram.show(size[0] / size[1], native[0] / native[1], self.stretch_var.get())
        self.stretch_info.configure(text=stretch_text(size[0], size[1], native))

    def refresh_mode_label(self):
        current, native = self.api.current_mode(), self.api.native_mode()
        self.current_value.configure(
            text=f"{current[0]}x{current[1]} @ {current[2]} Hz" if current else "Unavailable")
        self.native_value.configure(
            text=f"{native[0]}x{native[1]} @ {native[2]} Hz" if native else "Unavailable")
        if native:
            self.native_size = (native[0], native[1])
            self.refresh_diagram()

    def apply_resolution(self):
        size = self.entered_resolution()
        if size is None:
            self.status("Enter a valid width and height first.", "warn")
            return
        if self.confirm_window is not None:
            return
        ok, message = self.api.set_mode(*size)
        if not ok:
            self.status(message, "warn")
            return
        self.resolution_changed = True
        self._sync_marker()
        self.status(message, "ok")
        # Windows can reset scaling while it switches modes, so set it again right after.
        self.root.after(450, lambda: self._finish_apply(message))

    def _finish_apply(self, message):
        extra = ""
        if self.stretch_switch.enabled:
            ok, scaling_message = self.api.scaling.apply(
                ScalingControl.STRETCHED if self.stretch_var.get()
                else self.api.scaling.restore_target())
            if not ok:
                extra = " " + scaling_message
        self.refresh_scaling()
        self.refresh_mode_label()
        self.reapply_vibrance()
        if extra:
            self.status(message + extra, "warn")
        if self.confirm_var.get():
            self.ask_keep_display()

    def ask_keep_display(self):
        window = self.confirm_window = tk.Toplevel(self.root)
        window.title("Keep these display settings?")
        window.configure(bg=PANEL, highlightthickness=2, highlightbackground=ORANGE)
        window.resizable(False, False)
        window.attributes("-topmost", True)
        message = label(window, "", 12, TEXT, True)
        message.pack(padx=px(28), pady=(px(22), px(14)))
        bar = tk.Canvas(window, width=px(260), height=px(5), bg=FIELD, highlightthickness=0)
        bar.pack(pady=(0, px(16)))

        def draw_bar(fraction):
            bar.delete("all")
            bar.create_rectangle(0, 0, px(260) * fraction, px(5), width=0,
                                 fill=mix(ERROR, ORANGE, fraction))

        draw_bar(1.0)
        if ANIMATIONS:
            animate(bar, "count", 10000, lambda t: draw_bar(1 - t), ease=linear)
        row = tk.Frame(window, bg=PANEL)
        row.pack(pady=(0, px(20)))
        button(row, "Keep", self.keep_resolution).pack(side="left", padx=px(6))
        revert = button(row, "Revert now", self.revert_resolution, True)
        revert.pack(side="left", padx=px(6))
        window.protocol("WM_DELETE_WINDOW", self.revert_resolution)
        window.bind("<Escape>", lambda _e: self.revert_resolution())
        window.bind("<Return>", lambda _e: self.revert_resolution())

        def countdown(seconds):
            if seconds <= 0:
                self.revert_resolution()
                return
            message.configure(text=f"Keep these display settings?\nReverting in {seconds} seconds.")
            if not ANIMATIONS:
                draw_bar(seconds / 10)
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
        self.status("Display settings kept until you revert or exit Ray Color.", "ok")

    def revert_resolution(self):
        self.close_confirm()
        if self.api.restore_mode():
            self.resolution_changed = False
            self.status("Native resolution restored.", "ok")
        else:
            self.status("Could not restore automatically. Use Windows Settings > System > "
                        "Display.", "error")
        # Windows may have re-applied its own scaling during the mode switch; settle first.
        self.root.after(500, self._restore_scaling)
        self.root.after(700, self.refresh_mode_label)

    # ----- stretched scaling
    def refresh_scaling(self):
        """Show what Windows reports; disable the switch if scaling cannot be read."""
        value, error = self.api.scaling.current()
        if value is None:
            self.stretch_switch.set_enabled(False)
            self.stretch_var.set(False)
            self.stretch_badge.configure(text="UNAVAILABLE", fg=WARN)
            self.scaling_status.configure(
                text="Windows would not report the scaling mode (" + error + ") Use your GPU "
                     "software instead, see below.", fg=WARN)
        else:
            self.stretch_switch.set_enabled(True)
            self.stretch_var.set(value == ScalingControl.STRETCHED)
            on = value == ScalingControl.STRETCHED
            self.stretch_badge.configure(text="STRETCHED" if on else "OFF",
                                         fg=OK if on else MUTED)
            self.scaling_status.configure(
                text="Windows scaling mode right now: "
                     + ScalingControl.NAMES.get(value, str(value)) + ".", fg=MUTED)
        self.refresh_diagram()

    def toggle_stretch(self):
        want = self.stretch_var.get()
        target = ScalingControl.STRETCHED if want else self.api.scaling.restore_target()
        ok, message = self.api.scaling.apply(target)
        self.refresh_scaling()  # always show the truth, including after a refusal
        self._sync_marker()
        if ok:
            self.status(("Stretched scaling on. " if want else "Stretched scaling off. ")
                        + "Ctrl+Alt+N puts everything back.", "ok")
        else:
            self.status(message, "warn")

    def _restore_scaling(self):
        ok, message = self.api.scaling.put_back()
        if not ok:
            self.status(message, "warn")
        self.refresh_scaling()
        self._sync_marker()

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

    def _probe_vibrance(self):
        """Pick the vibrance backend and undo anything a crashed session left behind."""
        self.vibrance = self.api.vibrance
        self.vibrance.probe()
        saved = read_json(VIBRANCE_RECOVERY_PATH)
        if self.vibrance.backend == VibranceControl.NVIDIA and isinstance(saved, dict):
            level = saved.get("nvidia_level")
            if isinstance(level, int) and not isinstance(level, bool):
                percent = percent_from_level(level, *self.vibrance.level_range)
                ok, _message = self.vibrance.set_percent(percent, exact_level=level)
                if ok:
                    self.vibrance.original_level = level
                    self.vibrance.baseline = percent
                    self.recovered = True
        if self.vibrance.backend == VibranceControl.NVIDIA or saved is not None:
            self._remove_vibrance_recovery()

    def _build_colors(self, page):
        cfg = self.config["color"]
        body = card(page, "Reset")
        button(body, "Reset Display Colors", self.reset_colors, True).pack(fill="x")
        note(body, "Emergency hotkey: Ctrl+Alt+R. Gamma, color and vibrance changes are undone "
                   "when you exit Ray Color.").pack(fill="x", pady=(px(8), 0))

        body = card(page, "Color presets", "One click, then fine-tune below if you like. "
                                           "Presets also set vibrance when it is available.")
        grid = tk.Frame(body, bg=PANEL)
        grid.pack(fill="x")
        self.color_preset_buttons = {}
        for index, name in enumerate(COLOR_PRESETS):
            widget = button(grid, name, lambda n=name: self.use_preset(n))
            widget.grid(row=index // 3, column=index % 3, sticky="ew", padx=px(3), pady=px(3))
            self.color_preset_buttons[name] = widget
        for column in range(3):
            grid.columnconfigure(column, weight=1, uniform="color_preset")

        body = card(page, "Digital Vibrance",
                    "Boosts or mutes color intensity without changing brightness.")
        self.vibrance_badge = badge(body.header, "")
        self.vibrance_badge.pack(side="right")
        start = cfg["vibrance"] if cfg["apply_on_start"] else self.vibrance.baseline
        self.config["color"]["vibrance"] = start
        self.vibrance_slider = Slider(
            body, "Vibrance level", 0, 100, 1, start, self.set_vibrance,
            fmt=lambda v: f"{v}%", default=self.vibrance.baseline)
        self.vibrance_slider.pack(fill="x", pady=(0, px(4)))
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=(px(8), 0))
        button(row, "Reset vibrance", self.reset_vibrance).pack(side="left")
        self.vibrance_baseline = label(row, "", 9, DIM)
        self.vibrance_baseline.pack(side="left", padx=px(12))
        self.vibrance_notice = note(body, "", DIM)
        self.vibrance_notice.pack(fill="x", pady=(px(10), 0))
        self._refresh_vibrance_ui()

        body = card(page, "Fine tuning (primary display)")
        self.color_sliders = {}
        for key, (text, low, high, step) in COLOR_RANGES.items():
            slider = Slider(body, text, low, high, step, cfg[key],
                            lambda value, k=key: self.set_color(k, value),
                            default=COLOR_DEFAULTS[key])
            slider.pack(fill="x", pady=px(4))
            self.color_sliders[key] = slider
        self.startup_var = tk.BooleanVar(value=cfg["apply_on_start"])
        Switch(body, "Apply my saved colors when Ray Color starts", self.startup_var,
               self.set_apply_on_start, "Includes gamma, brightness, contrast, warmth and "
                                        "vibrance.").pack(fill="x", pady=(px(8), 0))
        note(body, "HDR, Night light, f.lux or your GPU software can override these. Windows "
                   "may refuse extreme combinations. Brightness here adjusts the image, not the "
                   "monitor backlight.").pack(fill="x", pady=(px(10), 0))
        if self.recovered:
            self.status("Restored display colors left over from the previous session.", "ok")
        self.refresh_color_presets()

    def refresh_color_presets(self):
        """Highlight the preset that matches the current sliders, if any."""
        cfg = self.config["color"]
        for name, widget in self.color_preset_buttons.items():
            preset = COLOR_PRESETS[name]
            match = all(abs(cfg[key] - preset[key]) < 0.005 for key in COLOR_DEFAULTS)
            if match and self.vibrance.backend:
                wanted = self.vibrance.baseline if preset["vibrance"] is None else preset["vibrance"]
                match = cfg["vibrance"] == wanted
            restyle(widget, selected=match)

    def _refresh_vibrance_ui(self):
        backend = self.vibrance.backend
        names = {VibranceControl.NVIDIA: ("NVIDIA DRIVER", OK),
                 VibranceControl.WINDOWS: ("SOFTWARE", WARN), None: ("UNAVAILABLE", WARN)}
        text, color = names[backend]
        self.vibrance_badge.configure(text=text, fg=color)
        self.vibrance_notice.configure(text=self.vibrance.notice,
                                       fg=DIM if backend else WARN)
        self.vibrance_slider.set_enabled(backend is not None)
        self.vibrance_baseline.configure(
            text=f"Starting value: {self.vibrance.baseline}%" if backend else "")

    def set_apply_on_start(self):
        self.config["color"]["apply_on_start"] = self.startup_var.get()
        self.schedule_save()

    def set_color(self, key, value):
        self.config["color"][key] = value
        if self.color_job is None:  # throttle while dragging
            self.color_job = self.root.after(30, self.apply_colors)
        self.schedule_save()
        self.refresh_color_presets()

    def use_preset(self, name):
        preset = COLOR_PRESETS[name]
        for key in COLOR_DEFAULTS:
            self.config["color"][key] = preset[key]
            self.color_sliders[key].set(preset[key], animate=True)
        if self.vibrance.backend:
            target = self.vibrance.baseline if preset["vibrance"] is None else preset["vibrance"]
            self.config["color"]["vibrance"] = target
            self.vibrance_slider.set(target, animate=True)
            self.apply_vibrance()
        self.schedule_save()
        if name == "Default":
            self.restore_colors()
        else:
            self.apply_colors()
        self.status(f"Preset applied: {name}.", "ok")
        self.refresh_color_presets()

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
                        "remote desktop).", "warn")
            return
        # Written before the first change so a crash can be undone on next launch.
        if not self.colors_changed and not write_json(RECOVERY_PATH, self.original_ramp):
            self.status("Cannot write the recovery file, so colors were left unchanged.", "warn")
            return
        if self.api.set_ramp(build_ramp(self.original_ramp, **values)):
            self.colors_changed = True
            self.status("Display colors applied.", "ok")
        else:
            if not self.colors_changed:
                self._remove_recovery()
            self.status("Windows refused those values. Try settings closer to default.", "warn")

    def _remove_recovery(self):
        try:
            RECOVERY_PATH.unlink()
        except OSError:
            pass

    def _remove_vibrance_recovery(self):
        try:
            VIBRANCE_RECOVERY_PATH.unlink()
        except OSError:
            pass

    def restore_colors(self):
        if self.color_job:
            self.root.after_cancel(self.color_job)
            self.color_job = None
        if not self.colors_changed:
            self.status("Display colors are at their original values.", "ok")
            return True
        if self.api.set_ramp(self.original_ramp):
            self.colors_changed = False
            self._remove_recovery()
            self.status("Original display colors restored.", "ok")
            return True
        self.status("Could not restore colors. Restarting Windows will reset them.", "error")
        return False

    def reset_colors(self):
        for key, value in COLOR_DEFAULTS.items():
            self.config["color"][key] = value
            self.color_sliders[key].set(value, animate=True)
        self.schedule_save()
        self.reset_vibrance(quiet=True)
        if self.colors_changed:
            self.restore_colors()
        elif self.api.set_ramp(self.original_ramp or linear_ramp()):
            self.status("Original display colors restored.", "ok")
        else:
            self.status("Windows did not accept the reset. Restarting Windows will reset colors.",
                        "error")

    # ----- digital vibrance
    def set_vibrance(self, value):
        self.config["color"]["vibrance"] = value
        if self.vibrance_job is None:  # throttle while dragging
            self.vibrance_job = self.root.after(30, self.apply_vibrance)
        self.schedule_save()
        self.refresh_color_presets()

    def apply_vibrance(self):
        if self.vibrance_job:
            self.root.after_cancel(self.vibrance_job)
            self.vibrance_job = None
        if self.vibrance.backend is None:
            return
        percent = self.config["color"]["vibrance"]
        if percent == self.vibrance.baseline:
            if self.vibrance_changed and self.restore_vibrance():  # exact original value
                self.status(f"Digital vibrance back to {percent}%.", "ok")
            return  # nothing (more) to apply
        # Recorded before the first change so a crash can be undone on next launch.
        if (self.vibrance.backend == VibranceControl.NVIDIA and not self.vibrance_changed
                and not write_json(VIBRANCE_RECOVERY_PATH,
                                   {"nvidia_level": self.vibrance.original_level})):
            self.status("Cannot write the recovery file, so vibrance was left unchanged.", "warn")
            return
        ok, message = self.vibrance.set_percent(percent)
        if ok:
            self.vibrance_changed = True
            self.status(message, "ok")
        else:
            self.status(message, "warn")

    def reapply_vibrance(self):
        """Display changes can drop the software effect; put it back."""
        if self.vibrance_changed and self.vibrance.backend == VibranceControl.WINDOWS:
            self.vibrance.set_percent(self.config["color"]["vibrance"])

    def restore_vibrance(self):
        if not self.vibrance_changed:
            return True
        ok, message = self.vibrance.restore()
        if ok:
            self.vibrance_changed = False
            self._remove_vibrance_recovery()
        else:
            self.status(message, "warn")
        return ok

    def reset_vibrance(self, quiet=False):
        if self.vibrance_job:
            self.root.after_cancel(self.vibrance_job)
            self.vibrance_job = None
        self.vibrance_slider.set(self.vibrance.baseline, animate=True)
        self.config["color"]["vibrance"] = self.vibrance.baseline
        self.schedule_save()
        if self.vibrance.backend is None:
            if not quiet:
                self.status(self.vibrance.notice, "warn")
            return
        if self.restore_vibrance() and not quiet:
            self.status(f"Digital vibrance back to {self.vibrance.baseline}%.", "ok")
        self.refresh_color_presets()

    def reset_all(self):
        """One-click panic button: colors, vibrance, resolution and scaling."""
        self.reset_colors()
        if self.resolution_changed or self.api.scaling.changed:
            self.revert_resolution()
        self.status("Everything is back to normal.", "ok")

    # ----- lifecycle
    def _poll_events(self):
        actions = {1: self.toggle_crosshair, 2: self.reset_colors, 3: self.revert_resolution,
                   10: self.show_window, 11: self.quit_app}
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
        self.restore_vibrance()
        self.vibrance.close()
        if self.resolution_changed and self.api.restore_mode():
            self.resolution_changed = False
        self.api.scaling.put_back()
        self._sync_marker()
        self.api.stop_hotkeys()

    def _sync_marker(self):
        """Tell the helper process whether a display change is active (for forced kills)."""
        if self.resolution_changed or self.api.scaling.changed:
            write_json(DISPLAY_MARKER_PATH, {"mode": self.resolution_changed,
                                             "scaling": self.api.scaling.original})
        else:
            try:
                DISPLAY_MARKER_PATH.unlink()
            except OSError:
                pass

    def hide_window(self):
        """The X button: keep running (hotkeys and all settings stay active)."""
        self.save()
        if self.tray_ok:
            self.root.withdraw()
        else:
            self.root.iconify()  # no tray available: stay on the taskbar instead
        self.status("Running in the background. Use the tray icon to reopen or exit.")

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self._fade_in()

    def quit_app(self):
        """Really exit: undo every change and remove the tray icon."""
        try:
            self.save()
        finally:
            self.cleanup()
            self.api.remove_tray()
            self.root.destroy()

    close = quit_app


def main():
    if sys.platform != "win32":
        print(f"{APP_NAME} runs on Windows only.")
        return 1
    if len(sys.argv) == 3 and sys.argv[1] == "--watchdog" and sys.argv[2].isdigit():
        return run_watchdog(int(sys.argv[2]))
    WinAPI.enable_dpi_awareness()  # must happen before the first window exists
    WinAPI.set_app_id(APP_ID)      # likewise, so the taskbar uses our own icon
    api = WinAPI()
    root = tk.Tk()
    if not api.single_instance():
        root.withdraw()
        messagebox.showinfo(APP_NAME, "Ray Color is already running. Look for its icon in the "
                                      "taskbar or the hidden-icons tray, then choose Show.")
        root.destroy()
        return 0
    app = RayColorApp(root, api)
    start_watchdog()
    try:
        root.mainloop()
    finally:
        app.cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main())
