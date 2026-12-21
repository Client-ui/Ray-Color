"""Ray Color core: everything that is not user interface.

Config handling, crosshair geometry, gamma/vibrance math, profiles and share codes, and every
Windows call (user32 / gdi32 / the Magnification API, plus NVIDIA's own NVAPI for digital
vibrance when a driver is installed). It never opens, reads, hooks, injects into or modifies
any other process or file belonging to a game, and it never generates keyboard or mouse input.

Python 3.9+. Standard library only.
"""

import atexit
import base64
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
import zlib
from ctypes import wintypes
from pathlib import Path

from . import hotkeys as _hotkeys

APP_NAME = "Ray Color"
APP_VERSION = "2.4.0"
APP_ID = "RayColor.DesktopUtility"  # taskbar identity, so the icon is ours and not Python's
ROOT_DIR = Path(__file__).resolve().parent.parent
if getattr(sys, "frozen", False):  # installed build: keep settings in the user's profile
    APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / APP_NAME
    APP_DIR.mkdir(parents=True, exist_ok=True)
else:
    APP_DIR = ROOT_DIR
CONFIG_PATH = APP_DIR / "ray_color_config.json"
RECOVERY_PATH = APP_DIR / "ray_color_recovery.json"
VIBRANCE_RECOVERY_PATH = APP_DIR / "ray_color_vibrance_recovery.json"
BOOST_MARKER_PATH = APP_DIR / "ray_color_boost_marker.json"
ICON_DIR = APP_DIR / "icons"
BACKUP_DIR = APP_DIR / "backups"
DISPLAY_MARKER_PATH = APP_DIR / "ray_color_display_marker.json"


def resource_path(name):
    """Bundled asset (PyInstaller unpacks data next to the exe; from source it is ./assets)."""
    base = Path(getattr(sys, "_MEIPASS", ROOT_DIR))
    return base / "assets" / name


ORANGE = "#FF7A59"  # default crosshair color (the app accent can differ)
OVERLAY_KEY = "#010203"  # this exact color is rendered fully transparent

DISCLAIMER = (
    "Safety note: Ray Color leaves game processes and files alone (the one exception is the "
    "optional, off-by-default game priority boost), but strict anti-cheat "
    "systems can still flag external overlays and display utilities, and some games or "
    "tournaments forbid them. Your monitor's and GPU's built-in tools are the zero-risk choice."
)

SHAPES = ("Cross", "Dot", "Circle", "Cross + Dot", "T-Shape", "Circle + Dot", "Square", "X",
          "Diamond", "Chevron", "Corners")
SWATCHES = (
    ("#FFFFFF", "White"), ("#22E5FF", "Cyan"), ("#2DFF7A", "Green"), ("#A3FF12", "Lime"),
    ("#FFE600", "Yellow"), ("#FF9F1C", "Orange"), ("#FF3D3D", "Red"), ("#FF3D81", "Pink"),
    ("#FF00E5", "Magenta"), ("#B26BFF", "Violet"), ("#5B8CFF", "Blue"), ("#9AA0B4", "Steel"),
)
DEFAULT_COLOR = "#22E5FF"
ACCENT_NAMES = ("Aurora", "Prism", "Solar", "Ocean", "Mint", "Crimson")
RES_PRESETS = ((1920, 1080), (1440, 1080), (1280, 960), (1680, 1050), (1280, 1024), (1024, 768))

VIBRANCE_DEFAULT = 50  # percent; 50 is "no change" for the software fallback
COLOR_DEFAULTS = {"gamma": 1.0, "brightness": 0, "contrast": 100, "warmth": 0}
COLOR_PRESETS = {  # "vibrance": None means "your starting vibrance"
    "Default": {"gamma": 1.0, "brightness": 0, "contrast": 100, "warmth": 0, "vibrance": None},
    "Night": {"gamma": 1.0, "brightness": -8, "contrast": 94, "warmth": 80, "vibrance": 40},
    "High Clarity": {"gamma": 1.12, "brightness": 0, "contrast": 110, "warmth": 0, "vibrance": 60},
    "FPS Competitive": {"gamma": 1.25, "brightness": 4, "contrast": 108, "warmth": 0,
                        "vibrance": 70},
    "Shadow Lift": {"gamma": 1.35, "brightness": 6, "contrast": 112, "warmth": 0, "vibrance": 78},
    "Vivid": {"gamma": 1.05, "brightness": 0, "contrast": 108, "warmth": 0, "vibrance": 75},
    "Cinema": {"gamma": 0.92, "brightness": -3, "contrast": 112, "warmth": 12, "vibrance": 58},
    "Sunset": {"gamma": 1.0, "brightness": -2, "contrast": 104, "warmth": 45, "vibrance": 62},
    "Muted": {"gamma": 1.0, "brightness": 0, "contrast": 96, "warmth": 0, "vibrance": 25},
}
COLOR_RANGES = {  # key: (label, minimum, maximum, step)
    "gamma": ("Gamma", 0.70, 1.50, 0.01),
    "brightness": ("Brightness", -25, 25, 1),
    "contrast": ("Contrast %", 80, 125, 1),
    "warmth": ("Warmth (color temperature) %", 0, 100, 1),
}
from .tweaks import TWEAKS

CROSS_RANGES = {
    "size": ("Size (px)", 2, 60, 1),
    "thickness": ("Line thickness (px)", 1, 10, 1),
    "gap": ("Center gap (px)", 0, 30, 1),
    "opacity": ("Opacity %", 10, 100, 1),
    "scale": ("Overlay scale %", 25, 400, 1),
}
CROSS_ADVANCED = {
    "dot": ("Center dot size (px)", 1, 20, 1),
    "outline_width": ("Outline width (px)", 1, 4, 1),
    "offset_x": ("Move left / right (px)", -300, 300, 1),
    "offset_y": ("Move up / down (px)", -300, 300, 1),
}
CROSS_ALL = dict(CROSS_RANGES, **CROSS_ADVANCED)
CROSS_PRESETS = {  # quick styles: each one overrides only these keys
    "Classic": {"shape": "Cross", "size": 8, "thickness": 2, "gap": 4, "color": "#2DFF7A"},
    "Tight": {"shape": "Cross", "size": 5, "thickness": 1, "gap": 3, "color": "#22E5FF"},
    "Dot": {"shape": "Dot", "size": 4, "thickness": 2, "gap": 0, "color": "#FF3D3D"},
    "Micro Dot": {"shape": "Dot", "size": 2, "thickness": 1, "gap": 0, "color": "#FFE600"},
    "Ring": {"shape": "Circle", "size": 6, "thickness": 2, "gap": 2, "color": "#FFFFFF"},
    "Ring + Dot": {"shape": "Circle + Dot", "size": 8, "thickness": 2, "gap": 2, "dot": 3,
                   "color": "#B26BFF"},
    "T-Shape": {"shape": "T-Shape", "size": 7, "thickness": 2, "gap": 3, "color": "#FFE600"},
    "Big & Bold": {"shape": "Cross + Dot", "size": 14, "thickness": 3, "gap": 6, "dot": 4,
                   "color": "#FF00E5"},
    "X Mark": {"shape": "X", "size": 6, "thickness": 2, "gap": 3, "color": "#FF3D3D"},
    "Diamond": {"shape": "Diamond", "size": 6, "thickness": 2, "gap": 2, "color": "#FF3D81"},
    "Chevron": {"shape": "Chevron", "size": 8, "thickness": 3, "gap": 0, "color": "#A3FF12"},
    "Corners": {"shape": "Corners", "size": 8, "thickness": 2, "gap": 5, "color": "#FFFFFF"},
}
DEFAULT_CONFIG = {
    "crosshair": {"shape": "Cross", "size": 8, "thickness": 2, "gap": 4,
                  "opacity": 100, "outline": True, "color": DEFAULT_COLOR, "enabled": False,
                  "dot": 2, "outline_width": 1, "offset_x": 0, "offset_y": 0, "monitor": 0,
                  "outline_color": "#000000", "scale": 100, "auto_scale": False, "image": ""},
    "resolution": {"width": 1440, "height": 1080, "notes": "", "refresh": 0},
    "color": dict(COLOR_DEFAULTS, vibrance=VIBRANCE_DEFAULT, apply_on_start=True),
    "ui": {"animations": True, "accent": "Crimson", "surface": "Classic", "icon": "Crosshair", "icon_path": "",
           "close_to_tray": True, "geometry": "", "welcomed": False, "osd": True,
           "start_minimized": False, "default_profile": "", "active_profile": "",
           "zoom": 100},
    "automation": {"rules_enabled": True, "night_enabled": False, "night_start": "22:00", "night_end": "07:00",
                   "night_preset": "Night", "crosshair_only_in_games": False},
    "hotkeys": _hotkeys.defaults(),
    # Game boost. Every item is undone when the boost ends. "priority" touches the game's own
    # process, so it is off unless the user opts in.
    "boost": {"power_plan": True, "game_mode": True, "priority": False, "enabled": False},
}
SURFACE_NAMES = ("Classic", "Midnight")
DEFAULT_CONFIG["trainer"] = {"reaction_best": 0, "cps_best": 0.0}
DEFAULT_CONFIG["playtime"] = {}      # exe name -> seconds in front (only programs in game rules)
DEFAULT_CONFIG["sensitivity"] = {"dpi": 800, "sens": 1.0, "game": "Counter-Strike 2 / CS:GO",
                                 "yaw": 0.022}
MAX_RULES = 24
IMAGE_TYPES = (".png", ".gif")
MAX_IMAGE_BYTES = 2_000_000
MAX_IMAGE_SIDE = 512
PROFILE_CROSS_KEYS = ("shape", "size", "thickness", "gap", "opacity", "outline", "color", "dot",
                      "outline_width", "offset_x", "offset_y", "outline_color", "scale",
                      "auto_scale")
PROFILE_COLOR_KEYS = tuple(COLOR_DEFAULTS) + ("vibrance",)
MAX_PROFILES, MAX_RECENT, MAX_FAVORITES = 24, 10, 8


# ---------------------------------------------------------------- pure helpers

def clamp(value, low, high):
    return max(low, min(high, value))


def is_hex(color):
    return isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color) is not None


def scale_crosshair(cfg, factor):
    """A copy of cfg with every pixel measure multiplied by factor (min. 1 px lines)."""
    out = dict(cfg)
    for key in ("size", "gap", "dot", "outline_width", "offset_x", "offset_y"):
        out[key] = int(round(cfg[key] * factor))
    out["size"] = max(1, out["size"])
    out["dot"] = max(1, out["dot"])
    out["outline_width"] = max(1, out["outline_width"])
    out["thickness"] = max(1, int(round(cfg["thickness"] * factor)))
    return out


def attach_image(cfg, factor, master=None):
    """Return cfg with a '_image' PhotoImage (scaled by factor) when cfg['image'] is usable;
    the returned dict is always a copy. Large or unreadable files are ignored."""
    out = dict(cfg)
    out.pop("_image", None)
    path = cfg.get("image", "")
    if image_problem(path):
        return out
    import tkinter as tk
    try:
        photo = tk.PhotoImage(master=master, file=path)
        width, height = photo.width(), photo.height()
        if max(width, height) > MAX_IMAGE_SIDE or min(width, height) < 1:
            return out
        if abs(factor - 1) > 0.01:
            photo = _resize(photo, factor)
        out["_image"] = photo
    except (tk.TclError, MemoryError, ValueError):
        pass
    return out


def _resize(photo, factor):
    """Scale a PhotoImage by a float factor using integer zoom/subsample (approximate)."""
    from fractions import Fraction
    ratio = Fraction(factor).limit_denominator(8)
    up, down = max(1, ratio.numerator), max(1, ratio.denominator)
    if up > 1:
        photo = photo.zoom(up, up)
    if down > 1:
        photo = photo.subsample(down, down)
    return photo


def effective_scale(cfg, monitor_height):
    """Total multiplier for the real overlay: the user's percentage, times the monitor height
    relative to 1080p when 'auto scale' is on, so a crosshair looks the same on 1080p and 4K."""
    factor = cfg.get("scale", 100) / 100.0
    if cfg.get("auto_scale"):
        factor *= max(monitor_height, 480) / 1080.0
    return clamp(factor, 0.25, 8.0)


def parse_clock(text, default=0):
    """'22:30' -> minutes since midnight; anything else -> default."""
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip()) if isinstance(text, str) else None
    if not match:
        return default
    hours, minutes = int(match.group(1)), int(match.group(2))
    if hours > 23 or minutes > 59:
        return default
    return hours * 60 + minutes


def clock_text(minutes):
    minutes = int(minutes) % 1440
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def in_window(now, start, end):
    """True when minute-of-day `now` is inside [start, end); handles windows past midnight."""
    if start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end


def merge_config(data):
    """Return DEFAULT_CONFIG overlaid with every valid value found in data."""
    result = json.loads(json.dumps(DEFAULT_CONFIG))
    result["ui"]["recent_colors"] = []
    result["resolution"]["favorites"] = []
    result["profiles"] = {}
    result["rules"] = []
    result["playtime"] = {}
    if not isinstance(data, dict):
        return result
    for section, defaults in list(result.items()):
        saved = data.get(section)
        if section in ("profiles", "playtime") or not isinstance(saved, dict):
            continue
        for key, default in defaults.items():
            value = saved.get(key, default)
            if isinstance(default, bool):
                valid = isinstance(value, bool)
            elif isinstance(default, (int, float)):
                valid = (isinstance(value, (int, float)) and not isinstance(value, bool)
                         and math.isfinite(value))
            elif isinstance(default, str):
                valid = isinstance(value, str)
            else:
                valid = False  # lists are validated below
            if valid:
                defaults[key] = value
    cross = result["crosshair"]
    for key, (_, low, high, _step) in CROSS_ALL.items():
        cross[key] = int(clamp(cross[key], low, high))
    cross["monitor"] = int(clamp(cross["monitor"], 0, 15))
    if cross["shape"] not in SHAPES:
        cross["shape"] = "Cross"
    for key, fallback in (("color", DEFAULT_COLOR), ("outline_color", "#000000")):
        if not is_hex(cross[key]):
            cross[key] = fallback
    for key, (_, low, high, step) in COLOR_RANGES.items():
        value = clamp(result["color"][key], low, high)
        result["color"][key] = round(value, 2) if step < 1 else int(round(value))
    result["color"]["vibrance"] = int(round(clamp(result["color"]["vibrance"], 0, 100)))
    for key in ("width", "height"):
        result["resolution"][key] = int(clamp(result["resolution"][key], 320, 16384))
    result["resolution"]["refresh"] = int(clamp(result["resolution"]["refresh"], 0, 1000))
    ui = result["ui"]
    ui["zoom"] = int(clamp(ui["zoom"], 80, 150))
    if ui["accent"] not in ACCENT_NAMES:
        ui["accent"] = DEFAULT_CONFIG["ui"]["accent"]
    if ui["surface"] not in SURFACE_NAMES:
        ui["surface"] = DEFAULT_CONFIG["ui"]["surface"]
    trainer = result["trainer"]
    trainer["reaction_best"] = int(clamp(trainer["reaction_best"], 0, 5000))
    trainer["cps_best"] = round(clamp(trainer["cps_best"], 0, 50), 1)
    saved_play = data.get("playtime")
    if isinstance(saved_play, dict):
        for name, seconds in list(saved_play.items())[:60]:
            exe = clean_exe(name) if isinstance(name, str) else None
            if (exe and isinstance(seconds, (int, float)) and not isinstance(seconds, bool)
                    and math.isfinite(seconds) and seconds >= 0):
                result["playtime"][exe] = int(min(seconds, 10 ** 8))
    sens = result["sensitivity"]
    sens["dpi"] = int(clamp(sens["dpi"], 100, 32000))
    sens["sens"] = round(clamp(sens["sens"], 0.0001, 1000.0), 4)
    sens["yaw"] = round(clamp(sens["yaw"], 0.0001, 1.0), 6)
    if len(sens["game"]) > 40:
        sens["game"] = "Counter-Strike 2 / CS:GO"
    if not re.fullmatch(r"\d{3,5}x\d{3,5}\+-?\d{1,5}\+-?\d{1,5}", ui["geometry"]):
        ui["geometry"] = ""
    if len(ui["icon"]) > 24 or len(ui["icon_path"]) > 500:
        ui["icon"], ui["icon_path"] = DEFAULT_CONFIG["ui"]["icon"], ""
    saved_ui = data.get("ui") if isinstance(data.get("ui"), dict) else {}
    recent = saved_ui.get("recent_colors")
    if isinstance(recent, list):
        ui["recent_colors"] = [c.upper() for c in recent if is_hex(c)][:MAX_RECENT]
    saved_res = data.get("resolution") if isinstance(data.get("resolution"), dict) else {}
    favorites = saved_res.get("favorites")
    if isinstance(favorites, list):
        for item in favorites:
            if (isinstance(item, (list, tuple)) and len(item) == 2
                    and all(isinstance(v, int) and not isinstance(v, bool) for v in item)
                    and 320 <= item[0] <= 16384 and 200 <= item[1] <= 16384
                    and list(item) not in result["resolution"]["favorites"]):
                result["resolution"]["favorites"].append(list(item))
        result["resolution"]["favorites"] = result["resolution"]["favorites"][:MAX_FAVORITES]
    auto = result["automation"]
    for key in ("night_start", "night_end"):
        auto[key] = clock_text(parse_clock(auto[key], 22 * 60 if key == "night_start" else 7 * 60))
    if auto["night_preset"] not in COLOR_PRESETS or auto["night_preset"] == "Default":
        auto["night_preset"] = "Night"
    result["hotkeys"] = _hotkeys.clean(result["hotkeys"])
    result["rules"] = []
    saved_rules = data.get("rules")
    if isinstance(saved_rules, list):
        for item in saved_rules:
            rule = clean_rule(item)
            if rule and all(rule["exe"] != r["exe"] for r in result["rules"]):
                result["rules"].append(rule)
        result["rules"] = result["rules"][:MAX_RULES]
    image = cross["image"]
    if len(image) > 400 or not image.lower().endswith(IMAGE_TYPES):
        cross["image"] = ""
    saved_profiles = data.get("profiles")
    if isinstance(saved_profiles, dict):
        for name, profile in saved_profiles.items():
            clean = clean_profile(profile)
            if clean and valid_profile_name(name) and len(result["profiles"]) < MAX_PROFILES:
                result["profiles"][name.strip()] = clean
    return result


def clean_exe(text):
    """'C:\\Games\\CS2\\cs2.exe' or ' CS2.EXE ' -> 'cs2.exe'; None when it is not a plain exe name."""
    if not isinstance(text, str):
        return None
    name = text.replace("\\", "/").split("/")[-1].strip().lower()
    if not name.endswith(".exe") or not 5 <= len(name) <= 64:
        return None
    if not re.fullmatch(r"[a-z0-9 ._\-()+\[\]]+", name):
        return None
    return name


def clean_rule(item):
    """A game rule: when `exe` is in front, apply `profile` and (optionally) game boost."""
    if not isinstance(item, dict):
        return None
    exe = clean_exe(item.get("exe"))
    profile = item.get("profile")
    if exe is None or not isinstance(profile, str) or len(profile) > 32:
        return None
    return {"exe": exe, "profile": profile.strip(), "boost": item.get("boost") is True}


def image_problem(path):
    """None when path is a usable crosshair image, else a short reason."""
    if not isinstance(path, str) or not path:
        return "No image chosen."
    if not path.lower().endswith(IMAGE_TYPES):
        return "Use a PNG or GIF file."
    try:
        size = os.path.getsize(path)
    except OSError:
        return "That file is missing."
    if size > MAX_IMAGE_BYTES:
        return "That file is too big (2 MB max)."
    return None


def valid_profile_name(name):
    return isinstance(name, str) and 1 <= len(name.strip()) <= 32


def clean_profile(data):
    """Validate a profile ({'crosshair': {...}, 'color': {...}}) by running it through the same
    clamping as the config. Returns a fresh, safe dict or None."""
    if not isinstance(data, dict):
        return None
    if not isinstance(data.get("crosshair"), dict) and not isinstance(data.get("color"), dict):
        return None
    merged = merge_config({"crosshair": data.get("crosshair"), "color": data.get("color")})
    return {"crosshair": {k: merged["crosshair"][k] for k in PROFILE_CROSS_KEYS},
            "color": {k: merged["color"][k] for k in PROFILE_COLOR_KEYS}}


def profile_from_config(config):
    return {"crosshair": {k: config["crosshair"][k] for k in PROFILE_CROSS_KEYS},
            "color": {k: config["color"][k] for k in PROFILE_COLOR_KEYS}}


def profile_summary(profile):
    cross, color = profile["crosshair"], profile["color"]
    return (f"{cross['shape']} {cross['size']}px",
            f"gamma {color['gamma']:.2f}  \u00b7  vibrance {color['vibrance']}%")


SHARE_PREFIX = "RAY1-"


def encode_profile(name, profile):
    """Turn a profile into a short text code that can be pasted into chat."""
    payload = {"name": name, "crosshair": profile["crosshair"], "color": profile["color"]}
    raw = zlib.compress(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode(), 9)
    return SHARE_PREFIX + base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_profile(text):
    """Returns (name, profile) for a valid share code, otherwise None. Never raises."""
    try:
        text = "".join(str(text).split())
        if not text.startswith(SHARE_PREFIX) or len(text) > 6000:
            return None
        body = text[len(SHARE_PREFIX):]
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        unpacker = zlib.decompressobj()
        data = unpacker.decompress(raw, 20000)  # bounded: a hostile code cannot balloon
        if unpacker.unconsumed_tail:
            return None
        payload = json.loads(data.decode("utf-8"))
        profile = clean_profile(payload)
        if profile is None:
            return None
        name = payload.get("name") if isinstance(payload, dict) else None
        name = name.strip()[:32] if valid_profile_name(name) else "Imported"
        return name, profile
    except (ValueError, TypeError, zlib.error, UnicodeError):
        return None


BUILTIN_PROFILES = {}
for _name, _cross, _color in (
    ("Competitive", {"shape": "Cross + Dot", "size": 6, "thickness": 2, "gap": 3, "dot": 2,
                     "color": "#2DFF7A"}, "FPS Competitive"),
    ("Precision", {"shape": "Cross", "size": 4, "thickness": 1, "gap": 3, "color": "#22E5FF"},
     "Shadow Lift"),
    ("Cinematic", {"shape": "Dot", "size": 3, "thickness": 1, "gap": 0, "color": "#FFFFFF",
                   "opacity": 80}, "Cinema"),
    ("Night Owl", {"shape": "Circle + Dot", "size": 7, "thickness": 2, "gap": 2, "dot": 2,
                   "color": "#FF9F1C", "opacity": 75}, "Night"),
):
    _p = clean_profile({"crosshair": _cross, "color": {
        k: v for k, v in COLOR_PRESETS[_color].items() if v is not None}})
    BUILTIN_PROFILES[_name] = _p


MAX_JSON_BYTES = 2_000_000   # a settings file is a few KB; refuse anything absurd


def read_json(path):
    try:
        if os.path.getsize(path) > MAX_JSON_BYTES:
            return None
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
        try:
            temp.unlink()
        except OSError:
            pass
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


def draw_crosshair(canvas, center, cfg, cy=None):
    """Draw the crosshair described by cfg around (center, cy); cy defaults to center."""
    cx = center
    cy = center if cy is None else cy
    image = cfg.get("_image")
    if image is not None:
        canvas.create_image(cx, cy, image=image)
        canvas.crosshair_image = image  # keep a reference or Tk drops it
        return
    color = cfg["color"]
    if color.lower() == OVERLAY_KEY:
        color = "#020304"  # keep it from becoming invisible
    edge = cfg.get("outline_color", "#000000")
    if edge.lower() == OVERLAY_KEY:
        edge = "#020304"
    size, thick, gap, dot = cfg["size"], cfg["thickness"], cfg["gap"], cfg["dot"]
    shape, outline, ow = cfg["shape"], cfg["outline"], cfg["outline_width"]
    low_x, low_y = cx - thick // 2, cy - thick // 2
    tall = max(1, size * cfg.get("v_len", 100) // 100)
    dot_color = cfg.get("dot_color") or color
    high_x, high_y = low_x + thick, low_y + thick

    def box(x1, y1, x2, y2):
        if outline:
            canvas.create_rectangle(x1 - ow, y1 - ow, x2 + ow, y2 + ow, fill=edge, width=0)
        return (x1, y1, x2, y2)

    def stroke(kind, *coords, **kw):
        """Outlined line/polygon/oval: the edge color goes underneath, the color on top."""
        make = getattr(canvas, "create_" + kind)
        if outline:
            make(*coords, width=thick + 2 * ow, **dict(kw, **{
                "fill" if kind == "line" else "outline": edge}))
        make(*coords, width=thick, **dict(kw, **{"fill" if kind == "line" else "outline": color}))

    fills = []
    if shape in ("Cross", "Cross + Dot", "T-Shape"):
        if cfg.get("left", True): fills.append(box(cx - gap - size, low_y, cx - gap, high_y))   # left
        if cfg.get("right", True): fills.append(box(cx + gap, low_y, cx + gap + size, high_y))   # right
        if cfg.get("bottom", True): fills.append(box(low_x, cy + gap, high_x, cy + gap + tall))   # bottom
        if shape != "T-Shape" and cfg.get("top", True):                                        # T has no top arm
            fills.append(box(low_x, cy - gap - tall, high_x, cy - gap))
    if shape in ("Cross + Dot", "Circle + Dot"):
        fills.append(box(cx - dot // 2, cy - dot // 2, cx - dot // 2 + dot, cy - dot // 2 + dot))
    for coords in fills:  # fills go last so outlines never cover them
        canvas.create_rectangle(*coords, fill=color, width=0)

    if cfg.get("force_dot"):
        x, y = cx - dot // 2, cy - dot // 2
        canvas.create_rectangle(*box(x, y, x + dot, y + dot), fill=dot_color, width=0)

    r = size + gap
    if shape == "Dot":
        d = max(1.0, size / 2.0)
        if outline:
            canvas.create_oval(cx - d - ow, cy - d - ow, cx + d + ow, cy + d + ow,
                               fill=edge, outline=edge)
        canvas.create_oval(cx - d, cy - d, cx + d, cy + d, fill=color, outline=color)
    elif shape in ("Circle", "Circle + Dot"):
        stroke("oval", cx - r, cy - r, cx + r, cy + r)
        if shape == "Circle + Dot":  # dot drawn again so the ring outline cannot cover it
            start_x, start_y = cx - dot // 2, cy - dot // 2
            canvas.create_rectangle(start_x, start_y, start_x + dot, start_y + dot,
                                    fill=color, width=0)
    elif shape == "Square":
        stroke("rectangle", cx - r, cy - r, cx + r, cy + r)
    elif shape == "Diamond":
        stroke("polygon", cx, cy - r, cx + r, cy, cx, cy + r, cx - r, cy, fill="")
    elif shape == "Chevron":
        stroke("line", cx - size, cy - gap + size, cx, cy - gap, cx + size, cy - gap + size,
               capstyle="round", joinstyle="round")
    elif shape == "Corners":
        arm = max(size // 2 + 1, thick * 2)
        for sx in (-1, 1):
            for sy in (-1, 1):
                px_, py_ = cx + sx * r, cy + sy * r
                stroke("line", px_ - sx * arm, py_, px_, py_, px_, py_ - sy * arm,
                       joinstyle="miter")
    elif shape == "X":
        near, far = gap, gap + size
        for sx in (-1, 1):
            for sy in (-1, 1):
                stroke("line", cx + sx * near, cy + sy * near, cx + sx * far, cy + sy * far,
                       capstyle="round")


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
        declare(user.GetWindowRect, B, W, ctypes.POINTER(wintypes.RECT))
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
        try:  # Windows 10 1703+: per-monitor v2, the most predictable for overlay windows
            user = ctypes.WinDLL("user32")
            user.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            user.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
            if user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return
        except (OSError, AttributeError):
            pass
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

    def list_modes(self):
        """Every 32-bit mode the driver offers for the primary monitor, as sorted unique
        (width, height, hertz) tuples: biggest picture first, fastest refresh first."""
        found, index = set(), 0
        while index < 5000:
            mode = self._mode(index)
            if mode is None:
                break
            if mode.dmBitsPerPel == 32:
                found.add((mode.dmPelsWidth, mode.dmPelsHeight, mode.dmDisplayFrequency))
            index += 1
        return sorted(found, key=lambda m: (-m[0] * m[1], -m[0], -m[2]))

    def set_mode(self, width, height, hertz=0):
        """Test, then apply a mode. The change is temporary (not written to the registry).
        hertz=0 picks the fastest refresh rate that does not exceed the native one."""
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
        exact = [m for m in matches if hertz and m.dmDisplayFrequency == hertz]
        best = max(exact or within or matches, key=lambda m: m.dmDisplayFrequency)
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
    def make_overlay(self, child_id, x, y, size, key_color, opacity, height=None):
        """Make our own Tk overlay click-through, color-keyed and topmost, at exactly
        (x, y, size, size) in real pixels. If Windows resized it (a DPI change when it was
        moved to a monitor with a different scale), it is put back."""
        hwnd = self.user.GetAncestor(child_id, 2)  # GA_ROOT
        style = self.user.GetWindowLongW(hwnd, self.GWL_EXSTYLE)
        if style & self.CLICK_THROUGH != self.CLICK_THROUGH:
            self.user.SetWindowLongW(hwnd, self.GWL_EXSTYLE, style | self.CLICK_THROUGH)
        r, g, b = (int(key_color[i:i + 2], 16) for i in (1, 3, 5))
        colorref = r | (g << 8) | (b << 16)
        alpha = int(round(255 * opacity / 100))
        layered = self.user.SetLayeredWindowAttributes(hwnd, colorref, alpha, 0x1 | 0x2)
        rect = wintypes.RECT()
        placed = True
        tall = height or size
        for _attempt in range(3):
            # HWND_TOPMOST, SWP_NOACTIVATE
            placed = bool(self.user.SetWindowPos(hwnd, wintypes.HWND(-1), x, y, size, tall, 0x0010))
            if self.user.GetWindowRect(hwnd, ctypes.byref(rect)) and (
                    (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
                    == (x, y, size, tall)):
                break
        return bool(layered and placed)

    def overlay_matches(self, child_id, x, y, size):
        """True when the overlay window is already exactly where it should be."""
        hwnd = self.user.GetAncestor(child_id, 2)
        rect = wintypes.RECT()
        return bool(self.user.GetWindowRect(hwnd, ctypes.byref(rect))) and (
            (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top) == (x, y, size, size))

    def keep_on_top(self, child_id):
        """Re-assert topmost without moving or resizing (cheap, flicker-free)."""
        hwnd = self.user.GetAncestor(child_id, 2)
        # HWND_TOPMOST, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        self.user.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    def drop_topmost(self, child_id):
        """Undo keep_on_top: the window goes back to the normal stacking order."""
        hwnd = self.user.GetAncestor(child_id, 2)
        # HWND_NOTOPMOST, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        self.user.SetWindowPos(hwnd, wintypes.HWND(-2), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    def dpi_percent(self):
        """Windows display scaling of the primary monitor, like 100, 125, 150."""
        dc = self.user.GetDC(None)
        if not dc:
            return 100
        try:
            declare(self.gdi.GetDeviceCaps, ctypes.c_int, wintypes.HDC, ctypes.c_int)
            return int(round(self.gdi.GetDeviceCaps(dc, 88) * 100 / 96.0))  # LOGPIXELSX
        except (OSError, AttributeError):
            return 100
        finally:
            self.user.ReleaseDC(None, dc)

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

    def foreground_pid(self):
        """Process id of the program in front, or 0 when unknown."""
        try:
            hwnd = self.user.GetForegroundWindow()
            if not hwnd:
                return 0
            pid = wintypes.DWORD(0)
            self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            return int(pid.value)
        except (OSError, AttributeError, ValueError):
            return 0

    def foreground_exe(self):
        """Lower-case exe name of the program in front ('cs2.exe'), or '' when unknown."""
        try:
            pid = wintypes.DWORD(self.foreground_pid())
            if not pid.value:
                return ""
            kernel = self.kernel
            declare(kernel.OpenProcess, wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            declare(kernel.QueryFullProcessImageNameW, wintypes.BOOL, wintypes.HANDLE,
                    wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
            declare(kernel.CloseHandle, wintypes.BOOL, wintypes.HANDLE)
            handle = kernel.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return ""
            try:
                buffer = ctypes.create_unicode_buffer(1024)
                length = wintypes.DWORD(len(buffer))
                if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
                    return buffer.value.replace("\\", "/").split("/")[-1].lower()
            finally:
                kernel.CloseHandle(handle)
        except (OSError, AttributeError, ValueError):
            pass
        return ""

    def cursor_pos(self):
        point = wintypes.POINT()
        self.user.GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    def pixel_at(self, x, y):
        """'#RRGGBB' of the screen pixel at (x, y), or None."""
        dc = self.user.GetDC(None)
        if not dc:
            return None
        try:
            declare(self.gdi.GetPixel, wintypes.DWORD, wintypes.HDC, ctypes.c_int, ctypes.c_int)
            value = self.gdi.GetPixel(dc, int(x), int(y))
            if value == 0xFFFFFFFF:
                return None
            return "#%02X%02X%02X" % (value & 255, (value >> 8) & 255, (value >> 16) & 255)
        except (OSError, AttributeError):
            return None
        finally:
            self.user.ReleaseDC(None, dc)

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

    def create_tray(self, icon_path, tip, on_show, on_exit, extra=()):
        """Put an icon in the notification area. Returns False if Windows refuses."""
        self._tray = TrayIcon(on_show, on_exit, extra)
        return self._tray.create(icon_path, tip)

    def remove_tray(self):
        if getattr(self, "_tray", None):
            self._tray.remove()

    def set_tray_icon(self, icon_path):
        """Swap the notification-area icon in place. Returns False if that did not work."""
        tray = getattr(self, "_tray", None)
        return bool(tray and tray.set_icon(icon_path))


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

    def __init__(self, on_show, on_exit, extra=()):
        """extra: [(menu text, callback)] shown between Show and Exit."""
        self.on_show, self.on_exit, self.extra = on_show, on_exit, list(extra)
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

    def set_icon(self, icon_path):
        try:
            if not self.hwnd or self.nid is None:
                return False
            size = self.user.GetSystemMetrics(49)  # SM_CXSMICON
            icon = self.user.LoadImageW(None, str(icon_path), 1, size, size, 0x10)
            if not icon:
                return False
            old, self.icon = self.icon, icon
            self.nid.hIcon = icon
            ok = bool(self.shell.Shell_NotifyIconW(1, ctypes.byref(self.nid)))  # NIM_MODIFY
            if old:
                self.user.DestroyIcon(old)
            return ok
        except Exception:
            return False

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
        for number, (text, _callback) in enumerate(self.extra, 3):
            user.AppendMenuW(menu, 0, number, text)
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
        elif chosen >= 3 and chosen - 3 < len(self.extra):
            self.extra[chosen - 3][1]()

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


AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    python = Path(sys.executable)
    windowless = python.with_name("pythonw.exe")
    return f'"{windowless if windowless.exists() else python}" "{Path(sys.argv[0]).resolve()}" --minimized'


def autostart_enabled():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as key:
            winreg.QueryValueEx(key, APP_NAME)
        return True
    except (ImportError, OSError):
        return False


def set_autostart(enabled):
    """Add or remove the per-user 'start with Windows' entry (no admin rights needed)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, autostart_command())
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except (ImportError, OSError):
        return False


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
        command.append(str(Path(sys.argv[0]).resolve()))  # the entry script, ray_color.py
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



_merge_base = merge_config
NEW_CROSS = {"top": True, "bottom": True, "left": True, "right": True, "force_dot": False,
             "rainbow": False, "hide_ads": False, "v_len": 100, "dot_color": ""}
DEFAULT_CONFIG["crosshair"].update(NEW_CROSS)
DEFAULT_CONFIG["boost"].update(dict.fromkeys(TWEAKS, False))


def merge_config(data, *args, **kwargs):
    out = _merge_base(data, *args, **kwargs)
    raw = data if isinstance(data, dict) else {}
    for section in ("crosshair", "boost"):
        saved = raw.get(section) if isinstance(raw.get(section), dict) else {}
        for key in NEW_CROSS if section == "crosshair" else TWEAKS:
            value = saved.get(key)
            out[section][key] = value if type(value) is type(DEFAULT_CONFIG[section][key]) else DEFAULT_CONFIG[section][key]
    out["boost"]["priority"] = False
    cross = out["crosshair"]
    cross["v_len"] = max(25, min(300, cross["v_len"]))
    if not re.fullmatch("#[0-9A-Fa-f]{6}", cross["dot_color"]):
        cross["dot_color"] = ""
    slots = raw.get("slots") if isinstance(raw.get("slots"), dict) else {}
    out["slots"] = {k: merge_config({"crosshair": v})["crosshair"] for k, v in slots.items()
                    if k in ("1", "2", "3") and isinstance(v, dict)}
    out["automation"].update(rules_enabled=False, crosshair_only_in_games=False)
    return out
