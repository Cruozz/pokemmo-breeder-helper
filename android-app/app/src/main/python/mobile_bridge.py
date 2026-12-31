"""Small JSON boundary between the native Android UI and the desktop planner.

Keep this module free of Android details.  It deliberately calls the same
``planner`` and ``execution`` modules as the Windows application so both clients
produce the same material choices and Nidoran/Ditto/nature-hand behavior.
"""

from __future__ import annotations

import json
import traceback
import time
from typing import Any

from execution import (
    ExecutionPlan,
    build_execution_plan,
    is_virtual_species_placeholder,
    validate_cosmetic_inputs,
)
from models import Monster, normalize_gender
from planner import make_report_with_candidates, nature_matches, normalize_nature, parse_iv_requirements
from species_data import BREEDABLE_EGG_GROUPS, get_species_database, normalize_breedable_egg_group
from reference_data import get_reference_database
from route_roles import RouteSource, classify_routes
from chain_planner import ChainCandidate, is_ditto
from breeding_cost import PriceBook

RULES_VERSION = "0.2.43"
_market_cache = None
_market_cache_time = 0.0


def _purchase_market_snapshot(current):
    """Fetch public listings only; never send inventory or target data."""
    global _market_cache, _market_cache_time
    from market_data import MarketClient, MarketError
    if _market_cache is not None and not _market_cache.stale and 0 <= time.monotonic() - _market_cache_time < 600:
        return _market_cache
    try:
        snapshot = MarketClient().snapshot()
    except MarketError:
        return None
    _market_cache, _market_cache_time = snapshot, time.monotonic()
    return snapshot



def inventory_duplicates(inventory_json: str) -> str:
    from storage import find_high_confidence_duplicate_groups
    inventory = [Monster.from_dict(item) for item in json.loads(inventory_json)]
    groups = find_high_confidence_duplicate_groups(inventory)
    return json.dumps([[item.id for item in group] for group in groups])


def species_icons() -> str:
    return json.dumps({name: record.id for record in get_species_database().records
                       for name in (*record.names, record.identifier, record.display_name)})


def species_reference(species: str) -> str:
    database = get_species_database()
    record = database.get(species, fuzzy=False)
    if record is None:
        raise ValueError("请先选择精灵。")
    reference = get_reference_database()
    lines = [f"#{record.id} {record.display_name}", "蛋组：" + " / ".join(record.egg_groups), "分布"]
    locations = reference.locations_for_species(record.id)
    lines.extend(" · ".join(part for part in (loc.region, loc.route, loc.encounter, loc.rarity, loc.notes) if part) for loc in locations)
    if not locations:
        lines.append("离线资料暂未收录分布。")
    lines.append("遗传技能来源（需父母实际携带技能）")
    for move, sources in reference.egg_moves_for_species(record.id).items():
        lines.append(move + "：" + "；".join(sources))
    return json.dumps(lines, ensure_ascii=False)


def validate_material(material_json: str) -> str:
    value = json.loads(material_json)
    record = get_species_database().get(str(value.get("species", "")).strip(), fuzzy=False)
    if record is None:
        raise ValueError("请选择有效的精灵名称。")
    ivs = value.get("ivs", [])
    if len(ivs) != 6 or any(v is not None and (type(v) is not int or not 0 <= v <= 31) for v in ivs):
        raise ValueError("六项个体值必须是 0–31 或 X。")
    if len(value.get("moves", [])) > 4:
        raise ValueError("最多记录 4 个技能。")
    monster = Monster.from_dict(value)
    if monster.gender and monster.gender not in record.allowed_genders:
        raise ValueError("该精灵不支持所选性别。")
    monster.species = record.display_name
    if monster.is_costume:
        from cosmetics import costume_family
        monster.costume_id = costume_family(monster.species)
        if not monster.costume_id:
            raise ValueError("当前时装登记支持小火龙、狃拉、圆陆鲨、利欧路、喵喵五个进化家族。")
        monster.costume_lineage = monster.costume_lineage or monster.id
    else:
        monster.costume_id = monster.costume_lineage = ""
    monster.egg_groups = list(record.egg_groups)
    monster.account = monster.account.strip() or "主账号"
    return json.dumps(monster.to_dict(), ensure_ascii=False)


def egg_groups() -> str:
    return json.dumps(list(BREEDABLE_EGG_GROUPS), ensure_ascii=False)


def valid_mother_species(response_json: str, step_number: int) -> str:
    try:
        response = json.loads(response_json)
        plan = ExecutionPlan.from_dict(response["plan"])
        items = plan.valid_mother_species_for_step(int(step_number))
        return _response({"ok": True, "items": items, "error": ""})
    except Exception as exc:
        return _response({"ok": False, "items": [], "error": str(exc)})


def assign_mother_species(inventory_json: str, response_json: str, step_number: int, actual_species: str) -> str:
    try:
        inventory = [Monster.from_dict(item) for item in json.loads(inventory_json or "[]") if isinstance(item, dict)]
        response = json.loads(response_json)
        plan = ExecutionPlan.from_dict(response["plan"])
        result = plan.assign_purchased_mother_species(int(step_number), str(actual_species).strip())
        presented = _present_plan(plan, inventory)
        if plan.candidate_snapshot:
            presented["candidate_description"] = ChainCandidate.from_dict(plan.candidate_snapshot).description()
        if "inventory_used_count" in response.get("plan", {}):
            presented["inventory_used_count"] = response["plan"]["inventory_used_count"]
        response["plan"] = presented
        return _response({
            "ok": True,
            "error": "",
            "warnings": result.get("warnings", []),
            "cost_summary": result.get("cost_summary", ""),
            "response": response,
        })
    except Exception as exc:
        return _response({"ok": False, "error": str(exc), "warnings": [], "response": None})


def _final_target(plan: ExecutionPlan) -> Monster:
    return plan.final_target_monster()


def _meets_final_target(plan: ExecutionPlan, child: Monster) -> bool:
    """Delegate to the shared final-target verification in execution.py."""
    return plan.meets_final_target(child)


def _present_plan(plan: ExecutionPlan, inventory: list[Monster]) -> dict[str, Any]:
    """Render the exact saved execution plan, never generate a second UI tree."""
    database = get_species_database()
    value = plan.to_dict()
    producers = {step.child.id for step in plan.steps}
    known = {key: Monster.from_dict(item) for key, item in plan.materials.items()}
    known.update({monster.id: monster for monster in inventory})
    known.update({step.child.id: step.child for step in plan.steps})
    steps_by_id = {step.child.id: step for step in plan.steps}
    target_moves = set(_final_target(plan).moves)
    def source(key, path=frozenset()):
        if key in path:
            raise ValueError("执行路线存在循环依赖")
        monster = known.get(key) or _purchase_parent(key)
        step = steps_by_id.get(key)
        node = RouteSource(key, (step.planned_gender or monster.gender) if step else monster.gender if monster else "",
                           is_ditto(monster.species) if monster else False)
        if step:
            node.parents = [(source(step.parent_a_id, path | {key}), step.item_a),
                            (source(step.parent_b_id, path | {key}), step.item_b)]
        return node
    roles = {}
    for step in plan.steps:
        if plan.is_final_step(step):
            roles.update(classify_routes(source(step.child.id), nature_phase=plan.nature_phase))
    for step, item in zip(plan.steps, value["steps"]):
        item.update(
            route_role=roles.get(step.child.id, "iv"),
            route_moves=sorted(target_moves.intersection(step.child.moves)),
            display_gender=step.child.gender if step.completed else step.expected_gender if step.effective_gender_policy in {"locked", "fixed"} else "",
            gender_instruction=step.gender_instruction,
            gender_policy=step.effective_gender_policy,
            requires_purchase=step.requires_purchase,
            needs_mother_species=is_virtual_species_placeholder(step.child.species),
            should_check_nature=plan.should_check_nature(step),
            can_record_early_nature=plan.can_record_early_nature(step),
            is_final=plan.is_final_step(step),
            dependencies=[key for key in (step.parent_a_id, step.parent_b_id) if key in producers],
            child_species_id=_species_id(database, step.child.species),
        )
        for side, parent_id in (("a", step.parent_a_id), ("b", step.parent_b_id)):
            parent = known.get(parent_id) or _purchase_parent(parent_id)
            item[f"parent_{side}_species"] = parent.species if parent else ""
            item[f"parent_{side}_species_id"] = _species_id(database, parent.species) if parent else None
            item[f"parent_{side}_record"] = parent.to_dict() if parent else None
            item[f"parent_{side}_role"] = roles.get(parent_id, "iv")
            item[f"parent_{side}_moves"] = sorted(target_moves.intersection(parent.moves)) if parent else []
    if plan.candidate_snapshot:
        cand = ChainCandidate.from_dict(plan.candidate_snapshot)
        value["cost_summary"] = cand.cost_report().summary()
        value["predicted_species"] = cand.root.output_species
        value["predicted_species_id"] = _species_id(database, cand.root.output_species)
        value["cross_group_materials"] = [m.to_dict() for m in cand.cross_group_materials()]
    else:
        value["predicted_species"] = plan.steps[-1].child.species if plan.steps else plan.target_species
        value["predicted_species_id"] = _species_id(database, value["predicted_species"])
        value["cross_group_materials"] = []
    value["virtual_mother_steps"] = [s.number for s in plan.virtual_mother_steps()]
    value["status_text"] = plan.status_text()
    value["final_target"] = _final_target(plan).to_dict()
    value["final_target_species_id"] = (
        value["predicted_species_id"] if plan.target_egg_group else _species_id(database, plan.target_species)
    )
    value["phase_label"] = {
        "maternal": "母体升V", "gamble_upper": f"赌{plan.nature_attempt_level}V性格手",
        "gamble_lower": f"赌{plan.nature_attempt_level}V性格手", "promote": "性格手升V并合成",
        "guarantee": "性格保底并合成", "finish": "合成最终成品", "strict": "合成最终成品",
    }.get(plan.nature_phase, "合成最终成品")
    if plan.completed and not plan.needs_replan:
        value["phase_label"] = "成品已完成"
    value["retained_materials"] = [
        known[key].to_dict() for key in (
            plan.candidate_snapshot.get("retained_body_id"),
            plan.candidate_snapshot.get("retained_upper_id"),
        ) if key in known
    ]
    return value


def _response(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _species_id(database: Any, species: str) -> int | None:
    record = database.get(species, fuzzy=True) if species else None
    return record.id if record is not None else None


def _purchase_parent(parent_id: str) -> Monster | None:
    """Recover the useful display fields encoded in planner purchase IDs."""
    if not parent_id.startswith("buy:"):
        return None
    parts = parent_id.split(":")
    if len(parts) < 4:
        return None
    return Monster(id=parent_id, species=parts[2], gender=parts[3])


def search_species(query: str, limit: int = 12) -> str:
    database = get_species_database()
    records = database.search(query, max(1, min(int(limit), 30)))
    return _response(
        {
            "items": [
                {
                    "id": record.id,
                    "display_name": record.display_name,
                    "identifier": record.identifier,
                    "egg_moves": sorted(get_reference_database().egg_moves_for_species(record.id)),
                    "egg_groups": list(record.egg_groups),
                    "allowed_genders": list(record.allowed_genders),
                    "female_percent": record.female_percent,
                    "required_gender": database.required_evolution_gender(record) or "",
                    "offspring_species": (
                        database.breeding_offspring(record).display_name
                        if database.breeding_offspring(record)
                        else record.display_name
                    ),
                }
                for record in records
            ]
        }
    )


def generate_plan(inventory_json: str, request_json: str) -> str:
    try:
        raw_inventory = json.loads(inventory_json or "[]")
        request = json.loads(request_json or "{}")
        if not isinstance(raw_inventory, list):
            raise ValueError("库存 JSON 顶层必须是数组。")
        inventory = [
            Monster.from_dict(item)
            for item in raw_inventory
            if isinstance(item, dict)
        ]

        database = get_species_database()
        raw_egg_group = str(request.get("target_egg_group", "")).strip()
        target_egg_group = normalize_breedable_egg_group(raw_egg_group) if raw_egg_group else ""
        if raw_egg_group and not target_egg_group:
            raise ValueError(f"蛋组「{raw_egg_group}」不能作为孵蛋目标，请从 13 个可繁殖蛋组中选择。")
        allow_cross_group = bool(request.get("allow_cross_group", True))

        requested_gender = normalize_gender(str(request.get("target_gender", "")))
        iv_values = list(request.get("ivs") or ["X"] * 6)
        iv_values = [str(value).strip() or "X" for value in iv_values[:6]]
        iv_values += ["X"] * (6 - len(iv_values))

        if target_egg_group:
            resolved_species_name = f"{target_egg_group}组"
            groups = [target_egg_group]
            target_gender = requested_gender if bool(request.get("lock_gender", False)) else ""
            selected_moves: tuple[str, ...] = ()
            request["target_egg_group"] = target_egg_group
            request["allow_cross_group"] = allow_cross_group
            request["target_moves"] = []
            request["need_hidden_ability"] = False
            request["target_costume"] = False
            request["costume_lineage"] = ""
        else:
            record = database.get(str(request.get("species", "")), fuzzy=True)
            if record is None:
                raise ValueError("没有找到目标精灵，请先从搜索结果中选择。")
            breeding_parent = database.breeding_parent(record)
            groups = list(breeding_parent.egg_groups if breeding_parent else record.egg_groups)
            resolved_species_name = record.display_name
            required_gender = database.required_evolution_gender(record) or ""
            target_gender = required_gender or (
                requested_gender if bool(request.get("lock_gender", False)) else ""
            )
            selected_moves = get_reference_database().normalize_egg_move_selection(record.id, request.get("target_moves"))
            request["target_moves"] = list(selected_moves)

        pricing = PriceBook(request.get("cost_pricing") or {"include_inventory_value": False})
        if pricing.require_market_availability:
            pricing.market_loader = _purchase_market_snapshot
        purchase_limit = request.get("max_purchase_v")
        if purchase_limit is not None and (type(purchase_limit) is not int or not 1 <= purchase_limit <= 6):
            raise ValueError("补购最高 V 数必须是 1–6。")
        strategy = request.get("strategy", "inventory")
        if strategy not in {"inventory", "steps", "cost"}:
            raise ValueError("请选择有效的计算策略。")

        report, candidates = make_report_with_candidates(
            inventory,
            resolved_species_name,
            target_gender,
            str(request.get("nature", "")).strip(),
            "/".join(iv_values),
            groups,
            bool(request.get("target_alpha", False)),
            bool(request.get("allow_ditto", True)),
            strategy,
            "chain" if request.get("nature_strategy") == "chain" else "late",
            bool(request.get("allow_alpha_materials", False)),
            frozenset(request.get("excluded_ids") or ()),
            str(request.get("intermediate_gender_strategy") or "lock_all"),
            False if target_egg_group else bool(request.get("need_hidden_ability", False)),
            selected_moves,
            bool(request.get("convert_maternal_with_ditto", False)),
            frozenset(request.get("preferred_material_ids") or ()),
            cost_pricing=pricing,
            max_purchase_v=purchase_limit,
            min_inventory_v=request.get("min_inventory_v", 0),
            min_purchase_v=request.get("min_purchase_v", 0),
            allow_lower_ditto=request.get("allow_lower_ditto", False),
            cosmetic_options={key: request.get(key) for key in ("particle_mode", "target_particles", "target_costume", "costume_lineage") if key in request},
            target_egg_group=target_egg_group,
            allow_cross_group=allow_cross_group,
        )
        if not candidates:
            return _response(
                {
                    "ok": False,
                    "error": ("没有找到可执行路线。未获取到可用采购行情，请检查网络或补充库存。"
                              if pricing.require_market_availability and pricing._purchase_market_checked and pricing.snapshot is None
                              else "没有找到可执行路线。"),
                    "report": report,
                    "candidate_count": 0,
                    "plan": None,
                }
            )

        candidate = candidates[0]
        plan = build_execution_plan(candidate)
        request.update(candidates[0].cosmetic_options)
        plan.planning_options = request
        if not plan.steps and (candidate.root.leaf is None or not _meets_final_target(plan, candidate.root.leaf)):
            return _response({"ok": False, "error": "当前阶段没有可执行步骤，且现有素材尚未满足最终目标。",
                              "report": report, "candidate_count": 0, "plan": None})
        plan.lock_known_counterparts(inventory)
        plan_value = _present_plan(plan, inventory)
        plan_value["candidate_description"] = candidate.description()
        plan_value["inventory_used_count"] = len(
            [value for value in candidate.root.used_ids if not str(value).startswith("buy:")]
        )
        return _response(
            {
                "ok": True,
                "rules_version": RULES_VERSION,
                "error": "",
                "report": report,
                "candidate_count": len(candidates),
                "plan": plan_value,
            }
        )


    except Exception as exc:
        return _response({"ok": False, "error": str(exc), "plan": None,
                          "debug": traceback.format_exc(limit=8)})


def complete_step(inventory_json: str, response_json: str, outcome_json: str) -> str:
    """Pure transaction: return new inventory/plan only after all checks pass.

    Android persists both atomically. No desktop files or game APIs are used.
    Just like 0.2.2, a changed outcome PAUSES the saved route; it does not
    silently replace the user's plan with a newly generated candidate.
    """
    try:
        response = json.loads(response_json)
        if response.get("rules_version") != RULES_VERSION:
            raise ValueError("旧版路线仅保留为备忘，请按当前规则重新生成并启用路线；已完成子代仍保留。")
        inventory = [Monster.from_dict(item) for item in json.loads(inventory_json)]
        outcome = json.loads(outcome_json)
        plan = ExecutionPlan.from_dict(response["plan"])
        step = next((item for item in plan.steps if item.number == int(outcome["number"])), None)
        if step is None or not plan.is_step_ready(step):
            raise ValueError("步骤已完成、尚有依赖，或路线已暂停；不能核销。")
        if step.preparations and outcome.get("preparations_confirmed") is not True:
            raise ValueError("请先确认已完成本步的配种前技能准备。")
        actual_ids = {step.parent_a_id, step.parent_b_id} - {
            key for key in (step.parent_a_id, step.parent_b_id) if key.startswith("buy:")
        }
        if step.parent_a_id == step.parent_b_id:
            raise ValueError("不能重复使用同一只素材。")
        if not actual_ids.issubset({item.id for item in inventory}):
            raise ValueError("父母素材已不在库存，请核对或重新规划。")
        if any(item.id == step.child.id for item in inventory):
            raise ValueError("该子代已经入库，不能重复核销。")
        validate_cosmetic_inputs(plan, step, [item for item in inventory if item.id in actual_ids])
        actual_mother = str(outcome.get("actual_mother_species", "")).strip()
        if is_virtual_species_placeholder(step.child.species):
            if actual_mother:
                plan.assign_purchased_mother_species(step.number, actual_mother)
            elif plan.target_egg_group:
                raise ValueError("本步使用补购的兼容母体，请先选择实际购买的母体精灵名称，不能将虚拟蛋组名称写入库存。")
        child = Monster.from_dict(step.child.to_dict())
        if step.effective_gender_policy == "random":
            gender = normalize_gender(str(outcome.get("gender", "")))
            if gender not in {"F", "M"}:
                raise ValueError("请记录实际孵出的性别。")
            child.gender = gender
        else:
            child.gender = step.expected_gender
            child.gender_unconfirmed = step.effective_gender_policy == "irrelevant"
        checked = plan.should_check_nature(step)
        if not checked and outcome.get("nature_hit") is True:
            if not plan.can_record_early_nature(step):
                raise ValueError("本步尚未达到提前性格记录档位，或已经使用不变之石。")
            checked = True
        hit = False
        if checked:
            if type(outcome.get("nature_hit")) is not bool:
                raise ValueError("请确认是否爆出目标性格。")
            hit = outcome["nature_hit"]
            child.nature = plan.target_nature if hit else ""
            child.breeding_target_key = plan.nature_target_key
            child.breeding_role = "nature_hand" if step.nature_check_role == "nature_hand" else "maternal"
            child.nature_attempt_level = sum(value is not None for value in child.ivs)
            child.nature_attempt_result = "hit" if hit else "miss"
        final = plan.is_final_step(step)
        all_done = all(item.completed or item is step for item in plan.steps)
        gender_pending = final and hit and step.nature_check_role != "nature_hand" and plan.target_gender in {"F", "M"} and child.gender != plan.target_gender
        mismatch = step.effective_gender_policy != "irrelevant" and child.gender != (step.planned_gender or step.child.gender)
        paused = bool(
            (mismatch and not all_done) or (hit and (not all_done or gender_pending))
            or (hit and step.nature_check_role == "nature_hand") or (final and checked and not hit)
        )
        finished = bool(final and all_done and not paused and _meets_final_target(plan, child))
        paused = paused or bool(final and all_done and not finished)
        updated = [item for item in inventory if item.id not in actual_ids]
        if not finished:
            updated.append(child)
        step.child, step.completed, step.in_progress = child, True, False
        plan.lock_known_counterparts(updated)
        plan.needs_replan = paused
        if paused:
            plan.replan_reason = (
                "实际性别与原计划不同" if mismatch else
                "命中目标性格，请查看下一阶段建议" if hit else
                "本档未命中目标性格，进入下一档性格手或保底" if checked else
                "当前阶段已完成，子代已保留；继续按最终目标规划"
            )
            plan.planning_options["preferred_material_ids"] = [child.id]
        presented = _present_plan(plan, updated)
        # These describe the original candidate, not the remaining inventory.
        for key in ("candidate_description", "inventory_used_count"):
            if key in response["plan"]:
                presented[key] = response["plan"][key]
        response["plan"] = presented
        return _response({"ok": True, "inventory": [item.to_dict() for item in updated],
                          "response": response, "message": "成品已完成，不再进入素材库存。" if finished else
                          "结果已保存，原路线暂停；生成建议并确认启用后继续。" if paused else "父母已核销，子代已保存；继续原路线。"})
    except Exception as exc:
        return _response({"ok": False, "error": str(exc)})
