"""Inventory workspace: a virtual table model, so thousands of records scroll without per-row widgets."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QTableView, QVBoxLayout, QWidget

from cosmetics import particle_names
from inventory_order import inventory_in_display_order
from models import Monster

from .theme import COLORS
from .widgets import window_frame

COLUMNS = (
    ("账号", 82), ("位置（页-行,列）", 112), ("状态", 64), ("种类", 96), ("性别", 72), ("类别", 56), ("梦特", 60),
    ("性格", 60), ("个体值", 120), ("蛋组", 100), ("技能", 160), ("OCR", 52), ("粒子 / 时装", 180),
)


def monster_row(monster: Monster) -> tuple[str, ...]:
    unreviewed = monster.unreviewed_fields
    gender = "待确认（本路线无需）" if monster.gender_unconfirmed else {"F": "母", "M": "公", "N": "无性别"}.get(monster.gender, "未识别")
    cosmetics = " · ".join(part for part in (
        "时装" if monster.is_costume else "时装未填写" if "is_costume" in unreviewed else "",
        particle_names(monster.particles) if monster.particles else "带粒子" if monster.has_particles else "粒子未填写" if "has_particles" in unreviewed else "",
    ) if part)
    return (
        monster.account,
        monster.position_label or "未定位",
        "已审核" if monster.verified else "未审核",
        monster.species,
        gender,
        "头目" if monster.is_alpha else "未填写" if "is_alpha" in unreviewed else "普通",
        "已解锁" if monster.has_hidden_ability else "未填写" if "has_hidden_ability" in unreviewed else "否",
        monster.nature or "未填写",
        monster.iv_string,
        monster.group_string,
        "、".join(monster.moves),
        "" if monster.confidence is None else f"{monster.confidence:.0%}",
        cosmetics,
    )


class InventoryModel(QAbstractTableModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.monsters: list[Monster] = []
        self.rows: list[tuple[str, ...]] = []
        self.pending_brush = QColor(COLORS["warning_soft"])
        self.pending_text = QColor(COLORS["warning_text"])

    def set_inventory(self, monsters: list[Monster], display_order: list[str] | None = None) -> None:
        self.beginResetModel()
        self.monsters = list(inventory_in_display_order(monsters, display_order or []))
        self.rows = [monster_row(monster) for monster in self.monsters]
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return self.rows[index.row()][index.column()]
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignCenter
        if not self.monsters[index.row()].verified:
            if role == Qt.ItemDataRole.BackgroundRole:
                return self.pending_brush
            if role == Qt.ItemDataRole.ForegroundRole:
                return self.pending_text
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[section][0]
        return None


class InventoryFilter(QSortFilterProxyModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.query = ""
        self.status = "全部状态"
        self.kind = "全部类别"
        self.account = "全部账号"

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        model: InventoryModel = self.sourceModel()
        monster = model.monsters[row]
        if self.status == "已审核" and not monster.verified or self.status == "未审核" and monster.verified:
            return False
        if self.kind == "头目" and not monster.is_alpha or self.kind == "普通" and monster.is_alpha:
            return False
        if self.account != "全部账号" and monster.account != self.account:
            return False
        return not self.query or self.query in " ".join(model.rows[row]).lower()


class InventoryPage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.model = InventoryModel(self)
        self.proxy = InventoryFilter(self)
        self.proxy.setSourceModel(self.model)

        self.search = QLineEdit(placeholderText="搜索种类、性格、个体值、仓位、粒子…")
        self.status = QComboBox()
        self.status.addItems(("全部状态", "已审核", "未审核"))
        self.kind = QComboBox()
        self.kind.addItems(("全部类别", "普通", "头目"))
        self.account = QComboBox()
        self.summary = QLabel(objectName="Muted")
        filters = QHBoxLayout()
        filters.setSpacing(8)
        for caption, widget, stretch in (("搜索", self.search, 3), ("核对状态", self.status, 0), ("类别", self.kind, 0), ("账号", self.account, 0)):
            label = QLabel(caption, objectName="Section")
            filters.addWidget(label)
            filters.addWidget(widget, stretch)
        controls = window_frame("库存检索", filters, self.summary)

        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(26)
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        for column, (_title, width) in enumerate(COLUMNS):
            header.resizeSection(column, width)
        header.setSectionResizeMode(len(COLUMNS) - 1, QHeaderView.ResizeMode.Stretch)
        table_window = window_frame("素材库存", self.table)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(10)
        layout.addWidget(controls)
        layout.addWidget(table_window, 1)

        self.search.textChanged.connect(self._apply_filters)
        for combo in (self.status, self.kind, self.account):
            combo.currentTextChanged.connect(self._apply_filters)

    def set_inventory(self, monsters: list[Monster], display_order: list[str] | None = None) -> None:
        self.model.set_inventory(monsters, display_order)
        accounts = sorted({monster.account for monster in monsters if monster.account})
        current = self.account.currentText() or "全部账号"
        self.account.blockSignals(True)
        self.account.clear()
        self.account.addItems(("全部账号", *accounts))
        self.account.setCurrentText(current if current in accounts else "全部账号")
        self.account.blockSignals(False)
        self._apply_filters()

    def _apply_filters(self) -> None:
        self.proxy.query = self.search.text().strip().lower()
        self.proxy.status = self.status.currentText()
        self.proxy.kind = self.kind.currentText()
        self.proxy.account = self.account.currentText() or "全部账号"
        self.proxy.invalidateFilter()
        total = len(self.model.monsters)
        unverified = sum(1 for monster in self.model.monsters if not monster.verified)
        usable = sum(1 for monster in self.model.monsters if monster.planner_usable)
        self.summary.setText(f"显示 {self.proxy.rowCount()} / {total} 条 · 未审核 {unverified} · 可用 {usable}")
