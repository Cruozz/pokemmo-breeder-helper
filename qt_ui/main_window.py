"""Main window: red title bar with workspace navigation over the teal backdrop."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from storage import load_inventory, load_inventory_display_order

from .inventory_page import InventoryPage
from .theme import ASSET_DIR
from .widgets import window_frame

WORKSPACES = (("scan", "扫描素材"), ("inventory", "素材库存"), ("planner", "孵蛋规划"), ("live", "实时情报"))


def placeholder(title: str) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(12, 10, 12, 12)
    note = QLabel(f"「{title}」正在迁移到新界面。迁移完成前，请继续使用原版程序中的这一页。")
    note.setWordWrap(True)
    layout.addWidget(window_frame(title, note))
    layout.addStretch(1)
    return page


def author_page() -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(12, 10, 12, 12)
    row = QHBoxLayout()
    message = QLabel("制作不易，请作者喝杯咖啡\n量力而行，有问题请反馈。")
    row.addWidget(message, 1, Qt.AlignmentFlag.AlignTop)
    for name, caption in (("donation-wechat.png", "微信码"), ("donation-alipay.jpg", "支付宝码")):
        picture = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(str(ASSET_DIR / name))
        if not pixmap.isNull():
            picture.setPixmap(pixmap.scaledToWidth(120, Qt.TransformationMode.SmoothTransformation))
        row.addWidget(window_frame(caption, picture))
    layout.addWidget(window_frame("作者的话", row))
    layout.addStretch(1)
    return page


class MainWindow(QMainWindow):
    def __init__(self, title: str) -> None:
        super().__init__()
        self.setWindowTitle(title)
        self.resize(1100, 860)
        self.setMinimumSize(720, 560)

        root = QWidget(objectName="AppBackground")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._title_bar())
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(root)

        self.inventory_page = InventoryPage()
        self.page_index = {}
        for key, label in WORKSPACES:
            widget = self.inventory_page if key == "inventory" else placeholder(label)
            self.page_index[key] = self.pages.addWidget(widget)
        self.page_index["author"] = self.pages.addWidget(author_page())
        self.statusBar().showMessage("准备就绪")
        self.reload_inventory()
        self.select("inventory")

    def _title_bar(self) -> QWidget:
        bar = QWidget(objectName="TitleBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 6, 12, 8)
        row.setSpacing(4)
        icon = QLabel()
        pixmap = QPixmap(str(ASSET_DIR / "app-icon.png"))
        if not pixmap.isNull():
            icon.setPixmap(pixmap.scaled(28, 28, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        row.addWidget(icon)
        row.addWidget(QLabel("孵蛋助手", objectName="TitleText"))
        row.addSpacing(14)
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for key, label in (*WORKSPACES, ("author", "作者的话")):
            button = QPushButton(label, objectName="NavTab", checkable=True)
            button.clicked.connect(lambda _checked=False, k=key: self.select(k))
            self.nav.addButton(button)
            button.setProperty("workspace", key)
            if key == "author":
                row.addStretch(1)
            row.addWidget(button)
        return bar

    def select(self, key: str) -> None:
        self.pages.setCurrentIndex(self.page_index[key])
        for button in self.nav.buttons():
            button.setChecked(button.property("workspace") == key)

    def reload_inventory(self) -> None:
        monsters = load_inventory()
        self.inventory_page.set_inventory(monsters, load_inventory_display_order())
        self.statusBar().showMessage(f"已载入库存 {len(monsters)} 条")
