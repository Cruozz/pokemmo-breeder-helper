"""Pixel Pokédex pages for 资料: 精灵图鉴, 群怪分布 (按精灵 / 按地点) and 努力值.

Facts come from ``guide_data`` (snapshot, horde purity) and ``dex_data`` (matchups,
evolution tree, horde and EV spots); cards, chips and bars are painted by
``qt_ui.dex_widgets``.  ``QtGuideWorkspace`` keeps the old interface used by QtApp:
``show(mode, species_id)``, ``pages`` and ``destroy()``.
"""
from __future__ import annotations

import queue
import threading

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QAbstractButton, QButtonGroup, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSplitter, QStackedWidget, QVBoxLayout, QWidget,
)

from . import tk_shim

tk_shim.install()

import dex_data  # noqa: E402
from game_clock import game_clock  # noqa: E402
from guide_data import PERIOD_KEYS, REGIONS, SEASONS, STAT_LABELS, ev_values, get_guide_database, group_hordes  # noqa: E402
from guide_views import PAGE_TITLES  # noqa: E402

from .dex_widgets import (  # noqa: E402
    CHIP_H, CONDITION_GRID, INK, INK_BLUE, METHOD_COLORS, MUTED, REGION_COLORS, STAT_COLORS, TYPE_COLORS, YELLOW,
    CardGrid, CardList, ChipCloud, EvolutionChain, GenderBar, PortraitDisc, StatBars, chip_width, draw_backdrop,
    draw_block, draw_chip, draw_condition_grid, draw_frame, draw_now_mark, pixel_font, shared_sprites, tint,
)

# Current game (season, period); refreshed by QtGuideWorkspace's clock and read while painting cards.
_game_now = {"key": game_clock().key}


def _now() -> tuple[str, str]:
    return _game_now["key"]
from .widgets import FlowLayout, window_frame  # noqa: E402

CARD = QSize(138, 166)
HORDE_CARD = QSize(138, 166)
ICON = 34


# ---------------------------------------------------------------- small helpers
def _label(text: str = "", *, tone: str = "", name: str = "", wrap: bool = False) -> QLabel:
    label = QLabel(text)
    if tone:
        label.setProperty("tone", tone)
    if name:
        label.setObjectName(name)
    label.setWordWrap(wrap)
    return label


def _combo(values, width: int = 0) -> QComboBox:
    combo = QComboBox()
    combo.addItems(list(values))
    if width:
        combo.setMinimumWidth(width)
    return combo


def _field(label: str, widget: QWidget) -> QWidget:
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(4)
    row.addWidget(_label(label, tone="field"))
    row.addWidget(widget, 1)
    return holder


def _scroll(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidget(widget)
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
    return area


def _segment(labels, on_change) -> tuple[QWidget, QButtonGroup]:
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(2)
    group = QButtonGroup(holder)
    group.setExclusive(True)
    for index, text in enumerate(labels):
        button = QPushButton(text, objectName="DexSegment", checkable=True)
        button.setChecked(index == 0)
        group.addButton(button, index)
        row.addWidget(button)
    group.idClicked.connect(on_change)
    return holder, group


def _types(record: dict) -> tuple[str, ...]:
    return dex_data.species_types(record)


def _type_color(record: dict) -> QColor:
    types = _types(record)
    return QColor(TYPE_COLORS.get(types[0], TYPE_COLORS["NORMAL"]) if types else TYPE_COLORS["NORMAL"])


def _type_chips(record: dict) -> list[tuple[str, str]]:
    return [(dex_data.type_label(key), TYPE_COLORS.get(key, "#A8A8B0")) for key in _types(record)]


def _ev_chips(record: dict, quantity: int = 1) -> list[tuple[str, str]]:
    return [(f"{STAT_LABELS[key]} +{value * quantity}", STAT_COLORS[key]) for key, value in ev_values(record).items() if value]


def _elide(painter: QPainter, text: str, width: int) -> str:
    return painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, max(0, width))


def _text(painter: QPainter, rect: QRect, text: str, color=INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter) -> None:
    painter.setPen(QColor(color))
    painter.drawText(rect, align, _elide(painter, text, rect.width()))


def _chips_row(painter: QPainter, x: int, y: int, chips, limit: int, h: int = CHIP_H) -> int:
    """Draw chips left to right until ``limit``; returns the x after the last one."""
    for chip in chips:
        width = chip_width(painter.fontMetrics(), chip[0])
        if x + width > limit:
            break
        x += draw_chip(painter, x, y, chip[0], chip[1], h=h, width=width) + 4
    return x


def _quantity_text(quantities) -> str:
    sizes = [size for size in quantities if size > 1]
    return ("×" + "/".join(str(size) for size in sizes)) if sizes else "单只"


class TypeToggle(QAbstractButton):
    """Type chip that toggles a filter; unselected chips fade while any type is selected."""

    def __init__(self, key: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.label = dex_data.type_label(key)
        self.dimmed = False
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"只看{self.label}属性（可再选一个组合双属性）")

    def sizeHint(self) -> QSize:
        return QSize(chip_width(QFontMetrics(pixel_font()), self.label, 8) + 6, CHIP_H + 6)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setFont(pixel_font())
        fill = QColor(TYPE_COLORS[self.key])
        if self.dimmed and not self.isChecked():
            fill = tint(fill, .6)
        if self.isChecked():
            painter.fillRect(self.rect(), QColor(YELLOW).darker(115))
            painter.fillRect(self.rect().adjusted(1, 1, -1, -1), QColor(YELLOW))
        draw_chip(painter, 3, 3, self.label, fill, width=self.width() - 6, pad=8)


class StatToggle(QAbstractButton):
    def __init__(self, key: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(64, 32)

    def sizeHint(self) -> QSize:
        return QSize(76, 34)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setFont(pixel_font())
        fill = QColor(STAT_COLORS[self.key])
        rect = self.rect()
        if self.isChecked():
            painter.fillRect(rect, QColor(INK))
            draw_block(painter, rect.adjusted(2, 2, -2, -2), YELLOW, QColor(YELLOW).darker(140))
            inner = rect.adjusted(5, 5, -5, -5)
        else:
            inner = rect.adjusted(2, 4, -2, -4)
            fill = tint(fill, .25)
        draw_chip(painter, inner.x(), inner.y(), STAT_LABELS[self.key], fill, h=inner.height(), width=inner.width(), ink=INK)


# ---------------------------------------------------------------- painters
def paint_species_card(painter: QPainter, rect: QRect, species_id: int, name: str, record: dict, *,
                       selected: bool, hovered: bool, note: str = "", badge: str = "") -> None:
    sprites = shared_sprites()
    draw_frame(painter, rect, selected=selected, hovered=hovered)
    _text(painter, QRect(rect.x() + 9, rect.y() + 6, rect.width() - 18, 14), f"No.{species_id:03}" + (f" · {note}" if note else ""), MUTED)
    if badge:
        width = chip_width(painter.fontMetrics(), badge, 4)
        draw_chip(painter, rect.right() - 6 - width, rect.y() + 5, badge, YELLOW, h=16, pad=4, ink=INK)
    radius = min(44, (rect.width() - 24) // 2)
    center = QPoint(rect.center().x(), rect.y() + 26 + radius)
    draw_backdrop(painter, center, radius, _type_color(record))
    sprites.draw(painter, center, species_id, radius * 2 - 2, max_scale=2)
    _text(painter, QRect(rect.x() + 6, center.y() + radius + 6, rect.width() - 12, 16), name, INK, Qt.AlignmentFlag.AlignCenter)
    chips = _type_chips(record)
    metrics = painter.fontMetrics()
    widths = [chip_width(metrics, text, 5) for text, _fill in chips]
    x = rect.center().x() - (sum(widths) + 4 * (len(widths) - 1)) // 2
    for (text, fill), width in zip(chips, widths):
        x += draw_chip(painter, x, rect.bottom() - CHIP_H - 7, text, fill, pad=5, width=width) + 4


def _icon_row(painter: QPainter, x: int, y: int, limit: int, species_ids, database, size: int = ICON) -> list:
    """Small sprites on mini discs; returns hit targets."""
    sprites, hits = shared_sprites(), []
    for identifier in species_ids:
        if x + size > limit:
            break
        record = database.by_id.get(identifier)
        center = QPoint(x + size // 2, y + size // 2)
        draw_backdrop(painter, center, size // 2 - 1, _type_color(record) if record else QColor("#A8A8B0"))
        sprites.draw(painter, center, identifier, size - 2, max_scale=1)
        hits.append((QRect(x, y, size, size), identifier))
        x += size + 4
    return hits


# ---------------------------------------------------------------- page base
class _GuidePage(QWidget):
    title = ""

    def __init__(self, database, navigate, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.database = database
        self.navigate = navigate
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(180)
        self._refresh_timer.timeout.connect(self.refresh)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(8)
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(_label(self.title, name="PageHeading"))
        self.header_extra = QHBoxLayout()
        self.header_extra.setSpacing(6)
        header.addLayout(self.header_extra)
        header.addStretch(1)
        self.count = _label("", tone="muted")
        header.addWidget(self.count)
        self.root.addLayout(header)
        self.entry = QLineEdit()
        self.entry.setClearButtonEnabled(True)
        self.entry.setMinimumWidth(200)
        self.entry.textChanged.connect(self.schedule)
        self.entry.returnPressed.connect(self.refresh)
        self.combos: dict[str, QComboBox] = {}

    def _add_combo(self, flow: FlowLayout, key: str, label: str, values, width: int = 96) -> QComboBox:
        combo = _combo(values, width)
        combo.currentIndexChanged.connect(self.schedule)
        self.combos[key] = combo
        flow.addWidget(_field(label, combo))
        return combo

    def _value(self, key: str) -> str:
        return self.combos[key].currentText()

    def _regions(self) -> tuple[str, ...]:
        present = {row.region for row in self.database.encounters}
        return tuple(region for region in REGIONS if region == "全部地区" or region in present)

    def schedule(self, *_args) -> None:
        self._refresh_timer.start()

    def reset(self) -> None:
        for combo in self.combos.values():
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self.entry.blockSignals(True)
        self.entry.clear()
        self.entry.blockSignals(False)
        self.refresh()

    def refresh(self) -> None:
        raise NotImplementedError

    def focus_species(self, species_id: int) -> None:
        self.reset()

    def destroy(self) -> None:
        self._refresh_timer.stop()


# ---------------------------------------------------------------- 精灵图鉴
class PokedexPage(_GuidePage):
    title = PAGE_TITLES["pokedex"]
    SORTS = ("图鉴编号", "种族值合计", *STAT_LABELS.values())

    def __init__(self, database, navigate, parent: QWidget | None = None) -> None:
        super().__init__(database, navigate, parent)
        self.records = []
        self.selected = None
        self.shiny = False
        self.horde_species = {row.species_id for row in database.hordes}
        self.sort = _combo(self.SORTS, 104)
        self.sort.currentIndexChanged.connect(self.schedule)
        self.header_extra.addWidget(_field("排序", self.sort))

        filters = QWidget()
        flow = FlowLayout(filters, spacing=8)
        self.entry.setPlaceholderText("搜索中文名、英文名或编号…")
        flow.addWidget(_field("搜索", self.entry), 1)
        self._add_combo(flow, "generation", "世代", ("全部世代", *(label for label, _a, _b in dex_data.GENERATIONS)), 118)
        groups = sorted({value for record in database.species for value in record["egg_groups"]})
        self._add_combo(flow, "egg_group", "蛋组", ("全部蛋组", *groups), 92)
        self.ability = QLineEdit()
        self.ability.setPlaceholderText("特性关键词")
        self.ability.setFixedWidth(104)
        self.ability.textChanged.connect(self.schedule)
        flow.addWidget(self.ability)
        clear = QPushButton("清空筛选")
        clear.clicked.connect(self.reset)
        flow.addWidget(clear)
        type_row = QWidget()
        type_flow = FlowLayout(type_row, spacing=2)
        self.type_buttons: dict[str, TypeToggle] = {}
        self.type_order: list[str] = []
        for key in dex_data.TYPE_KEYS:
            button = TypeToggle(key)
            button.toggled.connect(lambda checked, value=key: self._type_toggled(value, checked))
            self.type_buttons[key] = button
            type_flow.addWidget(button)
        self.root.addWidget(window_frame("筛选", filters, type_row))

        self.grid = CardGrid(self._paint_card, CARD, empty_text="没有符合条件的精灵；试试清空关键词或属性。")
        self.grid.currentChanged.connect(self._show)
        grid_frame = window_frame("图鉴", _scroll(self.grid))

        self.detail = self._build_detail()
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(grid_frame)
        splitter.addWidget(self.detail_scroll)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([600, 450])
        self.splitter = splitter
        self.root.addWidget(splitter, 1)
        self.refresh()

    # ---- detail ----
    def _build_detail(self) -> QWidget:
        sprites = shared_sprites()
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 4, 0)
        column.setSpacing(8)

        nav = QHBoxLayout()
        self.previous_button = QPushButton("◀")
        self.previous_button.clicked.connect(lambda: self._step(-1))
        self.next_button = QPushButton("▶")
        self.next_button.clicked.connect(lambda: self._step(1))
        nav.addWidget(self.previous_button)
        nav.addStretch(1)
        nav.addWidget(self.next_button)

        hero = QWidget()
        hero_row = QHBoxLayout(hero)
        hero_row.setContentsMargins(0, 0, 0, 0)
        hero_row.setSpacing(10)
        self.disc = PortraitDisc(sprites, 176)
        self.disc.toggled.connect(self._shiny_toggled)
        hero_row.addWidget(self.disc, 0, Qt.AlignmentFlag.AlignTop)
        facts = QVBoxLayout()
        facts.setSpacing(4)
        self.number = _label("", tone="muted")
        self.name = _label("", name="PageHeading")
        self.english = _label("", tone="muted")
        self.type_cloud = ChipCloud()
        facts.addWidget(self.number)
        facts.addWidget(self.name)
        facts.addWidget(self.english)
        facts.addWidget(self.type_cloud)
        facts.addSpacing(4)
        self.shiny_button = QPushButton("★ 闪光", checkable=True)
        self.shiny_button.setObjectName("DexSegment")
        self.shiny_button.toggled.connect(self._shiny_button)
        self.horde_button = QPushButton("查看群怪分布")
        self.horde_button.setProperty("variant", "blue")
        self.horde_button.clicked.connect(self._jump_hordes)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        buttons.addWidget(self.shiny_button)
        buttons.addWidget(self.horde_button)
        buttons.addStretch(1)
        facts.addLayout(buttons)
        facts.addStretch(1)
        hero_row.addLayout(facts, 1)
        column.addWidget(window_frame("", nav, hero, red=True))

        info = QWidget()
        grid = QGridLayout(info)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.egg_cloud = ChipCloud()
        self.gender = GenderBar()
        self.abilities = _label("", wrap=True)
        self.hidden = _label("", wrap=True)
        self.catch = _label("")
        self.ev_cloud = ChipCloud()
        rows = (("蛋组", self.egg_cloud), ("性别", self.gender), ("特性", self.abilities), ("隐藏特性", self.hidden),
                ("捕获度", self.catch), ("击倒努力值", self.ev_cloud))
        for index, (title, widget) in enumerate(rows):
            grid.addWidget(_label(title, tone="field"), index, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(widget, index, 1)
        grid.setColumnStretch(1, 1)
        column.addWidget(window_frame("基本资料", info))

        self.stats = StatBars()
        column.addWidget(window_frame("种族值", self.stats))

        matchup = QWidget()
        matchup_grid = QGridLayout(matchup)
        matchup_grid.setContentsMargins(0, 0, 0, 0)
        matchup_grid.setHorizontalSpacing(8)
        matchup_grid.setVerticalSpacing(4)
        self.matchup_rows = {}
        for index, value in enumerate((4, 2, .5, .25, 0)):
            title = _label(("弱点 " if value > 1 else "抵抗 " if value else "无效 ") + dex_data.multiplier_text(value), tone="field")
            cloud = ChipCloud()
            matchup_grid.addWidget(title, index, 0, Qt.AlignmentFlag.AlignTop)
            matchup_grid.addWidget(cloud, index, 1)
            self.matchup_rows[value] = (title, cloud)
        matchup_grid.setColumnStretch(1, 1)
        note = _label("受到攻击时的属性倍率（第五世代相性，无妖精属性）；未计入漂浮、引火等特性。", tone="muted", wrap=True)
        column.addWidget(window_frame("属性相性", matchup, note))

        self.evolution = EvolutionChain(sprites)
        self.evolution.color_for = lambda identifier: _type_color(self.database.by_id[identifier])
        self.evolution.speciesClicked.connect(self.select_species)
        column.addWidget(window_frame("进化", self.evolution))

        segment, self.move_group = _segment([label for label in ("升级", "遗传", "教学", "学习器", "其他")], self._show_moves)
        self.move_buttons = self.move_group.buttons()
        self.move_cloud = ChipCloud()
        column.addWidget(window_frame("招式", segment, self.move_cloud))

        self.wild = CardList(self._measure_wild, self._paint_wild, selectable=False, gap=4,
                             empty_text="暂无普通野外遭遇记录；不代表无法通过其他方式获取。")
        self.wild_frame = window_frame("野外分布", self.wild)
        column.addWidget(self.wild_frame)
        column.addStretch(1)
        self.detail_scroll = _scroll(body)
        self.detail_scroll.setMinimumWidth(380)
        return body

    def _paint_card(self, painter, rect, record, selected, hovered) -> None:
        paint_species_card(painter, rect, record["id"], record["name"], record, selected=selected, hovered=hovered)

    def _type_toggled(self, key: str, checked: bool) -> None:
        if checked:
            self.type_order.append(key)
            while len(self.type_order) > 2:
                oldest = self.type_order.pop(0)
                button = self.type_buttons[oldest]
                button.blockSignals(True)
                button.setChecked(False)
                button.blockSignals(False)
        elif key in self.type_order:
            self.type_order.remove(key)
        for button in self.type_buttons.values():
            button.dimmed = bool(self.type_order)
            button.update()
        self.refresh()

    def reset(self) -> None:
        for button in self.type_buttons.values():
            button.blockSignals(True)
            button.setChecked(False)
            button.dimmed = False
            button.blockSignals(False)
            button.update()
        self.type_order.clear()
        self.ability.blockSignals(True)
        self.ability.clear()
        self.ability.blockSignals(False)
        super().reset()

    def refresh(self) -> None:
        self._refresh_timer.stop()
        records = self.database.find_species(self.entry.text(), egg_group=self._value("egg_group"), ability=self.ability.text())
        generation = self.combos["generation"].currentIndex()
        if generation:
            _label_text, low, high = dex_data.GENERATIONS[generation - 1]
            records = [record for record in records if low <= record["id"] <= high]
        if self.type_order:
            wanted = set(self.type_order)
            records = [record for record in records if wanted <= set(_types(record))]
        sort = self.sort.currentText()
        if sort == "种族值合计":
            records.sort(key=lambda record: (-sum(record["stats"].values()), record["id"]))
        elif sort in STAT_LABELS.values():
            key = dex_data.stat_key(sort)
            records.sort(key=lambda record: (-record["stats"].get(key, 0), record["id"]))
        self.records = records
        self.count.setText(f"{len(records)} / {len(self.database.species)} 只")
        self.grid.set_items(records, self.selected if self.selected in records else None)

    def select_species(self, species_id: int) -> None:
        record = self.database.by_id.get(species_id)
        if record is None:
            return
        if not self.grid.select_item(record):
            self._show(record)

    def focus_species(self, species_id: int) -> None:
        self.reset()
        self.select_species(species_id)

    def _step(self, offset: int) -> None:
        if self.selected in self.records:
            self.grid.select_item(self.records[(self.records.index(self.selected) + offset) % len(self.records)])

    def _neighbour(self, offset: int):
        if self.selected not in self.records or len(self.records) < 2:
            return None
        return self.records[(self.records.index(self.selected) + offset) % len(self.records)]

    def _shiny_toggled(self, shiny: bool) -> None:
        self.shiny = shiny
        self.shiny_button.blockSignals(True)
        self.shiny_button.setChecked(shiny)
        self.shiny_button.blockSignals(False)

    def _shiny_button(self, checked: bool) -> None:
        if checked != self.disc.shiny:
            self.disc.toggle()
        self.shiny_button.setChecked(self.disc.shiny)

    def _jump_hordes(self) -> None:
        if self.selected is not None:
            self.navigate("hordes", self.selected["id"])

    def _show(self, record) -> None:
        self.selected = record
        enabled = record is not None
        for widget in (self.previous_button, self.next_button, self.shiny_button, self.horde_button):
            widget.setEnabled(enabled)
        if record is None:
            self.disc.set_species(None, TYPE_COLORS["NORMAL"])
            self.number.setText("")
            self.name.setText("没有匹配的精灵")
            self.english.setText("")
            for cloud in (self.type_cloud, self.egg_cloud, self.ev_cloud, self.move_cloud):
                cloud.set_chips([])
            self.stats.set_stats({})
            self.evolution.set_tree(None, None)
            self.wild.set_items([])
            return
        identifier = record["id"]
        self.disc.set_species(identifier, _type_color(record), self.shiny and shared_sprites().image(identifier, True) is not None)
        self.shiny_button.blockSignals(True)
        self.shiny_button.setChecked(self.disc.shiny)
        self.shiny_button.blockSignals(False)
        self.number.setText(f"No.{identifier:03}")
        self.name.setText(record["name"])
        self.english.setText(dex_data.english_name(identifier))
        self.type_cloud.set_chips(_type_chips(record))
        previous, following = self._neighbour(-1), self._neighbour(1)
        self.previous_button.setText(f"◀ No.{previous['id']:03} {previous['name']}" if previous else "◀")
        self.next_button.setText(f"No.{following['id']:03} {following['name']} ▶" if following else "▶")
        self.previous_button.setEnabled(previous is not None)
        self.next_button.setEnabled(following is not None)
        has_hordes = identifier in self.horde_species
        self.horde_button.setEnabled(has_hordes)
        self.horde_button.setToolTip("" if has_hordes else "这只精灵没有群怪记录")

        self.egg_cloud.set_chips([(group, "#D8E0F0", INK_BLUE) for group in record["egg_groups"]])
        self.gender.set_split(dex_data.gender_split(record["gender_ratio"]))
        abilities = list(dict.fromkeys(value["name"] for value in record["abilities"][:2]))
        self.abilities.setText(" / ".join(abilities) or "未标注")
        self.hidden.setText(record["abilities"][2]["name"] if len(record["abilities"]) > 2 else "未标注")
        self.catch.setText(str(record["catch_rate"]))
        self.ev_cloud.set_chips(_ev_chips(record), "无")
        self.stats.set_stats(record["stats"])
        groups = dict(dex_data.matchup_groups(_types(record)))
        for value, (title, cloud) in self.matchup_rows.items():
            chips = [(dex_data.type_label(key), TYPE_COLORS[key]) for key in groups.get(value, ())]
            cloud.set_chips(chips)
            title.setVisible(bool(chips))
            cloud.setVisible(bool(chips))
        self.evolution.set_tree(dex_data.evolution_tree(self.database, identifier), identifier)
        self.moves = dex_data.learnset(record)
        for button, label in zip(self.move_buttons, self.moves):
            button.setText(f"{label} {len(self.moves[label])}")
        self._show_moves(self.move_group.checkedId())
        self.wild.set_items(self._wild_items(identifier))
        self.detail_scroll.verticalScrollBar().setValue(0)

    def _show_moves(self, index: int) -> None:
        labels = list(getattr(self, "moves", {}) or ())
        if not labels:
            return
        label = labels[max(0, index)]
        moves = self.moves[label]
        if label == "升级":
            chips = [((f"Lv.{level} " if level else "") + name, "#E8F0FF", INK_BLUE) for level, name in moves]
        else:
            chips = [(name, "#F4F4F8", INK) for _level, name in moves]
        self.move_cloud.set_chips(chips, f"没有{label}招式记录")

    def _wild_items(self, species_id: int) -> list[dict]:
        rows = self.database.find_encounters(quantity="全部遭遇", species_id=species_id)
        grouped = {}
        for row in rows:
            grouped.setdefault((row.point_key, row.quantity), []).append(row)
        items = []
        for (_key, quantity), group in grouped.items():
            by_chance: dict[str, set] = {}
            for row in group:
                for period, chance in row.chances:
                    by_chance.setdefault(chance, set()).add(period)
            chances = ["全天 " + chance if len(periods) == 3 else "/".join(p for p in PERIOD_KEYS if p in periods) + " " + chance
                       for chance, periods in by_chance.items()]
            items.append({
                "region": group[0].region, "location": group[0].location, "method": group[0].method, "quantity": quantity,
                "level": dex_data.level_text(group), "conditions": frozenset().union(*(dex_data.row_conditions(r) for r in group)),
                "chances": "出现率：" + ("；".join(chances) or "时段未标注"),
            })
        items.sort(key=lambda item: (item["quantity"] == 1, item["region"], item["location"]))
        return items

    @staticmethod
    def _measure_wild(_item, _width) -> int:
        return 6 + CHIP_H + 4 + CHIP_H + 2 + 14 + 6

    def _paint_wild(self, painter, rect, item, _selected, _hovered):
        draw_frame(painter, rect, accent=REGION_COLORS.get(item["region"], "#A8A8B0"))
        grid_x = rect.right() - CONDITION_GRID.width() - 8
        x, y = rect.x() + 12, rect.y() + 6
        x += draw_chip(painter, x, y, item["region"], REGION_COLORS.get(item["region"], "#A8A8B0")) + 6
        _text(painter, QRect(x, y, grid_x - x - 6, CHIP_H), item["location"])
        y += CHIP_H + 4
        x = rect.x() + 12
        x += draw_chip(painter, x, y, item["method"], METHOD_COLORS.get(item["method"], "#A8A8B0")) + 4
        quantity = item["quantity"]
        x += draw_chip(painter, x, y, f"×{quantity} 群" if quantity > 1 else "单只", YELLOW if quantity > 1 else "#E4E4EC", ink=INK) + 6
        _text(painter, QRect(x, y, grid_x - x - 6, CHIP_H), item["level"], INK_BLUE)
        _text(painter, QRect(rect.x() + 12, y + CHIP_H + 2, grid_x - rect.x() - 18, 14), item["chances"], MUTED)
        draw_condition_grid(painter, grid_x, rect.y() + 6, item["conditions"], _now())
        draw_now_mark(painter, rect, grid_x - 6, y, item["conditions"], _now())
        return []


# ---------------------------------------------------------------- 群怪分布
class HordePage(_GuidePage):
    title = PAGE_TITLES["hordes"]

    def __init__(self, database, navigate, parent: QWidget | None = None) -> None:
        super().__init__(database, navigate, parent)
        self.view = 0
        self.groups = []
        self.spots = []
        self.selected_species = None
        self.horde_conditions: dict[int, frozenset] = {}
        segment, self.view_group = _segment(("按精灵", "按地点"), self._switch_view)
        self.header_extra.addWidget(segment)

        filters = QWidget()
        flow = FlowLayout(filters, spacing=8)
        self.entry.setPlaceholderText("搜索精灵或地点…")
        flow.addWidget(_field("搜索", self.entry), 1)
        self._add_combo(flow, "region", "地区", self._regions(), 86)
        self._add_combo(flow, "season", "季节", SEASONS, 86)
        self._add_combo(flow, "period", "时段", ("全部时段", *PERIOD_KEYS), 86)
        self._add_combo(flow, "quantity", "数量", ("全部群怪", "3只", "5只"), 86)
        self._add_combo(flow, "method", "方式", ("全部方式", *sorted({row.method for row in database.hordes})), 96)
        clear = QPushButton("清空筛选")
        clear.clicked.connect(self.reset)
        flow.addWidget(clear)
        legend = _label("右侧小方格：横向春夏秋冬、纵向清晨／白天／夜晚，亮格表示会出现。", tone="muted", wrap=True)
        self.root.addWidget(window_frame("筛选", filters, legend))

        self.stack = QStackedWidget()
        self.root.addWidget(self.stack, 1)

        # 按精灵
        self.grid = CardGrid(self._paint_card, HORDE_CARD, empty_text="没有符合条件的群怪；试试清空关键词或放宽季节、时段。")
        self.grid.currentChanged.connect(self._show_species)
        species_detail = QWidget()
        detail_col = QVBoxLayout(species_detail)
        detail_col.setContentsMargins(0, 0, 0, 0)
        detail_col.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.disc = PortraitDisc(shared_sprites(), 96)
        head.addWidget(self.disc, 0, Qt.AlignmentFlag.AlignTop)
        facts = QVBoxLayout()
        facts.setSpacing(3)
        self.species_title = _label("", name="PageHeading")
        self.species_types = ChipCloud()
        self.species_ev = ChipCloud()
        self.dex_button = QPushButton("查看精灵图鉴")
        self.dex_button.setProperty("variant", "blue")
        self.dex_button.clicked.connect(self._jump_dex)
        facts.addWidget(self.species_title)
        facts.addWidget(self.species_types)
        facts.addWidget(self.species_ev)
        facts.addWidget(self.dex_button, 0, Qt.AlignmentFlag.AlignLeft)
        head.addLayout(facts, 1)
        detail_col.addLayout(head)
        self.species_note = _label("", tone="muted", wrap=True)
        detail_col.addWidget(self.species_note)
        self.species_spots = CardList(self._measure_species_spot, self._paint_species_spot, selectable=False, gap=4,
                                      empty_text="当前筛选下没有群怪地点。")
        self.species_spots.targetClicked.connect(self.select_species)
        detail_col.addWidget(self.species_spots, 1)
        self.stack.addWidget(self._split(window_frame("群怪精灵", _scroll(self.grid)), window_frame("群怪地点", _scroll(species_detail))))

        # 按地点
        self.location_list = CardList(self._measure_location, self._paint_location, gap=4,
                                      empty_text="没有符合条件的群怪地点；试试清空关键词或放宽季节、时段。")
        self.location_list.currentChanged.connect(self._show_location)
        location_detail = QWidget()
        location_col = QVBoxLayout(location_detail)
        location_col.setContentsMargins(0, 0, 0, 0)
        location_col.setSpacing(6)
        self.location_title = _label("", name="PageHeading", wrap=True)
        self.location_chips = ChipCloud()
        self.location_note = _label("", tone="muted", wrap=True)
        location_col.addWidget(self.location_title)
        location_col.addWidget(self.location_chips)
        location_col.addWidget(self.location_note)
        self.members = CardList(self._measure_member, self._paint_member, selectable=False, gap=4, empty_text="")
        self.members.targetClicked.connect(self._member_clicked)
        location_col.addWidget(self.members, 1)
        self.stack.addWidget(self._split(window_frame("群怪地点", _scroll(self.location_list)),
                                         window_frame("这里的群怪", _scroll(location_detail))))
        self.refresh()

    @staticmethod
    def _split(left: QWidget, right: QWidget) -> QSplitter:
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(left)
        splitter.addWidget(right)
        right.setMinimumWidth(380)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([540, 520])
        return splitter

    def _filters(self) -> dict:
        return {"region": self._value("region"), "season": self._value("season"), "period": self._value("period"),
                "quantity": self._value("quantity"), "method": self._value("method")}

    def _switch_view(self, index: int) -> None:
        self.view = index
        self.stack.setCurrentIndex(index)
        self.refresh()

    def refresh(self) -> None:
        self._refresh_timer.stop()
        filters = self._filters()
        if self.view == 0:
            rows = self.database.find_encounters(self.entry.text(), **filters)
            self.groups = group_hordes(rows)
            points = {row.point_key for row in rows}
            self.count.setText(f"{len(self.groups)} 种精灵 · {len(points)} 个地点")
            current = next((group for group in self.groups if self.selected_species == group.species_id), None)
            self.grid.set_items(self.groups, current)
        else:
            self.spots = dex_data.horde_spots(self.database, self.entry.text(), **filters)
            self.count.setText(f"{len(self.spots)} 个群怪地点")
            self.location_list.set_items(self.spots)

    def focus_species(self, species_id: int) -> None:
        self.view_group.button(0).setChecked(True)
        self.view = 0
        self.stack.setCurrentIndex(0)
        self.reset()
        self.select_species(species_id)

    def select_species(self, species_id: int) -> None:
        group = next((group for group in self.groups if group.species_id == species_id), None)
        if group is None:
            self.selected_species = species_id
            self.entry.blockSignals(True)
            self.entry.clear()
            self.entry.blockSignals(False)
            for combo in self.combos.values():
                combo.blockSignals(True)
                combo.setCurrentIndex(0)
                combo.blockSignals(False)
            self.refresh()
            group = next((group for group in self.groups if group.species_id == species_id), None)
        if group is not None:
            self.grid.select_item(group)
        else:
            self._show_species(None, missing=species_id)

    def _member_clicked(self, species_id: int) -> None:
        self.view_group.button(0).setChecked(True)
        self._switch_view(0)
        self.select_species(species_id)

    def _jump_dex(self) -> None:
        if self.selected_species is not None:
            self.navigate("pokedex", self.selected_species)

    # ---- 按精灵 ----
    def _paint_card(self, painter, rect, group, selected, hovered) -> None:
        record = self.database.by_id[group.species_id]
        sizes = sorted({row.quantity for row in group.encounters})
        paint_species_card(painter, rect, group.species_id, group.name, record, selected=selected, hovered=hovered,
                           note=f"{group.location_count}处", badge=_quantity_text(sizes))
        draw_now_mark(painter, rect, rect.right() - 6, rect.y() + 24, self._horde_conditions(group.species_id), _now(), short=True)

    def _horde_conditions(self, species_id: int) -> frozenset:
        """Every season/time this species hordes anywhere, regardless of the current filters."""
        cache = self.horde_conditions
        if species_id not in cache:
            cache[species_id] = frozenset().union(*(dex_data.row_conditions(row) for row in self.database.hordes
                                                    if row.species_id == species_id))
        return cache[species_id]

    def _show_species(self, group, missing: int | None = None) -> None:
        identifier = group.species_id if group is not None else missing
        self.selected_species = identifier
        self.dex_button.setEnabled(identifier is not None)
        if identifier is None:
            self.disc.set_species(None, TYPE_COLORS["NORMAL"])
            self.species_title.setText("没有匹配的群怪")
            self.species_types.set_chips([])
            self.species_ev.set_chips([])
            self.species_note.setText("")
            self.species_spots.set_items([])
            return
        record = self.database.by_id[identifier]
        self.disc.set_species(identifier, _type_color(record))
        self.species_title.setText(f"No.{identifier:03} {record['name']}")
        self.species_types.set_chips(_type_chips(record))
        self.species_ev.set_chips([("单只努力值", "#E4E4EC", INK), *_ev_chips(record)])
        spots = dex_data.species_horde_spots(self.database, identifier, **self._filters()) if group is not None else []
        self.species_note.setText(
            f"{len(spots)} 个群怪地点；“同群”是同一地点、季节和时段还可能遇到的其他群怪，点小图标切换过去。"
            if spots else "这只精灵没有群怪记录，或当前筛选下没有群怪地点。")
        self.species_spots.set_items(spots)

    @staticmethod
    def _measure_species_spot(spot, _width) -> int:
        return 6 + CHIP_H + 4 + CHIP_H + 6 + (ICON + 8 if spot.companions else 0) + 4

    def _paint_species_spot(self, painter, rect, spot, _selected, _hovered):
        draw_frame(painter, rect, accent=REGION_COLORS.get(spot.region, "#A8A8B0"))
        grid_x = rect.right() - CONDITION_GRID.width() - 8
        x, y = rect.x() + 12, rect.y() + 6
        x += draw_chip(painter, x, y, spot.region, REGION_COLORS.get(spot.region, "#A8A8B0")) + 6
        _text(painter, QRect(x, y, grid_x - x - 6, CHIP_H), spot.location)
        y += CHIP_H + 4
        x = rect.x() + 12
        x += draw_chip(painter, x, y, spot.method, METHOD_COLORS.get(spot.method, "#A8A8B0")) + 4
        x += draw_chip(painter, x, y, _quantity_text(spot.quantities) + " 群", YELLOW, ink=INK) + 6
        _text(painter, QRect(x, y, grid_x - x - 6, CHIP_H), spot.level, INK_BLUE)
        draw_condition_grid(painter, grid_x, rect.y() + 6, spot.conditions, _now())
        hits = []
        if spot.companions:
            icons_y = rect.y() + 6 + 2 * CHIP_H + 4 + 8
            _text(painter, QRect(rect.x() + 12, icons_y, 36, ICON), "同群", MUTED)
            hits = _icon_row(painter, rect.x() + 48, icons_y, rect.right() - 8, spot.companions, self.database)
        draw_now_mark(painter, rect, grid_x - 6, y, spot.conditions, _now())
        return hits

    # ---- 按地点 ----
    @staticmethod
    def _measure_location(_spot, _width) -> int:
        return 6 + CHIP_H + 4 + CHIP_H + 4 + ICON + 6

    def _paint_location(self, painter, rect, spot, selected, hovered):
        draw_frame(painter, rect, selected=selected, hovered=hovered, accent=REGION_COLORS.get(spot.region, "#A8A8B0"))
        x, y = rect.x() + 12, rect.y() + 6
        x += draw_chip(painter, x, y, spot.region, REGION_COLORS.get(spot.region, "#A8A8B0")) + 6
        _text(painter, QRect(x, y, rect.right() - x - 8, CHIP_H), spot.location)
        y += CHIP_H + 4
        x = rect.x() + 12
        x += draw_chip(painter, x, y, spot.method, METHOD_COLORS.get(spot.method, "#A8A8B0")) + 4
        x += draw_chip(painter, x, y, _quantity_text(spot.quantities) + " 群", YELLOW, ink=INK) + 6
        _text(painter, QRect(x, y, rect.right() - x - 8, CHIP_H), f"{len(spot.members)} 种群怪", MUTED)
        chip_y = y
        y += CHIP_H + 4
        ids = sorted(spot.members, key=lambda member: not member.highlighted)
        _icon_row(painter, rect.x() + 12, y, rect.right() - 8, [member.species_id for member in ids], self.database)
        draw_now_mark(painter, rect, rect.right() - 8, chip_y, spot.conditions, _now())
        return []

    def _show_location(self, spot) -> None:
        if spot is None:
            self.location_title.setText("没有匹配的地点")
            self.location_chips.set_chips([])
            self.location_note.setText("")
            self.members.set_items([])
            return
        self.location_title.setText(spot.location)
        self.location_chips.set_chips([
            (spot.region, REGION_COLORS.get(spot.region, "#A8A8B0")),
            (spot.method, METHOD_COLORS.get(spot.method, "#A8A8B0")),
            (_quantity_text(spot.quantities) + " 群", YELLOW, INK),
            (dex_data.condition_summary(spot.conditions), "#E4E4EC", INK),
        ])
        self.location_note.setText("每张卡片是一种会成群出现的精灵，努力值按整群计算；点精灵图标查看它的所有群怪地点。")
        self.members.set_items(list(spot.members))

    @staticmethod
    def _measure_member(_member, _width) -> int:
        return max(56, CONDITION_GRID.height() + 12)

    def _paint_member(self, painter, rect, member, _selected, _hovered):
        record = self.database.by_id[member.species_id]
        draw_frame(painter, rect, accent=YELLOW if member.highlighted else None)
        grid_x = rect.right() - CONDITION_GRID.width() - 8
        center = QPoint(rect.x() + 36, rect.center().y())
        draw_backdrop(painter, center, 24, _type_color(record))
        shared_sprites().draw(painter, center, member.species_id, 52, max_scale=1)
        x, y = rect.x() + 68, rect.y() + 7
        _text(painter, QRect(x, y, 96, CHIP_H), member.name)
        _chips_row(painter, x + 100, y, _type_chips(record), grid_x - 6)
        y += CHIP_H + 6
        size = max(member.quantities)
        x += draw_chip(painter, x, y, _quantity_text(member.quantities), YELLOW, ink=INK) + 4
        x = _chips_row(painter, x, y, _ev_chips(record, size), grid_x - 70)
        _text(painter, QRect(x + 2, y, grid_x - x - 8, CHIP_H), member.level, INK_BLUE)
        draw_condition_grid(painter, grid_x, rect.y() + 6, member.conditions, _now())
        draw_now_mark(painter, rect, grid_x - 6, rect.y() + 7, member.conditions, _now())
        return [(QRect(rect.x() + 8, rect.y() + 2, 60, rect.height() - 4), member.species_id)]


# ---------------------------------------------------------------- 努力值
class EffortPage(_GuidePage):
    title = PAGE_TITLES["effort"]

    def __init__(self, database, navigate, parent: QWidget | None = None) -> None:
        super().__init__(database, navigate, parent)
        self.stat = "hp"
        stats = QWidget()
        stats_row = QHBoxLayout(stats)
        stats_row.setContentsMargins(0, 0, 0, 0)
        stats_row.setSpacing(4)
        self.stat_group = QButtonGroup(stats)
        self.stat_group.setExclusive(True)
        for index, key in enumerate(STAT_LABELS):
            button = StatToggle(key)
            button.setChecked(index == 0)
            self.stat_group.addButton(button, index)
            stats_row.addWidget(button)
        stats_row.addStretch(1)
        self.stat_group.idClicked.connect(self._stat_changed)

        filters = QWidget()
        flow = FlowLayout(filters, spacing=8)
        self.entry.setPlaceholderText("搜索精灵或地点…")
        flow.addWidget(_field("搜索", self.entry), 1)
        self._add_combo(flow, "region", "地区", self._regions(), 86)
        self._add_combo(flow, "season", "季节", SEASONS, 86)
        self._add_combo(flow, "period", "时段", ("全部时段", *PERIOD_KEYS), 86)
        self._add_combo(flow, "quantity", "数量", ("全部群怪", "3只", "5只"), 86)
        clear = QPushButton("清空筛选")
        clear.clicked.connect(self.reset)
        flow.addWidget(clear)
        hint = _label("纯点：该地点在亮格对应的季节／时段里，所有群怪都只给这一项努力值。按每群可得努力值从高到低排列；点精灵图标查看图鉴。",
                      tone="muted", wrap=True)
        self.root.addWidget(window_frame("选择努力项", stats, filters, hint))

        self.spots_list = CardList(self._measure_spot, self._paint_spot, selectable=False, gap=6,
                                   empty_text="没有符合条件的纯点；请清空关键词或放宽地区、季节、时段筛选。")
        self.spots_list.targetClicked.connect(lambda identifier: self.navigate("pokedex", identifier))
        self.root.addWidget(window_frame("纯点地点", _scroll(self.spots_list)), 1)
        self.refresh()

    def _stat_changed(self, index: int) -> None:
        self.stat = list(STAT_LABELS)[index]
        self.refresh()

    def refresh(self) -> None:
        self._refresh_timer.stop()
        spots = dex_data.effort_spots(self.database, self.stat, self.entry.text(), region=self._value("region"),
                                      season=self._value("season"), period=self._value("period"), quantity=self._value("quantity"))
        species = {member.species_id for spot in spots for member in spot.members}
        self.count.setText(f"{STAT_LABELS[self.stat]} · {len(spots)} 个纯点 · {len(species)} 种精灵")
        self.spots_list.set_items(spots)

    def focus_species(self, species_id: int) -> None:
        self.reset()
        record = self.database.by_id.get(species_id)
        if record is not None:
            self.entry.setText(record["name"])
            self.refresh()

    def _member_layout(self, spot, width: int) -> list[tuple[int, int, int, object]]:
        """(x, y, w, member) relative to the members area."""
        metrics = QFontMetrics(pixel_font())
        positions, x, y = [], 0, 0
        for member in spot.members:
            label = self._member_label(member)
            w = ICON + 6 + max(metrics.horizontalAdvance(member.name), metrics.horizontalAdvance(label)) + 10
            if x and x + w > width:
                x, y = 0, y + ICON + 4
            positions.append((x, y, w, member))
            x += w + 6
        return positions

    @staticmethod
    def _member_label(member) -> str:
        return f"{_quantity_text(member.quantities)} · " + "/".join(f"+{total}" for total in member.totals) + f" · {member.level}"

    def _members_width(self, width: int) -> int:
        return max(120, width - 92 - CONDITION_GRID.width() - 24)

    def _measure_spot(self, spot, width: int) -> int:
        positions = self._member_layout(spot, self._members_width(width))
        rows_h = (positions[-1][1] + ICON) if positions else ICON
        return max(70, 6 + CHIP_H + 4 + rows_h + 8)

    def _paint_spot(self, painter, rect, spot, selected, hovered):
        color = QColor(STAT_COLORS[self.stat])
        draw_frame(painter, rect, selected=selected, hovered=hovered)
        badge = QRect(rect.x() + 8, rect.y() + 8, 76, 54)
        draw_block(painter, badge, color, color.darker(150))
        big = pixel_font(24)
        painter.setFont(big)
        best, low = spot.best, spot.lowest
        _text(painter, QRect(badge.x(), badge.y() + 4, badge.width(), 26), f"+{best}", INK, Qt.AlignmentFlag.AlignCenter)
        painter.setFont(pixel_font())
        _text(painter, QRect(badge.x(), badge.y() + 32, badge.width(), 16),
              f"{STAT_LABELS[self.stat]}/群" if best == low else f"最低 +{low}", INK, Qt.AlignmentFlag.AlignCenter)
        grid_x = rect.right() - CONDITION_GRID.width() - 10
        x, y = rect.x() + 92, rect.y() + 6
        x += draw_chip(painter, x, y, spot.region, REGION_COLORS.get(spot.region, "#A8A8B0")) + 6
        x += draw_chip(painter, x, y, spot.method, METHOD_COLORS.get(spot.method, "#A8A8B0")) + 6
        _text(painter, QRect(x, y, grid_x - x - 8, CHIP_H), spot.location)
        draw_condition_grid(painter, grid_x, rect.y() + 6, spot.conditions, _now())
        draw_now_mark(painter, rect, None, 0, spot.conditions, _now())
        area_x, area_y = rect.x() + 92, rect.y() + 6 + CHIP_H + 4
        hits = []
        sprites = shared_sprites()
        for mx, my, mw, member in self._member_layout(spot, self._members_width(rect.width())):
            record = self.database.by_id[member.species_id]
            box = QRect(area_x + mx, area_y + my, mw, ICON)
            center = QPoint(box.x() + ICON // 2, box.center().y())
            draw_backdrop(painter, center, ICON // 2 - 1, _type_color(record))
            sprites.draw(painter, center, member.species_id, ICON - 2, max_scale=1)
            _text(painter, QRect(box.x() + ICON + 6, box.y() + 1, mw - ICON - 6, 16), member.name)
            _text(painter, QRect(box.x() + ICON + 6, box.y() + 17, mw - ICON - 6, 16), self._member_label(member), INK_BLUE)
            hits.append((QRect(box.x(), box.y(), ICON, ICON), member.species_id))
        return hits


PAGES = {"pokedex": PokedexPage, "hordes": HordePage, "effort": EffortPage}


class QtGuideWorkspace(QWidget):
    def __init__(self, parent, navigate) -> None:
        super().__init__(parent)
        self.navigate = navigate
        self.pages: dict[str, _GuidePage] = {}
        self.database = None
        self.mode = "hordes"
        self.pending_species = None
        self.result_queue = queue.Queue()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 12)
        self.clock_label = _label("", tone="info", wrap=True)
        outer.addWidget(self.clock_label)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        # One game minute is 15 real seconds.
        self.clock_timer = QTimer(self)
        self.clock_timer.setInterval(15_000)
        self.clock_timer.timeout.connect(self.update_clock)
        self.clock_timer.start()
        self.update_clock()
        self.loading = _label("正在读取本地查询资料…", tone="info", wrap=True)
        self.loading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.loading)
        threading.Thread(target=self._load, daemon=True).start()
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(60)
        self.poll_timer.timeout.connect(self._poll)
        self.poll_timer.start()

    def update_clock(self, now=None) -> None:
        clock = game_clock(now)
        self.clock_label.setText(
            clock.summary() + "\n按服务器 UTC 时间推算（现实 1 小时＝游戏 4 小时，季节按月轮换；闪光大赛等活动期间季节可能加快）。"
            "分布卡片的小方格里，红框是当前季节和时段；灰掉的卡片现在遇不到。")
        if clock.key != _game_now["key"]:
            _game_now["key"] = clock.key
            for page in self.pages.values():
                for view in page.findChildren(QWidget):
                    if isinstance(view, (CardGrid, CardList)):
                        view.update()

    def _load(self) -> None:
        try:
            self.result_queue.put((get_guide_database(), None))
        except Exception as error:  # noqa: BLE001 - shown to the user, other features keep working
            self.result_queue.put((None, error))

    def _poll(self) -> None:
        try:
            self.database, error = self.result_queue.get_nowait()
        except queue.Empty:
            return
        self.poll_timer.stop()
        if error:
            self.loading.setText(f"本地资料读取失败：{error}\n请使用完整发行包。库存与孵蛋功能不受影响。")
            return
        self.show(self.mode, self.pending_species)

    def show(self, mode: str | None = None, species_id: int | None = None) -> None:
        if mode is None:
            super().show()
            return
        self.mode = mode
        self.pending_species = species_id
        if self.database is None:
            return
        if mode not in self.pages:
            page = PAGES[mode](self.database, self.navigate)
            self.pages[mode] = page
            self.stack.addWidget(page)
        page = self.pages[mode]
        self.stack.setCurrentWidget(page)
        if species_id is not None:
            page.focus_species(species_id)
            self.pending_species = None
        page.entry.setFocus()

    def destroy(self) -> None:
        self.poll_timer.stop()
        self.clock_timer.stop()
        for page in self.pages.values():
            page.destroy()
