# Tutorial screenshots for the 导入ZIP flow: inventory page with the button highlighted,
# then the import preview window (real dump.zip via GAME_DUMP env var, sandboxed inventory).
import os
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QPushButton
from qt_ui import compat
from qt_ui.app_dialogs import ChildWindow
from models import Monster
from storage import save_inventory

path = os.environ["GAME_DUMP"]

demo = ["风妖精", "耿鬼", "猫老大", "皮卡丘", "伊布", "迷你龙", "鲤鱼王", "百变怪", "卡比兽", "飞天螳螂", "小火龙", "杰尼龟"]
app.inventory = [
    Monster(id=f"demo{i}", account="演示角色", page=str(i // 10 + 1), slot=str(i % 10 + 1), species=name,
            ivs=[31, 31, 30, 31, 31, 31], nature="胆小", gender="F" if i % 2 else "M")
    for i, name in enumerate(demo)
]
app.accounts = ["演示角色"]
save_inventory(app.inventory)

compat.filedialog.askopenfilename = classmethod(lambda cls, **kw: str(path))
app._select_workspace_mode("inventory")
app.refresh_inventory_tree()
for _ in range(3):
    qapp.processEvents()


def mark(pixmap, widget, ref_widget):
    top = widget.mapTo(ref_widget, QPoint(0, 0))
    rect = QRect(top, widget.size()).adjusted(-5, -5, 5, 5)
    painter = QPainter(pixmap)
    pen = QPen(QColor(220, 40, 30))
    pen.setWidth(6)
    painter.setPen(pen)
    painter.drawRect(rect)
    painter.end()


pm = window.grab()
mark(pm, app.inventory_game_import_button, window)
pm.save(str(OUT / "tut_inventory.png"))
print("shot tut_inventory", flush=True)

app.import_game_dump()
dialogs = [w for w in QApplication.topLevelWidgets()
           if isinstance(w, ChildWindow) and w.windowTitle() == "导入ZIP" and w.isVisible()]
assert len(dialogs) == 1, dialogs
dialog = dialogs[0]
for _ in range(3):
    qapp.processEvents()
pm = dialog.grab()
for button in dialog.findChildren(QPushButton):
    if button.text() == "导入":
        mark(pm, button, dialog)
pm.save(str(OUT / "tut_dialog.png"))
print("shot tut_dialog", dialog.size(), flush=True)
