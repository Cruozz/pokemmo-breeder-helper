"""Draw the pixel-art app icon (a Ditto wearing the top of an eggshell) for Windows and Android.

The art is drawn on a 32×32 grid and only scaled by whole numbers with nearest-neighbour, so the
pixels stay crisp. Writes assets/app-icon.png (1024 px) and assets/app-icon.ico, and the Android
launcher breeder_launcher.png: the 432 px adaptive-icon layer (full pink background, art inside the
safe zone) plus legacy mipmaps (the framed icon).

    python scripts/build_app_icon.py   (needs Pillow, e.g. PYTHONPATH=vendor)
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ANDROID_RES = ROOT / "android-app" / "app" / "src" / "main" / "res"
N = 32
INK = (44, 28, 64)
DITTO = [(120, 82, 176), (160, 120, 212), (192, 156, 236), (226, 204, 252)]
EGG = [(214, 188, 140), (246, 232, 196), (255, 248, 230), (255, 255, 255)]
SPOT = [(52, 140, 76), (96, 196, 104), (150, 228, 140)]
BLUSH = (246, 150, 186)
PINK, PINK_RING = (246, 184, 200), (252, 222, 230)
SPOT_MID = [(0, 0, 2), (1, 0, 1), (0, 1, 1), (1, 1, 0)]
SPOT_SMALL = [(0, 0, 1), (1, 0, 0)]
SAFE_RADIUS = 432 * 33 / 108  # adaptive icon: 66 dp safe circle in the 108 dp layer


def ellipse(cx, cy, rx, ry):
    return {(x, y) for y in range(N) for x in range(N) if ((x + .5 - cx) / rx) ** 2 + ((y + .5 - cy) / ry) ** 2 <= 1}


def egg_mask(cx, cy, rx, ry, taper=0.18):
    cells = set()
    for y in range(N):
        t = (y + .5 - cy) / ry
        if abs(t) < 1:
            half = rx * math.sqrt(1 - t * t) * (1 + taper * t)
            cells |= {(x, y) for x in range(N) if abs(x + .5 - cx) <= half}
    return cells


def outline(mask):
    return {(x + dx, y + dy) for x, y in mask for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
            if 0 <= x + dx < N and 0 <= y + dy < N and (x + dx, y + dy) not in mask}


def draw_object(pixels, mask, tones, center, radii):
    """Fill with sphere-style banding lit from the upper left, then a dark outline."""
    (cx, cy), (rx, ry) = center, radii
    lx, ly, lz = -.55, -.7, .6
    norm = math.sqrt(lx * lx + ly * ly + lz * lz)
    for x, y in mask:
        u, v = (x + .5 - cx) / rx, (y + .5 - cy) / ry
        value = (u * lx + v * ly + math.sqrt(max(0.0, 1 - u * u - v * v)) * lz) / norm
        pixels[(x, y)] = tones[3 if value > .9 else 2 if value > .55 else 1 if value > .05 else 0]
    for cell in outline(mask):
        pixels[cell] = INK


def frame(pixels):
    """Rounded GBA-style tile: dark edge, light inner ring, pink fill."""
    r = 6
    mask = {(x, y) for y in range(N) for x in range(N)
            if not ((x < r or x >= N - r) and (y < r or y >= N - r))
            or min(math.hypot(x + .5 - cx, y + .5 - cy) for cx in (r, N - r) for cy in (r, N - r)) <= r}
    edge = {(x, y) for x, y in mask if any((x + dx, y + dy) not in mask for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))}
    ring = {(x, y) for x, y in mask - edge if any((x + dx, y + dy) in edge for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))}
    for cell in mask:
        pixels[cell] = INK if cell in edge else PINK_RING if cell in ring else PINK


def draw(framed: bool = True) -> dict[tuple[int, int], tuple]:
    pixels: dict[tuple[int, int], tuple] = {}
    if framed:
        frame(pixels)
    # Ditto: a melted blob with a domed top, flat base and a raised arm nub on each side.
    cx, cy, w, h = 16, 19.5, 26, 16
    ditto = ellipse(cx, cy + h * .15, w * .5, h * .42) | ellipse(cx, cy - h * .12, w * .36, h * .36)
    ditto = {(x, y) for x, y in ditto if y + .5 <= cy + h * .5}
    ditto |= ellipse(cx - w * .45, cy - h * .05, w * .13, h * .16) | ellipse(cx + w * .45, cy - h * .1, w * .13, h * .16)
    draw_object(pixels, ditto, DITTO, (16, 20), (13, 8))
    for side in (-1, 1):
        eye = round(16 + side * 4.5 - .5)
        for x in (eye, eye - side):
            pixels[(x, 18)] = pixels[(x, 19)] = INK
        pixels[(eye + side * 2, 20)] = pixels[(eye + side, 20)] = BLUSH
    for x in range(13, 19):
        pixels[(x, 23)] = INK
    pixels[(12, 22)] = pixels[(19, 22)] = INK
    # The top half of an eggshell, worn as a hat, with a zigzag crack.
    shell = egg_mask(16, 13, 8, 9, taper=.05)
    hat = {(x, y) for x, y in shell if y < 11 + (x // 2) % 2}
    draw_object(pixels, hat, EGG, (16, 9), (8, 6))
    for (sx, sy), shape in (((13, 6), SPOT_MID), ((19, 8), SPOT_SMALL)):
        for dx, dy, tone in shape:
            if (sx + dx, sy + dy) in hat:
                pixels[(sx + dx, sy + dy)] = SPOT[tone]
    return pixels


def render(pixels, scale: int) -> Image.Image:
    image = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    for (x, y), color in pixels.items():
        image.putpixel((x, y), (*color, 255))
    return image.resize((N * scale, N * scale), Image.Resampling.NEAREST)


def adaptive_layer(pixels, canvas: int = 432) -> Image.Image:
    """Full pink background with the art at the largest whole scale that stays inside the safe circle."""
    cells = list(pixels)
    left = min(x for x, _ in cells)
    right = max(x for x, _ in cells) + 1
    top = min(y for _, y in cells)
    bottom = max(y for _, y in cells) + 1
    mid_x, mid_y = (left + right) / 2, (top + bottom) / 2
    reach = max(math.hypot(x + dx - mid_x, y + dy - mid_y) for x, y in cells for dx in (0, 1) for dy in (0, 1))
    scale = int(SAFE_RADIUS // reach)
    art = render(pixels, scale)
    image = Image.new("RGBA", (canvas, canvas), (*PINK, 255))
    image.alpha_composite(art, (round(canvas / 2 - mid_x * scale), round(canvas / 2 - mid_y * scale)))
    return image


def main() -> None:
    framed, bare = draw(), draw(framed=False)
    assets = ROOT / "assets"
    render(framed, 32).save(assets / "app-icon.png", optimize=True)
    tile32 = render(framed, 1)
    frames = [tile32.resize((16, 16), Image.Resampling.BOX), tile32, render(framed, 2).resize((48, 48), Image.Resampling.BOX),
              render(framed, 2), render(framed, 4), render(framed, 8)]
    frames[-1].save(assets / "app-icon.ico", format="ICO", sizes=[frame.size for frame in frames], append_images=frames[:-1])
    adaptive_layer(bare).save(ANDROID_RES / "drawable-nodpi" / "breeder_launcher.png", optimize=True)
    for folder, canvas, scale in (("mipmap-mdpi", 48, 1), ("mipmap-hdpi", 72, 2), ("mipmap-xhdpi", 96, 3),
                                  ("mipmap-xxhdpi", 144, 4), ("mipmap-xxxhdpi", 192, 6)):
        image = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
        offset = (canvas - N * scale) // 2
        image.alpha_composite(render(framed, scale), (offset, offset))
        image.save(ANDROID_RES / folder / "breeder_launcher.png", optimize=True)


if __name__ == "__main__":
    main()
