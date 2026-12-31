"""End-to-end material boundaries, including the scoped Ditto exception."""
import json
from itertools import combinations

import pytest

from chain_planner import ChainState, SpeciesProfile, _maternal_conversion_candidates
from execution import build_execution_plan
from models import Monster
from planner import STAT_NAMES, make_report_with_candidates
from planner_worker import calculate, decode_result, encode_request
from test_mobile_bridge import _load_bridge
from test_planner_worker import sample_request


def material(key, gender, perfect, **kw):
    return Monster(id=key, species="百变怪" if gender == "N" else "伊布", gender=gender,
                   ivs=[31 if i in perfect else 8 for i in range(6)], **kw)


def plan(inventory, level=3, nature="", gender="F", **kw):
    return make_report_with_candidates(inventory, "伊布", gender, nature,
        "/".join(["31"] * level + ["x"] * (6-level)), ["陆上"], **kw)


def leaves(state):
    if state.leaf:
        yield state.leaf
    else:
        yield from leaves(state.action.parent_a)
        yield from leaves(state.action.parent_b)


def test_all_one_tier_shapes_need_exactly_one_male_brace():
    profile = SpeciesProfile("伊布", "伊布", ("陆上",), False, ("F", "M"))

    def state(mask, gender):
        return ChainState(species="伊布" if gender == "M" else "百变怪", gender=gender,
                          egg_groups=("陆上",) if gender == "M" else (), mask=mask, has_nature=False,
                          nature="", is_alpha=False, used_ids=frozenset({gender}),
                          generation=0, breeds=0, braces=0, everstones=0, material_v=mask.bit_count())

    for v in range(2, 7):
        masks = lambda n: [sum(1 << i for i in bits) for bits in combinations(range(6), n)]
        for male_mask in masks(v):
            for ditto_mask in masks(v-1):
                children = _maternal_conversion_candidates(
                    [state(male_mask, "M")], [state(ditto_mask, "N")], profile, 63,
                    min_inventory_v=v, allow_lower_ditto=True)
                assert bool(children) == (ditto_mask & male_mask == ditto_mask)
                for child in children:
                    assert child.mask == male_mask and child.gender == "F"
                    assert child.force_gender_lock and child.maternal_conversion
                    assert child.action.item_a == STAT_NAMES[(male_mask ^ ditto_mask).bit_length()-1]+"护腕"
                    assert not child.action.item_b


@pytest.mark.parametrize("v", range(2, 7))
def test_lower_conversion_works_at_every_floor_and_executes(v):
    stock = [material("male", "M", range(v)), material("ditto", "N", range(v-1))]
    r, c = plan(stock, v, allow_ditto=False, convert_maternal_with_ditto=True,
                allow_lower_ditto=True, min_inventory_v=v, max_purchase_v=1)
    assert c and c[0].root.used_ids == {"male", "ditto"}, r
    step, = build_execution_plan(c[0]).steps
    assert step.child.gender == "F" and step.child.v_count == v
    assert "不使用 3V＋2V" not in r


@pytest.mark.parametrize("strategy", ["inventory", "cost", "steps"])
def test_inventory_floor_is_not_purchase_floor_or_soft_preference(strategy):
    stock = [material("low", "F", [0], nature="固执"), material("also-low", "M", [1])]
    r, c = plan(stock, strategy=strategy, min_inventory_v=2,
                max_purchase_v=1, preferred_material_ids={"low"}, allow_ditto=False)
    assert c and "库存最低 2V" in r, r
    for route in c:
        assert all(m.id.startswith("buy:") and m.v_count == 1 for m in leaves(route.root))
    r, c = plan(stock, 4, strategy=strategy, min_inventory_v=2, min_purchase_v=2,
                max_purchase_v=2, allow_ditto=False)
    assert c, r
    for route in c:
        assert all(m.id.startswith("buy:") and m.v_count == 2 for m in leaves(route.root))


def test_unknown_zero_and_thirty_do_not_count_toward_either_limit():
    low = Monster(id="one", species="伊布", gender="F", ivs=[31, 0, 30, None, 1, 2])
    assert low.v_count == 1
    r, c = make_report_with_candidates([low], "伊布", "F", "", "31/0/30/x/x/x", ["陆上"],
                                        min_inventory_v=2, min_purchase_v=2, strategy="steps")
    assert not c and "没有自动降低" in r


@pytest.mark.parametrize("nature", ["", "固执"])
def test_equal_to_goal_purchase_floor_does_not_require_a_lower_parent(nature):
    r, c = plan([], 2, nature, min_purchase_v=2, max_purchase_v=2,
                nature_strategy="chain", allow_ditto=False)
    assert c and c[0].root.breeds == 1, r
    assert all(m.v_count == 2 for m in leaves(c[0].root))
    assert c[0].root.nature == nature


def test_reserved_ditto_cannot_sneak_into_ordinary_nature_or_preferred_route():
    stock = [material("mother", "F", [0, 1]), material("ditto", "N", [0], nature="固执")]
    for allow in [True, False]:
        r, c = plan(stock, 2, "固执", min_inventory_v=2, allow_ditto=True, max_purchase_v=1,
                    convert_maternal_with_ditto=allow, allow_lower_ditto=True, nature_strategy="chain",
                    preferred_material_ids={"ditto"})
        assert c and all("ditto" not in route.root.used_ids for route in c), r


@pytest.mark.parametrize("block", ["disabled", "off", "excluded", "unverified", "alpha", "extra", "nature", "mismatch"])
def test_exception_never_overrides_other_protections(block):
    male = material("male", "M", [0, 1], nature="固执")
    ditto = material("ditto", "N", [2] if block == "mismatch" else [0],
                     verified=block != "unverified", is_alpha=block == "alpha")
    if block == "extra":
        ditto.ivs[5] = 31
    _, candidates = plan([male, ditto], 3 if block == "mismatch" else 2,
        "固执" if block == "nature" else "", nature_strategy="chain", allow_ditto=False,
        min_inventory_v=2, max_purchase_v=1, convert_maternal_with_ditto=block != "disabled",
        allow_lower_ditto=block != "off", excluded_ids={"ditto"} if block == "excluded" else set())
    assert all("ditto" not in c.root.used_ids for c in candidates)


def test_no_match_in_box_does_not_block_buying_the_correct_tier():
    r, c = plan([material("male", "M", [0, 1, 2]), material("wrong", "N", [0])],
                min_purchase_v=2, max_purchase_v=2, allow_ditto=False,
                convert_maternal_with_ditto=True, allow_lower_ditto=True)
    assert c and c[0].root.maternal_conversion and c[0].root.purchases == 1, r
    assert c[0].root.action.parent_b.leaf.v_count == 2
    assert c[0].root.action.parent_b.species == "百变怪"


def test_desktop_worker_propagates_floor_and_scoped_exception():
    values = list(sample_request()) + [1, {}, 2, 0, True]
    values[0] = [material("m", "M", [0, 1]), material("d", "N", [1])]
    values[1], values[2], values[5], values[15] = "伊布", "F", ["陆上"], True
    result = calculate(encode_request(values))
    report, candidates, error = decode_result(result)
    assert not error
    assert candidates and candidates[0].root.used_ids == {"m", "d"}, report


def test_mobile_preserves_material_settings_and_can_move_stone_to_ditto():
    bridge = _load_bridge()
    stock = [material("m", "M", [0, 1], nature="固执"), material("d", "N", [0], nature="固执")]
    options = dict(species="伊布", ivs=["31", "31", "X", "X", "X", "X"], lock_gender=True,
                   target_gender="F", nature="固执", nature_strategy="chain", min_inventory_v=2,
                   min_purchase_v=2, max_purchase_v=2, allow_lower_ditto=True,
                   allow_ditto=False, convert_maternal_with_ditto=True)
    data = json.loads(bridge.generate_plan(json.dumps([m.to_dict() for m in stock]), json.dumps(options)))
    assert data["ok"], data
    plan = data["plan"]
    step, = plan["steps"]
    assert step["child"]["nature"] == "固执" and step["child"]["gender"] == "F"
    assert step["parent_a_id"] == "m" and step["parent_b_id"] == "d"
    assert step["item_a"] == "攻击护腕" and step["item_b"] == "不变之石"
    for name in ("min_inventory_v", "min_purchase_v", "allow_lower_ditto"):
        assert plan["planning_options"][name] == options[name]


@pytest.mark.parametrize("limits", [
    dict(min_inventory_v=-1), dict(min_purchase_v=7), dict(min_inventory_v=True),
    dict(min_purchase_v="2"), dict(min_purchase_v=3, max_purchase_v=2), dict(allow_lower_ditto="false"),
])
def test_invalid_limits_fail_before_selection(limits):
    with pytest.raises(ValueError):
        plan([], **limits)

@pytest.mark.parametrize("stock_min,market_min,market_max,expected_steps", [
    (0, 3, 3, 2), (4, 0, 3, 2), (5, 0, 4, 1), (0, 4, 4, 1), (0, 5, 5, 1)
])
def test_saved_nature_checkpoint_never_requests_an_unusable_next_hand(
        stock_min, market_min, market_max, expected_steps):
    stock = [material("body", "F", range(5)), material("upper", "M", range(4))]
    r, c = plan(stock, 5, "固执", min_inventory_v=stock_min, min_purchase_v=market_min,
                max_purchase_v=market_max, allow_ditto=False, nature_strategy="late")
    assert c, r
    root = c[0].root
    assert root.has_nature and root.nature == "固执" and root.breeds == expected_steps
    assert "body" in root.used_ids
    for m in leaves(root):
        if m.id.startswith("buy:"):
            assert market_min <= m.v_count <= market_max
        else:
            assert m.v_count >= stock_min


def test_adding_exact_zero_does_not_lose_it_or_change_the_v_tier():
    m, d = material("m", "M", [0, 1]), material("d", "N", [0])
    m.ivs[5] = d.ivs[5] = 0
    opts = dict(allow_ditto=False, convert_maternal_with_ditto=True, allow_lower_ditto=True,
                min_inventory_v=2, max_purchase_v=1)
    r, c = make_report_with_candidates([m, d], "伊布", "F", "", "31/31/x/x/x/0", ["陆上"], **opts)
    assert c and c[0].root.used_ids == {"m", "d"}, r
    assert build_execution_plan(c[0]).steps[0].child.ivs == [31, 31, None, None, None, 0]
    d.ivs[5] = 9
    _, c = make_report_with_candidates([m, d], "伊布", "F", "", "31/31/x/x/x/0", ["陆上"], **opts)
    assert all("d" not in route.root.used_ids for route in c)


def test_lower_ditto_exception_is_limited_to_one_level_and_one_direction():
    for left, right, gender in [(3, 1, "F"), (2, 1, "M"), (1, 0, "F")]:
        m = material("m", "F" if gender == "M" else "M", range(left))
        d = material("d", "N", range(right))
        _, c = plan([m, d], left, gender=gender, allow_ditto=True, convert_maternal_with_ditto=True,
                    allow_lower_ditto=True)
        assert all(route.root.used_ids != {"m", "d"} for route in c)
