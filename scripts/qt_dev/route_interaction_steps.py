# Route view interaction probe (synthetic data, no user inventory). Run through run_limited.py + probe.py.
# Checks that the route section is one screen tall (text steps can no longer be squeezed away),
# left-drag pans even when it starts on a card, a still click still selects, a double click on a
# checkbox activates only once, the wheel scrolls (page first, then the map) and Ctrl+wheel zooms.
import random
import time

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QRadioButton

from chain_planner import find_chain_candidates
from execution import build_execution_plan
from models import Monster

rng = random.Random(7)
species = ["飞天螳螂", "凯罗斯", "圆丝蛛", "阿利多斯", "赫拉克罗斯"]
stock = []
for index in range(24):
    ivs = [None] * 6
    for stat in rng.sample([0, 1, 2, 4, 5], 1 if index % 3 else 2):
        ivs[stat] = 31
    stock.append(Monster(id=f"m{index}", species=species[index % 5], gender="F" if index % 2 else "M", nature="固执",
                         ivs=ivs, egg_groups=["虫"], account="示例", page="1", slot=str(1 + index)))
candidates, _ = find_chain_candidates(stock, "飞天螳螂", "F", "", [31, 31, 31, None, 31, 31], ["虫"], max_results=1)
assert candidates, "no synthetic candidate"
app.inventory = stock
app.current_candidates = candidates
app.active_plan = None
app.plan_view_mode = "proposal"
app._select_workspace_mode("planner")
window.setFixedSize(866, 1000)


def pump(rounds=6):
    for _ in range(rounds):
        qapp.processEvents()
        time.sleep(0.01)


def mouse(widget, kind, x, y, buttons=Qt.MouseButton.LeftButton, button=Qt.MouseButton.LeftButton, modifiers=Qt.KeyboardModifier.NoModifier):
    local = QPointF(x, y)
    QApplication.sendEvent(widget, QMouseEvent(kind, local, QPointF(widget.mapToGlobal(QPoint(int(x), int(y)))),
                                               button, buttons, modifiers))


def drag(widget, start, end, steps=8):
    mouse(widget, QEvent.Type.MouseButtonPress, *start)
    for index in range(1, steps + 1):
        x = start[0] + (end[0] - start[0]) * index / steps
        y = start[1] + (end[1] - start[1]) * index / steps
        mouse(widget, QEvent.Type.MouseMove, x, y, button=Qt.MouseButton.NoButton)
    mouse(widget, QEvent.Type.MouseButtonRelease, *end, buttons=Qt.MouseButton.NoButton)
    pump(2)


def wheel(widget, x, y, delta, modifiers=Qt.KeyboardModifier.NoModifier):
    local = QPointF(x, y)
    QApplication.sendEvent(widget, QWheelEvent(local, QPointF(widget.mapToGlobal(QPoint(int(x), int(y)))), QPoint(0, 0),
                                               QPoint(0, delta), Qt.MouseButton.NoButton, modifiers,
                                               Qt.ScrollPhase.NoScrollPhase, False))
    pump(2)


def card_center(mmap, key):
    rect = mmap.canvas._items[mmap.canvas.find_withtag(f"card:{key}")[0]].sceneBoundingRect()
    return mmap.canvas.mapFromScene(rect.center())


app._render_plan_tree(candidates[0])
pump()
rv = app.plan_map
mmap = rv.map
canvas = mmap.canvas
area = app.workspace_stack.currentWidget()
route_frame = rv.parentWidget()
while route_frame is not None and route_frame.parentWidget() is not area.widget():
    route_frame = route_frame.parentWidget()
assert route_frame is not None
expected = max(520, area.viewport().height() - 20)
assert route_frame.height() == expected, (route_frame.height(), expected)
print("route section height", route_frame.height(), "of viewport", area.viewport().height(), flush=True)


def assert_compact_rows(tag):
    # FlowLayout's worst-case minimum used to stretch the page and spread every row apart.
    layout = area.widget().layout()
    for index in range(layout.count()):
        widget = layout.itemAt(index).widget()
        if widget is None or not widget.isVisible() or widget is route_frame or not widget.hasHeightForWidth():
            continue
        wanted = widget.heightForWidth(widget.width())
        assert abs(widget.height() - wanted) <= 2, (tag, type(widget).__name__, widget.height(), wanted)
    print(f"{tag}: rows at content height, page {area.widget().height()}", flush=True)


for collapsed in (True, False):
    if app.planner_form.isVisible() == collapsed:
        app._toggle_planner_details()
    pump()
    assert_compact_rows("collapsed form" if collapsed else "expanded form")
if app.planner_form.isVisible():
    app._toggle_planner_details()
pump()

# Wheel over the half-visible map scrolls the page until the map is fully on screen, then the map.
page_bar, map_bar = area.verticalScrollBar(), canvas.verticalScrollBar()
page_bar.setValue(0)
map_bar.setValue(0)
pump()
vp = canvas.viewport()
for _ in range(80):
    wheel(vp, 200, 100, -120)
    if map_bar.value() > 0:
        break
bottom = canvas.mapTo(area.viewport(), QPoint(0, canvas.height())).y()
assert bottom <= area.viewport().height(), (bottom, area.viewport().height())
assert map_bar.value() > 0, "wheel never reached the map"
while map_bar.value() < map_bar.maximum():
    wheel(vp, 200, 100, -120)
page_before = page_bar.value()
wheel(vp, 200, 100, -120)
assert page_bar.value() > page_before or page_bar.value() == page_bar.maximum(), "end of map did not hand over to the page"
print("wheel: page", page_bar.value(), "then map", map_bar.value(), flush=True)
map_bar.setValue(0)
pump()

# Ctrl+wheel zooms around the pointer; plain wheel does not zoom.
zoom = mmap.zoom
started = time.perf_counter()
wheel(vp, 200, 100, 120, Qt.KeyboardModifier.ControlModifier)
zoom_ms = (time.perf_counter() - started) * 1000
assert mmap.zoom > zoom, (zoom, mmap.zoom)
wheel(vp, 200, 100, -120, Qt.KeyboardModifier.ControlModifier)
assert abs(mmap.zoom - zoom) < 1e-9
print(f"ctrl+wheel zoom ok ({zoom_ms:.0f} ms per step)", flush=True)

# A drag that starts on a card pans and does not select; a still click selects.
leaf = next(node for node in mmap.nodes_by_key.values() if node.kind == "inventory")
mmap.canvas.centerOn(*[value for value in (mmap.positions[leaf.key][0] + 140, mmap.positions[leaf.key][1] + 37)])
pump()
mmap.selected_key = ""
start = card_center(mmap, leaf.key)
h0, v0 = canvas.horizontalScrollBar().value(), canvas.verticalScrollBar().value()
drag(vp, (start.x(), start.y()), (start.x() - 120, start.y() - 90))
moved = (canvas.horizontalScrollBar().value() - h0, canvas.verticalScrollBar().value() - v0)
assert moved[0] > 0 or moved[1] > 0, moved
assert mmap.selected_key == "", mmap.selected_key
print("drag on card pans", moved, flush=True)
point = card_center(mmap, leaf.key)
drag(vp, (point.x(), point.y()), (point.x() + 1, point.y()), steps=1)
assert mmap.selected_key == leaf.key, mmap.selected_key
print("still click selects", flush=True)

# Double click on an executable step checkbox activates it exactly once.
plan = build_execution_plan(candidates[0])
app.active_plan = plan
app.plan_view_mode = "active"
app.displayed_plan_id = plan.id
app._render_plan_tree(None)
pump()
calls = []
mmap.on_step_activate = lambda number: calls.append(number)
ready = next(node for node in mmap.nodes_by_key.values() if node.step_number is not None and node.actionable)
box = mmap.canvas._items[mmap.canvas.find_withtag(f"check:{ready.key}")[0]].sceneBoundingRect()
mmap.canvas.centerOn(box.center())
pump()
point = mmap.canvas.mapFromScene(box.center())
mouse(vp, QEvent.Type.MouseButtonPress, point.x(), point.y())
mouse(vp, QEvent.Type.MouseButtonRelease, point.x(), point.y(), buttons=Qt.MouseButton.NoButton)
mouse(vp, QEvent.Type.MouseButtonDblClick, point.x(), point.y())
mouse(vp, QEvent.Type.MouseButtonRelease, point.x(), point.y(), buttons=Qt.MouseButton.NoButton)
pump()
assert calls == [ready.step_number], calls
print("double click activates once", flush=True)

# Text steps keep their height with the full form, advanced rules and a long report above.
if not app.planner_form.isVisible():
    app._toggle_planner_details()
if not app.planner_rules_frame.isVisible():
    app._toggle_planner_rules()
app.plan_purchase_var.set("\n".join(f"第 {i} 行很长的规划说明。" for i in range(40)))
next(r for r in rv.findChildren(QRadioButton) if r.text() == "文字步骤").click()
pump(10)
tv = rv.text
assert tv.canvas.viewport().height() >= 360, tv.canvas.viewport().size()
assert tv.steps and len(tv.canvas._items) > 50, (len(tv.steps), len(tv.canvas._items))
assert route_frame.height() == max(520, area.viewport().height() - 20)
print("text steps", len(tv.steps), "items", len(tv.canvas._items), "viewport", tv.canvas.viewport().size().toTuple(), flush=True)

# Kanban: drag scrolls the board, a still click on 孵出并核销 activates once (on release).
tcalls = []
tv.on_step_activate = lambda number: tcalls.append(number)
tvp = tv.canvas.viewport()
page_bar.setValue(page_bar.maximum())
pump()
tv.canvas.verticalScrollBar().setValue(0)
drag(tvp, (300, 300), (300, 120))
assert tv.canvas.verticalScrollBar().value() > 0, "kanban drag did not scroll"
tv.canvas.verticalScrollBar().setValue(0)
pump()
button = next(i for i in tv.canvas._items if any(tag.startswith("activate:") for tag in tv.canvas._tags[i]))
center = tv.canvas.mapFromScene(tv.canvas._items[button].sceneBoundingRect().center())
assert tvp.rect().contains(center), center
mouse(tvp, QEvent.Type.MouseButtonPress, center.x(), center.y())
assert not tcalls, "activated on press"
mouse(tvp, QEvent.Type.MouseButtonRelease, center.x(), center.y(), buttons=Qt.MouseButton.NoButton)
pump()
assert len(tcalls) == 1, tcalls
print("kanban drag scrolls, button activates on release", flush=True)
shot("route-interaction")
print("PROBE-STEPS OK", flush=True)
