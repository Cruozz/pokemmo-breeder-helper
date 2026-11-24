"""Builds the Android splash artwork res/drawable-nodpi/launch_art.png.

An original pixel-art scene drawn on a 128x96 logical grid and scaled x8
with nearest-neighbour to the shipped 1024x768 PNG: a Ditto leaning on a
Pokémon egg over a cream sky and a soft green ground strip. Reproducible;

    .runtime\\python312\\python.exe scripts\\build_launch_art.py            # writes the PNG
    .runtime\\python312\\python.exe scripts\\build_launch_art.py --preview  # also writes %TEMP%\\breeder-video\\launch-preview.png
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "vendor"))
from PIL import Image, ImageChops, ImageDraw

W, H = 128, 96
SCALE = 8

SKY = (255, 244, 200)        # #FFF4C8 cream
SKY_BAND = (255, 233, 168)   # #FFE9A8
GROUND = (207, 232, 169)     # #CFE8A9
TUFT = (156, 203, 122)       # #9CCB7A
SHADOW = (185, 215, 154)     # #B9D79A ground shadow
DITTO = (215, 166, 224)      # #D7A6E0
DITTO_SHADE = (185, 135, 199)  # #B987C7
DITTO_HI = (241, 212, 245)   # #F1D4F5
DITTO_LINE = (110, 74, 126)  # #6E4A7E
EGG = (247, 241, 220)        # #F7F1DC
EGG_SHADE = (230, 221, 191)  # #E6DDBF
EGG_LINE = (94, 90, 72)      # #5E5A48
SPOT = (124, 194, 107)       # #7CC26B
EYE = (42, 35, 51)           # #2A2333
HEART = (226, 87, 76)        # #E2574C
WHITE = (255, 255, 255)
GOLD = (255, 216, 77)        # #FFD84D

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                   "android-app", "app", "src", "main", "res", "drawable-nodpi", "launch_art.png")


def dither_band(d, y0, y1, phase=0):
    """A horizontal band of every-other-pixel SKY_BAND, ordered-dithered."""
    for y in range(y0, y1):
        for x in range((y + phase) % 2, W, 2):
            d.point((x, y), fill=SKY_BAND)


def sparkle(d, x, y, size, color):
    """A 4-point sparkle: a plus of `size` px arms with 1px tips."""
    for i in range(-size, size + 1):
        d.point((x + i, y), fill=color)
        d.point((x, y + i), fill=color)
    if size > 2:
        for i in (-1, 1):
            d.point((x + i * (size - 1), y + i), fill=color)
            d.point((x + i * (size - 1), y - i), fill=color)


def heart(d, x, y):
    """A tiny pixel heart, 7 wide x 6 tall, top-left at (x, y)."""
    rows = ["0110110", "1111111", "1111111", "0111110", "0011100", "0001000"]
    for dy, row in enumerate(rows):
        for dx, c in enumerate(row):
            if c == "1":
                d.point((x + dx, y + dy), fill=HEART)


def union_mask(shapes, inflate=0):
    """An L mask that is 255 inside the union of the given ellipses."""
    m = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(m)
    for box in shapes:
        md.ellipse((box[0] - inflate, box[1] - inflate,
                    box[2] + inflate, box[3] + inflate), fill=255)
    return m


def shifted(mask, dx, dy):
    out = Image.new("L", (W, H), 0)
    out.paste(mask, (dx, dy))
    return out


def contour_band(mask, dx, dy, sector):
    """Mask of the silhouette's inner edge toward (+dx, +dy), clipped to
    `sector`: silhouette minus itself shifted up/left, inside the sector."""
    edge = ImageChops.subtract(mask, shifted(mask, dx, dy))
    return ImageChops.multiply(edge, sector)


EGG_X, EGG_Y, EGG_W, EGG_H = 84, 52, 26, 34   # w:h ~0.76


def egg_polygon(x, y, w, h, steps=36):
    """A single smooth egg outline: an ellipse whose horizontal radius is
    scaled by (1 + 0.18 * y_norm), narrower on top and wider at the bottom."""
    cx, cy = x + w / 2.0, y + h / 2.0
    pts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        yn = math.sin(t)                  # -1 top, +1 bottom
        rx = (w / 2.0) * (1.0 + 0.18 * yn)
        pts.append((cx + rx * math.cos(t), cy + (h / 2.0) * yn))
    return pts


def egg_mask(inflate=0):
    m = Image.new("L", (W, H), 0)
    i = inflate
    ImageDraw.Draw(m).polygon(
        egg_polygon(EGG_X - i, EGG_Y - i, EGG_W + 2 * i, EGG_H + 2 * i), fill=255)
    return m


def build_egg():
    """An RGBA egg layer with a smooth egg outline, a right-bottom shade
    crescent, a highlight and clipped green spots."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    body = egg_mask()
    outline = egg_mask(inflate=2)
    layer.paste(EGG_LINE, (0, 0), outline)
    layer.paste(EGG, (0, 0), body)
    # Shade crescent along the right/bottom contour.
    sector = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sector).ellipse((90, 62, 116, 92), fill=255)
    layer.paste(EGG_SHADE, (0, 0), contour_band(body, -3, -4, sector))
    # Irregular green spots, clipped to the egg body.
    spots = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(spots)
    sd.ellipse((87, 60, 94, 66), fill=255)
    sd.ellipse((98, 56, 104, 62), fill=255)
    sd.ellipse((90, 71, 98, 78), fill=255)
    sd.ellipse((99, 68, 104, 74), fill=255)
    layer.paste(SPOT, (0, 0), ImageChops.multiply(spots, body))
    # Small highlight upper-left.
    hi = Image.new("L", (W, H), 0)
    ImageDraw.Draw(hi).ellipse((88, 55, 93, 59), fill=255)
    layer.paste(WHITE, (0, 0), ImageChops.multiply(hi, body))
    return layer


def build_ditto():
    """An RGBA Ditto layer: amorphous blob on a rounded wavy base, solid
    arm nubs merged into the silhouette, a lower-right shade crescent."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shapes = [
        (24, 56, 80, 88),   # wide base, rounded bottom on the ground
        (36, 84, 50, 92),   # slight base bumps for a wavy foot line
        (60, 84, 72, 92),
        (32, 44, 56, 70),   # left bump
        (52, 46, 74, 68),   # right bump leaning toward the egg
        (18, 76, 28, 86),   # left arm nub planted on the ground
        (72, 62, 82, 72),   # right arm nub just touching the egg's left side
    ]
    body = union_mask(shapes)
    outline = union_mask(shapes, inflate=2)
    layer.paste(DITTO_LINE, (0, 0), outline)
    layer.paste(DITTO, (0, 0), body)
    # Shade crescent following the lower-right contour.
    sector = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sector).ellipse((44, 64, 88, 96), fill=255)
    layer.paste(DITTO_SHADE, (0, 0), contour_band(body, -4, -5, sector))
    # Highlight upper-left, clipped to the body.
    hi = Image.new("L", (W, H), 0)
    ImageDraw.Draw(hi).ellipse((28, 48, 40, 57), fill=255)
    layer.paste(DITTO_HI, (0, 0), ImageChops.multiply(hi, body))
    return layer


def build():
    img = Image.new("RGB", (W, H), SKY)
    d = ImageDraw.Draw(img)

    # Cream sky with three dithered horizontal bands.
    dither_band(d, 6, 12, 0)
    dither_band(d, 18, 26, 1)
    dither_band(d, 34, 44, 0)

    # Soft ground strip with darker tufts.
    d.rectangle((0, 74, W, H), fill=GROUND)
    for x in (6, 22, 58, 78, 96, 116):
        d.polygon([(x, 78), (x + 2, 74), (x + 4, 78)], fill=TUFT)
    for x in (14, 44, 88, 108, 122):
        d.polygon([(x, 82), (x + 2, 79), (x + 4, 82)], fill=TUFT)
    for x in (30, 68, 104):
        d.point((x, 88), fill=TUFT)
        d.point((x + 3, 90), fill=TUFT)

    # Soft ground shadows under the characters.
    d.ellipse((16, 86, 84, 94), fill=SHADOW)
    d.ellipse((80, 84, 112, 91), fill=SHADOW)

    # Sparkles in the sky, before the characters so nothing is covered.
    sparkle(d, 90, 14, 4, WHITE)
    sparkle(d, 14, 30, 3, GOLD)
    sparkle(d, 108, 40, 3, GOLD)
    sparkle(d, 70, 22, 2, WHITE)

    # Egg fully visible right of Ditto, both resting on the ground; the
    # group spans x16-114, centered on the 128-wide canvas.
    img.paste(build_egg(), (0, 0), build_egg())
    img.paste(build_ditto(), (0, 0), build_ditto())

    # Ditto face: dot eyes and a thin curved smile.
    d.ellipse((40, 60, 43, 63), fill=EYE)
    d.ellipse((54, 60, 57, 63), fill=EYE)
    d.arc((44, 62, 54, 72), start=25, end=155, fill=EYE)

    # A small red heart floating between the two.
    heart(d, 76, 34)

    return img


def main():
    img = build()
    art = img.resize((W * SCALE, H * SCALE), Image.NEAREST)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    art.save(OUT, optimize=True)
    print("wrote", os.path.abspath(OUT), art.size)
    if "--preview" in sys.argv:
        preview_dir = os.path.join(os.environ.get("TEMP", "."), "breeder-video")
        os.makedirs(preview_dir, exist_ok=True)
        full = os.path.join(preview_dir, "launch-art.png")
        art.save(full, optimize=True)
        print("wrote", full, art.size)
        preview = img.resize((320, 240), Image.NEAREST)
        path = os.path.join(preview_dir, "launch-preview.png")
        preview.save(path, optimize=True)
        print("wrote", path, preview.size)


if __name__ == "__main__":
    main()
