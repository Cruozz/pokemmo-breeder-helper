from __future__ import annotations

import itertools
import re
from collections import Counter
from dataclasses import dataclass

from chain_planner import find_chain_candidates
from egg_group_planner import find_egg_group_candidates
from models import Monster, normalize_gender
from reference_data import get_reference_database
from species_data import get_species_database, normalize_breedable_egg_group


STAT_NAMES = ("HP", "攻击", "防御", "特攻", "特防", "速度")

NATURE_ALIASES = {
    "adamant": "adamant", "固执": "adamant",
    "bashful": "bashful", "害羞": "bashful",
    "bold": "bold", "大胆": "bold",
    "brave": "brave", "勇敢": "brave",
    "calm": "calm", "温和": "calm", "沉着": "calm",
    "careful": "careful", "慎重": "careful",
    "docile": "docile", "坦率": "docile",
    "gentle": "gentle", "温顺": "gentle",
    "hardy": "hardy", "勤奋": "hardy",
    "hasty": "hasty", "急躁": "hasty",
    "impish": "impish", "淘气": "impish",
    "jolly": "jolly", "爽朗": "jolly",
    "lax": "lax", "乐天": "lax", "松懈": "lax",
    "lonely": "lonely", "孤独": "lonely", "怕寂寞": "lonely",
    "mild": "mild", "慢吞吞": "mild",
    "modest": "modest", "内敛": "modest",
    "naive": "naive", "天真": "naive",
    "naughty": "naughty", "顽皮": "naughty",
    "quiet": "quiet", "冷静": "quiet",
    "rash": "rash", "马虎": "rash",
    "relaxed": "relaxed", "悠闲": "relaxed",
    "sassy": "sassy", "自大": "sassy",
    "serious": "serious", "认真": "serious",
    "timid": "timid", "胆小": "timid",
    "quirky": "quirky", "浮躁": "quirky",
    "neutral": "neutral", "无修正": "neutral", "无修正（任一）": "neutral", "无属性增减": "neutral",
}

NEUTRAL_NATURE_KEYS = {"hardy", "docile", "serious", "bashful", "quirky"}


def parse_iv_requirements(value: str) -> list[int | None]:
    parts = re.split(r"[/,，\s]+", (value or "").strip())
    result: list[int | None] = []
    for part in parts[:6]:
        token = part.strip().lower()
        if token in {"", "x", "any", "任意", "-", "—", "?"}:
            result.append(None)
        else:
            try:
                number = int(token)
            except ValueError:
                result.append(None)
            else:
                result.append(number if 0 <= number <= 31 else None)
    return result + [None] * max(0, 6 - len(result))


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", "", (value or "").strip().lower())


def normalize_nature(value: str) -> str:
    compact = normalize_text(value)
    if not compact:
        return ""
    if compact in NATURE_ALIASES:
        return NATURE_ALIASES[compact]
    for alias, canonical in NATURE_ALIASES.items():
        if alias in compact:
            return canonical
    return compact


def nature_matches(target_key: str, candidate: str) -> bool:
    candidate_key = normalize_nature(candidate)
    if target_key == "neutral":
        return candidate_key in NEUTRAL_NATURE_KEYS
    return bool(target_key) and candidate_key == target_key


def shares_egg_group(a: Monster, b: Monster, target_groups: list[str]) -> bool:
    a_groups = {normalize_text(x) for x in a.egg_groups}
    b_groups = {normalize_text(x) for x in b.egg_groups}
    ditto_names = {"ditto", "百变怪"}
    if normalize_text(a.species) in ditto_names or normalize_text(b.species) in ditto_names:
        return not (normalize_text(a.species) in ditto_names and normalize_text(b.species) in ditto_names)
    if not a_groups or not b_groups:
        if target_groups:
            return bool(a_groups & {normalize_text(x) for x in target_groups}) or bool(
                b_groups & {normalize_text(x) for x in target_groups}
            )
        return False
    return bool(a_groups & b_groups)


def target_iv_guaranteed(a: Monster, b: Monster, target: list[int | None], brace_a: int | None, brace_b: int | None) -> list[bool]:
    result: list[bool] = []
    for index, required in enumerate(target):
        if required is None:
            result.append(True)
            continue
        shared = a.ivs[index] == required and b.ivs[index] == required
        braced = (brace_a == index and a.ivs[index] == required) or (brace_b == index and b.ivs[index] == required)
        result.append(shared or braced)
    return result


@dataclass
class Candidate:
    a: Monster
    b: Monster
    nature_holder: Monster | None
    brace_a: int | None
    brace_b: int | None
    cost: int
    guaranteed: list[bool]

    def description(self, target_gender: str) -> str:
        items: list[str] = []
        if self.nature_holder:
            items.append(f"Everstone → {self.nature_holder.species} {self.nature_holder.gender}")
        if self.brace_a is not None:
            items.append(f"Brace({STAT_NAMES[self.brace_a]}) → {self.a.species}")
        if self.brace_b is not None:
            items.append(f"Brace({STAT_NAMES[self.brace_b]}) → {self.b.species}")
        if target_gender in {"M", "F"}:
            items.append(f"子代选择{'雄性' if target_gender == 'M' else '雌性'}")
        item_text = "；".join(items) if items else "无需强制道具"
        return (
            f"父代 A：{self.a.species} {self.a.gender} {self.a.iv_string} {self.a.nature or '性格未知'}\n"
            f"父代 B：{self.b.species} {self.b.gender} {self.b.iv_string} {self.b.nature or '性格未知'}\n"
            f"操作：{item_text}\n"
            f"保证结果：{self.cost:,} 金币估算；{', '.join(STAT_NAMES[i] for i, ok in enumerate(self.guaranteed) if ok)}"
        )


def find_candidates(
    inventory: list[Monster],
    species: str,
    target_gender: str,
    nature: str,
    iv_string: str,
    egg_groups: list[str],
    max_results: int = 8,
) -> tuple[list[Candidate], list[str]]:
    species_key = normalize_text(species)
    target_gender = normalize_gender(target_gender) or ""
    target_ivs = parse_iv_requirements(iv_string)
    nature_key = normalize_nature(nature)
    missing: list[str] = []
    inventory = [monster for monster in inventory if not monster.has_unrequested_perfect_iv(target_ivs)]

    females = [m for m in inventory if normalize_gender(m.gender) == "F" and normalize_text(m.species) == species_key]
    if not females:
        missing.append(f"目标种类 {species or '未填写'} 的雌性母体")

    possible_males = [m for m in inventory if normalize_gender(m.gender) == "M" or normalize_text(m.species) == "ditto"]
    pairs = [(a, b) for a in females for b in possible_males if a.id != b.id and shares_egg_group(a, b, egg_groups)]
    if not pairs and females:
        missing.append("与目标母体兼容的雄性蛋组素材或 Ditto（请为素材填写蛋组）")

    candidates: list[Candidate] = []
    for a, b in pairs:
        nature_holders: list[Monster | None]
        if nature_key:
            nature_holders = [m for m in (a, b) if nature_matches(nature_key, m.nature)]
            if not nature_holders:
                continue
        else:
            nature_holders = [None]

        for nature_holder in nature_holders:
            allowed_a = [None] if nature_holder is a else [None] + [i for i, value in enumerate(target_ivs) if value is not None and a.ivs[i] == value]
            allowed_b = [None] if nature_holder is b else [None] + [i for i, value in enumerate(target_ivs) if value is not None and b.ivs[i] == value]
            for brace_a, brace_b in itertools.product(allowed_a, allowed_b):
                if brace_a is not None and brace_b is not None and brace_a == brace_b:
                    continue
                guaranteed = target_iv_guaranteed(a, b, target_ivs, brace_a, brace_b)
                if not all(guaranteed):
                    continue
                cost = 10_000 * sum(x is not None for x in (brace_a, brace_b))
                cost += 5_000 if nature_holder else 0
                cost += 5_000 if target_gender in {"M", "F"} else 0
                candidates.append(Candidate(a, b, nature_holder, brace_a, brace_b, cost, guaranteed))

    if nature_key and not candidates and pairs:
        missing.append(f"性格为 {nature or '目标性格'} 且可以携带 Everstone 的兼容素材")

    for index, required in enumerate(target_ivs):
        if required is None or any(candidate.guaranteed[index] for candidate in candidates):
            continue
        missing.append(f"{STAT_NAMES[index]} IV={required} 的可兼容父代素材；或准备两只共享该 IV 的父代")

    candidates.sort(key=lambda item: (item.cost, sum(x is not None for x in (item.brace_a, item.brace_b))))
    return candidates[:max_results], list(dict.fromkeys(missing))


def make_report_with_candidates(
    inventory: list[Monster], species: str, target_gender: str, nature: str,
    iv_string: str, egg_groups: list[str], target_alpha: bool = False,
    allow_ditto: bool = True, strategy: str = "inventory", nature_strategy: str = "late",
    allow_alpha_materials: bool = False, excluded_ids=None,
    intermediate_gender_strategy: str = "lock_all", need_hidden_ability: bool = False,
    target_moves=None, convert_maternal_with_ditto: bool = False,
    preferred_material_ids=None, cost_pricing=None, max_purchase_v=None,
    cosmetic_options: dict | None = None,
    min_inventory_v: int = 0, min_purchase_v: int = 0, allow_lower_ditto: bool = False,
    target_egg_group: str = "", allow_cross_group: bool = True,
) -> tuple[str, list]:
    from cosmetics import ACTIVE_COSMETICS, CosmeticPolicy, monster_costume, particle_names
    resolved_egg_group = normalize_breedable_egg_group(target_egg_group) if target_egg_group else ""
    if target_egg_group and not resolved_egg_group:
        return f"蛋组「{target_egg_group}」不能作为孵蛋目标，请从 13 个可繁殖蛋组中选择。", []
    effective_cosmetic_options = dict(cosmetic_options or {})
    if resolved_egg_group:
        effective_cosmetic_options["target_costume"] = False
        effective_cosmetic_options["costume_lineage"] = ""
    policy = CosmeticPolicy.from_options(effective_cosmetic_options, "" if resolved_egg_group else species)
    filtered = [monster for monster in inventory if policy.allowed(monster)]
    token = ACTIVE_COSMETICS.set(policy)
    try:
        if resolved_egg_group:
            report, candidates = _make_egg_group_report_with_candidates(
                filtered, resolved_egg_group, target_gender, nature, iv_string,
                target_alpha=target_alpha, allow_ditto=allow_ditto, strategy=strategy,
                nature_strategy=nature_strategy, allow_alpha_materials=allow_alpha_materials,
                excluded_ids=excluded_ids, intermediate_gender_strategy=intermediate_gender_strategy,
                convert_maternal_with_ditto=convert_maternal_with_ditto,
                preferred_material_ids=preferred_material_ids, cost_pricing=cost_pricing,
                max_purchase_v=max_purchase_v, min_inventory_v=min_inventory_v,
                min_purchase_v=min_purchase_v, allow_lower_ditto=allow_lower_ditto,
                allow_cross_group=allow_cross_group,
            )
        else:
            report, candidates = _make_report_with_candidates(
                filtered, species, target_gender, nature, iv_string, egg_groups,
                target_alpha, allow_ditto, strategy, nature_strategy, allow_alpha_materials,
                excluded_ids, intermediate_gender_strategy, need_hidden_ability, target_moves,
                convert_maternal_with_ditto or bool(policy.target_costume),
                preferred_material_ids, cost_pricing, max_purchase_v,
                min_inventory_v, min_purchase_v, allow_lower_ditto,
            )
        accepted = []
        for candidate in candidates:
            root = candidate.root
            lineage = root.costume_lineage
            if candidate.nature_phase in {"gamble_upper", "gamble_lower"} and (policy.target_costume or policy.target_particles):
                body = next((m for m in filtered if m.id == candidate.retained_body_id), None)
                if body is None or (policy.target_costume and monster_costume(body) != policy.target_costume):
                    continue
                if not policy.target_particles.issubset(body.particles):
                    continue
                if policy.unique and root.particles.intersection(body.particles):
                    continue
                lineage = (body.costume_lineage or body.id) if body.is_costume else ""
            elif not policy.accepts_goal(root):
                continue
            candidate.cosmetic_options = policy.to_options(lineage)
            accepted.append(candidate)
        gap = _particle_gap_lines(
            inventory, policy, parse_iv_requirements(iv_string), excluded_ids, target_alpha=target_alpha,
            allow_alpha_materials=allow_alpha_materials, allow_ditto=allow_ditto,
            convert_maternal_with_ditto=convert_maternal_with_ditto or bool(policy.target_costume),
            min_inventory_v=min_inventory_v, allow_lower_ditto=allow_lower_ditto,
        ) if not accepted and policy.target_particles else []
        if gap:
            report = "目标粒子缺口（没有可参与本次规划的库存携带者，已跳过路线搜索）：\n" + "\n".join(gap) + "\n\n" + report
        if cosmetic_options and (policy.target_particles or policy.target_costume or policy.particle_mode != "protect"):
            summary = []
            if policy.target_particles:
                summary.append("目标粒子：" + particle_names(policy.target_particles))
            if policy.target_costume:
                summary.append("时装后代全程作为主线；本次规划关闭 X 位 31 素材保护")
                summary.append("时装公体转母可同时升 V；必须用实际护腕／不变石保证保留原目标 IV，且子代不低于双方素材档位")
            if policy.unique:
                summary.append("双亲实际携带的全部粒子不得重复，未选作目标的粒子也参与检查")
            report = "\n".join(summary) + "\n\n" + report
        if not accepted and not gap and (policy.target_particles or policy.target_costume):
            report += "\n未找到同时满足粒子、时装主线和个体／性格要求的路线；请核对素材粒子种类及母系。"
        return report, accepted
    finally:
        ACTIVE_COSMETICS.reset(token)


def _make_egg_group_report_with_candidates(
    inventory: list[Monster],
    target_egg_group: str,
    target_gender: str,
    nature: str,
    iv_string: str,
    *,
    target_alpha: bool = False,
    allow_ditto: bool = True,
    strategy: str = "inventory",
    nature_strategy: str = "late",
    allow_alpha_materials: bool = False,
    excluded_ids: set[str] | frozenset[str] | None = None,
    intermediate_gender_strategy: str = "lock_all",
    convert_maternal_with_ditto: bool = False,
    preferred_material_ids: set[str] | frozenset[str] | None = None,
    cost_pricing=None,
    max_purchase_v: int | None = None,
    min_inventory_v: int = 0,
    min_purchase_v: int = 0,
    allow_lower_ditto: bool = False,
    allow_cross_group: bool = True,
) -> tuple[str, list]:
    species_db = get_species_database()
    target_ivs = parse_iv_requirements(iv_string)
    excluded_id_set = {str(v) for v in (excluded_ids or ()) if str(v)}
    available_inventory = [m for m in inventory if m.id not in excluded_id_set]
    excluded_count = len(inventory) - len(available_inventory)
    iv_protected_count = sum(m.has_unrequested_perfect_iv(target_ivs) for m in available_inventory)
    planning_inventory = [m for m in available_inventory if not m.has_unrequested_perfect_iv(target_ivs)]

    for monster in planning_inventory:
        record = species_db.get(monster.species, fuzzy=True)
        if record is None:
            continue
        monster.species = record.display_name
        if not monster.egg_groups:
            monster.egg_groups = list(record.egg_groups)
        if not monster.gender and record.allowed_genders == ("N",):
            monster.gender = "N"

    nature_key = normalize_nature(nature)
    normalized_gender = normalize_gender(target_gender)
    candidates, missing = find_egg_group_candidates(
        planning_inventory,
        target_egg_group,
        normalized_gender,
        nature_key,
        target_ivs,
        nature,
        target_alpha=target_alpha,
        allow_ditto=allow_ditto,
        strategy=strategy,
        nature_strategy=nature_strategy,
        allow_alpha_materials=allow_alpha_materials,
        intermediate_gender_strategy=intermediate_gender_strategy,
        prefer_ditto=allow_ditto,
        convert_maternal_with_ditto=convert_maternal_with_ditto,
        preferred_material_ids=frozenset(preferred_material_ids or ()),
        cost_pricing=cost_pricing,
        max_purchase_v=max_purchase_v,
        min_inventory_v=min_inventory_v,
        min_purchase_v=min_purchase_v,
        allow_lower_ditto=allow_lower_ditto,
        allow_cross_group=allow_cross_group,
    )

    strategy_key = (
        "cost" if str(strategy).strip().lower() in {"cost", "省钱规划", "最省钱", "总消耗价值"}
        else "steps" if str(strategy).strip().lower() in {"steps", "step", "步骤优先", "孵化次数优先"}
        else "inventory"
    )
    strategy_title = {"cost": "总消耗价值优先", "steps": "步骤优先", "inventory": "库存优先"}[strategy_key]
    lines: list[str] = []
    if min_inventory_v:
        low_count = sum(m.planner_usable and m.v_count < min_inventory_v for m in planning_inventory)
        lines.append(f"库存最低 {min_inventory_v}V：{low_count} 只低于门槛，不参与常规配对。")
    if min_purchase_v:
        lines.append(f"补购最低 {min_purchase_v}V" + (f"，最高 {max_purchase_v}V。" if max_purchase_v else "。"))
    if convert_maternal_with_ditto and allow_lower_ditto:
        lines.append("转母例外：2V～6V 公体可配低一档的百变怪，仅此配对可低于库存或补购下限 1V。")
    if excluded_count:
        lines.append(f"本次规划已排除 {excluded_count} 只受保护库存素材；记录仍保留在素材库存中。")
    if iv_protected_count:
        protected_stats = "、".join(STAT_NAMES[i] for i, v in enumerate(target_ivs) if v is None)
        lines.append(
            f"完整素材保护：目标 X 项（{protected_stats}）为 31 的 {iv_protected_count} 只库存素材"
            "不参与本次规划，避免将多 V 素材按少 V 消耗；库存记录仍保留。"
        )
    gender_text = {"F": "指定雌性（允许双性及纯母作最终母线）", "M": "指定雄性（排除纯母与无性别）"}.get(
        normalized_gender, "不限性别（排除纯母与无性别成品）"
    )
    predicted_text = f"｜预计成品 {candidates[0].root.output_species}" if candidates else ""
    cross_text = "允许单跳跨蛋组素材" if allow_cross_group else "仅使用目标蛋组素材"
    lines.append(
        f"孵蛋目标：{target_egg_group}组（不限物种）｜{'头目' if target_alpha else '普通'}｜"
        f"{gender_text}｜{cross_text}{predicted_text}"
    )
    lines.append("物种专属项（梦特、遗传技能、目标时装）在按蛋组模式下已自动关闭；库存粒子与时装保护继续生效。")

    if candidates:
        cross_used = candidates[0].cross_group_materials()
        if cross_used:
            cross_desc = "；".join(
                f"{m.species} {m.gender} {m.iv_string}（{'/'.join(m.egg_groups)}，{m.account} {m.position_label or '待采购'}）"
                for m in cross_used
            )
            lines.append(f"跨蛋组素材（经双蛋组母体单跳引入）：{cross_desc}")
        lines.append(f"库存预检：{candidates[0].inventory_audit_text()}")
        if candidates[0].root.purchases:
            lines.append(
                "仅用库存无法严格完成目标；以下路线先最大化使用库存。"
                "若包含需补购的兼容母体，请先确认合法物种（优先 50/50 性别比、非宝宝形态）再购买。"
            )
        else:
            lines.append("库存预检通过：该路线可以完全使用现有已确认素材完成。")
        lines.append("")
        lines.append(f"找到 {len(candidates)} 个方案，方案 1 为当前{strategy_title}的推荐路线：")
        lines.append("")
        for idx, candidate in enumerate(candidates, 1):
            lines.append(f"方案 {idx}（预计成品：{candidate.root.output_species}）")
            lines.append("成本估算｜" + candidate.cost_report().summary())
            lines.append(candidate.description())
            lines.append("")
    else:
        lines.append("当前库存没有找到能严格保证目标蛋组结果的完整孵化链。")
        if min_inventory_v or min_purchase_v:
            lines.append("没有自动降低 V 数门槛。请补充符合条件的素材，或调整库存／补购最低 V 数后重试。")
        lines.append("")

    if missing:
        lines.append("需要补充或核对的素材：")
        lines.extend(f"- {item}" for item in missing)
    else:
        lines.append("没有发现额外缺口。")
    lines.append("")
    lines.append("提示：按蛋组规划会自动在合法物种中比较库存、步骤与真实指定性别费用。")
    return "\n".join(lines), candidates


def _make_report_with_candidates(
    inventory: list[Monster],
    species: str,
    target_gender: str,
    nature: str,
    iv_string: str,
    egg_groups: list[str],
    target_alpha: bool = False,
    allow_ditto: bool = True,
    strategy: str = "inventory",
    nature_strategy: str = "late",
    allow_alpha_materials: bool = False,
    excluded_ids: set[str] | frozenset[str] | None = None,
    intermediate_gender_strategy: str = "lock_all",
    need_hidden_ability: bool = False,
    target_moves: tuple[str, ...] | list[str] | None = None,
    convert_maternal_with_ditto: bool = False,
    preferred_material_ids: set[str] | frozenset[str] | None = None,
    cost_pricing=None,
    max_purchase_v: int | None = None,
    min_inventory_v: int = 0, min_purchase_v: int = 0, allow_lower_ditto: bool = False,
) -> tuple[str, list]:
    if not species.strip():
        return "请先填写目标种类。", []
    species_db = get_species_database()
    target_record = species_db.get(species, fuzzy=True)
    resolved_species = target_record.display_name if target_record else species.strip()
    target_line = species_db.evolution_line(target_record) if target_record else ()
    target_ancestry = species_db.ancestry(target_record) if target_record else ()
    linked_breeding_family = species_db.linked_breeding_family(target_record) if target_record else ()
    breeding_family = linked_breeding_family or tuple(
        record for record in target_line if "未发现" not in record.egg_groups
    )
    breeding_parent = species_db.breeding_parent(target_record) if target_record else None
    offspring_record = species_db.breeding_offspring(target_record) if target_record else None
    linked_gender_offspring = (
        species_db.breeding_offspring_by_gender(target_record)
        if linked_breeding_family and target_record
        else ()
    )

    if normalize_text(resolved_species) in {"百变怪", "ditto"}:
        return "百变怪不能通过孵蛋获得；它只能作为其他精灵的孵化素材。", []
    if target_record and breeding_parent is None:
        return f"{resolved_species} 没有可参与孵化的进化形态，不能作为常规孵化目标。", []
    if target_record and species_db.requires_incense_for_target(target_record):
        return (
            f"{resolved_species} 需要对应熏香才能作为子代孵出；熏香会占用父母的携带道具位，"
            "当前严格规划器尚未安全建模这项冲突，因此暂不生成可能误导你的路线。"
        ), []

    resolved_groups = list(egg_groups)
    if target_record:
        # The final form may be unable to breed (for example a baby Pokemon),
        # while its breeding parent has the actual usable egg groups.
        resolved_groups = list(breeding_parent.egg_groups) if breeding_parent else resolved_groups

    target_ivs = parse_iv_requirements(iv_string)
    excluded_id_set = {str(value) for value in (excluded_ids or ()) if str(value)}
    available_inventory = [monster for monster in inventory if monster.id not in excluded_id_set]
    excluded_count = len(inventory) - len(available_inventory)
    iv_protected_count = sum(monster.has_unrequested_perfect_iv(target_ivs) for monster in available_inventory)
    planning_inventory = [monster for monster in available_inventory
                          if not monster.has_unrequested_perfect_iv(target_ivs)]

    for monster in planning_inventory:
        record = species_db.get(monster.species, fuzzy=True)
        if record is None:
            continue
        monster.species = record.display_name
        if not monster.egg_groups:
            monster.egg_groups = list(record.egg_groups)
        if not monster.gender and record.allowed_genders == ("N",):
            monster.gender = "N"

    family_keys = {
        normalize_text(record.display_name)
        for record in breeding_family
    } or {normalize_text(resolved_species)}
    nature_key = normalize_nature(nature)
    reference_db = get_reference_database()
    try:
        selected_moves = reference_db.normalize_egg_move_selection(
            offspring_record.id if offspring_record else resolved_species, target_moves,
        )
    except ValueError as exc:
        return f"遗传技能设置无效：{exc}", []
    egg_move_donors: dict[str, tuple[str, ...]] = {}
    if selected_moves and offspring_record is not None:
        for move in selected_moves:
            egg_move_donors[move] = tuple(dict.fromkeys(
                route.direct_donor.species
                for route in reference_db.egg_move_routes(offspring_record.id, move)
            ))
    candidates, missing = find_chain_candidates(
        planning_inventory,
        resolved_species,
        target_gender,
        nature_key,
        target_ivs,
        resolved_groups,
        nature,
        target_allowed_genders=(
            tuple(gender for gender, _record in linked_gender_offspring)
            if linked_gender_offspring
            else (offspring_record or target_record).allowed_genders if target_record else None
        ),
        target_gender_species=tuple(
            (gender, record.display_name)
            for gender, record in linked_gender_offspring
        ) or None,
        target_alpha=target_alpha,
        allow_ditto=allow_ditto,
        strategy=strategy,
        target_family_species=tuple(record.display_name for record in breeding_family) or None,
        target_goal_species=tuple(record.display_name for record in target_ancestry) or None,
        offspring_species=offspring_record.display_name if offspring_record else resolved_species,
        breeding_species=breeding_parent.display_name if breeding_parent else resolved_species,
        nature_strategy=nature_strategy,
        allow_alpha_materials=allow_alpha_materials,
        intermediate_gender_strategy=intermediate_gender_strategy,
        need_hidden_ability=need_hidden_ability,
        target_moves=selected_moves,
        egg_move_donors=egg_move_donors,
        prefer_ditto=allow_ditto,
        convert_maternal_with_ditto=convert_maternal_with_ditto,
        preferred_material_ids=frozenset(preferred_material_ids or ()),
        cost_pricing=cost_pricing,
        max_purchase_v=max_purchase_v,
        min_inventory_v=min_inventory_v, min_purchase_v=min_purchase_v,
        allow_lower_ditto=allow_lower_ditto,
    )
    strategy_key = "cost" if str(strategy).strip().lower() in {"cost", "省钱规划", "最省钱", "总消耗价值"} else "steps" if str(strategy).strip().lower() in {"steps", "step", "步骤优先", "孵化次数优先"} else "inventory"
    strategy_title = {"cost": "总消耗价值优先", "steps": "步骤优先", "inventory": "库存优先"}[strategy_key]
    lines: list[str] = []
    if min_inventory_v:
        low_count = sum(m.planner_usable and m.v_count < min_inventory_v for m in planning_inventory)
        lines.append(f"库存最低 {min_inventory_v}V：{low_count} 只低于门槛，不参与常规配对。")
        planning_inventory = [m for m in planning_inventory if m.v_count >= min_inventory_v]
    target_inventory_genders = {
        normalize_gender(monster.gender)
        for monster in planning_inventory
        if monster.planner_usable and normalize_text(monster.species) in family_keys
    }
    resolved_group_keys = {normalize_text(group) for group in resolved_groups if normalize_text(group)}
    protected_alpha_materials = [
        monster
        for monster in planning_inventory
        if (
            monster.planner_usable
            and monster.is_alpha
            and not target_alpha
            and not allow_alpha_materials
            and (
                normalize_text(monster.species) in family_keys
                or (
                    allow_ditto
                    and normalize_text(monster.species) in {"百变怪", "ditto"}
                )
                or bool(resolved_group_keys & {normalize_text(group) for group in monster.egg_groups})
            )
        )
    ]
    eligible_inventory_dittos = [
        monster
        for monster in planning_inventory
        if (
            allow_ditto
            and monster.planner_usable
            and normalize_text(monster.species) in {"百变怪", "ditto"}
            and (
                monster.is_alpha
                if target_alpha
                else allow_alpha_materials or not monster.is_alpha
            )
        )
    ]

    if allow_lower_ditto and convert_maternal_with_ditto and candidates:
        reserved_used = candidates[0].root.used_ids
        eligible_inventory_dittos.extend(m for m in available_inventory if allow_ditto and m.id in reserved_used
                                         and m.v_count < min_inventory_v and normalize_text(m.species) in {"百变怪", "ditto"})
    if min_purchase_v:
        lines.append(f"补购最低 {min_purchase_v}V" + (f"，最高 {max_purchase_v}V。" if max_purchase_v else "。"))
    if convert_maternal_with_ditto and allow_lower_ditto:
        lines.append("转母例外：2V～6V 公体可配低一档的百变怪，仅此配对可低于库存或补购下限 1V。公体用护腕锁定唯一未重合的 V。")
    if excluded_count:
        lines.append(f"本次规划已排除 {excluded_count} 只受保护库存素材；记录仍保留在素材库存中。")
        lines.append("")
    if iv_protected_count:
        protected_stats = "、".join(STAT_NAMES[i] for i, value in enumerate(target_ivs) if value is None)
        lines.append(f"完整素材保护：目标 X 项（{protected_stats}）为 31 的 {iv_protected_count} 只库存素材"
                     "不参与本次规划，避免将多 V 素材按少 V 消耗；库存记录仍保留。")
        lines.append("")
    if target_record:
        ratio = (
            "尼多家族特殊规则：中间代锁母，最终成品锁公"
            if linked_gender_offspring and target_gender == "M"
            else "尼多家族特殊规则：中间代与成品均锁母"
            if linked_gender_offspring and target_gender == "F"
            else "无性别"
            if target_record.female_percent is None
            else f"雌性 {target_record.female_percent:g}%"
        )
        hatch_name = offspring_record.display_name if offspring_record else resolved_species
        selected_form_text = f"｜所选形态 {resolved_species}（孵化后进化）" if hatch_name != resolved_species else ""
        reuse_text = (
            f"｜中间代需先进化为 {breeding_parent.display_name} 再参与下一步"
            if breeding_parent and hatch_name != breeding_parent.display_name
            else ""
        )
        lines.append(
            f"孵蛋目标：{hatch_name}｜{'头目' if target_alpha else '普通'}｜"
            f"蛋组 {' / '.join(resolved_groups)}｜{ratio}{selected_form_text}{reuse_text}"
        )
        if target_alpha:
            lines.append("素材范围：头目目标仅使用头目素材。")
        elif allow_alpha_materials:
            lines.append("素材范围：普通与头目库存均可参与；最终子代仍严格为普通。")
        else:
            lines.append("素材范围：仅使用普通素材；头目库存已保护。")
            if protected_alpha_materials:
                protected_ditto_count = sum(
                    normalize_text(monster.species) in {"百变怪", "ditto"}
                    for monster in protected_alpha_materials
                )
                ditto_text = f"，其中百变怪 {protected_ditto_count} 只" if protected_ditto_count else ""
                lines.append(
                    f"库存保护提示：检测到 {len(protected_alpha_materials)} 只可关联本路线的头目素材"
                    f"{ditto_text}，本次不会使用。若确实要消耗它们，请勾选“普通目标允许使用头目素材”。"
                )
        if allow_ditto:
            used_dittos = [
                monster
                for monster in eligible_inventory_dittos
                if candidates and monster.id in candidates[0].root.used_ids
            ]
            if used_dittos:
                used_text = "；".join(
                    f"{monster.account or '账号未记录'} {monster.position_label or '未定位'} "
                    f"{monster.iv_string}"
                    for monster in used_dittos
                )
                lines.append(
                    f"百变怪策略：已把消耗库存百变怪作为优先约束，并在这些路线中继续优化采购与孵化次数；"
                    f"本方案使用 {used_text}。"
                )
            elif eligible_inventory_dittos:
                lines.append(
                    "百变怪策略：已检查符合素材类别的库存百变怪，但当前 IV 重叠无法在不降级素材、"
                    "不放弃目标保底的前提下接入最佳路线。"
                )
            else:
                lines.append("百变怪策略：已启用，但当前素材类别内没有已确认的库存百变怪可供规划。")
        else:
            lines.append(
                "百变怪支线策略：除一次性母体转换外，其他支线不使用百变怪。"
                if convert_maternal_with_ditto
                else "百变怪策略：本次不使用百变怪。"
            )
        if convert_maternal_with_ditto:
            lines.append("转母须保住公体原有的目标个体值。普通公体用更高档百变怪时，必须同时锁定目标性格并升 V。")
            if nature and str(nature_strategy).strip().lower() == "chain":
                lines.append("不变石链：由目标性格的一方携带不变之石；若公体要带护腕，须由同性格的百变怪锁性格。")
            if candidates and candidates[0].root.maternal_conversion:
                lines.append(
                    "母体转换：比较候选后，已单独使用目标公体＋百变怪锁母建立母系；"
                    "该权限独立于其他支线的百变怪开关。"
                )
            elif candidates and not target_inventory_genders.intersection({"F", "M"}):
                lines.append(
                    "母体来源：库存没有目标公体或母体，因此不绕行购买公体＋百变怪；"
                    + (
                        "步骤优先已直接采购较高档目标母体。"
                        if strategy_key == "steps"
                        else "库存优先会从最低实用档目标母体开始采购。"
                    )
                )
            elif candidates:
                lines.append(
                    "母体转换：本次候选未选择转母路线；可能现有母体系路线更合适，或没有可用的公体与百变怪组合。"
                )
        if need_hidden_ability:
            lines.append("梦特约束：成品必须保留梦特潜力；仅同进化线的梦特父母可以向该子代传递。")
        if selected_moves:
            lines.append(f"遗传技能：{'、'.join(selected_moves)}（库存携带者优先，缺失时按内置遗传链补购）")
        lines.append("")
    if candidates:
        lines.append(f"库存预检：{candidates[0].inventory_audit_text()}")
        if candidates[0].root.purchases:
            lines.append(
                "仅用库存无法严格完成目标；以下路线先最大化使用库存。"
                "交易行素材购买后可直接执行对应步骤，无需 OCR 扫描入库。"
            )
        else:
            lines.append("库存预检通过：该路线可以完全使用现有已确认素材完成。")
        lines.append("")
        lines.append(f"找到 {len(candidates)} 个方案，方案 1 为当前{strategy_title}的推荐路线：")
        if strategy_key == "cost":
            lines.append("按已报价的可行候选比较，缺价路线不视为完整成本；搜索保留有限候选，不保证全市场全局最低。")
        lines.append("")
        for index, candidate in enumerate(candidates, 1):
            lines.append(f"方案 {index}")
            lines.append("成本估算｜" + candidate.cost_report().summary())
            lines.append(candidate.description())
            lines.append("")
    else:
        lines.append("当前库存没有找到能严格保证目标结果的完整孵化链。")
        if min_inventory_v or min_purchase_v:
            lines.append("没有自动降低 V 数门槛。请补充符合条件的素材，或调整库存／补购最低 V 数后重试。")
        if selected_moves and offspring_record is not None:
            gap = _egg_move_gap_lines(
                available_inventory, planning_inventory, offspring_record, selected_moves,
                target_alpha=target_alpha, allow_alpha_materials=allow_alpha_materials, cost_pricing=cost_pricing,
            )
            if gap:
                lines.append("")
                lines.append("遗传技能缺口（技能须先传到下列与目标同蛋组的精灵，再传入目标）：")
                lines.extend(gap)
        lines.append("")

    if missing:
        lines.append("需要补充或核对的素材：")
        lines.extend(f"- {item}" for item in missing)
    else:
        lines.append("没有发现额外缺口。")

    lines.append("")
    lines.append("提示：当前规划覆盖种类、普通/头目、性别、IV、性格、蛋组、梦特潜力与所选遗传技能；特殊性别比例费用仍需人工确认。")
    return "\n".join(lines), candidates


def _particle_gap_lines(
    inventory: list[Monster], policy, target_ivs, excluded_ids, *, target_alpha: bool,
    allow_alpha_materials: bool, allow_ditto: bool, convert_maternal_with_ditto: bool,
    min_inventory_v: int = 0, allow_lower_ditto: bool = False,
) -> list[str]:
    """Per target particle with no usable carrier: who carries it and why each one is blocked."""
    from chain_planner import leaf_block_reason
    from cosmetics import particle_names
    excluded = {str(value) for value in (excluded_ids or ())}
    lines, alpha_blocked = [], False
    for particle in sorted(policy.target_particles):
        groups: dict[str, Counter] = {}
        for monster in inventory:
            if particle not in monster.particles:
                continue
            reason = "本次手动保护" if monster.id in excluded else leaf_block_reason(
                monster, target_ivs, target_alpha=target_alpha, allow_alpha_materials=allow_alpha_materials,
                allow_ditto=allow_ditto, convert_maternal_with_ditto=convert_maternal_with_ditto,
                min_inventory_v=min_inventory_v, allow_lower_ditto=allow_lower_ditto,
            )
            groups.setdefault(reason, Counter())[monster.species] += 1
        if "" in groups:
            continue
        parts = [
            f"{reason}：" + "、".join(f"{species} {count} 只" for species, count in species.most_common())
            for reason, species in sorted(groups.items(), key=lambda item: -sum(item[1].values()))
        ]
        lines.append(f"- {particle_names([particle])}：" + ("；".join(parts) if parts else "库存没有携带者"))
        alpha_blocked = alpha_blocked or "头目（未允许使用头目素材）" in groups
    if alpha_blocked:
        lines.append("勾选“普通目标允许使用头目素材”后重新规划，可用这些头目携带者把粒子传入（成品仍为普通）。")
    if lines:
        lines.append("粒子只能来自库存携带者；交易行补购的素材不带粒子。")
    return lines


def _egg_move_gap_lines(
    available: list[Monster], planning: list[Monster], offspring_record, moves, *,
    target_alpha: bool, allow_alpha_materials: bool, cost_pricing=None,
) -> list[str]:
    """Per selected move: owned entry species of its egg chains and why they were unusable."""
    species_db, reference = get_species_database(), get_reference_database()
    planning_ids = {monster.id for monster in planning}
    alpha_blocked = False
    lines = []
    for move in moves:
        entries = list(dict.fromkeys(
            route.direct_donor.species for route in reference.egg_move_routes(offspring_record.id, move)
        ))
        if not entries:
            continue
        parts = []
        for name in entries[:4]:
            record = species_db.get(name)
            family = [item.display_name for item in species_db.evolution_line(record)] if record else [name]
            owned = [monster for monster in available if monster.planner_usable and monster.species in family]
            label = "／".join(family)
            if not owned:
                parts.append(f"{label} 库存没有")
                continue
            protected = sum(monster.id not in planning_ids for monster in owned)
            wrong_tier = sum(monster.id in planning_ids and monster.is_alpha != target_alpha for monster in owned)
            usable = len(owned) - protected - wrong_tier
            detail = [f"可用 {usable} 只"]
            if wrong_tier and target_alpha:
                detail.append(f"普通 {wrong_tier} 只（头目目标不能用）")
            elif wrong_tier:
                detail.append(f"头目 {wrong_tier} 只" + ("（未允许使用头目素材）" if not allow_alpha_materials else ""))
                alpha_blocked = alpha_blocked or (usable == 0 and not allow_alpha_materials)
            if protected:
                detail.append(f"目标 X 项为 31 受保护 {protected} 只")
            parts.append(f"{label} " + "，".join(detail))
        lines.append(f"- {move}：{'；'.join(parts)}")
    if alpha_blocked:
        lines.append("勾选“普通目标允许使用头目素材”后重新规划，可用这些头目素材做技能支线（成品仍为普通）。")
    snapshot = getattr(cost_pricing, "snapshot", None)
    if lines and getattr(cost_pricing, "require_market_availability", False) and (snapshot is None or snapshot.stale):
        lines.append("交易行宝可梦行情目前已过期，规划不会自动补购遗传链素材；可在“成本与报价”中为所需素材手动报价后重新规划。")
    return lines


def make_report(
    inventory: list[Monster],
    species: str,
    target_gender: str,
    nature: str,
    iv_string: str,
    egg_groups: list[str],
    target_alpha: bool = False,
    allow_ditto: bool = True,
    strategy: str = "inventory",
    nature_strategy: str = "late",
    allow_alpha_materials: bool = False,
    excluded_ids: set[str] | frozenset[str] | None = None,
    intermediate_gender_strategy: str = "lock_all",
    need_hidden_ability: bool = False,
    target_moves: tuple[str, ...] | list[str] | None = None,
    convert_maternal_with_ditto: bool = False,
    preferred_material_ids: set[str] | frozenset[str] | None = None,
    min_inventory_v: int = 0, min_purchase_v: int = 0, allow_lower_ditto: bool = False,
    max_purchase_v: int | None = None,
    target_egg_group: str = "", allow_cross_group: bool = True,
) -> str:
    report, _candidates = make_report_with_candidates(
        inventory,
        species,
        target_gender,
        nature,
        iv_string,
        egg_groups,
        target_alpha,
        allow_ditto,
        strategy,
        nature_strategy,
        allow_alpha_materials,
        excluded_ids,
        intermediate_gender_strategy,
        need_hidden_ability,
        target_moves,
        convert_maternal_with_ditto,
        preferred_material_ids,
        min_inventory_v=min_inventory_v, min_purchase_v=min_purchase_v,
        allow_lower_ditto=allow_lower_ditto, max_purchase_v=max_purchase_v,
        target_egg_group=target_egg_group, allow_cross_group=allow_cross_group,
    )
    return report
