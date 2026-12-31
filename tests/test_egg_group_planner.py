from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from breeding_cost import ACTIVE_BOOK, PriceBook, material_record
from chain_planner import (
    GENDER_STRATEGY_MINIMAL,
    GENDER_STRATEGY_SMART,
    child_gender_policy,
    find_chain_candidates,
)
from egg_group_planner import find_egg_group_candidates, goal_species_allowed
from execution import (
    ExecutionPlan,
    build_execution_plan,
    is_virtual_species_placeholder,
)
from models import Monster
from planner import make_report_with_candidates
from species_data import BREEDABLE_EGG_GROUPS, get_species_database, normalize_breedable_egg_group

ANDROID_PY = Path(__file__).resolve().parents[1] / "android-app" / "app" / "src" / "main" / "python"
if str(ANDROID_PY) not in sys.path:
    sys.path.insert(0, str(ANDROID_PY))
import mobile_bridge  # noqa: E402


def _mon(
    mon_id: str,
    species: str,
    gender: str,
    ivs: list[int | None],
    *,
    nature: str = "爽朗",
    is_alpha: bool = False,
    particles: list[str] | None = None,
    has_particles: bool = False,
    is_costume: bool = False,
    egg_groups: list[str] | None = None,
) -> Monster:
    return Monster(
        id=mon_id,
        species=species,
        gender=gender,
        nature=nature,
        ivs=ivs,
        egg_groups=egg_groups or [],
        is_alpha=is_alpha,
        particles=particles or [],
        has_particles=has_particles or bool(particles),
        is_costume=is_costume,
        account="测试",
        source="测试",
        verified=True,
    )


def test_breedable_egg_groups_catalog():
    assert len(BREEDABLE_EGG_GROUPS) == 13
    assert "未发现" not in BREEDABLE_EGG_GROUPS
    assert "百变怪" not in BREEDABLE_EGG_GROUPS
    assert normalize_breedable_egg_group("陆上") == "陆上"
    assert normalize_breedable_egg_group("未发现") == ""
    assert normalize_breedable_egg_group("百变怪") == ""

    cands, missing = find_egg_group_candidates([], "未发现", "", "", [31, 31, None, None, None, None])
    assert not cands
    assert missing and "13 个可繁殖蛋组" in missing[0]


def test_species_mode_regression_and_genderless_preserved():
    inv = [
        _mon("m1", "小磁怪", "N", [31, None, None, None, None, None]),
        _mon("d1", "百变怪", "N", [None, 31, None, None, None, None]),
    ]
    cands, _ = find_chain_candidates(
        inv, "小磁怪", "", "", [31, 31, None, None, None, None], ["矿物"], allow_ditto=True
    )
    assert cands and cands[0].root.purchases == 0
    assert cands[0].offspring_species == "小磁怪"

    # In egg-group mode (矿物), genderless 小磁怪 must be excluded even with allow_ditto=True.
    eg_cands, _ = find_egg_group_candidates(
        inv, "矿物", "", "", [31, 31, None, None, None, None], allow_ditto=True
    )
    assert eg_cands
    assert eg_cands[0].offspring_species != "小磁怪"
    assert "m1" not in eg_cands[0].root.used_ids


def test_egg_group_non_inferior_to_single_species():
    # Two different 陆上 species hold disjoint IVs: species mode for either 喵喵 or 卡蒂狗
    # requires buying or extra steps if restricted to one species female, while egg-group mode uses both cleanly.
    inv = [
        _mon("a1", "喵喵", "F", [31, None, None, None, None, None]),
        _mon("a2", "卡蒂狗", "M", [None, 31, None, None, None, None]),
        _mon("a3", "小拉达", "F", [None, None, 31, None, None, None]),
        _mon("a4", "尾立", "M", [None, 31, None, None, None, None]),
    ]
    target_ivs = [31, 31, 31, None, None, None]
    eg_cands, _ = find_egg_group_candidates(inv, "陆上", "", "", target_ivs, allow_ditto=False)
    assert eg_cands
    eg_best = eg_cands[0].root
    assert eg_best.purchases == 0

    for sp in ("喵喵", "卡蒂狗", "小拉达", "尾立"):
        sp_cands, _ = find_chain_candidates(inv, sp, "", "", target_ivs, ["陆上"], allow_ditto=False)
        if sp_cands:
            assert (eg_best.purchases, eg_best.breeds) <= (sp_cands[0].root.purchases, sp_cands[0].root.breeds)


def test_cross_group_owned_mother_and_toggle_comparison():
    inv = [
        _mon("c1", "小火龙", "F", [31, None, None, None, None, None]),  # 怪兽 + 龙
        _mon("b1", "妙蛙种子", "M", [None, 31, None, None, None, None]),  # 怪兽 + 植物
    ]
    ivs = [31, 31, None, None, None, None]

    c_on, _ = find_egg_group_candidates(inv, "龙", "", "", ivs, allow_ditto=False, allow_cross_group=True)
    c_off, _ = find_egg_group_candidates(inv, "龙", "", "", ivs, allow_ditto=False, allow_cross_group=False)

    assert c_on and c_on[0].root.purchases == 0
    assert c_on[0].offspring_species == "小火龙"
    cross_mats = c_on[0].cross_group_materials()
    assert len(cross_mats) == 1 and cross_mats[0].species == "妙蛙种子"

    assert c_off and c_off[0].root.purchases == 1
    assert c_on[0].root.purchases <= c_off[0].root.purchases


def test_cross_group_via_ditto_converted_dual_group_male_without_general_ditto():
    # Even when allow_ditto=False, convert_maternal_with_ditto=True converts 小火龙♂ into 小火龙♀
    # and discovers 怪兽 as a legal single-hop secondary group for 龙 target!
    inv = [
        _mon("c1", "小火龙", "M", [31, None, None, None, None, None]),  # 怪兽 + 龙
        _mon("d1", "百变怪", "N", [31, None, None, None, None, None]),
        _mon("b1", "妙蛙种子", "M", [None, 31, None, None, None, None]),  # 怪兽 + 植物
    ]
    ivs = [31, 31, None, None, None, None]

    cands, _ = find_egg_group_candidates(
        inv,
        "龙",
        "",
        "",
        ivs,
        allow_ditto=False,
        convert_maternal_with_ditto=True,
        allow_cross_group=True,
    )
    assert cands
    assert cands[0].root.purchases == 0
    assert {"c1", "d1", "b1"} <= cands[0].root.used_ids


def test_cross_group_strict_single_hop_blocks_third_group():
    # Target = 龙. 小火龙♀ (怪兽/龙) opens 怪兽 as single-hop secondary group.
    # 妙蛙种子♀ (怪兽/植物) + 走路草♂ (植物) would be a 2-hop chain (龙 -> 怪兽 -> 植物),
    # which MUST be blocked!
    inv = [
        _mon("c1", "小火龙", "F", [31, None, None, None, None, None]),  # 怪兽/龙
        _mon("b1", "妙蛙种子", "F", [None, 31, None, None, None, None]),  # 怪兽/植物
        _mon("o1", "走路草", "M", [None, None, 31, None, None, None]),  # 植物 only!
    ]
    ivs = [31, 31, 31, None, None, None]
    cands, _ = find_egg_group_candidates(inv, "龙", "", "", ivs, allow_ditto=False, allow_cross_group=True)
    assert cands
    for cand in cands:
        assert "o1" not in cand.root.used_ids


def test_pure_male_material_and_finished_product_rules():
    # 1) Pure-male 飞腿郎♂ (人型) can be male donor for 人型 雌性 target!
    inv_f = [
        _mon("j1", "迷唇姐", "F", [31, None, None, None, None, None]),  # pure-female 人型
        _mon("h1", "飞腿郎", "M", [None, 31, None, None, None, None]),  # pure-male 人型
    ]
    cands_f, _ = find_egg_group_candidates(
        inv_f, "人型", "F", "", [31, 31, None, None, None, None], allow_ditto=False
    )
    assert cands_f and cands_f[0].root.purchases == 0
    assert cands_f[0].offspring_species == "迷唇娃"
    assert cands_f[0].root.gender == "F"

    # 2) Pure-male existing finished product (肯泰罗♂ 5V) matches directly even with allow_ditto=False!
    inv_tauros = [
        _mon("t1", "肯泰罗", "M", [31, 31, 31, None, 31, 31], nature="爽朗"),
    ]
    ivs_5v = [31, 31, 31, None, 31, 31]
    for desired_gender in ("", "M"):
        cands, _ = find_egg_group_candidates(
            inv_tauros, "陆上", desired_gender, "爽朗", ivs_5v, "爽朗", allow_ditto=False
        )
        assert cands and cands[0].root.breeds == 0 and cands[0].root.used_ids == frozenset({"t1"})

    # For Female target, pure-male 肯泰罗 cannot match directly.
    cands_tauros_f, _ = find_egg_group_candidates(
        inv_tauros, "陆上", "F", "爽朗", ivs_5v, "爽朗", allow_ditto=False
    )
    assert not cands_tauros_f or cands_tauros_f[0].root.breeds > 0

    # 3) Newly breeding pure-male requires allow_ditto=True.
    inv_breed_tauros = [
        _mon("t2", "肯泰罗", "M", [31, None, None, None, None, None]),
        _mon("d2", "百变怪", "N", [None, 31, None, None, None, None]),
    ]
    c_ditto_on, _ = find_egg_group_candidates(
        inv_breed_tauros, "陆上", "M", "", [31, 31, None, None, None, None], allow_ditto=True
    )
    assert c_ditto_on and c_ditto_on[0].root.purchases == 0 and c_ditto_on[0].offspring_species == "肯泰罗"

    c_ditto_off, _ = find_egg_group_candidates(
        inv_breed_tauros, "陆上", "M", "", [31, 31, None, None, None, None], allow_ditto=False
    )
    assert c_ditto_off and c_ditto_off[0].root.purchases >= 1
    assert c_ditto_off[0].offspring_species != "肯泰罗"


def test_pure_female_and_two_sex_evolution_rules():
    # Pure-female 大奶罐♀ must be rejected for unspecified & male targets, allowed only for female target.
    assert not goal_species_allowed("大奶罐", ("陆上",), "陆上", "")
    assert not goal_species_allowed("大奶罐", ("陆上",), "陆上", "M")
    assert goal_species_allowed("大奶罐", ("陆上",), "陆上", "F")

    # Single-sex evolutions whose offspring are two-sex MUST be treated as two-sex!
    assert goal_species_allowed("雪妖女", ("妖精", "矿物"), "妖精", "")
    assert goal_species_allowed("蜂女王", ("虫",), "虫", "")
    assert goal_species_allowed("艾路雷朵", ("不定形",), "不定形", "")
    assert goal_species_allowed("尼多兰", ("怪兽", "陆上"), "陆上", "")

    # Pure-female 大奶罐♀ can NEVER be used as a male-producing donor branch even when target_gender == "F"!
    inv = [
        _mon("miltank1", "大奶罐", "F", [31, None, None, None, None, None]),
        _mon("miltank2", "大奶罐", "F", [None, 31, None, None, None, None]),
        _mon("m1", "喵喵", "M", [None, None, 31, None, None, None]),
    ]
    cands, _ = find_egg_group_candidates(
        inv, "陆上", "F", "", [31, 31, 31, None, None, None], allow_ditto=False
    )
    assert cands
    # A route cannot use BOTH 大奶罐 because one branch must produce a Male donor!
    assert not ({"miltank1", "miltank2"} <= cands[0].root.used_ids)


def test_downstream_driven_child_gender_policy():
    # 1) Both unbuilt two-sex branches inside target group -> minimal/smart allows "random".
    inv_same = [
        _mon("f1", "喵喵", "F", [31, None, None, None, None, None]),
        _mon("m1", "卡蒂狗", "M", [None, 31, None, None, None, None]),
        _mon("f2", "小拉达", "F", [None, 31, None, None, None, None]),
        _mon("m2", "尾立", "M", [None, None, 31, None, None, None]),
    ]
    cands_same, _ = find_egg_group_candidates(
        inv_same,
        "陆上",
        "",
        "",
        [31, 31, 31, None, None, None],
        allow_ditto=False,
        intermediate_gender_strategy=GENDER_STRATEGY_MINIMAL,
    )
    assert cands_same and cands_same[0].root.purchases == 0
    root = cands_same[0].root
    assert root.action is not None
    # Both children of the final step are newly bred two-sex lines inside 陆上 -> at least the first can be random!
    p_a = child_gender_policy(
        root.action.parent_a, root, "", GENDER_STRATEGY_MINIMAL, root.action.parent_b, target_egg_group="陆上"
    )
    p_b = child_gender_policy(
        root.action.parent_b, root, "", GENDER_STRATEGY_MINIMAL, root.action.parent_a, target_egg_group="陆上"
    )
    assert "random" in {p_a, p_b}

    # 2) Cross-group mate: 小火龙 (怪兽/龙) mating with 妙蛙种子♂ (怪兽/植物) for 龙 target -> 小火龙 MUST lock "F", NOT "random"!
    inv_cross = [
        _mon("cf1", "小火龙", "F", [31, None, None, None, None, None]),
        _mon("cm1", "小火龙", "M", [None, 31, None, None, None, None]),
        _mon("bf1", "妙蛙种子", "F", [None, 31, None, None, None, None]),
        _mon("bm1", "妙蛙种子", "M", [None, None, 31, None, None, None]),
    ]
    cands_cross, _ = find_egg_group_candidates(
        inv_cross,
        "龙",
        "",
        "",
        [31, 31, 31, None, None, None],
        allow_ditto=False,
        allow_cross_group=True,
        intermediate_gender_strategy=GENDER_STRATEGY_MINIMAL,
    )
    assert cands_cross and cands_cross[0].root.purchases == 0
    croot = cands_cross[0].root
    assert croot.action is not None
    # Mother branch (小火龙) is paired with out-of-group sibling (妙蛙种子), so mother MUST lock F and sibling MUST lock M!
    assert child_gender_policy(
        croot.action.parent_a, croot, "", GENDER_STRATEGY_MINIMAL, croot.action.parent_b, target_egg_group="龙"
    ) == "locked"
    assert child_gender_policy(
        croot.action.parent_b, croot, "", GENDER_STRATEGY_MINIMAL, croot.action.parent_a, target_egg_group="龙"
    ) == "locked"


def test_exact_gender_fee_ranking_and_cost_cross_group_purchase():
    db = get_species_database()
    eevee_id = db.get("伊布").id
    meowth_id = db.get("喵喵").id

    # 50/50 喵喵 (5,000 fee) must outrank 12.5% 伊布 (21,000 fee) when gender lock is needed!
    inv = [
        _mon("e1", "伊布", "F", [31, None, None, None, None, None]),
        _mon("m1", "喵喵", "F", [31, None, None, None, None, None]),
        _mon("f1", "尾立", "M", [None, 31, None, None, None, None]),
    ]
    book = PriceBook({"gender_overrides": {f"{eevee_id}:F": 21000, f"{meowth_id}:F": 5000}})
    cands, _ = find_egg_group_candidates(
        inv, "陆上", "F", "", [31, 31, None, None, None, None],
        allow_ditto=False, strategy="cost", cost_pricing=book,
    )
    assert cands
    assert cands[0].offspring_species == "喵喵"

    # Flipping override so 伊布 is cheaper must flip the preference (proving exact PriceBook lookup!).
    book_flip = PriceBook({"gender_overrides": {f"{eevee_id}:F": 1000, f"{meowth_id}:F": 9000}})
    cands_flip, _ = find_egg_group_candidates(
        inv, "陆上", "F", "", [31, 31, None, None, None, None],
        allow_ditto=False, strategy="cost", cost_pricing=book_flip,
    )
    assert cands_flip
    assert cands_flip[0].offspring_species == "伊布"

    # Cost mode cross-group male purchase: dual-group 小火龙♀ (怪兽/龙) in 龙 target.
    # Quote 怪兽 male much cheaper than 龙 male -> cost mode picks 怪兽 male purchase!
    inv_dual = [_mon("ch1", "小火龙", "F", [31, None, None, None, None, None])]
    dragon_probe = _mon("p_dr", "龙组兼容雄性", "M", [None, 31, None, None, None, None], nature="", egg_groups=["龙"])
    monster_probe = _mon("p_mo", "怪兽组兼容雄性", "M", [None, 31, None, None, None, None], nature="", egg_groups=["怪兽"])
    book_cross = PriceBook({
        "prices": {
            material_record(dragon_probe, True)["key"]: 50000,
            material_record(monster_probe, True)["key"]: 4000,
        }
    })
    cands_cost, _ = find_egg_group_candidates(
        inv_dual, "龙", "", "", [31, 31, None, None, None, None],
        allow_ditto=False, strategy="cost", allow_cross_group=True, cost_pricing=book_cross,
    )
    assert cands_cost
    assert any("怪兽" in item for item in cands_cost[0].purchase_requirements())


def test_purchased_mother_preselection_and_completion_virtual_guard(tmp_path):
    # Only male in 陆上 -> planner buys a virtual 陆上组兼容雌性 mother.
    inv = [_mon("m1", "卡蒂狗", "M", [None, 31, None, None, None, None])]
    ivs = [31, 31, None, None, None, None]
    report, cands = make_report_with_candidates(
        inv, "", "", "", "31/31/x/x/x/x", [], allow_ditto=False, target_egg_group="陆上", allow_cross_group=True
    )
    assert cands and "陆上组（不限物种）" in report
    plan = build_execution_plan(cands[0])
    assert plan.target_egg_group == "陆上"

    vsteps = plan.virtual_mother_steps()
    assert len(vsteps) == 1
    step = vsteps[0]
    assert is_virtual_species_placeholder(step.child.species)

    options = plan.valid_mother_species_for_step(step.number)
    names = [opt["species"] for opt in options]
    assert "喵喵" in names
    assert "大奶罐" not in names  # pure-female forbidden for unspecified target!
    eevee_opt = next(opt for opt in options if opt["species"] == "伊布")
    assert eevee_opt["female_percent"] == 12.5 and "特殊性别比" in eevee_opt["hint"]

    # Illegal assignment rejected.
    with pytest.raises(ValueError):
        plan.assign_purchased_mother_species(step.number, "大奶罐")
    with pytest.raises(ValueError):
        plan.assign_purchased_mother_species(step.number, "迷唇姐")

    # Legal assignment updates plan + cost summary cleanly.
    res = plan.assign_purchased_mother_species(step.number, "喵喵")
    assert res["species"] == "喵喵"
    assert not plan.virtual_mother_steps()
    assert plan.steps[0].child.species == "喵喵"
    assert "喵喵" in (plan.steps[0].parent_a_label + plan.steps[0].parent_b_label)

    # Round-trip persistence and legacy backward compatibility.
    restored = ExecutionPlan.from_dict(plan.to_dict())
    assert restored.target_egg_group == "陆上"
    assert restored.allow_cross_group is True
    assert restored.steps[0].child.species == "喵喵"

    legacy = ExecutionPlan.from_dict({"id": "legacy-1", "target_species": "伊布"})
    assert legacy.target_egg_group == ""
    assert legacy.allow_cross_group is True

    # Test mobile_bridge completion guard against virtual placeholder writeback!
    mobile_inv = [
        _mon("m1", "卡蒂狗", "M", [None, 31, None, None, None, None]).to_dict(),
        _mon("m2", "尾立", "M", [None, None, 31, None, None, None]).to_dict(),
    ]
    inv_json = json.dumps(mobile_inv, ensure_ascii=False)
    req_json = json.dumps({
        "target_egg_group": "陆上",
        "allow_cross_group": True,
        "ivs": [31, 31, 31, None, None, None],
        "allow_ditto": False,
    }, ensure_ascii=False)
    resp_json = mobile_bridge.generate_plan(inv_json, req_json)
    gen = json.loads(resp_json)
    assert gen["ok"] and gen["plan"]["virtual_mother_steps"]
    vnum = gen["plan"]["virtual_mother_steps"][0]

    # Completing step with virtual mother without choosing real species MUST fail!
    bad = json.loads(mobile_bridge.complete_step(
        inv_json, resp_json,
        json.dumps({"number": vnum, "gender": "F"}, ensure_ascii=False),
    ))
    assert not bad["ok"]
    assert "母体精灵" in bad["error"]

    # Pre-assigning real mother species works cleanly too.
    assigned_json = mobile_bridge.assign_mother_species(inv_json, resp_json, vnum, "喵喵")
    assigned = json.loads(assigned_json)
    assert assigned["ok"] and vnum not in assigned["response"]["plan"]["virtual_mother_steps"]

    # Supplying actual_mother_species directly at completion also succeeds and writes real species!
    good = json.loads(mobile_bridge.complete_step(
        inv_json, resp_json,
        json.dumps({"number": vnum, "gender": "F", "actual_mother_species": "喵喵"}, ensure_ascii=False),
    ))
    assert good["ok"]
    saved_species = [m["species"] for m in good["inventory"]]
    assert "喵喵" in saved_species
    assert not any(is_virtual_species_placeholder(sp) for sp in saved_species)


def test_shared_meets_final_target_parity_and_existing_protections():
    inv = [
        _mon("p1", "喵喵", "M", [31, 31, 31, None, 31, 31], nature="爽朗", particles=["南瓜"]),
        _mon("p2", "小拉达", "F", [31, 31, 31, None, 31, 31], nature="爽朗", is_costume=True),
        _mon("p3", "尾立", "F", [31, 31, 31, 31, 31, 31], nature="爽朗"),  # extra X-stat 31!
    ]
    ivs = [31, 31, 31, None, 31, 31]
    cands, _ = find_egg_group_candidates(inv, "陆上", "", "爽朗", ivs, "爽朗", allow_ditto=False)
    assert cands
    # None of p1 (particle), p2 (costume), or p3 (extra 31 in SpA) may be consumed or matched as unprotected stock!
    assert not ({"p1", "p2", "p3"} & cands[0].root.used_ids)

    plan = build_execution_plan(cands[0])
    # Shared meets_final_target matches mobile_bridge._meets_final_target identically.
    ok_child = _mon("c_ok", "喵喵", "F", ivs, nature="爽朗")
    bad_group = _mon("c_bad_g", "凯西", "F", ivs, nature="爽朗")  # 人型, not 陆上
    bad_pure_f = _mon("c_bad_f", "大奶罐", "F", ivs, nature="爽朗")  # pure-female forbidden for unspecified gender
    for sample, expected in ((ok_child, True), (bad_group, False), (bad_pure_f, False)):
        assert plan.meets_final_target(sample) is expected
        assert mobile_bridge._meets_final_target(plan, sample) is expected


def test_late_nature_strategy_with_owned_5v_male_and_maternal_phase():
    ivs = [31, 31, 31, None, 31, 31]
    # Case A: Owned 5V wrong-nature male + 4V target-nature female in 陆上 -> 1 breed finish!
    inv_finish = [
        _mon("m5", "卡蒂狗", "M", ivs, nature="淘气"),
        _mon("f4", "喵喵", "F", [31, 31, 31, None, 31, None], nature="爽朗"),
    ]
    cands_a, _ = find_egg_group_candidates(
        inv_finish, "陆上", "", "爽朗", ivs, "爽朗",
        allow_ditto=False, nature_strategy="late",
    )
    assert cands_a
    assert cands_a[0].root.purchases == 0
    assert cands_a[0].root.breeds == 1
    assert cands_a[0].offspring_species == "喵喵"

    # Case B: Maternal phase with only 大奶罐♀ + males -> must still reject 大奶罐 for unspecified target gender!
    inv_mat = [
        _mon("mk", "大奶罐", "F", [31, 31, 31, None, 31, None], nature="淘气"),
        _mon("m1", "尾立", "M", [None, 31, 31, None, 31, 31], nature="淘气"),
    ]
    cands_b, _ = find_egg_group_candidates(
        inv_mat, "陆上", "", "爽朗", ivs, "爽朗",
        allow_ditto=False, nature_strategy="late",
    )
    assert cands_b
    assert cands_b[0].offspring_species != "大奶罐"


def test_random_gender_mismatch_replan_stays_in_egg_group_mode():
    mobile_inv = [
        _mon("f1", "喵喵", "F", [31, None, None, None, None, None]).to_dict(),
        _mon("m1", "卡蒂狗", "M", [None, 31, None, None, None, None]).to_dict(),
        _mon("f2", "小拉达", "F", [None, 31, None, None, None, None]).to_dict(),
        _mon("m2", "尾立", "M", [None, None, 31, None, None, None]).to_dict(),
    ]
    inv_json = json.dumps(mobile_inv, ensure_ascii=False)
    req_json = json.dumps({
        "target_egg_group": "陆上",
        "allow_cross_group": True,
        "ivs": [31, 31, 31, None, None, None],
        "allow_ditto": False,
        "intermediate_gender_strategy": "minimal",
    }, ensure_ascii=False)
    resp_json = mobile_bridge.generate_plan(inv_json, req_json)
    gen = json.loads(resp_json)
    assert gen["ok"] and gen["plan"]["target_egg_group"] == "陆上"
    first_step = gen["plan"]["steps"][0]
    expected_gender = first_step["child"]["gender"]
    opposite = "M" if expected_gender == "F" else "F"
    replan_res = json.loads(mobile_bridge.complete_step(
        inv_json, resp_json,
        json.dumps({"number": first_step["number"], "gender": opposite}, ensure_ascii=False),
    ))
    assert replan_res["ok"]
    paused_plan = replan_res["response"]["plan"]
    assert paused_plan["needs_replan"] is True
    assert paused_plan["target_egg_group"] == "陆上"
    # Replan using saved planning_options -> stays in egg-group mode!
    new_resp = json.loads(mobile_bridge.generate_plan(
        json.dumps(replan_res["inventory"], ensure_ascii=False),
        json.dumps(paused_plan["planning_options"], ensure_ascii=False),
    ))
    assert new_resp["ok"]
    assert new_resp["plan"]["target_egg_group"] == "陆上"
    assert new_resp["plan"]["allow_cross_group"] is True

