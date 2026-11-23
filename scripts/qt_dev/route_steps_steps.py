# Kanban text-steps probe: synthetic plan (same fixture as planner_reflow_steps.py).
# Checks card geometry/tags/clicks in the 文字步骤 view at several window widths and saves
# screenshots to %TEMP%\qt-probe.
import random
from PySide6.QtWidgets import QGraphicsTextItem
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
candidates, _missing = find_chain_candidates(stock, "飞天螳螂", "", "固执", [31, 31, 31, None, 31, 31], ["虫"], max_results=1)
assert candidates, "no synthetic candidate"
candidate = candidates[0]
app.inventory = stock
plan = build_execution_plan(candidate)
app.active_plan = plan
app.plan_view_mode = "active"
app.displayed_plan_id = plan.id
app._select_workspace_mode("planner")
app._render_plan_tree(None)

rv = app.plan_map
rv.set_mode("text")
tview = rv.text
canvas = tview.canvas
area = app.workspace_stack.currentWidget()
area.ensureWidgetVisible(app.plan_map, 0, 0)


def check_board(tag):
    tview._layout()
    tview._draw()
    qapp.processEvents()
    assert tview.steps, f"{tag}: no steps"
    rects = tview._card_rects
    vp_w = canvas.winfo_width()
    for step in tview.steps:
        key = step.node.key
        assert key in rects, f"{tag}: no card for step {key}"
        allowed = rects[key].adjusted(-2, -14, 4, 4)  # stroke overhang + stamp above + shadow
        for iid in canvas.find_withtag(f"step:{key}"):
            rect = canvas._items[iid].sceneBoundingRect()
            assert allowed.contains(rect), f"{tag}: item of {key} escapes card: {rect} vs {allowed}"
            assert rect.right() <= vp_w + 1, f"{tag}: item right {rect.right():.0f} > viewport {vp_w}"
        want = bool(step.node.actionable and not step.node.completed)
        have = bool(canvas.find_withtag(f"activate:{key}"))
        assert have == want, f"{tag}: activate mismatch on {key} want={want} have={have}"
    keys = sorted(rects)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            assert not rects[a].intersects(rects[b]), f"{tag}: cards intersect {a}/{b}"
    lanes = ", ".join(f"{int(r.width())}x{int(r.height())}" for r, *_ in tview._lanes)
    print(f"{tag}: lanes {len(tview._lanes)} [{lanes}] cards {len(rects)} viewport {vp_w}", flush=True)


# active plan at three window widths
for width in (700, 1100, 1500):
    window.setFixedSize(width, 860)
    qapp.processEvents()
    check_board(f"active {width}")
    area.ensureWidgetVisible(app.plan_map, 0, 0)
    canvas.verticalScrollBar().setValue(0)
    qapp.processEvents()
    shot(f"steps-active-{width}")

# click: body of a non-actionable card selects + reports; activate button also activates
records = []
tview.on_step_select = lambda number: records.append(("select", number))
tview.on_step_activate = lambda number: records.append(("activate", number))
window.setFixedSize(1100, 860)
tview._layout()
tview._draw()
qapp.processEvents()

body = next(step.node for step in tview.steps if not (step.node.actionable and not step.node.completed))
canvas._pointer = tview._card_rects[body.key].center()
tview._click()
assert tview.selected_key == body.key, tview.selected_key
assert records == [("select", body.step_number)], records
records.clear()

act = next((step.node for step in tview.steps if step.node.actionable and not step.node.completed), None)
assert act is not None, "synthetic plan has no actionable step"
item_id = canvas.find_withtag(f"activate:{act.key}")[0]
canvas._pointer = canvas._items[item_id].sceneBoundingRect().center()
tview._click()
assert ("activate", act.step_number) in records, records
print("clicks ok:", body.step_number, act.step_number, records, flush=True)
records.clear()
tview.on_step_select = app._select_plan_step_number
tview.on_step_activate = app._activate_plan_step_number

# proposal preview at 1100
app.active_plan = None
app.plan_view_mode = "proposal"
app._render_plan_tree(candidate)
window.setFixedSize(1100, 860)
qapp.processEvents()
check_board("preview 1100")
area.ensureWidgetVisible(app.plan_map, 0, 0)
canvas.verticalScrollBar().setValue(0)
qapp.processEvents()
shot("steps-preview-1100")
print("PROBE-STEPS OK", flush=True)
