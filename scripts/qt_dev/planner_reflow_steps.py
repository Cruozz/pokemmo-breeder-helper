# Planner reflow probe: synthetic plan on the planner page at several window widths.
# Asserts every visible button/combo/label inside the planner scroll area fits within the
# viewport width, screenshots 700/1100 collapsed+expanded, and crops a value-tile card.
import random
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QComboBox, QGraphicsSimpleTextItem, QGraphicsTextItem, QLabel, QPushButton, QWidget
from chain_planner import find_chain_candidates
from execution import build_execution_plan
from mind_map import MindMapNode
from models import Monster

rng = random.Random(7)
species = [("飞天螳螂", 123), ("凯罗斯", 127), ("圆丝蛛", 167), ("阿利多斯", 168), ("赫拉克罗斯", 214)]
natures = ["固执", "爽朗", "胆小", "开朗", "大胆", ""]
stock = []
for index in range(14):
    name, _sid = species[index % len(species)]
    ivs = [None] * 6
    for stat in rng.sample([0, 1, 2, 4, 5], 1 if index % 3 else 2):
        ivs[stat] = 31
    stock.append(Monster(id=f"m{index}", species=name, gender="F" if index % 2 else "M", nature=rng.choice(natures),
                         ivs=ivs, egg_groups=["虫"], account=("示例主号", "示例小号")[index % 2],
                         page=str(1 + index // 6), slot=str(1 + index % 6)))
candidates, _missing = find_chain_candidates(stock, "飞天螳螂", "", "固执", [31, 31, 31, None, 31, 31], ["虫"], max_results=1)
assert candidates, "no synthetic candidate"
app.inventory = stock
plan = build_execution_plan(candidates[0])
app.active_plan = plan
app.plan_view_mode = "active"
app.displayed_plan_id = plan.id
app._select_workspace_mode("planner")
app._render_plan_tree(None)
mmap = app.plan_map.map

area = app.workspace_stack.currentWidget()
page = area.widget()
viewport = area.viewport()


def check_width(width: int, collapsed: bool) -> list[str]:
    app._set_planner_details_collapsed(collapsed)
    window.setFixedSize(width, 860)
    qapp.processEvents()
    for _ in range(3):
        qapp.processEvents()
    vp_w = viewport.width()
    offenders = []
    seen = 0
    for widget in page.findChildren(QWidget):
        if not isinstance(widget, (QPushButton, QComboBox, QLabel)):
            continue
        if not widget.isVisibleTo(page):
            continue
        if widget.width() <= 0 or widget.height() <= 0:
            offenders.append(f"{type(widget).__name__} {widget.text()[:20]!r} size {widget.width()}x{widget.height()}")
            continue
        right = widget.mapTo(viewport, QPoint(widget.width(), 0)).x()
        if right > vp_w + 1:
            offenders.append(f"{type(widget).__name__} {widget.text()[:20]!r} right={right} vp={vp_w}")
        else:
            seen += 1
    state = "collapsed" if collapsed else "expanded"
    print(f"{width}px {state}: viewport {vp_w}, checked {seen} widgets, offenders {len(offenders)}", flush=True)
    for line in offenders[:10]:
        print("   OVER:", line, flush=True)
    return offenders


all_offenders = []
for width in (700, 900, 1100, 1400):
    for collapsed in (True, False):
        all_offenders += [f"{width}/{'c' if collapsed else 'e'}: {o}" for o in check_width(width, collapsed)]
        if width in (700, 1100):
            area.ensureWidgetVisible(app.planner_actions, 0, 0)
            qapp.processEvents()
            shot(f"reflow-{width}-{'collapsed' if collapsed else 'expanded'}")
assert not all_offenders, f"{len(all_offenders)} overflowing widgets"

# ---- value tiles: step card "4V" + 悠闲 + 锁定, leaf with 性格未知 ----
leaf = MindMapNode(
    key="v-leaf", title="圆丝蛛", species_name="圆丝蛛", kind="inventory",
    iv_text="1V", iv_values=("X", "31", "X", "X", "X", "X"), gender="F",
    route_role="iv", location="示例主号 1-2", nature="性格未知", held_item="攻击护腕",
)
step = MindMapNode(
    key="v-step", title="4V 凯罗斯", species_name="凯罗斯", kind="current",
    step_number=1, iv_text="4V", iv_values=("31", "31", "X", "31", "X", "31"),
    gender="M", route_role="maternal", nature="悠闲", nature_text="性格：锁定",
    held_item="不变之石", children=[leaf],
)
window.setFixedSize(1100, 860)
mmap.set_root(step)
mmap.set_zoom(1.0)
mmap._center_on_root()
qapp.processEvents()

canvas = mmap.canvas
label = lambda item: item.text() if isinstance(item, QGraphicsSimpleTextItem) else item.toPlainText()
card_rect = canvas._items[canvas.find_withtag("card:v-step")[0]].sceneBoundingRect()
texts = {label(canvas._items[i]) for i in canvas.find_withtag("node:v-step")
         if isinstance(canvas._items[i], (QGraphicsTextItem, QGraphicsSimpleTextItem))}
for wanted in ("31", "X", "悠闲", "锁定"):
    assert wanted in texts, f"missing {wanted!r} on step card: {sorted(texts)}"
leaf_texts = {label(canvas._items[i]) for i in canvas.find_withtag("node:v-leaf")
              if isinstance(canvas._items[i], (QGraphicsTextItem, QGraphicsSimpleTextItem))}
assert "性格未知" in leaf_texts, f"missing nature tag on leaf: {sorted(leaf_texts)}"
view_rect = canvas.mapFromScene(card_rect.adjusted(-6, -26, 6, 6)).boundingRect()
canvas.viewport().grab().copy(view_rect.intersected(canvas.viewport().rect())).save(str(OUT / "newmap-values.png"))
print("value tiles ok:", sorted(texts), flush=True)

app._render_plan_tree(None)  # leave the map on the real plan
print("PROBE-STEPS OK", flush=True)
