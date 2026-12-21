"""Design tokens, animation engine and canvas drawing helpers for the Ray Color interface."""

import math
import re
import time
import tkinter as tk
import tkinter.font as tkfont

from . import art
from .core import ACCENT_NAMES, clamp, is_hex


class _Theme:
    """Attribute bag read by every widget at draw time (T.SURFACE, T.A1, ...)."""


T = _Theme()
# Two background styles. Classic is the original warm, accent-tinted dark; Midnight is a cooler,
# nearly neutral blue-black. The accent color is independent of both.
SURFACES = {
    "Classic": ({
        "BG": "#11161B", "SIDEBAR": "#171D24", "SURFACE": "#1B222A", "SURFACE2": "#232C36",
        "RAISED": "#2F3A46", "BORDER": "#3B4856", "HAIR": "#2B353F",
        "TEXT": "#EEF2F5", "MUTED": "#B3BEC9", "DIM": "#8592A0"},
        {"BG": 0.0, "SIDEBAR": 0.0, "SURFACE": 0.008, "SURFACE2": 0.012, "RAISED": 0.02,
         "BORDER": 0.03, "HAIR": 0.015}),
    "Midnight": ({
        "BG": "#05070C", "SIDEBAR": "#090C13", "SURFACE": "#0E131C", "SURFACE2": "#151B28",
        "RAISED": "#212A3D", "BORDER": "#2B364D", "HAIR": "#1A2333",
        "TEXT": "#F5F8FC", "MUTED": "#AAB6CA", "DIM": "#7B88A0"},
        {"BG": 0.012, "SIDEBAR": 0.018, "SURFACE": 0.022, "SURFACE2": 0.03, "RAISED": 0.045,
         "BORDER": 0.06, "HAIR": 0.04}),
}
_SURFACE = "Classic"
BASE = {
    "BG": "#09090C", "SIDEBAR": "#0C0C10", "SURFACE": "#131318", "SURFACE2": "#1A1A21",
    "RAISED": "#25252E", "BORDER": "#2E2E3A", "HAIR": "#1E1E26",
    "TEXT": "#EFEFF4", "MUTED": "#B4B4C4", "DIM": "#838399",
    "OK": "#34D399", "WARN": "#FBBF24", "ERROR": "#FB7185",
}
for _k, _v in BASE.items():
    setattr(T, _k, _v)

# name: (gradient start, gradient end, text on top of the gradient)
ACCENTS = {
    "Aurora": ("#22D3EE", "#34D399", "#031612"),
    "Prism": ("#8B5CF6", "#F472B6", "#FFFFFF"),
    "Solar": ("#F97316", "#FACC15", "#1A1206"),
    "Ocean": ("#22D3EE", "#6366F1", "#FFFFFF"),
    "Mint": ("#10B981", "#A3E635", "#06150F"),
    "Crimson": ("#F43F5E", "#FB923C", "#FFFFFF"),
}
assert tuple(ACCENTS) == ACCENT_NAMES
TINT = SURFACES["Classic"][1]


def mix(first, second, t):
    """Blend two #RRGGBB colors; t=0 gives first, t=1 gives second."""
    t = clamp(t, 0.0, 1.0)
    a = [int(first[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(second[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def set_accent(name, surface=None):
    global _SURFACE
    if surface in SURFACES:
        _SURFACE = surface
    base, tint = SURFACES[_SURFACE]
    for key in ("TEXT", "MUTED", "DIM"):
        setattr(T, key, base[key])
    start, end, on = ACCENTS.get(name, ACCENTS["Crimson"])
    # surfaces pick up a little of the accent so every theme feels like its own app
    for key, amount in tint.items():
        setattr(T, key, mix(base[key], start, amount))
    T.NAME, T.A1, T.A2, T.ON = name, start, end, on
    T.ACCENT = mix(start, end, 0.35)          # a solid stand-in for the gradient
    T.ACCENT_HI = mix(T.ACCENT, "#FFFFFF", 0.25)
    T.ACCENT_SOFT = mix(T.SURFACE, start, 0.16)
    T.ACCENT_LINE = mix(T.SURFACE, start, 0.55)


set_accent("Crimson")

FAMILY = "Segoe UI"
FAMILY_SEMI = "Segoe UI Semibold"
MONO = "Consolas"


def init_fonts(root):
    """Pick the best installed families; anything missing falls back to Tk's default."""
    global FAMILY, FAMILY_SEMI, MONO
    try:
        families = set(tkfont.families(root))
    except tk.TclError:
        return
    if "Segoe UI" not in families:
        default = tkfont.nametofont("TkDefaultFont").actual("family")
        FAMILY = FAMILY_SEMI = default
    elif "Segoe UI Semibold" not in families:
        FAMILY_SEMI = "Segoe UI"
    if "Bahnschrift SemiBold" in families:
        FAMILY_SEMI = "Bahnschrift SemiBold"
    if "Consolas" not in families:
        MONO = tkfont.nametofont("TkFixedFont").actual("family")


def font(size=10, bold=False):
    if bold and FAMILY_SEMI == FAMILY:
        return (FAMILY, -px_font(size), "bold")
    return (FAMILY_SEMI if bold else FAMILY, -px_font(size))


def mono(size=10):
    return (MONO, -px_font(size))


_SCALE = 1.0
_BASE = 1.0
_ZOOM = 1.0


def init_scale(root, zoom=100):
    """Remember the display scale so every size follows Windows DPI scaling, times the
    user's own interface-size preference."""
    global _SCALE, _BASE, _ZOOM
    _BASE = max(1.0, root.winfo_fpixels("1i") / 96.0)
    _ZOOM = zoom / 100.0
    _SCALE = _BASE * _ZOOM


def set_zoom(percent):
    global _SCALE, _ZOOM
    _ZOOM = percent / 100.0
    _SCALE = _BASE * _ZOOM


def px(value):
    return int(round(value * _SCALE))


def px_font(points):
    """Font sizes are given in CSS-like pixels (negative Tk size = pixels)."""
    return max(8, int(round(points * 1.333 * _SCALE)))


def text_width(text, size=10, bold=False):
    return tkfont.Font(font=font(size, bold)).measure(text)


# ---------------------------------------------------------------- animation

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


def ease_in_out(t):
    return 3 * t * t - 2 * t * t * t


def linear(t):
    return t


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
        try:
            update(1.0)
        except tk.TclError:
            return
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


# ---------------------------------------------------------------- drawing helpers

def _smooth_box(canvas, x1, y1, x2, y2, r, fill, outline, width, tags):
    """Rounded box with anti-aliased corners: flat rectangles plus four cached corner images."""
    x1, y1, x2, y2 = math.floor(x1), math.floor(y1), math.ceil(x2), math.ceil(y2)
    r = int(min(r, (x2 - x1) // 2, (y2 - y1) // 2))

    def block(a, b, c, d, color):
        if c > a and d > b:
            canvas.create_rectangle(a, b, c, d, width=0, fill=color, tags=tags)

    if fill:
        block(x1 + r, y1, x2 - r, y2, fill)
        block(x1, y1 + r, x2, y2 - r, fill)
    if outline:
        block(x1 + r, y1, x2 - r, y1 + width, outline)
        block(x1 + r, y2 - width, x2 - r, y2, outline)
        block(x1, y1 + r, x1 + width, y2 - r, outline)
        block(x2 - width, y1 + r, x2, y2 - r, outline)
    for flip_x, x in ((False, x1), (True, x2 - r)):
        for flip_y, y in ((False, y1), (True, y2 - r)):
            key = ("corner", r, fill, outline, width, flip_x, flip_y)
            image = art.photo(canvas, key, lambda: art.corner(r, fill, outline, width, flip_x, flip_y))
            canvas.create_image(x, y, anchor="nw", image=image, tags=tags)


def rrect(canvas, x1, y1, x2, y2, r, **kw):
    """Rounded rectangle as an exact polygon (arcs sampled, no spline smoothing)."""
    r = max(0.0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    fill, outline = kw.get("fill", ""), kw.get("outline", "")
    if isinstance(canvas, tk.Canvas) and r >= 3 and (fill or outline):
        return _smooth_box(canvas, x1, y1, x2, y2, r, fill, outline,
                           max(1, int(round(kw.get("width", 1)))), kw.get("tags", ()))
    if r < 1:
        return canvas.create_polygon(x1, y1, x2, y1, x2, y2, x1, y2, **kw)
    steps = max(4, int(r / 1.5))
    pts = []
    for cx, cy, start in ((x2 - r, y1 + r, -90), (x2 - r, y2 - r, 0),
                          (x1 + r, y2 - r, 90), (x1 + r, y1 + r, 180)):
        for i in range(steps + 1):
            ang = math.radians(start + 90.0 * i / steps)
            pts += [cx + r * math.cos(ang), cy + r * math.sin(ang)]
    return canvas.create_polygon(pts, **kw)


def gradient_h(canvas, x1, y1, x2, y2, c1, c2, r=0, step=2, tags=()):
    """Left-to-right gradient inside a rounded rectangle, drawn as thin vertical stripes whose
    ends follow the rounded corners."""
    width = max(x2 - x1, 1)
    height = y2 - y1
    r = max(0, min(r, width / 2, height / 2))
    step = max(1, int(step))
    x = x1
    while x < x2:
        xe = min(x + step, x2)
        mid = (x + xe) / 2
        inset = 0.0
        if r and mid - x1 < r:
            inset = r - math.sqrt(max(r * r - (r - (mid - x1)) ** 2, 0))
        elif r and x2 - mid < r:
            inset = r - math.sqrt(max(r * r - (r - (x2 - mid)) ** 2, 0))
        canvas.create_rectangle(x, y1 + inset, xe + 0.5, y2 - inset, width=0, tags=tags,
                                fill=mix(c1, c2, (mid - x1) / width))
        x = xe


def gradient_v(canvas, x1, y1, x2, y2, c1, c2, step=3, tags=()):
    height = max(y2 - y1, 1)
    y = y1
    while y < y2:
        ye = min(y + step, y2)
        canvas.create_rectangle(x1, y, x2, ye + 0.5, width=0, tags=tags,
                                fill=mix(c1, c2, ((y + ye) / 2 - y1) / height))
        y = ye


def draw_icon(c, name, cx, cy, s, color, w=None, tags=()):
    """Anti-aliased icon on a real canvas; plain canvas shapes anywhere else."""
    if not isinstance(c, tk.Canvas):
        return _shapes(c, name, cx, cy, s, color, w, tags)
    size = 2 * int(math.ceil(s * 1.2 + 2))
    # snap the colour a little, so hover fades reuse cached images
    color = "#%02X%02X%02X" % tuple(min(255, (v + 4) // 8 * 8) for v in art.rgb(color))

    def build():
        shapes = art.Recorder()
        _shapes(shapes, name, size / 2, size / 2, s, color, w, ())
        return shapes.raster(size, color)

    c.create_image(cx, cy, image=art.photo(c, ("icon", name, size, s, w, color), build), tags=tags)


def _shapes(c, name, cx, cy, s, color, w=None, tags=()):
    """Small line icons drawn with canvas primitives so they stay crisp at any DPI.
    s is the half-size in pixels."""
    w = w or max(1.6, s / 5.5)
    kw = dict(fill=color, width=w, capstyle="round", joinstyle="round", tags=tags)
    ok = dict(outline=color, width=w, tags=tags)

    def P(x, y):
        return cx + x * s, cy + y * s

    def line(*pts, **extra):
        flat = [v for x, y in pts for v in P(x, y)]
        c.create_line(*flat, **dict(kw, **extra))

    def oval(x1, y1, x2, y2, **extra):
        a, b = P(x1, y1), P(x2, y2)
        c.create_oval(*a, *b, **dict(ok, **extra))

    if name == "home":
        line((-1, -0.05), (0, -0.95), (1, -0.05))
        line((-0.68, -0.25), (-0.68, 0.9), (0.68, 0.9), (0.68, -0.25))
        line((-0.2, 0.9), (-0.2, 0.3), (0.2, 0.3), (0.2, 0.9))
    elif name == "crosshair":
        oval(-0.55, -0.55, 0.55, 0.55)
        for a, b in (((0, -1), (0, -0.28)), ((0, 1), (0, 0.28)),
                     ((-1, 0), (-0.28, 0)), ((1, 0), (0.28, 0))):
            line(a, b)
    elif name == "colors":
        oval(-0.95, -0.95, 0.95, 0.95)
        a, b = P(-0.95, -0.95), P(0.95, 0.95)
        c.create_arc(*a, *b, start=90, extent=180, fill=color, outline=color, tags=tags)
    elif name == "display":
        line((-1, -0.75), (1, -0.75), (1, 0.45), (-1, 0.45), (-1, -0.75))
        line((0, 0.45), (0, 0.85))
        line((-0.5, 0.88), (0.5, 0.88))
    elif name == "profiles":
        oval(-0.38, -0.95, 0.38, -0.19)
        a, b = P(-0.95, 0.1), P(0.95, 1.9)
        c.create_arc(*a, *b, start=0, extent=180, style="arc", outline=color, width=w, tags=tags)
    elif name == "tools":
        for x0, y0 in ((-0.95, -0.95), (0.08, -0.95), (-0.95, 0.08), (0.08, 0.08)):
            a, b = P(x0, y0), P(x0 + 0.87, y0 + 0.87)
            rrect(c, *a, *b, s * 0.22, outline=color, fill="", width=w, tags=tags)
    elif name == "settings":
        oval(-0.36, -0.36, 0.36, 0.36)
        for k in range(8):
            ang = k * math.pi / 4
            line((math.cos(ang) * 0.62, math.sin(ang) * 0.62),
                 (math.cos(ang) * 0.98, math.sin(ang) * 0.98))
        oval(-0.7, -0.7, 0.7, 0.7)
    elif name == "power":
        a, b = P(-0.7, -0.62), P(0.7, 0.78)
        c.create_arc(*a, *b, start=120, extent=300, style="arc", outline=color, width=w,
                     tags=tags)
        line((0, -1), (0, -0.1))
    elif name == "reset":
        a, b = P(-0.75, -0.75), P(0.75, 0.75)
        c.create_arc(*a, *b, start=60, extent=270, style="arc", outline=color, width=w,
                     tags=tags)
        line((0.55, -0.95), (0.62, -0.4), (0.05, -0.5))
    elif name == "search":
        oval(-0.9, -0.9, 0.35, 0.35)
        line((0.28, 0.28), (0.95, 0.95))
    elif name == "plus":
        line((-0.8, 0), (0.8, 0))
        line((0, -0.8), (0, 0.8))
    elif name == "x":
        line((-0.7, -0.7), (0.7, 0.7))
        line((-0.7, 0.7), (0.7, -0.7))
    elif name == "check":
        line((-0.8, 0.05), (-0.25, 0.6), (0.85, -0.6))
    elif name == "trash":
        line((-0.8, -0.55), (0.8, -0.55))
        line((-0.3, -0.55), (-0.3, -0.85), (0.3, -0.85), (0.3, -0.55))
        line((-0.6, -0.3), (-0.5, 0.9), (0.5, 0.9), (0.6, -0.3))
    elif name == "copy":
        rrect(c, *P(-0.45, -0.45), *P(0.9, 0.9), s * 0.2, outline=color, fill="", width=w,
              tags=tags)
        line((-0.2, -0.45), (-0.2, -0.8), (-0.85, -0.8), (-0.85, 0.15), (-0.45, 0.15))
    elif name == "download":
        line((0, -0.9), (0, 0.4))
        line((-0.5, -0.1), (0, 0.45), (0.5, -0.1))
        line((-0.85, 0.9), (0.85, 0.9))
    elif name == "upload":
        line((0, 0.5), (0, -0.8))
        line((-0.5, -0.3), (0, -0.85), (0.5, -0.3))
        line((-0.85, 0.9), (0.85, 0.9))
    elif name == "eye":
        c.create_arc(*P(-1, -0.6), *P(1, 1.0), start=20, extent=140, style="arc",
                     outline=color, width=w, tags=tags)
        c.create_arc(*P(-1, -1.0), *P(1, 0.6), start=200, extent=140, style="arc",
                     outline=color, width=w, tags=tags)
        oval(-0.28, -0.28, 0.28, 0.28)
    elif name == "moon":
        a, b = P(-0.85, -0.85), P(0.85, 0.85)
        c.create_arc(*a, *b, start=40, extent=250, style="arc", outline=color, width=w,
                     tags=tags)
        c.create_arc(*P(-0.3, -0.95), *P(1.0, 0.35), start=60, extent=225, style="arc",
                     outline=color, width=w, tags=tags)
    elif name == "bolt":
        line((0.25, -1), (-0.6, 0.15), (0.05, 0.15), (-0.25, 1), (0.65, -0.2), (0, -0.2), (0.25, -1))
    elif name == "star":
        pts = []
        for k in range(10):
            ang = -math.pi / 2 + k * math.pi / 5
            rad = 1.0 if k % 2 == 0 else 0.45
            pts.append((math.cos(ang) * rad, math.sin(ang) * rad))
        line(*pts, pts[0])
    elif name == "star_fill":
        pts = []
        for k in range(10):
            ang = -math.pi / 2 + k * math.pi / 5
            rad = 1.0 if k % 2 == 0 else 0.45
            pts += list(P(math.cos(ang) * rad, math.sin(ang) * rad))
        c.create_polygon(pts, fill=color, outline=color, width=w, joinstyle="round", tags=tags)
    elif name == "chevron_down":
        line((-0.7, -0.3), (0, 0.4), (0.7, -0.3))
    elif name == "chevron_right":
        line((-0.3, -0.7), (0.4, 0), (-0.3, 0.7))
    elif name == "dice":
        rrect(c, *P(-0.9, -0.9), *P(0.9, 0.9), s * 0.3, outline=color, fill="", width=w,
              tags=tags)
        for x, y in ((-0.4, -0.4), (0.4, 0.4), (0, 0)):
            oval(x - 0.1, y - 0.1, x + 0.1, y + 0.1, fill=color)
    elif name == "pattern":
        rrect(c, *P(-1, -0.8), *P(1, 0.8), s * 0.2, outline=color, fill="", width=w, tags=tags)
        for x in (-0.4, 0.2):
            line((x, -0.8), (x, 0.8))
        line((-1, 0), (1, 0))
    elif name == "info":
        oval(-0.95, -0.95, 0.95, 0.95)
        line((0, -0.1), (0, 0.5))
        oval(-0.07, -0.5, 0.07, -0.36, fill=color)
    elif name == "folder":
        line((-1, -0.55), (-1, 0.75), (1, 0.75), (1, -0.35), (0.1, -0.35), (-0.15, -0.65),
             (-1, -0.65), (-1, -0.55))
    elif name == "gauge":
        c.create_arc(*P(-0.95, -0.95), *P(0.95, 0.95), start=-40, extent=260, style="arc",
                     outline=color, width=w, tags=tags)
        line((0, 0.05), (0.52, -0.5))
        oval(-0.12, -0.07, 0.12, 0.17)
    elif name == "bell":
        c.create_arc(*P(-0.75, -0.9), *P(0.75, 0.6), start=0, extent=180, style="arc",
                     outline=color, width=w, tags=tags)
        line((-0.75, -0.15), (-0.75, 0.55), (-0.95, 0.7), (0.95, 0.7), (0.75, 0.55), (0.75, -0.15))
        line((-0.2, 0.95), (0.2, 0.95))


LOGO = {"style": "Crosshair"}      # the chosen built-in icon style (set by the app)


def draw_logo(c, cx, cy, size, style=None):
    """The Ray Color mark in the chosen icon style, anti-aliased."""
    from . import icons
    start, end, glyph = icons.style_colors(style or LOGO["style"], (T.A1, T.A2))
    side = max(8, int(round(size)))

    def build():
        return side, side, icons.render(side, start, end, glyph, samples=4 if side <= 100 else 3)

    c.create_image(cx, cy, image=art.photo(c, ("logo", side, start, end, glyph), build), tags="logo")
