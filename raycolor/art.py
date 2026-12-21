"""Anti-aliased artwork drawn in pure Python (Tk's canvas has no smoothing of its own).

Shapes are turned into coverage masks by their distance to each pixel, packed as PNG and cached
per Tk interpreter, so every icon stays crisp at any display scaling without image files."""

import base64
import math
import struct
import tkinter as tk
import zlib


def png(width, height, rgba):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\x00" + bytes(rgba[y * width * 4:(y + 1) * width * 4]) for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def photo(widget, key, build):
    """Cached PhotoImage. build() returns (width, height, rgba)."""
    root = widget._root()
    cache = root.__dict__.setdefault("_art_cache", {})
    image = cache.get(key)
    if image is None:
        data = base64.b64encode(png(*build()))
        image = cache[key] = tk.PhotoImage(master=root, data=data, format="png")
    return image


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def over(buf, i, color, alpha):
    """Paint color with 0..1 alpha onto the RGBA pixel at byte offset i."""
    if alpha <= 0:
        return
    alpha = min(alpha, 1.0)
    below = buf[i + 3] / 255 * (1 - alpha)
    total = alpha + below
    for k in range(3):
        buf[i + k] = round((color[k] * alpha + buf[i + k] * below) / total)
    buf[i + 3] = round(total * 255)


def segment_distance(x, y, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    length = dx * dx + dy * dy
    t = 0.0 if not length else max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / length))
    return math.hypot(x - x1 - t * dx, y - y1 - t * dy)


def inside(x, y, points):
    hit, j = False, len(points) - 1
    for i, (xi, yi) in enumerate(points):
        xj, yj = points[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


class Recorder:
    """Looks like a canvas to the icon code, but only remembers the shapes."""

    def __init__(self):
        self.strokes, self.fills = [], []          # (points, half width), points

    def _add(self, points, fill, outline, width, closed):
        if fill:
            self.fills.append(points)
        if outline:
            self.strokes.append((points + points[:1] if closed else points, width / 2))

    def create_line(self, *xy, fill="#000", width=1, **_kw):
        self.strokes.append((list(zip(xy[::2], xy[1::2])), width / 2))

    def create_polygon(self, *xy, fill="", outline="", width=1, **_kw):
        if len(xy) == 1:
            xy = xy[0]
        self._add(list(zip(xy[::2], xy[1::2])), fill, outline, width, True)

    def create_oval(self, x1, y1, x2, y2, fill="", outline="#000", width=1, **_kw):
        cx, cy, rx, ry = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2, (y2 - y1) / 2
        points = [(cx + rx * math.cos(k * math.pi / 24), cy + ry * math.sin(k * math.pi / 24))
                  for k in range(48)]
        self._add(points, fill, outline, width, True)

    def create_arc(self, x1, y1, x2, y2, start=0, extent=90, style="pieslice", fill="",
                   outline="#000", width=1, **_kw):
        cx, cy, rx, ry = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2, (y2 - y1) / 2
        angles = [math.radians(start + extent * k / 32) for k in range(33)]
        points = [(cx + rx * math.cos(a), cy - ry * math.sin(a)) for a in angles]
        if style == "arc":
            self.strokes.append((points, width / 2))
        else:
            self._add(points + [(cx, cy)], fill, outline, width, True)

    def raster(self, size, color):
        color, buf = rgb(color), bytearray(size * size * 4)
        for py in range(size):
            for px in range(size):
                x, y, alpha = px + 0.5, py + 0.5, 0.0
                for points, half in self.strokes:
                    for (x1, y1), (x2, y2) in zip(points, points[1:]):
                        alpha = max(alpha, half + 0.5 - segment_distance(x, y, x1, y1, x2, y2))
                for points in self.fills:
                    if alpha < 1:
                        hits = sum(inside(px + (a + 0.5) / 4, py + (b + 0.5) / 4, points)
                                   for a in range(4) for b in range(4))
                        alpha = max(alpha, hits / 16)
                over(buf, py * size * 4 + px * 4, color, alpha)
        return size, size, buf


def switch(width, height, left, right, knob, position, ring=None):
    """A toggle: gradient pill with a shadowed round knob. position is 0..1."""
    c1, c2, c3 = rgb(left), rgb(right), rgb(knob)
    half, r = height / 2, height / 2 - 1
    knob_r = height / 2 - height * 0.15
    knob_x = half + (width - height) * position
    buf = bytearray(width * height * 4)
    for py in range(height):
        for px in range(width):
            x, y, i = px + 0.5, py + 0.5, (py * width + px) * 4
            edge = math.hypot(x - max(half, min(width - half, x)), y - half) - r
            t = x / width
            over(buf, i, [a + (b - a) * t for a, b in zip(c1, c2)], 0.5 - edge)
            if ring:
                over(buf, i, rgb(ring), 1.5 - abs(edge))
            over(buf, i, (0, 0, 0), 0.35 * max(0.0, min(1.0, (knob_r + 2 - math.hypot(x - knob_x, y - half - 1)) / 3)))
            over(buf, i, c3, knob_r + 0.5 - math.hypot(x - knob_x, y - half))
    return width, height, buf


def lens(size, color):
    """The Home artwork: fine concentric rings with tick marks, like a sight reticle."""
    c, mid, buf = rgb(color), size / 2, bytearray(size * size * 4)
    rings = ((0.48, 0.30), (0.40, 0.18), (0.33, 0.45))
    for py in range(size):
        for px in range(size):
            x, y, i = px + 0.5 - mid, py + 0.5 - mid, (py * size + px) * 4
            d = math.hypot(x, y)
            for radius, strength in rings:
                over(buf, i, c, strength * (1.2 - abs(d - radius * size)))
            if 0.42 * size < d < 0.46 * size:                  # a tick every 15 degrees
                step = math.pi / 12
                angle = math.atan2(y, x)
                off = abs(angle - round(angle / step) * step) * d
                over(buf, i, c, 0.7 * (1.2 - off))
    return size, size, buf


def corner(r, fill, outline, width, flip_x, flip_y):
    """One smooth r x r corner of a rounded box. fill or outline may be empty."""
    inner = rgb(fill) if fill else None
    edge = rgb(outline) if outline else None
    buf = bytearray(r * r * 4)
    for py in range(r):
        for px in range(r):
            dx = r - ((r - 1 - px if flip_x else px) + 0.5)
            dy = r - ((r - 1 - py if flip_y else py) + 0.5)
            d, i = math.hypot(dx, dy) - r, (py * r + px) * 4
            if inner:
                over(buf, i, inner, 0.5 - d)
            if edge:
                over(buf, i, edge, min(0.5 - d, d + width + 0.5))
    return r, r, buf
