# Tutorial screenshots for the 导入ZIP flow (unmarked) plus widget rectangles for callouts.
# Uses the real dump.zip from GAME_DUMP against a sandboxed demo inventory.
import json
import os
from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QPushButton, QSpinBox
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


def rect(widget, ref):
    top = widget.mapTo(ref, QPoint(0, 0))
    return [top.x(), top.y(), top.x() + widget.width(), top.y() + widget.height()]


def union(*boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


geometry = {"inventory_button": rect(app.inventory_game_import_button, window)}
window.grab().save(str(OUT / "tut_inventory.png"))

app.import_game_dump()
dialog = next(w for w in QApplication.topLevelWidgets()
              if isinstance(w, ChildWindow) and w.windowTitle() == "导入ZIP" and w.isVisible())
for _ in range(3):
    qapp.processEvents()
spins = dialog.findChildren(QSpinBox)
geometry.update(
    dialog_account=rect(dialog.findChildren(QComboBox)[0], dialog),
    dialog_pages=union(*(rect(s, dialog) for s in spins)),
    dialog_pages_frame=rect(spins[0].parentWidget(), dialog),
    dialog_checks=union(*(rect(c, dialog) for c in dialog.findChildren(QCheckBox))),
    dialog_import=rect(next(b for b in dialog.findChildren(QPushButton) if b.text() == "导入"), dialog),
)
dialog.grab().save(str(OUT / "tut_dialog.png"))
(OUT / "tut_geometry.json").write_text(json.dumps(geometry), encoding="utf-8")
print("geometry", geometry, flush=True)
