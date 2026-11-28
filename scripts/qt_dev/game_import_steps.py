# Game-export import probe: synthetic dump.zip + sandbox inventory, opens the import window,
# checks the plan summary, imports with "replace conflicts", and screenshots the window and inventory.
# Set GAME_DUMP to a real dump.zip to preview it against an empty sandbox inventory instead.
import os
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton, QSpinBox
from qt_ui import compat
from qt_ui.app_dialogs import ChildWindow
from models import Monster
from storage import load_inventory, save_inventory
from test_game_dump import game_monster, write_dump

real = os.environ.get("GAME_DUMP", "")
if real:
    path = real
else:
    path = write_dump(str(OUT), {"pc": [
        game_monster("1", 120, 547, "风妖精'草", "29/23/29/31/31/31", alpha=True, hidden_ability=True),
        game_monster("2", 121, 94, "耿鬼'幽毒", "31/31/0/18/25/19", particles=[{"particle_string_id": 10841, "particle_name": "灵棺"}]),
        game_monster("3", 122, 53, "猫老大'普", "1/2/3/4/5/6", form_id=1, form_name="忍者(Ninja)"),
        game_monster("4", 185, 25, "皮卡丘'电", "7/7/7/7/7/7"),
    ], "accountPC": [], "battleBox": {}, "party": []})
    app.inventory = [
        Monster(id="ocr", account="角色甲", page="3", slot="1", species="风妖精", ivs=[29, 23, 29, 31, 31, 31], moves=["剧毒", "顺凤"]),
        Monster(id="occupant", account="角色甲", page="3", slot="3", species="皮卡丘", ivs=[0] * 6),
        Monster(id="gone", account="角色甲", page="4", slot="1", species="伊布", ivs=[2] * 6),
    ]
    app.accounts = ["角色甲", "角色乙"]
    save_inventory(app.inventory)

starts = []
compat.filedialog.askopenfilename = classmethod(lambda cls, **kw: starts.append(kw.get("initialdir")) or str(path))
app._select_workspace_mode("inventory")
qapp.processEvents()
button = app.inventory_game_import_button
assert button.isVisible() and button.geometry().right() <= button.parentWidget().width(), "import button clipped"
shot("game_import_inventory_before")

app.import_game_dump()
dialogs = [w for w in QApplication.topLevelWidgets() if isinstance(w, ChildWindow) and w.windowTitle() == "导入ZIP" and w.isVisible()]
assert len(dialogs) == 1, dialogs
dialog = dialogs[0]
for _ in range(3):
    qapp.processEvents()
dialog.grab().save(str(OUT / "game_import_dialog.png"))
labels = [w.text() for w in dialog.findChildren(QLabel) if "资料一致" in w.text()]
print("summary:", labels)
if not real:
    assert labels and "更新 1" in labels[0] and "新增 2" in labels[0] and "仓位冲突 1" in labels[0] and "游戏中已不在 1" in labels[0], labels
    spins = dialog.findChildren(QSpinBox)
    importer = next(b for b in dialog.findChildren(QPushButton) if b.text() == "导入")
    assert [spin.value() for spin in spins] == [3, 4], [spin.value() for spin in spins]
    spins[1].setValue(3)
    assert not importer.isEnabled(), "repeated page must block import"
    spins[1].setValue(6)
    assert importer.isEnabled()
    summary = next(w.text() for w in dialog.findChildren(QLabel) if "资料一致" in w.text())
    assert "新增 2" in summary, summary
    dialog.grab().save(str(OUT / "game_import_dialog_pages.png"))
    checks = dialog.findChildren(QCheckBox)
    checks[0].setChecked(True)
    compat.messagebox.askyesno = classmethod(lambda cls, title="", message="", **k: print(f"[ask] {title}: {message} -> yes", flush=True) or True)
    next(b for b in dialog.findChildren(QPushButton) if b.text() == "导入").click()
    qapp.processEvents()
    stored = {item.id: item for item in load_inventory()}
    assert "occupant" not in stored and "gone" in stored, sorted(stored)
    assert stored["ocr"].moves == ["剧毒", "顺风"] and stored["ocr"].game_object_id == "1", stored["ocr"]
    assert sorted(item.species for item in stored.values()) == sorted(["风妖精", "耿鬼", "猫老大", "伊布", "皮卡丘"])
    assert next(item for item in stored.values() if item.species == "皮卡丘").position_label == "6-1,6"
    assert not dialog.isVisible()
    print("status:", app.status_var.get())
    compat.filedialog.askopenfilename = classmethod(lambda cls, **kw: starts.append(kw.get("initialdir")) or "")
    app.import_game_dump()
    assert starts[-1] == str(Path(path)), starts
    shot("game_import_inventory_after")
