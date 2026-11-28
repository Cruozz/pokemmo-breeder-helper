"""GBA-style pixel theme for the Qt desktop UI: palette, bundled pixel font and 9-slice frames."""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
ASSET_DIR = RESOURCE_DIR / "assets"
FONT_FILE = ASSET_DIR / "fonts" / "fusion-pixel-12px-proportional-zh_hans.ttf"
FRAME_DIR = ASSET_DIR / "ui"
FALLBACK_FAMILY = "Microsoft YaHei UI"

COLORS = {
    "app_bg": "#7CCCB4",
    "surface": "#F8F8F8",
    "surface_alt": "#F0F0F4",
    "ink": "#303038",
    "ink_blue": "#283850",
    "muted": "#686878",
    "border": "#C8C8D0",
    "ring": "#88A8E0",
    "frame": "#283040",
    "accent": "#D84830",
    "title_bar": "#C83C28",
    "title_edge": "#902818",
    "title_hover": "#D85440",
    "yellow": "#F8C030",
    "selected": "#FFF4C8",
    "success_soft": "#E0F8E0",
    "success_text": "#206838",
    "warning_soft": "#FFE8C8",
    "warning_text": "#885000",
    "danger_soft": "#FFE8E8",
    "danger_text": "#A02818",
    "info_soft": "#E8F0FF",
    "disabled": "#A8A8B0",
    "money": "#F8E070",
}

PIXEL_UI_COLORS = {
    "app_bg": COLORS["app_bg"],
    "surface": COLORS["surface"],
    "surface_alt": "#ECF6F0",
    "ink": COLORS["ink"],
    "ink_blue": COLORS["ink_blue"],
    "muted": COLORS["muted"],
    "border": COLORS["border"],
    "border_blue": COLORS["ring"],
    "accent": COLORS["accent"],
    "accent_hover": COLORS["title_bar"],
    "action": "#4078C8",
    "action_hover": "#2858A8",
    "accent_soft": COLORS["info_soft"],
    "selected": COLORS["selected"],
    "teal": "#4078C8",
    "teal_soft": COLORS["info_soft"],
    "success": "#389858",
    "success_text": COLORS["success_text"],
    "success_soft": COLORS["success_soft"],
    "warning": "#D88818",
    "warning_text": COLORS["warning_text"],
    "warning_soft": COLORS["warning_soft"],
    "danger": COLORS["title_bar"],
    "danger_text": COLORS["danger_text"],
    "danger_soft": COLORS["danger_soft"],
    "disabled": COLORS["disabled"],
    "preview": "#1C2430",
}


def _window(rings: tuple[str, ...], fill: str, unit: int = 2) -> Image.Image:
    size = (2 * len(rings) + 2) * unit
    image = Image.new("RGB", (size, size), rings[0])
    draw = ImageDraw.Draw(image)
    for index, color in enumerate((*rings[1:], fill), start=1):
        offset = index * unit
        draw.rectangle((offset, offset, size - 1 - offset, size - 1 - offset), fill=color)
    return image


def _bevel(fill: str, light: str, shade: str, edge: str, size: int = 16) -> Image.Image:
    image = Image.new("RGB", (size, size), edge)
    draw = ImageDraw.Draw(image)
    inner = size - 3
    draw.rectangle((2, 2, inner, inner), fill=shade)
    draw.rectangle((2, 2, inner - 2, inner - 2), fill=light)
    draw.rectangle((4, 4, inner - 2, inner - 2), fill=fill)
    return image


def _arrow(color: str) -> Image.Image:
    image = Image.new("RGBA", (10, 6), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    for row in range(5):
        draw.line((row, row, 9 - row, row), fill=color)
    return image


def frame_images() -> dict[str, Image.Image]:
    c = COLORS
    plain = ("#FFFFFF", "#B8B8C0")
    return {
        "window": _window((c["frame"], c["surface"], c["ring"]), c["surface"]),
        "window_red": _window((c["frame"], c["surface"], "#E86850"), c["surface"]),
        "button": _bevel(c["surface"], *plain, c["frame"]),
        "button_hover": _bevel("#FFF8E0", *plain, c["frame"]),
        "button_pressed": _bevel(c["surface"], "#B8B8C0", "#FFFFFF", c["frame"]),
        "button_disabled": _bevel("#E4E4EA", "#ECECF0", "#D0D0D8", c["disabled"]),
        "primary": _bevel(c["yellow"], "#FFE890", "#C89010", c["frame"]),
        "primary_hover": _bevel("#FFD458", "#FFE890", "#C89010", c["frame"]),
        "primary_pressed": _bevel(c["yellow"], "#C89010", "#FFE890", c["frame"]),
        "blue": _bevel("#B8D0F8", "#E0ECFF", "#6888C8", c["frame"]),
        "blue_hover": _bevel("#CCDCFA", "#E0ECFF", "#6888C8", c["frame"]),
        "danger": _bevel("#FFE0D8", "#FFF4F0", "#E09080", c["frame"]),
        "danger_hover": _bevel("#FFEDE8", "#FFF4F0", "#E09080", c["frame"]),
        "tab": _bevel("#E4E4EC", *plain, c["frame"]),
        "tab_hover": _bevel("#FFF8E0", *plain, c["frame"]),
        "tab_selected": _bevel(c["yellow"], "#FFE890", "#C89010", c["frame"]),
        "nav_selected": _bevel(c["surface"], "#FFFFFF", "#C8C0B0", c["title_edge"]),
        "arrow_down": _arrow(c["frame"]),
    }


def ensure_frames(directory: Path = FRAME_DIR) -> Path:
    """Write the 9-slice PNGs once; Qt stretches them, so they stay tiny and draw at 1:1 on the borders."""
    directory.mkdir(parents=True, exist_ok=True)
    for name, image in frame_images().items():
        target = directory / f"{name}.png"
        if not target.exists():
            image.save(target)
    return directory


def load_pixel_font() -> str:
    font_id = QFontDatabase.addApplicationFont(str(FONT_FILE)) if FONT_FILE.exists() else -1
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    return families[0] if families else FALLBACK_FAMILY


def stylesheet(frames: Path) -> str:
    c = COLORS
    url = lambda name: f"url({(frames / f'{name}.png').as_posix()})"
    image = lambda name, edge: f"border-width: {edge}px; border-image: {url(name)} {edge} {edge} {edge} {edge} stretch stretch;"
    return f"""
* {{ color: {c['ink']}; }}
QMainWindow, QWidget#AppBackground {{ background: {c['app_bg']}; }}
QWidget#TitleBar {{ background: {c['title_bar']}; border-bottom: 4px solid {c['title_edge']}; }}
QLabel#TitleText {{ color: #FFFFFF; font-size: 24px; }}
QPushButton#NavTab {{ color: #FFFFFF; background: transparent; border: none; border-image: none; padding: 6px 12px; min-height: 0; }}
QPushButton#NavTab:hover {{ background: {c['title_hover']}; border-image: none; }}
QPushButton#NavTab:checked {{ color: {c['ink']}; {image('nav_selected', 4)} padding: 2px 8px; }}
QFrame#Window {{ {image('window', 6)} }}
QFrame#WindowRed {{ {image('window_red', 6)} }}
QFrame#Window QLabel, QFrame#WindowRed QLabel {{ background: transparent; }}
QLabel#Section {{ color: {c['ink_blue']}; }}
QLabel#Muted {{ color: {c['muted']}; }}
QLabel#Status {{ background: {c['info_soft']}; color: {c['ink_blue']}; padding: 4px 8px; }}
QLabel#Banner, QFrame#Window QLabel#Banner, QFrame#WindowRed QLabel#Banner {{ background: {c['frame']}; color: {c['money']}; padding: 6px 10px; border: 2px solid {c['surface']}; }}
QLabel[tone="info"], QFrame#Window QLabel[tone="info"] {{ background: {c['info_soft']}; color: {c['ink_blue']}; padding: 4px 8px; }}
QLabel[tone="success"], QFrame#Window QLabel[tone="success"] {{ background: {c['success_soft']}; color: {c['success_text']}; padding: 4px 8px; }}
QLabel[tone="warning"], QFrame#Window QLabel[tone="warning"] {{ background: {c['warning_soft']}; color: {c['warning_text']}; padding: 4px 8px; }}
QLabel[tone="danger"], QFrame#Window QLabel[tone="danger"] {{ background: {c['danger_soft']}; color: {c['danger_text']}; padding: 4px 8px; }}
QLabel[tone="muted"] {{ color: {c['muted']}; }}
QLabel[tone="field"] {{ color: {c['ink_blue']}; }}
QMenu {{ background: {c['surface']}; border: 2px solid {c['frame']}; padding: 2px; }}
QMenu::item {{ padding: 4px 16px; }}
QMenu::item:selected {{ background: {c['selected']}; color: {c['ink']}; }}
QPushButton#NavTab::menu-indicator {{ image: none; width: 0; }}
QPushButton {{ {image('button', 4)} padding: 1px 8px; min-height: 22px; }}
QPushButton:hover {{ border-image: {url('button_hover')} 4 4 4 4 stretch stretch; }}
QPushButton:pressed {{ border-image: {url('button_pressed')} 4 4 4 4 stretch stretch; }}
QPushButton:disabled {{ border-image: {url('button_disabled')} 4 4 4 4 stretch stretch; color: {c['disabled']}; }}
QPushButton[variant="primary"] {{ border-image: {url('primary')} 4 4 4 4 stretch stretch; }}
QPushButton[variant="primary"]:hover {{ border-image: {url('primary_hover')} 4 4 4 4 stretch stretch; }}
QPushButton[variant="primary"]:pressed {{ border-image: {url('primary_pressed')} 4 4 4 4 stretch stretch; }}
QPushButton[variant="blue"] {{ border-image: {url('blue')} 4 4 4 4 stretch stretch; color: {c['ink_blue']}; }}
QPushButton[variant="blue"]:hover {{ border-image: {url('blue_hover')} 4 4 4 4 stretch stretch; }}
QPushButton[variant="danger"] {{ border-image: {url('danger')} 4 4 4 4 stretch stretch; color: {c['danger_text']}; }}
QPushButton[variant="danger"]:hover {{ border-image: {url('danger_hover')} 4 4 4 4 stretch stretch; }}
QPushButton[variant="primary"]:disabled, QPushButton[variant="blue"]:disabled, QPushButton[variant="danger"]:disabled {{ border-image: {url('button_disabled')} 4 4 4 4 stretch stretch; color: {c['disabled']}; }}
QPushButton#MapLayoutToggle:checked {{ border-image: {url('primary')} 4 4 4 4 stretch stretch; }}
QPushButton#MapLayoutToggle:checked:hover {{ border-image: {url('primary_hover')} 4 4 4 4 stretch stretch; }}
QPushButton#DexSegment:checked {{ border-image: {url('primary')} 4 4 4 4 stretch stretch; }}
QPushButton#DexSegment:checked:hover {{ border-image: {url('primary_hover')} 4 4 4 4 stretch stretch; }}
QLabel#CycleValue, QFrame#WindowRed QLabel#CycleValue {{ font-size: 24px; color: {c['accent']}; }}
QWidget#TabPage {{ background: transparent; }}
QFrame#CostCard {{ background: {c['info_soft']}; border: 2px solid {c['frame']}; }}
QFrame#CostCard QLabel {{ background: transparent; }}
QLabel#CostHeading {{ font-size: 24px; color: {c['ink_blue']}; }}
QLabel#CostTitle {{ color: {c['ink_blue']}; }}
QLabel#CostTotal {{ font-size: 24px; color: #1D4ED8; }}
QLabel#CostCash {{ color: {c['ink_blue']}; }}
QLabel#CostPending {{ color: {c['warning_text']}; }}
QLabel#PageHeading {{ font-size: 24px; color: {c['ink_blue']}; }}
QLabel#AlphaName {{ font-size: 24px; color: {c['ink_blue']}; }}
QToolButton#PortraitButton {{ {image('button', 4)} padding: 6px; }}
QToolButton#PortraitButton:hover {{ border-image: {url('button_hover')} 4 4 4 4 stretch stretch; }}
QToolButton#PortraitButton:pressed {{ border-image: {url('button_pressed')} 4 4 4 4 stretch stretch; }}
QToolButton#PortraitButton:disabled {{ border-image: {url('button_disabled')} 4 4 4 4 stretch stretch; color: {c['disabled']}; }}
QFrame#SlotCard {{ background: {c['surface']}; border: 2px solid {c['border']}; }}
QFrame#SlotCard QLabel {{ background: transparent; }}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{
  background: #FFFFFF; border: 2px solid {c['frame']}; padding: 3px 6px;
  selection-background-color: {c['selected']}; selection-color: {c['ink']};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {{ border-color: {c['danger_text']}; }}
QComboBox::drop-down {{ border: none; border-left: 2px solid {c['frame']}; width: 18px; background: #E4E4EC; }}
QComboBox::down-arrow {{ image: {url('arrow_down')}; width: 10px; height: 6px; }}
QComboBox QAbstractItemView {{ background: #FFFFFF; border: 2px solid {c['frame']}; selection-background-color: {c['selected']}; selection-color: {c['ink']}; }}
QTabWidget::pane {{ {image('window', 6)} top: -2px; }}
QTabBar::tab {{ {image('tab', 4)} padding: 3px 12px; margin-right: 2px; color: {c['muted']}; }}
QTabBar::tab:hover {{ border-image: {url('tab_hover')} 4 4 4 4 stretch stretch; }}
QTabBar::tab:selected {{ border-image: {url('tab_selected')} 4 4 4 4 stretch stretch; color: {c['ink']}; }}
QTableView {{
  background: #FFFFFF; alternate-background-color: #F4F4F8; gridline-color: {c['border']};
  border: 2px solid {c['frame']}; selection-background-color: {c['selected']}; selection-color: {c['ink']};
}}
QTreeView {{
  background: #FFFFFF; alternate-background-color: #F4F4F8; border: 2px solid {c['frame']};
  selection-background-color: {c['selected']}; selection-color: {c['ink']}; show-decoration-selected: 1;
}}
QTreeView::item {{ padding: 3px 0; border-bottom: 1px solid #ECECF0; }}
QTreeView::item:selected {{ background: {c['selected']}; color: {c['ink']}; border-bottom: 1px solid {c['yellow']}; }}
QTreeView::item:hover {{ background: #FFF8E0; }}
QListWidget {{ background: #FFFFFF; border: 2px solid {c['frame']}; }}
QListWidget::item {{ padding: 3px 4px; }}
QListWidget::item:selected {{ background: {c['selected']}; color: {c['ink']}; }}
QListWidget::item:hover {{ background: #FFF8E0; }}
QRadioButton::indicator {{ width: 10px; height: 10px; border: 2px solid {c['frame']}; background: #FFFFFF; }}
QRadioButton::indicator:checked {{ background: {c['yellow']}; }}
QProgressBar {{ border: 2px solid {c['frame']}; background: #FFFFFF; height: 12px; }}
QProgressBar::chunk {{ background: {c['yellow']}; }}
QHeaderView::section {{
  background: #E4E4EC; color: {c['ink_blue']}; padding: 4px 6px; border: none;
  border-right: 1px solid #B8B8C0; border-bottom: 2px solid {c['frame']};
}}
QScrollBar:vertical {{ background: #E4E4EC; width: 14px; margin: 0; border-left: 2px solid {c['frame']}; }}
QScrollBar:horizontal {{ background: #E4E4EC; height: 14px; margin: 0; border-top: 2px solid {c['frame']}; }}
QScrollBar::handle {{ background: #A8B8D0; border: 2px solid {c['frame']}; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: #C0D0E8; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ width: 0; height: 0; background: none; }}
QCheckBox::indicator {{ width: 12px; height: 12px; border: 2px solid {c['frame']}; background: #FFFFFF; }}
QCheckBox::indicator:checked {{ background: {c['yellow']}; }}
QStatusBar {{ background: {c['frame']}; color: {c['money']}; }}
QStatusBar QLabel {{ color: {c['money']}; }}
QToolTip {{ background: {c['frame']}; color: {c['money']}; border: 2px solid {c['surface']}; padding: 4px; }}
"""


def apply_theme(app: QApplication) -> str:
    family = load_pixel_font()
    font = QFont(family)
    font.setPixelSize(12)
    font.setStyleStrategy(QFont.StyleStrategy.NoAntialias)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    app.setFont(font)
    app.setStyleSheet(stylesheet(ensure_frames()))
    return family


def configure_high_dpi() -> None:
    """Round the scale factor (125% -> 1x, 150% -> 2x) so pixel art and the 12px font stay on whole pixels."""
    from PySide6.QtGui import QGuiApplication

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.Round)
