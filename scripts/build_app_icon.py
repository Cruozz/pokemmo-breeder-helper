"""Draw the pixel-art app icon (a Ditto in front of a Pokémon egg) and write assets/app-icon.png/.ico.

Everything is drawn on small pixel grids (32×32, plus a hand-tuned 16×16 for tiny icon sizes) and
only ever scaled by whole numbers with nearest-neighbour, so the pixels stay crisp:

    python scripts/build_app_icon.py            (needs Pillow, e.g. PYTHONPATH=vendor)
    python scripts/build_app_icon.py --preview  (also writes a side-by-side preview to %TEMP%)
"""
from __future__ import annotations

import argparse
import math
import os
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PALETTE = {
    "K": (42, 26, 58, 255),      # outline
    "P": (180, 140, 216, 255),   # Ditto
    "L": (218, 196, 242, 255),   # Ditto light
    "D": (134, 98, 184, 255),    # Ditto shade
    "W": (255, 246, 220, 255),   # egg
    "H": (255, 255, 255, 255),   # egg light
    "C": (226, 206, 160, 255),   # egg shade
    "G": (104, 192, 112, 255),   # egg spot
    "g": (60, 142, 74, 255),     # egg spot shade
}


def _egg(size: int) -> set[tuple[int, int]]:
    s = size / 32
    cx, cy, rx, ry = 21.5 * s, 12.6 * s, 6.6 * s, 9.4 * s
    cells = set()
    for y in range(size):
        t = (y + 0.5 - cy) / ry
        if abs(t) >= 1:
            continue
        half = rx * math.sqrt(1 - t * t) * (1 + 0.16 * t)
        for x in range(size):
            if abs(x + 0.5 - cx) <= half:
                cells.add((x, y))
    return cells


# Hand-drawn Ditto (outline, light, base, shade): a melted blob with two raised arm nubs, dot eyes and a
# wide smile. (column, row) of the top-left cell on the 32 and 16 grids.
DITTO = {32: ((1, 14), (
    "........KKKKKK........",
    "......KKLLLLLLKK......",
    ".....KLLPPPPPPPPK.....",
    ".KK.KLPPPPPPPPPPPK.KK.",
    "KLLKLPPPPPPPPPPPPPKPDK",
    "KLPPPPPPPPPPPPPPPPPPDK",
    ".KPPPPPPKPPPPPKPPPPDK.",
    "..KPPPPPKPPPPPKPPPPDK.",
    "..KPPPPPPPPPPPPPPPPDK.",
    ".KPPPPPKPPPPPPPKPPPPDK",
    ".KPPPPPPKKKKKKKPPPPPDK",
    "KLPPPPPPPPPPPPPPPPPPDK",
    "KPPPPPPPPPPPPPPPPPPPDK",
    ".KDDPPPPPPPPPPPPPPDDK.",
    "..KKDDDDDDDDDDDDDDKK..",
    "....KKKKKKKKKKKKKK....",
)), 16: ((0, 6), (
    "....KKKK....",
    "...KLLPPK...",
    "KKKPPPPPPKKK",
    "KLPPKPPKPPDK",
    ".KPPPPPPPDK.",
    "KPPKPPPPKPDK",
    "KPPPKKKKPPDK",
    "KLPPPPPPPPDK",
    ".KDDDDDDDDK.",
    "..KKKKKKKK..",
))}


def _outline(mask: set[tuple[int, int]], size: int) -> set[tuple[int, int]]:
    return {(x + dx, y + dy) for x, y in mask for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
            if 0 <= x + dx < size and 0 <= y + dy < size and (x + dx, y + dy) not in mask}


def draw(size: int) -> list[list[str]]:
    grid = [["." for _ in range(size)] for _ in range(size)]
    egg = _egg(size)
    for x, y in _outline(egg, size):
        grid[y][x] = "K"
    xs = [x for x, _ in egg]
    ys = [y for _, y in egg]
    left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
    for x, y in egg:
        u = (x - left) / max(1, right - left)
        v = (y - top) / max(1, bottom - top)
        grid[y][x] = "C" if u + 0.7 * v > 1.18 or (x + 1, y) not in egg else "W"
    for hx, hy in ((18, 6), (18, 7), (19, 5), (17, 8)) if size == 32 else ((9, 3), (9, 4)):
        if (hx, hy) in egg:
            grid[hy][hx] = "H"
    spots = [(22, 6, 3), (25, 11, 2), (19, 12, 2), (23, 16, 3)] if size == 32 else [(11, 3, 1), (12, 6, 1), (9, 7, 1)]
    for sx, sy, r in spots:
        for y in range(sy, sy + r):
            for x in range(sx, sx + r):
                if (x, y) in egg and (x + 1, y) in egg:
                    grid[y][x] = "g" if (x == sx + r - 1 or y == sy + r - 1) and r > 1 else "G"
    (left, top), rows = DITTO[size]
    for dy, row in enumerate(rows):
        for dx, key in enumerate(row):
            if key != ".":
                grid[top + dy][left + dx] = key
    return grid


def render(grid: list[list[str]], scale: int) -> Image.Image:
    size = len(grid)
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    for y, row in enumerate(grid):
        for x, key in enumerate(row):
            if key != ".":
                image.putpixel((x, y), PALETTE[key])
    return image.resize((size * scale, size * scale), Image.Resampling.NEAREST)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    big, small = draw(32), draw(16)
    assets = ROOT / "assets"
    render(big, 32).save(assets / "app-icon.png", optimize=True)
    frames = [render(small, 1), render(big, 1), render(small, 3), render(big, 2), render(big, 4), render(big, 8)]
    frames[-1].save(assets / "app-icon.ico", format="ICO", sizes=[frame.size for frame in frames], append_images=frames[:-1])
    if args.preview:
        sheet = Image.new("RGBA", (256 + 128 + 64 + 48 + 32 + 16 + 70, 256), (200, 60, 44, 255))
        x = 10
        for frame in reversed(frames):
            sheet.alpha_composite(frame, (x, 0))
            x += frame.width + 10
        sheet.save(Path(os.environ.get("TEMP", ".")) / "app-icon-preview.png")


if __name__ == "__main__":
    main()
