"""App icons: a handful of built-in styles drawn in pure Python (no Pillow), written as real .ico
files for the window, taskbar and tray, plus support for a user's own .ico or .png.

The same designs are drawn live on a Tk canvas by theme.draw_logo; keep the two in step.
Coordinates here are a unit square from -1 to 1 with the tile filling it.
"""

import math
import struct
from pathlib import Path

SIZES = (16, 24, 32, 48, 64, 128)
GLYPHS = ("Crosshair", "Dot", "Ring", "Bolt", "Diamond")
MAX_CUSTOM_BYTES = 1024 * 1024

# name: (start color, end color, glyph). None colors follow the current accent.
STYLES = {
    "Crosshair": (None, None, "Crosshair"),
    "Dot": (None, None, "Dot"),
    "Ring": (None, None, "Ring"),
    "Bolt": (None, None, "Bolt"),
    "Diamond": (None, None, "Diamond"),
    "Aurora": ("#22D3EE", "#34D399", "Crosshair"),
    "Violet": ("#8B5CF6", "#F472B6", "Bolt"),
    "Graphite": ("#2A2F3A", "#5B6475", "Crosshair"),
}

_BOLT = ((0.15, -0.80), (-0.48, 0.10), (-0.02, 0.10), (-0.16, 0.80), (0.50, -0.14), (0.04, -0.14))


def _hex(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _in_polygon(x, y, points):
    inside = False
    j = len(points) - 1
    for i, (xi, yi) in enumerate(points):
        xj, yj = points[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def in_tile(x, y, radius=0.52):
    qx, qy = abs(x) - (1 - radius), abs(y) - (1 - radius)
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - radius <= 0


def in_glyph(glyph, x, y):
    """True where the white mark is drawn."""
    r = math.hypot(x, y)
    if glyph == "Dot":
        return r <= 0.30
    if glyph == "Ring":
        return abs(r - 0.45) <= 0.08
    if glyph == "Diamond":
        return abs(x) + abs(y) <= 0.56
    if glyph == "Bolt":
        return _in_polygon(x, y, _BOLT)
    # Crosshair: ring, four ticks and a centre dot
    if abs(r - 0.42) <= 0.055 or r <= 0.09:
        return True
    ax, ay = abs(x), abs(y)
    return (ay <= 0.055 and 0.22 <= ax <= 0.68) or (ax <= 0.055 and 0.22 <= ay <= 0.68)


def render(size, start, end, glyph, samples=None):
    """RGBA bytes (top row first) for a size x size icon."""
    samples = samples or (4 if size <= 64 else 2)
    c1, c2 = _hex(start), _hex(end)
    out = bytearray()
    step = 2.0 / (size * samples)
    for py in range(size):
        for px in range(size):
            hits = r = g = b = 0
            for sy in range(samples):
                y = -1 + (py * samples + sy + 0.5) * step
                for sx in range(samples):
                    x = -1 + (px * samples + sx + 0.5) * step
                    if not in_tile(x, y):
                        continue
                    hits += 1
                    if in_glyph(glyph, x, y):
                        r, g, b = r + 255, g + 255, b + 255
                    else:
                        t = (x + 1) / 2
                        r += c1[0] + (c2[0] - c1[0]) * t
                        g += c1[1] + (c2[1] - c1[1]) * t
                        b += c1[2] + (c2[2] - c1[2]) * t
            if hits:
                out += bytes((round(r / hits), round(g / hits), round(b / hits),
                              round(255 * hits / (samples * samples))))
            else:
                out += b"\x00\x00\x00\x00"
    return bytes(out)


def build_ico(images):
    """images: [(size, rgba bytes)] -> .ico file bytes (32-bit BMP entries, the most compatible)."""
    entries, blobs = [], []
    offset = 6 + 16 * len(images)
    for size, rgba in images:
        rows = [rgba[y * size * 4:(y + 1) * size * 4] for y in range(size)]
        pixels = bytearray()
        for row in reversed(rows):                      # BMP rows run bottom to top, as BGRA
            for i in range(0, len(row), 4):
                pixels += bytes((row[i + 2], row[i + 1], row[i], row[i + 3]))
        mask = b"\x00" * (((size + 31) // 32 * 4) * size)
        header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0,
                             len(pixels) + len(mask), 0, 0, 0, 0)
        blob = header + bytes(pixels) + mask
        entries.append(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset))
        blobs.append(blob)
        offset += len(blob)
    return struct.pack("<HHH", 0, 1, len(images)) + b"".join(entries) + b"".join(blobs)


def ico_from_png(data):
    """Wrap one PNG (up to 256 px) in an .ico container. Returns bytes, or raises ValueError."""
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("That is not a PNG file.")
    width, height = struct.unpack(">II", data[16:24])
    if not (1 <= width <= 256 and 1 <= height <= 256):
        raise ValueError("Use a PNG of at most 256 x 256 pixels.")
    entry = struct.pack("<BBBBHHII", width % 256, height % 256, 0, 0, 1, 32, len(data), 22)
    return struct.pack("<HHH", 0, 1, 1) + entry + data


def custom_problem(path):
    """None when path is a usable custom icon (.ico or .png), else a short reason."""
    if not isinstance(path, str) or not path:
        return "No icon chosen."
    lower = path.lower()
    if not lower.endswith((".ico", ".png")):
        return "Use an .ico or .png file."
    try:
        path_obj = Path(path)
        if path_obj.stat().st_size > MAX_CUSTOM_BYTES:
            return "That file is too big (1 MB max)."
        head = path_obj.read_bytes()[:32]
    except OSError:
        return "That file is missing."
    if lower.endswith(".ico"):
        return None if head[:4] == b"\x00\x00\x01\x00" else "That is not a valid .ico file."
    try:
        ico_from_png(path_obj.read_bytes())
    except (ValueError, OSError) as exc:
        return str(exc)
    return None


def style_colors(name, accent_pair):
    """(start, end, glyph) for a style, filling in the accent colors where the style follows them."""
    start, end, glyph = STYLES.get(name, STYLES["Crosshair"])
    return start or accent_pair[0], end or accent_pair[1], glyph


def ensure_icon(folder, name, accent_pair):
    """Path of the .ico for a built-in style, drawn and saved the first time it is needed."""
    start, end, glyph = style_colors(name, accent_pair)
    folder = Path(folder)
    path = folder / f"icon_{glyph}_{start[1:]}_{end[1:]}.ico"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        path.write_bytes(build_ico([(s, render(s, start, end, glyph)) for s in SIZES]))
    return path


def custom_ico(folder, path):
    """An .ico path for the user's own file (a PNG is wrapped and cached)."""
    if path.lower().endswith(".ico"):
        return Path(path)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "icon_custom.ico"
    target.write_bytes(ico_from_png(Path(path).read_bytes()))
    return target
