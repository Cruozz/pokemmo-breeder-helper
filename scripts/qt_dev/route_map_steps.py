# Route-map probe with a synthetic inventory (no user data). Run through run_limited.py + probe.py.
# Renders the candidate preview and the active execution plan in both layouts at several
# zooms, verifies card geometry/tags/clicks/fit, and saves screenshots to %TEMP%\qt-probe.
import random
from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsSimpleTextItem, QGraphicsTextItem
from chain_planner import find_chain_candidates
from execution import build_execution_plan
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
candidates, missing = find_chain_candidates(stock, "飞天螳螂", "", "固执", [31, 31, 31, None, 31, 31], ["虫"], max_results=1)
print("candidates", len(candidates), missing[:2], flush=True)
candidate = candidates[0]
app.inventory = stock
app._select_workspace_mode("planner")
window.setFixedSize(1500, 1150)
mmap = app.plan_map.map
mmap.setMinimumHeight(900)


def check_map(tag):
    canvas = mmap.canvas
    cards = {}
    for key, node in mmap.nodes_by_key.items():
        ids = canvas.find_withtag(f"card:{key}")
        assert ids, f"{tag}: no card item for {key}"
        rect = canvas._items[ids[0]].sceneBoundingRect()
        cards[key] = rect
        pad = 6 * mmap.zoom
        extra_top = 26 * mmap.zoom if node is mmap.root_node else 0.0
        allowed = rect.adjusted(-pad, -pad - extra_top, pad, pad)
        for iid in canvas.find_withtag(f"node:{key}"):
            item = canvas._items[iid]
            if isinstance(item, (QGraphicsTextItem, QGraphicsSimpleTextItem, QGraphicsPixmapItem)):
                r = item.sceneBoundingRect()
                assert allowed.contains(r), f"{tag}: {type(item).__name__} of {key} escapes card: {r} vs {allowed}"
        if node.step_number is not None:
            assert canvas.find_withtag(f"check:{key}"), f"{tag}: no checkbox for step {node.step_number}"
        if node.exclude_material_id:
            assert canvas.find_withtag(f"exclude:{key}"), f"{tag}: no exclude chip for {key}"
    keys = sorted(cards)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            assert not cards[a].intersects(cards[b]), f"{tag}: cards intersect {a} / {b}"
    region = canvas.sceneRect()
    print(f"{tag}: scene {int(region.width())}x{int(region.height())} nodes={len(cards)}", flush=True)


def run_layouts(tag):
    for mode in ("horizontal", "pyramid"):
        for zoom in (0.6, 1.0, 1.4):
            mmap._choose_layout(mode)
            mmap.set_zoom(zoom)
            qapp.processEvents()
            check_map(f"{tag} {mode}@{zoom}")


app.active_plan = None
app.plan_view_mode = "proposal"
app._render_plan_tree(candidate)
qapp.processEvents()
print("preview nodes", mmap.node_count, flush=True)
run_layouts("preview")
mmap._choose_layout("horizontal")
mmap.set_zoom(1.0)
qapp.processEvents()
mmap.grab().save(str(OUT / "newmap-preview-horizontal.png"))
mmap._choose_layout("pyramid")
qapp.processEvents()
mmap.grab().save(str(OUT / "newmap-preview-pyramid.png"))

# simulate a click on a step card: pointer at card center, then the Tk handler
step_node = next(node for node in mmap.nodes_by_key.values() if node.step_number is not None)
card_item = mmap.canvas._items[mmap.canvas.find_withtag(f"card:{step_node.key}")[0]]
mmap.canvas._pointer = card_item.sceneBoundingRect().center()
mmap._on_click()
assert mmap.selected_key == step_node.key, f"click selected {mmap.selected_key!r} instead of {step_node.key!r}"
detail = mmap.detail_var.get()
assert step_node.title in detail, detail
print("click ok:", detail[:90], flush=True)

plan = build_execution_plan(candidate)
app.active_plan = plan
app.plan_view_mode = "active"
app.displayed_plan_id = plan.id
app._render_plan_tree(None)
qapp.processEvents()
print("active nodes", mmap.node_count, "steps", len(plan.steps), flush=True)
run_layouts("active")
mmap._choose_layout("horizontal")
mmap.set_zoom(1.0)
qapp.processEvents()
mmap.grab().save(str(OUT / "newmap-active-horizontal.png"))
before = mmap.zoom
mmap.fit_button.click()
qapp.processEvents()
assert mmap.zoom != before, f"fit did not change zoom (still {mmap.zoom})"
assert 0.4 <= mmap.zoom <= 1.0, mmap.zoom
print("fit zoom", mmap.zoom, flush=True)
mmap.grab().save(str(OUT / "newmap-active-fit.png"))

area = app.workspace_stack.currentWidget()
area.ensureWidgetVisible(app.plan_map)
qapp.processEvents()
shot("newmap-window")
print("PROBE-STEPS OK", flush=True)
