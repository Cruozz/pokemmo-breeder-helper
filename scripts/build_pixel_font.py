"""Build the subset pixel UI font bundled with the desktop and Android apps.

Source: Fusion Pixel Font, 12px proportional, zh_hans TTF (TakWolf/fusion-pixel-font, SIL OFL 1.1),
from the release asset ``fusion-pixel-font-12px-proportional-ttf-v<version>.zip``.

fontTools is only needed for this offline step, never at runtime:

    python -m pip install --target <tools-dir> fonttools
    python scripts/build_pixel_font.py <unzipped-release-dir> --fonttools <tools-dir>

The subset keeps ASCII, Latin-1, common symbols, every GB2312 character and every character used in
the bundled data and UI sources. Characters outside the subset fall back to the system font.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FONT_NAME = "fusion-pixel-12px-proportional-zh_hans.ttf"
DESKTOP_FONT = PROJECT_ROOT / "assets" / "fonts" / FONT_NAME
ANDROID_FONT = PROJECT_ROOT / "android-app" / "app" / "src" / "main" / "res" / "font" / "fusion_pixel.ttf"
DESKTOP_LICENSE = PROJECT_ROOT / "assets" / "fonts" / "FUSION_PIXEL_LICENSE.txt"
ANDROID_LICENSE = PROJECT_ROOT / "android-app" / "app" / "src" / "main" / "res" / "raw" / "fusion_pixel_license.txt"
SOURCE_GLOBS = ("data/*.json", "*.py", "qt_ui/*.py", "android-app/app/src/main/java/**/*.kt", "android-app/app/src/main/python/*.py")
EXTRA_RANGES = (
    (0x0020, 0x007E), (0x00A0, 0x00FF), (0x2000, 0x206F), (0x2100, 0x21FF), (0x2200, 0x22FF),
    (0x2460, 0x24FF), (0x2500, 0x26FF), (0x2700, 0x27BF), (0x3000, 0x303F), (0xFF00, 0xFFEF),
)
LICENSE_PARTS = (
    ("Fusion Pixel Font", "OFL.txt"),
    ("Ark Pixel Font (glyph source)", "LICENSES/ark-pixel/OFL.txt"),
    ("Cubic 11 (glyph source)", "LICENSES/cubic-11/OFL.txt"),
    ("Galmuri (glyph source)", "LICENSES/galmuri/LICENSE.txt"),
)


def gb2312_characters() -> set[str]:
    characters = set()
    for high in range(0xA1, 0xF8):
        for low in range(0xA1, 0xFF):
            try:
                characters.add(bytes((high, low)).decode("gb2312"))
            except UnicodeDecodeError:
                continue
    return characters


def source_characters() -> set[str]:
    characters = set()
    for pattern in SOURCE_GLOBS:
        for path in PROJECT_ROOT.glob(pattern):
            characters.update(path.read_text(encoding="utf-8", errors="ignore"))
    return characters


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("release_dir", type=Path, help="unzipped fusion-pixel-font-12px-proportional-ttf release")
    parser.add_argument("--fonttools", type=Path, help="directory where fontTools was installed with pip --target")
    args = parser.parse_args()
    if args.fonttools:
        sys.path.insert(0, str(args.fonttools))
    from fontTools import subset

    characters = gb2312_characters() | source_characters()
    for start, end in EXTRA_RANGES:
        characters.update(chr(code) for code in range(start, end + 1))
    options = subset.Options()
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.name_legacy = True
    options.layout_features = ["*"]
    options.notdef_outline = True
    font = subset.load_font(str(args.release_dir / FONT_NAME), options)
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=sorted(ord(char) for char in characters if ord(char) >= 0x20))
    subsetter.subset(font)
    license_text = (
        "Fusion Pixel Font 12px proportional zh_hans\nhttps://github.com/TakWolf/fusion-pixel-font\n"
        "Bundled as a character subset built by scripts/build_pixel_font.py; glyph outlines are unchanged.\n"
        + "".join(
            f"\n\n==================== {title} ====================\n\n"
            + (args.release_dir / relative).read_text(encoding="utf-8").strip() + "\n"
            for title, relative in LICENSE_PARTS
        )
    )
    for font_path, license_path in ((DESKTOP_FONT, DESKTOP_LICENSE), (ANDROID_FONT, ANDROID_LICENSE)):
        font_path.parent.mkdir(parents=True, exist_ok=True)
        license_path.parent.mkdir(parents=True, exist_ok=True)
        subset.save_font(font, str(font_path), options)
        license_path.write_text(license_text, encoding="utf-8")
        print(f"{font_path.relative_to(PROJECT_ROOT)}: {font_path.stat().st_size:,} bytes, {len(font.getGlyphOrder())} glyphs")


if __name__ == "__main__":
    main()
