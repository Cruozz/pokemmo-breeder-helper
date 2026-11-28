# Pixel Pokédex / horde / EV pages: screenshots and layout checks at several window sizes.
#   .\.runtime\python312\python.exe scripts\qt_dev\run_limited.py --timeout 60 -- .\.runtime\python312\python.exe scripts\qt_dev\probe.py scripts\qt_dev\dex_pages_steps.py
import time

from PySide6.QtWidgets import QWidget


def settle(rounds=12):
    for _ in range(rounds):
        qapp.processEvents()
        time.sleep(0.01)


def open_mode(mode):
    app._select_workspace_mode(mode)
    for _ in range(300):
        qapp.processEvents()
        time.sleep(0.02)
        workspace = app.guide_workspace
        if workspace is not None and workspace.database is not None and mode in workspace.pages:
            break
    settle()
    return app.guide_workspace.pages[mode]


def check_fits(name):
    """Every visible widget of the current page must stay inside the window horizontally."""
    page = app.guide_workspace.stack.currentWidget()
    overflow = []
    for widget in page.findChildren(QWidget):
        if not widget.isVisible() or widget.width() <= 0:
            continue
        right = widget.mapTo(window, widget.rect().topRight()).x()
        if right > window.width() + 1:
            overflow.append((type(widget).__name__, widget.objectName(), right))
    print(f"[fit] {name}: {'ok' if not overflow else overflow[:5]}", flush=True)


dex = open_mode("pokedex")
shot("dex-list")
check_fits("dex 1100")
dex.select_species(6)
settle()
shot("dex-charizard")
dex.detail_scroll.verticalScrollBar().setValue(520)
settle()
shot("dex-charizard-lower")
dex.detail_scroll.verticalScrollBar().setValue(dex.detail_scroll.verticalScrollBar().maximum())
settle()
shot("dex-charizard-bottom")
dex.select_species(133)
settle()
dex.detail_scroll.verticalScrollBar().setValue(560)
settle()
shot("dex-eevee-evolution")
dex.type_buttons["WATER"].click()
dex.type_buttons["FLYING"].click()
settle()
shot("dex-filter-water-flying")
print("water+flying:", [record["name"] for record in dex.records], flush=True)
dex.reset()

app._navigate_guide("hordes", 10)
settle()
hordes = app.guide_workspace.pages["hordes"]
shot("hordes-species")
check_fits("hordes 1100")
hordes.view_group.button(1).click()
settle()
shot("hordes-location")
hordes.entry.setText("常磐森林")
hordes.refresh()
settle()
shot("hordes-location-search")

effort = open_mode("effort")
shot("effort-hp")
check_fits("effort 1100")
effort.stat_group.button(4).click()
settle()
shot("effort-spdef")

# ---- interactions ----
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

dex = open_mode("pokedex")
dex.reset()
settle()
QTest.mouseClick(dex.grid, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, dex.grid.cell_rect(2).center())
settle()
assert dex.selected["id"] == 3, dex.selected["id"]
QTest.keyClick(dex.grid, Qt.Key.Key_Right)
settle()
assert dex.selected["id"] == 4, dex.selected["id"]
QTest.keyClick(dex.grid, Qt.Key.Key_Down)
settle()
assert dex.selected["id"] == 4 + dex.grid.columns, (dex.selected["id"], dex.grid.columns)
dex.evolution.speciesClicked.emit(6)
settle()
assert dex.selected["id"] == 6
for key in ("FIRE", "FLYING", "DRAGON"):
    dex.type_buttons[key].click()
settle()
assert dex.type_order == ["FLYING", "DRAGON"], dex.type_order
assert not dex.type_buttons["FIRE"].isChecked()
print("dragon+flying:", [record["name"] for record in dex.records], flush=True)
dex.reset()
started = time.perf_counter()
dex.entry.setText("龙")
dex.refresh()
print(f"[time] dex refresh {1000 * (time.perf_counter() - started):.1f} ms, {len(dex.records)} results", flush=True)
dex.reset()

app._navigate_guide("hordes", 16)
settle()
hordes = app.guide_workspace.pages["hordes"]
assert hordes.view == 0 and hordes.selected_species == 16
companion = next(spot.companions[0] for spot in hordes.species_spots.items if spot.companions)
hordes.species_spots.targetClicked.emit(companion)
settle()
assert hordes.selected_species == companion
started = time.perf_counter()
hordes.refresh()
print(f"[time] horde species refresh {1000 * (time.perf_counter() - started):.1f} ms", flush=True)
hordes.view_group.button(1).click()
settle()
started = time.perf_counter()
hordes.refresh()
print(f"[time] horde location refresh {1000 * (time.perf_counter() - started):.1f} ms, {len(hordes.spots)} spots", flush=True)
QTest.keyClick(hordes.location_list, Qt.Key.Key_Down)
settle()
assert hordes.location_list.current == 1
member = hordes.members.items[0].species_id
hordes.members.targetClicked.emit(member)
settle()
assert hordes.view == 0 and hordes.selected_species == member

effort = open_mode("effort")
effort.stat_group.button(5).click()
settle()
started = time.perf_counter()
effort.refresh()
print(f"[time] effort refresh {1000 * (time.perf_counter() - started):.1f} ms", flush=True)
target = effort.spots_list.items[0].members[0].species_id
effort.spots_list.targetClicked.emit(target)
settle()
assert app.guide_workspace.stack.currentWidget() is app.guide_workspace.pages["pokedex"]
assert app.guide_workspace.pages["pokedex"].selected["id"] == target
print("interactions ok", flush=True)

for width, height in ((760, 640), (1440, 900)):
    window.setFixedSize(width, height)
    settle(20)
    for mode in ("pokedex", "hordes", "effort"):
        open_mode(mode)
        settle()
        shot(f"{mode}-{width}")
        check_fits(f"{mode} {width}")
print(f"dex pages ok ({mem()} MB)", flush=True)
