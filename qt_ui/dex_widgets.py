"""Pixel Pokédex building blocks for the 资料 pages.

Everything is painted with QPainter on whole pixels (no antialiasing) to match the GBA
theme: type / stat / region palettes, one sprite cache cut from the bundled atlas,
chips, a virtualised card grid, painted card lists, stat bars, the evolution chain
and the season × time grid.  Only visible cards are painted, so 649 entries stay cheap.
"""
from __future__ import annotations

import math
from typing import Callable

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QScrollArea, QSizePolicy, QWidget

from dex_data import ALL_PERIODS, ALL_SEASONS, EvolutionNode
from pokedex_portrait import PortraitAtlas

from .theme import COLORS

INK = COLORS["ink"]
INK_BLUE = COLORS["ink_blue"]
MUTED = COLORS["muted"]
FRAME = COLORS["frame"]
YELLOW = COLORS["yellow"]
SELECTED = COLORS["selected"]
HOVER = "#FFF8E0"
TRACK = "#E4E4EC"
TRACK_EDGE = "#C8C8D0"

TYPE_COLORS = {
    "NORMAL": "#A8A878", "FIRE": "#F08030", "WATER": "#6890F0", "ELECTRIC": "#F8D030", "GRASS": "#78C850",
    "ICE": "#98D8D8", "FIGHTING": "#C03028", "POISON": "#A040A0", "GROUND": "#E0C068", "FLYING": "#A890F0",
    "PSYCHIC": "#F85888", "BUG": "#A8B820", "ROCK": "#B8A038", "GHOST": "#705898", "DRAGON": "#7038F8",
    "DARK": "#705848", "STEEL": "#B8B8D0", "FAIRY": "#EE99AC",
}
STAT_COLORS = {"hp": "#FF5959", "attack": "#F5AC78", "defense": "#FAE078",
               "sp_attack": "#9DB7F5", "sp_defense": "#A7DB8D", "speed": "#FA92B2"}
REGION_COLORS = {"关都": "#EE786B", "城都": "#D99A50", "丰缘": "#7ACB67", "神奥": "#9B8BE9", "合众": "#55B7C7"}
PERIOD_COLORS = {"清晨": "#F8A858", "白天": "#F8D030", "夜晚": "#6870C8"}
SEASON_COLORS = {"春": "#F890B8", "夏": "#78C850", "秋": "#E08838", "冬": "#78A8E8"}
METHOD_COLORS = {
    "草地": "#78C850", "深草丛": "#4E9A3A", "山洞": "#B8A070", "内部": "#C8B090", "水面": "#6890F0",
    "破旧钓竿": "#58A8C0", "好钓竿": "#58A8C0", "厉害钓竿": "#3888A8", "钓鱼": "#58A8C0", "岩石": "#A0A0A8",
    "头锤": "#C08850", "影子": "#7868A0", "卷尘地面": "#D8B868", "甜甜香气": "#F890B8", "甜甜蜜树": "#F890B8",
}
GENDER_COLORS = ("#4078C8", "#E8458B")
CHIP_H = 18


def qcolor(value) -> QColor:
    return value if isinstance(value, QColor) else QColor(value)


def tint(value, amount: float) -> QColor:
    """Mix toward white; amount 0 keeps the colour, 1 is white."""
    color = qcolor(value)
    return QColor(*(round(channel + (255 - channel) * amount) for channel in (color.red(), color.green(), color.blue())))


def readable_ink(fill) -> QColor:
    color = qcolor(fill)
    luminance = .299 * color.red() + .587 * color.green() + .114 * color.blue()
    return QColor(INK) if luminance > 165 else QColor("#FFFFFF")


def pixel_font(size: int = 12) -> QFont:
    font = QFont(QApplication.font())
    font.setPixelSize(size)
    font.setStyleStrategy(QFont.StyleStrategy.NoAntialias)
    return font


def chip_width(metrics: QFontMetrics, text: str, pad: int = 6) -> int:
    return metrics.horizontalAdvance(text) + pad * 2


def draw_block(painter: QPainter, rect: QRect, fill, edge) -> None:
    """Pixel box: 1px edge with clipped corners, flat fill and a light top row."""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    edge, fill = qcolor(edge), qcolor(fill)
    painter.fillRect(x + 1, y, w - 2, h, edge)
    painter.fillRect(x, y + 1, w, h - 2, edge)
    painter.fillRect(x + 1, y + 1, w - 2, h - 2, fill)
    painter.fillRect(x + 2, y + 1, w - 4, 1, tint(fill, .4))


def draw_chip(painter: QPainter, x: int, y: int, text: str, fill, *, h: int = CHIP_H, pad: int = 6,
              ink=None, edge=None, width: int | None = None) -> int:
    fill = qcolor(fill)
    w = width or chip_width(painter.fontMetrics(), text, pad)
    draw_block(painter, QRect(x, y, w, h), fill, edge or fill.darker(150))
    ink = qcolor(ink) if ink is not None else readable_ink(fill)
    rect = QRect(x, y, w, h)
    if ink.lightness() > 200:
        painter.setPen(fill.darker(170))
        painter.drawText(rect.translated(1, 1), Qt.AlignmentFlag.AlignCenter, text)
    painter.setPen(ink)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
    return w


def draw_frame(painter: QPainter, rect: QRect, *, fill="#FFFFFF", selected: bool = False, hovered: bool = False,
               accent=None) -> None:
    """GBA-ish card: 2px dark border (clipped corners), yellow ring when selected, optional left accent."""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    frame = QColor(FRAME)
    painter.fillRect(x + 2, y, w - 4, h, frame)
    painter.fillRect(x, y + 2, w, h - 4, frame)
    painter.fillRect(x + 1, y + 1, w - 2, h - 2, frame)
    background = QColor(SELECTED if selected else HOVER if hovered else fill)
    painter.fillRect(x + 2, y + 2, w - 4, h - 4, background)
    if selected:
        pen = QPen(QColor(YELLOW), 2)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(x + 3, y + 3, w - 7, h - 7)
    if accent is not None:
        painter.fillRect(x + 2, y + 2, 4, h - 4, qcolor(accent))


def draw_backdrop(painter: QPainter, center: QPoint, radius: int, color) -> None:
    """Pale Poké Ball disc behind a sprite, tinted by the primary type."""
    base, ring = tint(color, .8), tint(color, .5)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(base)
    painter.drawEllipse(center, radius, radius)
    pen = QPen(ring, 2)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(center, radius - 1, radius - 1)
    button = max(5, radius // 6)
    painter.drawLine(center.x() - radius + 2, center.y(), center.x() - button - 1, center.y())
    painter.drawLine(center.x() + button + 1, center.y(), center.x() + radius - 2, center.y())
    painter.drawEllipse(center, button, button)


NOW_RING = "#D83020"


def draw_condition_grid(painter: QPainter, x: int, y: int, conditions, now: tuple[str, str] | None = None) -> QSize:
    """Seasons across, 晨/昼/夜 down; lit cells are the season/time pairs that apply.
    `now` (season, period) gets a red ring: the current game season and time of day."""
    conditions = set(conditions)
    if now in {(season, period) for season in ALL_SEASONS for period in ALL_PERIODS}:
        column, row = ALL_SEASONS.index(now[0]), ALL_PERIODS.index(now[1])
        painter.fillRect(x + 11 + column * 12, y + 11 + row * 12, 14, 14, QColor(NOW_RING))
    painter.setPen(QColor(MUTED))
    for column, season in enumerate(ALL_SEASONS):
        painter.drawText(QRect(x + 12 + column * 12, y, 12, 12), Qt.AlignmentFlag.AlignCenter, season)
    for row, period in enumerate(ALL_PERIODS):
        top = y + 13 + row * 12
        painter.setPen(QColor(MUTED))
        painter.drawText(QRect(x, top - 1, 12, 12), Qt.AlignmentFlag.AlignCenter, "晨昼夜"[row])
        for column, season in enumerate(ALL_SEASONS):
            lit = (season, period) in conditions
            fill = qcolor(PERIOD_COLORS[period]) if lit else QColor("#F0F0F4")
            painter.fillRect(x + 13 + column * 12, top, 10, 10, fill.darker(160) if lit else QColor(TRACK_EDGE))
            painter.fillRect(x + 14 + column * 12, top + 1, 8, 8, fill)
    return QSize(12 + 4 * 12 + 1, 13 + 3 * 12)


CONDITION_GRID = QSize(61, 49)


def draw_now_mark(painter: QPainter, rect: QRect, right: int | None, y: int, conditions, now: tuple[str, str] | None,
                  *, short: bool = False) -> None:
    """Call last: greys a card that cannot be met at `now` and, unless `right` is None, puts a
    现在可遇／现在遇不到 chip ending at `right` on row `y` (with the season/time it needs unless `short`)."""
    from game_clock import unavailable_hint

    if now is None or not conditions:
        return
    hint = unavailable_hint(conditions, now)
    if hint:
        painter.fillRect(rect.adjusted(2, 2, -2, -2), QColor(240, 240, 244, 150))
    if right is None:
        return
    text = ("现在遇不到" if short else f"现在遇不到 · {hint}") if hint else "现在可遇"
    width = chip_width(painter.fontMetrics(), text, 4 if short else 6)
    draw_chip(painter, right - width, y, text, "#E4E4EA" if hint else "#78C878", pad=4 if short else 6,
              ink=MUTED if hint else INK)


class SpriteCache:
    """Trimmed sprites from the bundled atlas, scaled on whole pixels (downscaled smoothly only for icons)."""

    def __init__(self, atlas: PortraitAtlas | None = None) -> None:
        self.atlas = atlas if atlas is not None else PortraitAtlas()
        self._images: dict[tuple[int, bool], QImage | None] = {}
        self._pixmaps: dict[tuple, QPixmap | None] = {}

    def image(self, species_id: int, shiny: bool = False) -> QImage | None:
        key = (species_id, shiny)
        if key not in self._images:
            try:
                sprite = self.atlas.crop(species_id, shiny)
            except (OSError, ValueError):
                self._images[key] = None
            else:
                box = sprite.getchannel("A").getbbox()
                sprite = sprite.crop(box).convert("RGBA")
                data = sprite.tobytes("raw", "RGBA")
                self._images[key] = QImage(data, sprite.width, sprite.height, sprite.width * 4,
                                           QImage.Format.Format_RGBA8888).copy()
        return self._images[key]

    def fitted(self, species_id: int, box: int, *, shiny: bool = False, max_scale: int = 2) -> QPixmap | None:
        key = (species_id, shiny, box, max_scale)
        if key not in self._pixmaps:
            image = self.image(species_id, shiny)
            if image is None:
                self._pixmaps[key] = None
            else:
                side = max(image.width(), image.height())
                if side > box:
                    scaled = image.scaled(box, box, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                else:
                    scale = max(1, min(max_scale, box // side))
                    scaled = image.scaled(image.width() * scale, image.height() * scale,
                                          Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
                self._pixmaps[key] = QPixmap.fromImage(scaled)
        return self._pixmaps[key]

    def draw(self, painter: QPainter, center: QPoint, species_id: int, box: int, *, shiny: bool = False,
             max_scale: int = 2) -> QRect:
        pixmap = self.fitted(species_id, box, shiny=shiny, max_scale=max_scale)
        if pixmap is None:
            rect = QRect(center.x() - box // 4, center.y() - box // 4, box // 2, box // 2)
            painter.setPen(QColor(MUTED))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "?")
            return rect
        rect = QRect(center.x() - pixmap.width() // 2, center.y() - pixmap.height() // 2, pixmap.width(), pixmap.height())
        painter.drawPixmap(rect.topLeft(), pixmap)
        return rect

    def close(self) -> None:
        self._images.clear()
        self._pixmaps.clear()
        self.atlas.close()


_SHARED_SPRITES: SpriteCache | None = None


def shared_sprites() -> SpriteCache:
    global _SHARED_SPRITES
    if _SHARED_SPRITES is None:
        _SHARED_SPRITES = SpriteCache()
    return _SHARED_SPRITES


def _scroll_area(widget: QWidget) -> QScrollArea | None:
    parent = widget.parentWidget()
    while parent is not None and not isinstance(parent, QScrollArea):
        parent = parent.parentWidget()
    return parent


def _hfw_policy(widget: QWidget) -> None:
    policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
    policy.setHeightForWidth(True)
    widget.setSizePolicy(policy)


class CardGrid(QWidget):
    """Wrapping grid of same-size painted cards; arrow keys, click and double-click."""

    currentChanged = Signal(object)
    activated = Signal(object)

    def __init__(self, paint_card: Callable, cell: QSize, parent: QWidget | None = None, *, empty_text: str = "") -> None:
        super().__init__(parent)
        self.paint_card = paint_card
        self.min_cell = cell
        self.empty_text = empty_text
        self.items: list = []
        self.current = -1
        self.hover = -1
        self.columns = 1
        self.cell_w = cell.width()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        _hfw_policy(self)

    def set_items(self, items: list, current=None) -> None:
        self.items = list(items)
        self.hover = -1
        self.current = self.items.index(current) if current in self.items else (0 if self.items else -1)
        self._relayout(self.width())
        self.updateGeometry()
        self.update()
        area = _scroll_area(self)
        if area is not None and self.current <= 0:
            area.verticalScrollBar().setValue(0)
        self.currentChanged.emit(self.current_item())
        if self.current > 0:
            self._ensure_visible(self.current)

    def current_item(self):
        return self.items[self.current] if 0 <= self.current < len(self.items) else None

    def select_item(self, item) -> bool:
        if item not in self.items:
            return False
        self._set_current(self.items.index(item))
        return True

    # ---- geometry ----
    def _relayout(self, width: int) -> None:
        self.columns = max(1, width // self.min_cell.width())
        self.cell_w = max(self.min_cell.width(), width // self.columns) if width else self.min_cell.width()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        columns = max(1, width // self.min_cell.width())
        rows = math.ceil(len(self.items) / columns) if self.items else 1
        return rows * self.min_cell.height() + 4

    def sizeHint(self) -> QSize:
        return QSize(self.min_cell.width() * 4, self.heightForWidth(self.min_cell.width() * 4))

    def minimumSizeHint(self) -> QSize:
        return QSize(self.min_cell.width(), self.min_cell.height())

    def resizeEvent(self, event) -> None:
        self._relayout(event.size().width())
        super().resizeEvent(event)

    def cell_rect(self, index: int) -> QRect:
        row, column = divmod(index, self.columns)
        return QRect(column * self.cell_w, row * self.min_cell.height(), self.cell_w, self.min_cell.height())

    def index_at(self, pos: QPoint) -> int:
        column = pos.x() // max(1, self.cell_w)
        if column >= self.columns:
            return -1
        index = (pos.y() // self.min_cell.height()) * self.columns + column
        return index if 0 <= index < len(self.items) and pos.y() >= 0 else -1

    # ---- painting ----
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setFont(pixel_font())
        if not self.items:
            painter.setPen(QColor(MUTED))
            painter.drawText(self.rect().adjusted(12, 24, -12, 0), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap,
                             self.empty_text)
            return
        exposed = event.rect()
        first_row = max(0, exposed.top() // self.min_cell.height())
        last_row = exposed.bottom() // self.min_cell.height()
        for index in range(first_row * self.columns, min(len(self.items), (last_row + 1) * self.columns)):
            rect = self.cell_rect(index).adjusted(3, 3, -3, -3)
            self.paint_card(painter, rect, self.items[index], index == self.current, index == self.hover)

    # ---- interaction ----
    def _set_current(self, index: int) -> None:
        if not self.items:
            return
        index = max(0, min(index, len(self.items) - 1))
        if index == self.current:
            self._ensure_visible(index)
            return
        old, self.current = self.current, index
        if old >= 0:
            self.update(self.cell_rect(old))
        self.update(self.cell_rect(index))
        self._ensure_visible(index)
        self.currentChanged.emit(self.current_item())

    def _ensure_visible(self, index: int) -> None:
        area = _scroll_area(self)
        if area is not None and index >= 0:
            rect = self.cell_rect(index)
            area.ensureVisible(rect.center().x(), rect.center().y(), rect.width() // 2, rect.height() // 2 + 4)

    def mousePressEvent(self, event) -> None:
        index = self.index_at(event.position().toPoint())
        if index >= 0:
            self.setFocus()
            self._set_current(index)

    def mouseDoubleClickEvent(self, event) -> None:
        index = self.index_at(event.position().toPoint())
        if index >= 0:
            self.activated.emit(self.items[index])

    def mouseMoveEvent(self, event) -> None:
        index = self.index_at(event.position().toPoint())
        if index != self.hover:
            old, self.hover = self.hover, index
            for value in (old, index):
                if value >= 0:
                    self.update(self.cell_rect(value))
            self.setCursor(Qt.CursorShape.PointingHandCursor if index >= 0 else Qt.CursorShape.ArrowCursor)

    def leaveEvent(self, event) -> None:
        if self.hover >= 0:
            old, self.hover = self.hover, -1
            self.update(self.cell_rect(old))
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        rows_per_page = max(1, (_scroll_area(self).viewport().height() if _scroll_area(self) else 400) // self.min_cell.height())
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Up: -self.columns, Qt.Key.Key_Down: self.columns,
                Qt.Key.Key_PageUp: -self.columns * rows_per_page, Qt.Key.Key_PageDown: self.columns * rows_per_page}.get(key)
        if step is not None and self.items:
            self._set_current(max(0, self.current) + step)
        elif key == Qt.Key.Key_Home:
            self._set_current(0)
        elif key == Qt.Key.Key_End:
            self._set_current(len(self.items) - 1)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.current_item() is not None:
            self.activated.emit(self.current_item())
        else:
            super().keyPressEvent(event)


class CardList(QWidget):
    """Vertical list of variable-height painted cards.

    ``measure(item, width) -> height``; ``paint(painter, rect, item, selected, hovered)`` returns
    clickable ``[(QRect, target), ...]`` (e.g. species sprites) that emit ``targetClicked``.
    """

    currentChanged = Signal(object)
    targetClicked = Signal(object)

    def __init__(self, measure: Callable, paint: Callable, parent: QWidget | None = None, *, selectable: bool = True,
                 gap: int = 6, empty_text: str = "") -> None:
        super().__init__(parent)
        self.measure = measure
        self.paint_item = paint
        self.selectable = selectable
        self.gap = gap
        self.empty_text = empty_text
        self.items: list = []
        self.current = -1
        self.hover = -1
        self._tops: list[tuple[int, int]] = []
        self._layout_width = -1
        self._hits: dict[int, list] = {}
        if selectable:
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        _hfw_policy(self)

    def set_items(self, items: list, current=None) -> None:
        self.items = list(items)
        self.hover = -1
        self._hits.clear()
        if self.selectable:
            self.current = self.items.index(current) if current in self.items else (0 if self.items else -1)
        self._layout_width = -1
        self.updateGeometry()
        self.update()
        area = _scroll_area(self)
        if area is not None:
            area.verticalScrollBar().setValue(0)
        if self.selectable:
            self.currentChanged.emit(self.current_item())

    def current_item(self):
        return self.items[self.current] if 0 <= self.current < len(self.items) else None

    def _layout(self, width: int) -> int:
        if width != self._layout_width:
            self._layout_width = width
            self._tops, top = [], 0
            for item in self.items:
                height = self.measure(item, width)
                self._tops.append((top, height))
                top += height + self.gap
        return (self._tops[-1][0] + self._tops[-1][1] + 2) if self._tops else 64

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._layout(width)

    def sizeHint(self) -> QSize:
        return QSize(320, self._layout(max(320, self.width())))

    def minimumSizeHint(self) -> QSize:
        return QSize(220, 64)

    def resizeEvent(self, event) -> None:
        self._layout(event.size().width())
        super().resizeEvent(event)

    def item_rect(self, index: int) -> QRect:
        self._layout(self.width())
        top, height = self._tops[index]
        return QRect(0, top, self.width(), height)

    def index_at(self, pos: QPoint) -> int:
        self._layout(self.width())
        for index, (top, height) in enumerate(self._tops):
            if top <= pos.y() < top + height:
                return index
        return -1

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setFont(pixel_font())
        if not self.items:
            painter.setPen(QColor(MUTED))
            painter.drawText(self.rect().adjusted(12, 20, -12, 0), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap,
                             self.empty_text)
            return
        self._layout(self.width())
        exposed = event.rect()
        for index, (top, height) in enumerate(self._tops):
            if top > exposed.bottom():
                break
            if top + height < exposed.top():
                continue
            rect = QRect(0, top, self.width(), height)
            painter.save()
            self._hits[index] = self.paint_item(painter, rect, self.items[index],
                                                self.selectable and index == self.current, index == self.hover) or []
            painter.restore()

    def _target_at(self, index: int, pos: QPoint):
        return next((target for rect, target in self._hits.get(index, ()) if rect.contains(pos)), None)

    def _set_current(self, index: int) -> None:
        if not self.selectable or not self.items:
            return
        index = max(0, min(index, len(self.items) - 1))
        old, self.current = self.current, index
        if old != index:
            if old >= 0:
                self.update(self.item_rect(old))
            self.update(self.item_rect(index))
            self.currentChanged.emit(self.current_item())
        area = _scroll_area(self)
        if area is not None:
            rect = self.item_rect(index)
            area.ensureVisible(rect.center().x(), rect.center().y(), 0, rect.height() // 2 + 4)

    def mousePressEvent(self, event) -> None:
        pos = event.position().toPoint()
        index = self.index_at(pos)
        if index < 0:
            return
        if self.selectable:
            self.setFocus()
            self._set_current(index)
        target = self._target_at(index, pos)
        if target is not None:
            self.targetClicked.emit(target)

    def mouseMoveEvent(self, event) -> None:
        pos = event.position().toPoint()
        index = self.index_at(pos)
        if index != self.hover:
            old, self.hover = self.hover, index
            for value in (old, index):
                if 0 <= value < len(self.items):
                    self.update(self.item_rect(value))
        clickable = index >= 0 and (self.selectable or self._target_at(index, pos) is not None)
        self.setCursor(Qt.CursorShape.PointingHandCursor if clickable else Qt.CursorShape.ArrowCursor)

    def leaveEvent(self, event) -> None:
        if 0 <= self.hover < len(self.items):
            old, self.hover = self.hover, -1
            self.update(self.item_rect(old))
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:
        step = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1, Qt.Key.Key_PageUp: -5, Qt.Key.Key_PageDown: 5}.get(event.key())
        if step is not None and self.selectable and self.items:
            self._set_current(max(0, self.current) + step)
        elif event.key() == Qt.Key.Key_Home and self.selectable:
            self._set_current(0)
        elif event.key() == Qt.Key.Key_End and self.selectable:
            self._set_current(len(self.items) - 1)
        else:
            super().keyPressEvent(event)


class ChipCloud(QWidget):
    """Wrapping row of painted chips: ``set_chips([(text, fill), (text, fill, ink), ...])``."""

    def __init__(self, parent: QWidget | None = None, *, empty_text: str = "", gap: int = 4) -> None:
        super().__init__(parent)
        self.chips: list[tuple] = []
        self.empty_text = empty_text
        self.gap = gap
        _hfw_policy(self)

    def set_chips(self, chips, empty_text: str | None = None) -> None:
        self.chips = list(chips)
        if empty_text is not None:
            self.empty_text = empty_text
        self.updateGeometry()
        self.update()

    def _positions(self, width: int) -> list[tuple[int, int, int]]:
        metrics = QFontMetrics(pixel_font())
        positions, x, y = [], 0, 0
        for chip in self.chips:
            w = chip_width(metrics, chip[0])
            if x and x + w > width:
                x, y = 0, y + CHIP_H + self.gap
            positions.append((x, y, w))
            x += w + self.gap
        return positions

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        positions = self._positions(max(40, width))
        return (positions[-1][1] + CHIP_H) if positions else CHIP_H

    def sizeHint(self) -> QSize:
        return QSize(240, self.heightForWidth(240))

    def minimumSizeHint(self) -> QSize:
        return QSize(40, CHIP_H)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setFont(pixel_font())
        if not self.chips:
            painter.setPen(QColor(MUTED))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.empty_text)
            return
        for chip, (x, y, w) in zip(self.chips, self._positions(self.width())):
            draw_chip(painter, x, y, chip[0], chip[1], ink=chip[2] if len(chip) > 2 else None, width=w)


class StatBars(QWidget):
    """Six base stats as GBA-style bars (scale 0–255) with a total row."""

    LABELS = (("hp", "HP"), ("attack", "攻击"), ("defense", "防御"), ("sp_attack", "特攻"), ("sp_defense", "特防"), ("speed", "速度"))
    ROW = 20

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.stats: dict[str, int] = {}
        self.setMinimumHeight(self.ROW * 7 + 2)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_stats(self, stats: dict) -> None:
        self.stats = dict(stats or {})
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(320, self.ROW * 7 + 2)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setFont(pixel_font())
        label_w, value_w = 40, 34
        bar_x = label_w + value_w + 6
        bar_w = max(40, self.width() - bar_x - 2)
        best = max(self.stats.values(), default=0)
        for row, (key, label) in enumerate(self.LABELS):
            y = row * self.ROW
            value = int(self.stats.get(key, 0))
            painter.setPen(QColor(INK_BLUE))
            painter.drawText(QRect(0, y, label_w, self.ROW), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
            painter.setPen(QColor(INK if value != best else COLORS["accent"]))
            painter.drawText(QRect(label_w, y, value_w, self.ROW), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(value))
            track = QRect(bar_x, y + 4, bar_w, self.ROW - 8)
            painter.fillRect(track, QColor(FRAME))
            painter.fillRect(track.adjusted(1, 1, -1, -1), QColor(TRACK))
            filled = round((track.width() - 2) * min(value, 255) / 255)
            if filled > 0:
                color = qcolor(STAT_COLORS[key])
                painter.fillRect(track.x() + 1, track.y() + 1, filled, track.height() - 2, color)
                painter.fillRect(track.x() + 1, track.y() + 1, filled, 2, tint(color, .45))
                painter.fillRect(track.x() + 1, track.bottom() - 2, filled, 2, color.darker(125))
        y = 6 * self.ROW
        total = sum(int(self.stats.get(key, 0)) for key, _label in self.LABELS)
        painter.setPen(QColor(INK_BLUE))
        painter.drawText(QRect(0, y, label_w, self.ROW), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "合计")
        painter.setPen(QColor(INK))
        painter.drawText(QRect(label_w, y, value_w, self.ROW), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(total))
        painter.setPen(QColor(MUTED))
        painter.drawText(QRect(bar_x, y, bar_w, self.ROW), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         "最高项标红 · 满格 255")


class GenderBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.split: tuple[float, float] | None = None
        self.setFixedHeight(CHIP_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_split(self, split: tuple[float, float] | None) -> None:
        self.split = split
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(220, CHIP_H)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setFont(pixel_font())
        if self.split is None:
            draw_chip(painter, 0, 0, "无性别", "#A8A8B0")
            return
        male, female = self.split
        text_w = 64
        bar = QRect(text_w + 4, 3, max(40, self.width() - 2 * text_w - 8), CHIP_H - 6)
        painter.setPen(QColor(GENDER_COLORS[0]))
        painter.drawText(QRect(0, 0, text_w, CHIP_H), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"♂ {male:g}%")
        painter.setPen(QColor(GENDER_COLORS[1]))
        painter.drawText(QRect(bar.right() + 5, 0, text_w, CHIP_H), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"♀ {female:g}%")
        painter.fillRect(bar, QColor(FRAME))
        inner = bar.adjusted(1, 1, -1, -1)
        split = round(inner.width() * male / 100)
        painter.fillRect(inner.x(), inner.y(), split, inner.height(), QColor("#88B0F0"))
        painter.fillRect(inner.x() + split, inner.y(), inner.width() - split, inner.height(), QColor("#F8A0C8"))


class PortraitDisc(QWidget):
    """Large sprite on a type-tinted Poké Ball disc; click (or Enter/Space) toggles shiny."""

    toggled = Signal(bool)

    def __init__(self, sprites: SpriteCache, size: int = 184, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.sprites = sprites
        self.species_id: int | None = None
        self.color = QColor(TYPE_COLORS["NORMAL"])
        self.shiny = False
        self.setFixedSize(size, size)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("点击切换普通／闪光")

    def set_species(self, species_id: int | None, color, shiny: bool = False) -> None:
        self.species_id, self.color, self.shiny = species_id, qcolor(color), shiny
        self.update()

    def toggle(self) -> None:
        if self.species_id is None or self.sprites.image(self.species_id, True) is None:
            return
        self.shiny = not self.shiny
        self.update()
        self.toggled.emit(self.shiny)

    def mousePressEvent(self, _event) -> None:
        self.toggle()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.toggle()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setFont(pixel_font())
        center = QPoint(self.width() // 2, self.height() // 2)
        draw_backdrop(painter, center, self.width() // 2 - 4, self.color)
        if self.species_id is not None:
            self.sprites.draw(painter, center, self.species_id, self.width(), shiny=self.shiny, max_scale=3)
        if self.shiny:
            draw_chip(painter, 4, self.height() - CHIP_H - 2, "★ 闪光", YELLOW, ink=INK)
        if self.hasFocus():
            painter.setPen(QPen(QColor(COLORS["danger_text"]), 1, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))


class EvolutionChain(QWidget):
    """Evolution family as sprite cards: one row for linear lines, stage rows (wrapping) for branches."""

    speciesClicked = Signal(int)
    NODE_W, SPRITE, ARROW = 100, 64, 22

    def __init__(self, sprites: SpriteCache, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.sprites = sprites
        self.tree: EvolutionNode | None = None
        self.current_id: int | None = None
        self.color_for: Callable[[int], QColor] = lambda _identifier: QColor(TYPE_COLORS["NORMAL"])
        self._nodes: list[tuple[QRect, EvolutionNode]] = []
        self.setMouseTracking(True)
        _hfw_policy(self)

    def set_tree(self, tree: EvolutionNode | None, current_id: int | None) -> None:
        self.tree, self.current_id = tree, current_id
        self.updateGeometry()
        self.update()

    def _condition_lines(self, node: EvolutionNode, parent_name: str, metrics: QFontMetrics) -> list[str]:
        text = node.condition if not parent_name else f"{parent_name}·{node.condition}"
        if not text:
            return []
        lines, line = [], ""
        for char in text:
            if metrics.horizontalAdvance(line + char) > self.NODE_W - 8:
                lines.append(line)
                line = char
            else:
                line += char
        lines.append(line)
        return lines[:3]

    def _plan(self, width: int) -> tuple[list[tuple[QRect, EvolutionNode, list[str]]], list[tuple[str, QRect]], int]:
        """Node rects, arrow glyph rects and total height for a width."""
        if self.tree is None:
            return [], [], 0
        metrics = QFontMetrics(pixel_font())
        stages = self.tree.stages()
        parent_of = {child.species_id: node for stage in stages for node in stage for child in node.children}
        branching = any(len(stage) > 1 for stage in stages)
        base_h = self.SPRITE + 22

        def lines_for(node):
            parent = parent_of.get(node.species_id)
            show_parent = branching and parent is not None and len([s for s in stages if parent in s][0]) > 1
            return self._condition_lines(node, parent.name if show_parent else "", metrics)

        linear_w = len(stages) * self.NODE_W + (len(stages) - 1) * self.ARROW
        if not branching and linear_w <= width:
            lines = [lines_for(stage[0]) for stage in stages]
            height = base_h + 14 * max((len(item) for item in lines), default=0) + 6
            x = (width - linear_w) // 2 if len(stages) > 1 else 0
            nodes, arrows = [], []
            for index, stage in enumerate(stages):
                nodes.append((QRect(x, 0, self.NODE_W, height), stage[0], lines[index]))
                if index < len(stages) - 1:
                    arrows.append(("▶", QRect(x + self.NODE_W, 0, self.ARROW, self.SPRITE + 8)))
                x += self.NODE_W + self.ARROW
            return nodes, arrows, height
        per_row = max(1, (width + 6) // (self.NODE_W + 6))
        nodes, arrows, y = [], [], 0
        for index, stage in enumerate(stages):
            for start in range(0, len(stage), per_row):
                chunk = stage[start:start + per_row]
                lines = [lines_for(node) for node in chunk]
                height = base_h + 14 * max((len(item) for item in lines), default=0) + 6
                row_w = len(chunk) * self.NODE_W + (len(chunk) - 1) * 6
                x = (width - row_w) // 2
                for node, node_lines in zip(chunk, lines):
                    nodes.append((QRect(x, y, self.NODE_W, height), node, node_lines))
                    x += self.NODE_W + 6
                y += height + 4
            if index < len(stages) - 1:
                arrows.append(("▼", QRect(0, y, width, 16)))
                y += 18
        return nodes, arrows, y

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return max(self.SPRITE + 28, self._plan(width)[2])

    def sizeHint(self) -> QSize:
        return QSize(360, self.heightForWidth(360))

    def minimumSizeHint(self) -> QSize:
        return QSize(self.NODE_W, self.SPRITE + 28)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setFont(pixel_font())
        nodes, arrows, _height = self._plan(self.width())
        self._nodes = [(rect, node) for rect, node, _lines in nodes]
        for glyph, rect in arrows:
            painter.setPen(QColor(MUTED))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, glyph)
        for rect, node, lines in nodes:
            current = node.species_id == self.current_id
            draw_frame(painter, rect, selected=current)
            color = self.color_for(node.species_id)
            center = QPoint(rect.center().x(), rect.y() + 6 + self.SPRITE // 2)
            draw_backdrop(painter, center, self.SPRITE // 2 - 2, color)
            self.sprites.draw(painter, center, node.species_id, self.SPRITE + 8, max_scale=1)
            painter.setPen(QColor(INK))
            name_rect = QRect(rect.x() + 4, rect.y() + self.SPRITE + 8, rect.width() - 8, 14)
            painter.drawText(name_rect, Qt.AlignmentFlag.AlignCenter, f"{node.name}")
            painter.setPen(QColor(MUTED))
            for index, line in enumerate(lines):
                painter.drawText(QRect(rect.x() + 4, name_rect.bottom() + 2 + index * 14, rect.width() - 8, 14),
                                 Qt.AlignmentFlag.AlignCenter, line)
        if self.tree is not None and not self.tree.children:
            painter.setPen(QColor(MUTED))
            painter.drawText(QRect(self.NODE_W + 12, 0, max(0, self.width() - self.NODE_W - 12), self.height()),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "不进化（没有进化记录）")

    def _node_at(self, pos: QPoint) -> EvolutionNode | None:
        return next((node for rect, node in self._nodes if rect.contains(pos)), None)

    def mouseMoveEvent(self, event) -> None:
        node = self._node_at(event.position().toPoint())
        clickable = node is not None and node.species_id != self.current_id
        self.setCursor(Qt.CursorShape.PointingHandCursor if clickable else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event) -> None:
        node = self._node_at(event.position().toPoint())
        if node is not None and node.species_id != self.current_id:
            self.speciesClicked.emit(node.species_id)
