"""Generate the Ray Color app icon: assets/ray_color.png (1024 px master) and
assets/ray_color.ico (16-256 px, hand-tuned small sizes).

Run from the repository root:   python tools/make_icon.py
Needs Pillow and NumPy (build-time only; the app itself has no dependencies).

Small sizes are NOT just downscaled copies of the big artwork: below 64 px the
strokes get heavier and the ring is dropped at 16/20 px so the crosshair stays
readable on the taskbar and in the title bar.
"""

import struct
import sys
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets"

# Palette (matches the default "Prism" accent of the app)
TILE_TOP, TILE_BOTTOM = (139, 92, 246), (244, 114, 182)    # #8B5CF6 -> #F472B6
GLOW = (255, 255, 255)
EDGE = (255, 255, 255)
ORANGE_TOP, ORANGE_BOTTOM = (255, 255, 255), (234, 228, 255)  # white mark, faint lilac base

ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

# Geometry as fractions of the icon size, per size class.
#   ring_r / ring_w : ring radius and stroke      (ring_w = 0 -> no ring)
#   tick_a / tick_b : inner / outer end of the four ticks, measured from the center
#   tick_w          : tick stroke      dot_r : center dot radius
STYLES = {
    "large": dict(ring_r=0.250, ring_w=0.050, tick_a=0.105, tick_b=0.385, tick_w=0.050, dot_r=0.050),
    "mid":   dict(ring_r=0.235, ring_w=0.075, tick_a=0.100, tick_b=0.385, tick_w=0.075, dot_r=0.065),
    "small": dict(ring_r=0.0,   ring_w=0.0,   tick_a=0.125, tick_b=0.400, tick_w=0.125, dot_r=0.095),
}


def style_for(size):
    if size >= 64:
        return STYLES["large"]
    if size >= 24:
        return STYLES["mid"]
    return STYLES["small"]


def vertical_gradient(size, top, bottom):
    t = np.linspace(0.0, 1.0, size)[:, None, None]
    top, bottom = np.array(top, float), np.array(bottom, float)
    row = top + (bottom - top) * t                      # (size, 1, 3)
    return np.broadcast_to(row, (size, size, 3)).astype(np.uint8)


def render(size):
    """Render one icon frame at `size` px (RGBA), supersampled for clean edges."""
    ss = 8 if size <= 48 else (4 if size <= 256 else 2)
    s = size * ss
    st = style_for(size)

    margin = round(s * (0.02 if size >= 32 else 0.0))
    radius = round(s * (0.225 if size >= 32 else 0.22))
    tile_mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(tile_mask).rounded_rectangle(
        (margin, margin, s - 1 - margin, s - 1 - margin), radius=radius, fill=255)

    # Tile: diagonal violet-to-pink gradient + soft glow behind the crosshair
    yy, xx = np.mgrid[0:s, 0:s]
    t = ((xx + yy) / (2.0 * s))[..., None]
    rgb = np.array(TILE_TOP, float) * (1 - t) + np.array(TILE_BOTTOM, float) * t
    dist = np.hypot(xx - s / 2, yy - s / 2) / (s / 2)
    glow = np.clip(1.0 - dist / 0.85, 0.0, 1.0) ** 1.6 * (0.16 if size >= 32 else 0.10)
    rgb = rgb * (1 - glow[..., None]) + np.array(GLOW, float) * glow[..., None]
    tile = Image.fromarray(rgb.astype(np.uint8), "RGB").convert("RGBA")
    tile.putalpha(tile_mask)

    if size >= 32:  # thin lit edge, fades the tile away from the background
        edge = Image.new("L", (s, s), 0)
        d = ImageDraw.Draw(edge)
        w = max(1, round(s * 0.012))
        d.rounded_rectangle((margin, margin, s - 1 - margin, s - 1 - margin),
                            radius=radius, outline=255, width=w)
        edge_rgba = Image.new("RGBA", (s, s), EDGE + (0,))
        edge_rgba.putalpha(edge.point(lambda v: int(v * 0.55)))
        tile = Image.alpha_composite(tile, edge_rgba)

    # Crosshair mask
    c = s / 2
    mask = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(mask)
    if st["ring_w"]:
        ro, ri = (st["ring_r"] + st["ring_w"] / 2) * s, (st["ring_r"] - st["ring_w"] / 2) * s
        d.ellipse((c - ro, c - ro, c + ro, c + ro), fill=255)
        d.ellipse((c - ri, c - ri, c + ri, c + ri), fill=0)
    a, b, hw = st["tick_a"] * s, st["tick_b"] * s, st["tick_w"] * s / 2
    d.rectangle((c - b, c - hw, c - a, c + hw), fill=255)
    d.rectangle((c + a, c - hw, c + b, c + hw), fill=255)
    d.rectangle((c - hw, c - b, c + hw, c - a), fill=255)
    d.rectangle((c - hw, c + a, c + hw, c + b), fill=255)
    r = st["dot_r"] * s
    d.ellipse((c - r, c - r, c + r, c + r), fill=255)

    # Soft drop shadow so the orange separates from the glow
    shadow = Image.new("RGBA", (s, s), (60, 20, 110, 0))
    off = round(s * 0.012)
    shifted = Image.new("L", (s, s), 0)
    shifted.paste(mask, (0, off))
    shadow.putalpha(shifted.point(lambda v: int(v * 0.55)))
    tile = Image.alpha_composite(tile, shadow)

    fill = Image.fromarray(vertical_gradient(s, ORANGE_TOP, ORANGE_BOTTOM), "RGB").convert("RGBA")
    fill.putalpha(mask)
    tile = Image.alpha_composite(tile, fill)

    return tile.resize((size, size), Image.LANCZOS)


def ico_frame_bmp(img):
    """Classic 32-bit BMP/DIB icon frame (works with every Windows icon consumer)."""
    w, h = img.size
    px = np.array(img.convert("RGBA"))                      # RGBA, top-down
    bgra = px[..., [2, 1, 0, 3]][::-1].tobytes()            # BGRA, bottom-up
    header = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, len(bgra), 0, 0, 0, 0)
    row = ((w + 31) // 32) * 4
    return header + bgra + b"\x00" * (row * h)              # AND mask: alpha decides


def write_ico(frames, path):
    blobs = []
    for img in frames:
        if img.size[0] >= 256:
            buf = BytesIO()
            img.save(buf, "PNG", optimize=True)
            blobs.append(buf.getvalue())
        else:
            blobs.append(ico_frame_bmp(img))
    out = bytearray(struct.pack("<HHH", 0, 1, len(frames)))
    offset = 6 + 16 * len(frames)
    for img, blob in zip(frames, blobs):
        w, h = img.size
        out += struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    for blob in blobs:
        out += blob
    Path(path).write_bytes(bytes(out))


def main():
    OUT.mkdir(exist_ok=True)
    master = render(1024)
    master.save(OUT / "ray_color.png", optimize=True)
    frames = [render(n) for n in ICO_SIZES]
    write_ico(frames, OUT / "ray_color.ico")
    print(f"wrote {OUT / 'ray_color.png'} and {OUT / 'ray_color.ico'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
