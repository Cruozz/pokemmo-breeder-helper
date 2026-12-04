"""Render the executable dependency graph, never a separately numbered proposal."""
from execution import ExecutionPlan, gender_name
from mind_map import MindMapNode
from models import Monster
from chain_planner import is_ditto
from route_roles import RouteSource, classify_routes

ITEM_KEYS = dict(zip(
    ("HP护腕", "攻击护腕", "防御护腕", "特攻护腕", "特防护腕", "速度护腕", "不变之石"),
    ("power-weight", "power-bracer", "power-belt", "power-lens", "power-band", "power-anklet", "everstone"),
))


def step_display_gender(step):
    if step.completed:
        return step.child.gender
    return step.expected_gender if step.effective_gender_policy in {"locked", "fixed"} else ""


def execution_map(plan: ExecutionPlan, inventory, expanded, species_db) -> MindMapNode | None:
    producers = {step.child.id: step for step in plan.steps}
    inventory_by_id = {m.id: m for m in inventory}
    parents = {pid for step in plan.steps for pid in (step.parent_a_id, step.parent_b_id)}
    roots = [step for step in plan.steps if step.child.id not in parents]
    if not roots:
        return None

    sources = {}

    def route_source(pid, path=frozenset()):
        if pid in path:
            raise ValueError("执行路线存在循环依赖")
        if pid in sources:
            return sources[pid]
        step = producers.get(pid)
        payload = plan.materials.get(pid)
        monster = step.child if step else Monster.from_dict(payload) if payload else inventory_by_id.get(pid)
        source = RouteSource(
            pid, (step.planned_gender or monster.gender) if step else monster.gender if monster else "",
            is_ditto(monster.species) if monster else False,
            frozenset(monster.moves) if monster else frozenset(),
        )
        if step:
            source.parents = [(route_source(step.parent_a_id, path | {pid}), step.item_a),
                              (route_source(step.parent_b_id, path | {pid}), step.item_b)]
        sources[pid] = source
        return source

    route_roles = {}
    target_moves = plan.candidate_snapshot.get("target_moves", []) or [move for step in roots for move in step.child.moves]
    for step in roots:
        route_roles.update(classify_routes(route_source(step.child.id), nature_phase=plan.nature_phase,
                                          target_moves=target_moves))

    def sprite(name):
        record = species_db.get(name, fuzzy=True)
        return record.id if record else None

    def values(monster):
        return tuple("X" if v is None else str(v) for v in monster.ivs)

    wanted = tuple(value == 31 for value in plan.candidate_snapshot.get("target_ivs") or ())
    wanted = wanted if len(wanted) == 6 else ()

    def v_text(monster):
        # A 31 on a target X stat is shown muted and does not count toward the route's V.
        return f"{sum(v == 31 and (not wanted or wanted[i]) for i, v in enumerate(monster.ivs[:6]))}V"

    def build(step, edge_item="", path=frozenset(), prepared=()):
        if step.child.id in path:
            raise ValueError("执行路线存在循环依赖")
        path = path | {step.child.id}
        child = step.child
        opened = (plan.id, step.number) in expanded
        ready = plan.is_step_ready(step)
        status = ("已完成 · 来源已展开" if opened else "已完成 · 来源已折叠") if step.completed else (
            "执行暂停" if plan.needs_replan else "孵化中" if step.in_progress else "当前可执行" if ready else "等待下级完成")
        nature = "性格：锁定" if step.uses_everstone else (
            f"性格：{child.nature or '未命中目标'}" if step.completed and (plan.should_check_nature(step) or child.nature_attempt_result)
            else "爆性格：待确认" if plan.should_check_nature(step) else "性格：可登记提前命中" if plan.can_record_early_nature(step) else "性格：暂不统计")
        node = MindMapNode(
            key=f"{plan.id}-step-{step.number}", step_number=step.number,
            species_name=child.species,
            preparation_text=tuple(f"{item['species']} · {item['move']}：{item['method']}" for item in prepared),
            title=f"{'已完成' if step.completed else '步骤 ' + str(step.number)} · {child.species}",
            gender=step_display_gender(step),
            iv_text=v_text(child), iv_values=values(child), iv_target=wanted,
            detail=(f"实际{gender_name(child.gender)}" if step.completed else step.gender_instruction)
                + f" · 子代 {child.species}" + (f" · {child.notes}" if child.notes else "")
                + "".join(f"\n配种前：{item['species']} · {item['move']} · {item['method']}" for item in prepared),
            item_text=f"本只携带：{edge_item or '无需道具'}", item_keys=(ITEM_KEYS[edge_item],) if edge_item in ITEM_KEYS else (),
            status_text=status, nature_text=nature,
            location=f"{child.account} {child.position_label}" if step.completed and child.position_label else "",
            nature=child.nature or ("未登记" if step.completed else "随机"),
            held_item=edge_item,
            route_role=route_roles.get(child.id, "iv"),
            route_moves=tuple(sorted((set(child.moves) | {item['move'] for item in prepared}) & set(target_moves))),
            kind="completed" if step.completed else "in_progress" if step.in_progress else "current" if ready else "pending",
            completed=step.completed, in_progress=step.in_progress, actionable=ready, show_checkbox=True,
            history_toggleable=step.completed, sources_collapsed=step.completed and not opened, species_id=sprite(child.species),
        )
        if step.completed and not opened:
            return node
        for pid, label, item in ((step.parent_a_id, step.parent_a_label, step.item_a),
                                 (step.parent_b_id, step.parent_b_label, step.item_b)):
            preparations = [value for value in step.preparations if value.get("parent_id") == pid]
            if pid in producers:
                node.children.append(build(producers[pid], item, path, preparations))
                continue
            payload = plan.materials.get(pid)
            monster = Monster.from_dict(payload) if payload else inventory_by_id.get(pid)
            purchase = pid.startswith("buy:")
            historical = step.completed
            node.children.append(MindMapNode(
                key=f"{plan.id}-parent-{step.number}-{pid}",
                species_name=monster.species if monster else label,
                preparation_text=tuple(f"{value['species']} · {value['move']}：{value['method']}" for value in preparations),
                title=monster.species if monster else label,
                gender=monster.gender if monster else "",
                iv_text=v_text(monster) if monster else "",
                iv_values=values(monster) if monster else (),
                iv_target=wanted if monster else (),
                detail=(f"{monster.account} {monster.position_label or '未定位'}\n"
                        f"{gender_name(monster.gender)} · {monster.nature or '性格未知'}"
                        + (" · 梦特已解锁" if monster.has_hidden_ability else "")
                        + ("\n技能：" + "、".join(monster.moves) if monster.moves else "")
                        + "".join(f"\n配种前：{value['species']} · {value['move']} · {value['method']}" for value in preparations)) if monster else label,
                item_text=f"本只携带：{item or '无需道具'}",
                item_keys=(ITEM_KEYS[item],) if item in ITEM_KEYS else (),
                status_text="历史来源（不可再次使用）" if historical else "待采购" if purchase else "库存",
                location=("待采购" if purchase else f"{monster.account} {monster.position_label or '未定位'}") if monster else ("待采购" if purchase else ""),
                nature=(monster.nature or "性格未知") if monster else "",
                held_item=item,
                kind="completed" if historical else "purchase" if purchase else "inventory",
                route_role=route_roles.get(pid, "iv"),
                route_moves=tuple(sorted(((set(monster.moves) if monster else set()) | {value['move'] for value in preparations}) & set(target_moves))),
                completed=historical or not purchase, show_checkbox=False,
                species_id=sprite(monster.species) if monster else None,
            ))
        return node

    nodes = [build(step) for step in roots]
    if len(nodes) == 1:
        return nodes[0]
    return MindMapNode(key=f"{plan.id}-roots", title="执行路线", children=nodes)
