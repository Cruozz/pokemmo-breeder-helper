"""Egg-group breeding planner (species-agnostic target mode).

Shared by both Windows desktop and Android clients. Keeps the existing
single-species planner untouched while supporting true multi-species egg-group
optimization, single-hop cross-group donors for dual-egg-group mothers,
separated goal vs. material gender rules, and exact gender-fee accounting.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import combinations, permutations
from typing import Iterable

from breeding_cost import ACTIVE_BOOK, PriceBook, cost_search, cost_state_rank, material_record
from chain_planner import (
    ChainCandidate,
    ChainState,
    GENDER_STRATEGY_LOCK_ALL,
    SpeciesProfile,
    _conversion_v,
    _feature_diverse_beam,
    _fits_exact_subproblem,
    _forced_child,
    _group_key,
    _maternal_conversion_candidates,
    _material_usage_signature,
    _nature_floor_parents,
    _nature_matches,
    _nature_target_signature,
    _normalize_nature_for_chain,
    _normalize_strategy,
    _ordered_stat_pairs,
    _particle_seed_states,
    _plain_nature_hand_goals,
    _profile_for_hand_state,
    _purchase_v_allowed,
    _search_rank,
    _special_purchase_allowed,
    _state_rank,
    _stone_choices,
    gender_name,
    is_ditto,
    leaf_block_reason,
    normalize_intermediate_gender_strategy,
    normalize_text,
)
from cosmetics import ACTIVE_COSMETICS, cosmetic_signature, particle_names
from models import Monster, normalize_gender
from species_data import (
    BREEDABLE_EGG_GROUPS,
    get_species_database,
    normalize_breedable_egg_group,
)


@dataclass(frozen=True)
class SpeciesBreedingInfo:
    offspring_species: str
    breeding_species: str
    egg_groups: tuple[str, ...]
    output_genders: tuple[str, ...]
    gender_species: tuple[tuple[str, str], ...]
    female_percent: float | None
    needs_baby_evolution: bool

    def to_profile(self) -> SpeciesProfile:
        return SpeciesProfile(
            species=self.offspring_species,
            species_key=normalize_text(self.offspring_species),
            egg_groups=self.egg_groups,
            genderless=self.output_genders == ("N",),
            allowed_genders=self.output_genders,
            material_species=self.breeding_species or self.offspring_species,
            gender_species=self.gender_species,
        )


@lru_cache(maxsize=2048)
def species_breeding_info(
    species_name: str,
    fallback_groups: tuple[str, ...] = (),
) -> SpeciesBreedingInfo | None:
    """Resolve real PokeMMO breeding output traits for a species or placeholder."""
    cleaned = (species_name or "").strip()
    if not cleaned:
        return None
    if is_ditto(cleaned):
        return SpeciesBreedingInfo("百变怪", "百变怪", (), ("N",), (), None, False)
    db = get_species_database()
    record = db.get(cleaned, fuzzy=True)
    if record is None:
        groups = tuple(dict.fromkeys(g.strip() for g in fallback_groups if g and g.strip()))
        return SpeciesBreedingInfo(cleaned, cleaned, groups, ("F", "M"), (), 50.0, False)
    breedable = db.breeding_parent(record)
    offspring = db.breeding_offspring(record)
    if breedable is None or offspring is None:
        return None
    linked_family = db.linked_breeding_family(record)
    linked_by_gender = db.breeding_offspring_by_gender(record)
    output_genders = tuple(gender for gender, _rec in linked_by_gender) or offspring.allowed_genders
    gender_species = (
        tuple((gender, rec.display_name) for gender, rec in linked_by_gender)
        if linked_family
        else ()
    )
    actual_parent = record if "未发现" not in record.egg_groups else breedable
    egg_groups = tuple(actual_parent.egg_groups)
    female_percent = 50.0 if linked_family else offspring.female_percent
    needs_baby = bool(offspring.id != breedable.id and not linked_family)
    return SpeciesBreedingInfo(
        offspring_species=offspring.display_name,
        breeding_species=actual_parent.display_name,
        egg_groups=egg_groups,
        output_genders=output_genders,
        gender_species=gender_species,
        female_percent=female_percent,
        needs_baby_evolution=needs_baby,
    )


def goal_species_allowed(
    species_name: str,
    egg_groups: Iterable[str],
    target_egg_group: str,
    target_gender: str = "",
) -> bool:
    """Strict finished-product species rule for egg-group target mode.

    - Unspecified or Male target: two-sex or pure-male only (no pure-female, no genderless).
    - Female target: two-sex or pure-female only (no pure-male, no genderless).
    """
    if not species_name or is_ditto(species_name):
        return False
    group = normalize_breedable_egg_group(target_egg_group)
    if not group:
        return False
    tg_key = normalize_text(group)
    fallback = tuple(str(g).strip() for g in egg_groups if str(g).strip())
    info = species_breeding_info(species_name, fallback)
    if info is None:
        return False
    groups = info.egg_groups or fallback
    if tg_key not in _group_key(groups):
        return False
    if info.output_genders == ("N",) or not info.output_genders:
        return False
    desired = normalize_gender(target_gender)
    if desired == "F":
        return "F" in info.output_genders
    # For both "" (unspecified) and "M", exclude pure-female species so generic
    # egg-group stock is never locked to a female-only species.
    return "M" in info.output_genders


def _state_profile(state: ChainState) -> SpeciesProfile:
    if state.gender_species:
        allowed = tuple(gender for gender, _name in state.gender_species)
        return SpeciesProfile(
            state.species,
            normalize_text(state.species),
            tuple(state.egg_groups),
            False,
            allowed,
            state.breeding_species or state.output_species,
            state.gender_species,
        )
    info = species_breeding_info(state.species, tuple(state.egg_groups))
    if info is not None:
        return info.to_profile()
    return _profile_for_hand_state(state)


def _state_needs_baby(state: ChainState) -> bool:
    info = species_breeding_info(state.species, tuple(state.egg_groups))
    return bool(info and info.needs_baby_evolution)


def _state_gender_fee_key(state: ChainState, book: PriceBook | None) -> tuple[bool, int]:
    """Exact resolved gender fee bucket from PriceBook.gender_price (never coarse two-tier)."""
    if book is None:
        info = species_breeding_info(state.species, tuple(state.egg_groups))
        if info is None:
            return (False, 5000)
        if info.output_genders != ("F", "M") and not info.gender_species:
            return (False, 0)
        if info.female_percent in {0, 50, 100}:
            return (False, 5000)
        # Preserve exact female_percent distinction (e.g. 12.5% vs 25% vs 75% vs 87.5%)
        return (True, int(round((info.female_percent or 0.0) * 10)))
    price, _source = book.gender_price(state)
    if price is None:
        info = species_breeding_info(state.species, tuple(state.egg_groups))
        pct = int(round((info.female_percent or 0.0) * 10)) if info and info.female_percent is not None else -1
        return (True, pct)
    return (False, int(price))


def _species_fee_pair(species_name: str, egg_groups: tuple[str, ...], book: PriceBook | None) -> tuple:
    """Exact (F_fee, M_fee) signature for grouping interchangeable 1V leaves."""
    f_dummy = ChainState(species_name, "F", egg_groups, 0, False, "", False, frozenset(), 0, 0, 0, 0)
    m_dummy = ChainState(species_name, "M", egg_groups, 0, False, "", False, frozenset(), 0, 0, 0, 0)
    return (_state_gender_fee_key(f_dummy, book), _state_gender_fee_key(m_dummy, book))


def _cross_group_leaf_count(state: ChainState, tg_key: str) -> int:
    count = 0

    def walk(node: ChainState) -> None:
        nonlocal count
        if node.action is not None:
            walk(node.action.parent_a)
            walk(node.action.parent_b)
            return
        if not is_ditto(node.species) and tg_key not in _group_key(node.egg_groups):
            count += 1

    walk(state)
    return count


def _baby_step_count(state: ChainState) -> int:
    count = 0

    def walk(node: ChainState, is_root: bool = True) -> None:
        nonlocal count
        if node.action is None:
            return
        if not is_root and _state_needs_baby(node):
            count += 1
        walk(node.action.parent_a, False)
        walk(node.action.parent_b, False)

    walk(state, True)
    return count


def _egg_group_virtual_materials(
    target_group: str,
    target_ivs: list[int | None],
    need_nature: bool,
    nature_label: str,
    is_alpha: bool,
    allow_ditto: bool,
    existing_leaves: list[ChainState],
    *,
    secondary_groups: tuple[str, ...] = (),
    strategy: str = "inventory",
    allow_cross_group: bool = True,
    purchase_tier: int | None = None,
) -> list[ChainState]:
    """Generate target-group compatible purchase placeholders (and cheaper cross-group males in cost mode)."""
    required_stats = [i for i, v in enumerate(target_ivs) if v is not None]
    book = ACTIVE_BOOK.get()
    if book is not None:
        book.ensure_purchase_market()
    purchase_limit = getattr(book, "purchase_max_v", None)
    purchase_min = getattr(book, "purchase_min_v", 0)
    if purchase_min > target_ivs.count(31):
        return []
    if (
        purchase_tier is not None
        and purchase_limit is not None
        and purchase_tier > purchase_limit + sum(target_ivs[i] != 31 for i in required_stats)
    ):
        return []

    copies = max(4, 2 ** max(0, len(required_stats) - 1))
    alpha_copies = max(2, 2 ** max(0, len(required_stats) - 4))
    base_shapes = (
        [tuple(shape) for shape in combinations(required_stats, 2)]
        if is_alpha and len(required_stats) >= 2
        else [(stat_index,) for stat_index in required_stats]
    )
    if purchase_min:
        width = max(2 if is_alpha else 1, purchase_min)
        perfect = [i for i in required_stats if target_ivs[i] == 31]
        extras = [i for i in required_stats if target_ivs[i] != 31]
        base_shapes = [
            tuple(sorted((*fixed, *special)))
            for fixed in combinations(perfect, width)
            for length in range(len(extras) + 1)
            for special in combinations(extras, length)
        ]
        copies = max(2, 2 ** max(0, len(required_stats) - width))
    if purchase_tier is not None:
        if purchase_tier < max(2 if is_alpha else 1, purchase_min) or purchase_tier > len(required_stats):
            return []
        base_shapes = list(combinations(required_stats, purchase_tier))
        copies = alpha_copies = 2

    result: list[ChainState] = []
    sequence = 0

    def build_monster(
        species_label: str,
        gender: str,
        groups: tuple[str, ...],
        stat_indices: tuple[int, ...],
        has_nature: bool,
        role_suffix: str,
    ) -> tuple[Monster, int]:
        nonlocal sequence
        sequence += 1
        ivs: list[int | None] = [None] * 6
        mask = 0
        for idx in stat_indices:
            ivs[idx] = target_ivs[idx]
            mask |= 1 << idx
        shape = "-".join(str(idx) for idx in stat_indices) or "none"
        role = ("nature" if has_nature else "plain") + (f"-{role_suffix}" if role_suffix else "")
        monster = Monster(
            id=f"buy:{sequence}:{species_label}:{gender}:{shape}:{role}",
            species=species_label,
            gender=gender,
            nature=nature_label if has_nature else "",
            ivs=ivs,
            egg_groups=list(groups),
            is_alpha=is_alpha,
            account="待采购",
            source="需要补充",
            verified=True,
        )
        return monster, mask

    def add_material(
        species_label: str,
        gender: str,
        groups: tuple[str, ...],
        stat_indices: tuple[int, ...],
        has_nature: bool,
        *,
        state_species: str,
        role_suffix: str = "",
        material_copies: int | None = None,
    ) -> None:
        if not _purchase_v_allowed(sum(target_ivs[i] == 31 for i in stat_indices), is_alpha):
            return
        n_copies = copies if material_copies is None else material_copies
        for _ in range(n_copies):
            monster, mask = build_monster(species_label, gender, groups, stat_indices, has_nature, role_suffix)
            if book is not None and (book.require_market_availability or is_alpha):
                row = material_record(monster, True)
                book.materials[row["key"]] = row
                if not book.purchase_available(row):
                    continue
            result.append(
                ChainState(
                    species=state_species,
                    gender=gender,
                    egg_groups=groups,
                    mask=mask,
                    has_nature=has_nature,
                    nature=nature_label if has_nature else "",
                    is_alpha=is_alpha,
                    used_ids=frozenset({monster.id}),
                    generation=0,
                    breeds=0,
                    braces=0,
                    everstones=0,
                    purchases=1,
                    material_v=mask.bit_count(),
                    breeding_species=state_species,
                    is_virtual=True,
                    leaf=monster,
                )
            )

    generic_state_species = f"{target_group}组兼容素材"
    for gender in ("F", "M"):
        label = f"{target_group}组兼容雌性" if gender == "F" else f"{target_group}组兼容雄性"
        for shape in base_shapes:
            add_material(
                label,
                gender,
                (target_group,),
                shape,
                False,
                state_species=generic_state_species,
                role_suffix="egg-group-target",
                material_copies=alpha_copies if is_alpha else None,
            )
        if need_nature:
            nature_shapes = base_shapes if is_alpha or purchase_min or purchase_tier is not None else [()]
            for shape in nature_shapes:
                add_material(
                    label,
                    gender,
                    (target_group,),
                    shape,
                    True,
                    state_species=generic_state_species,
                    role_suffix="egg-group-target",
                    material_copies=alpha_copies if is_alpha else None,
                )

    # Complementary multi-IV nature holder when the user already owns a full-IV
    # wrong-nature breeder in the target egg group.
    target_mask = sum(1 << i for i in required_stats)
    tg_key = normalize_text(target_group)
    has_full_target = any(
        not s.is_virtual
        and not is_ditto(s.species)
        and tg_key in _group_key(s.egg_groups)
        and _fits_exact_subproblem(s, target_mask)
        and not s.has_nature
        for s in existing_leaves
    )
    if need_nature and len(required_stats) >= 2 and has_full_target and purchase_tier is None:
        for missing_stat in dict.fromkeys((required_stats[-1], required_stats[0])):
            comp_stats = tuple(i for i in required_stats if i != missing_stat)
            if is_alpha and len(comp_stats) < 2:
                continue
            for gender in ("F", "M"):
                label = f"{target_group}组兼容雌性" if gender == "F" else f"{target_group}组兼容雄性"
                add_material(
                    label,
                    gender,
                    (target_group,),
                    comp_stats,
                    True,
                    state_species=generic_state_species,
                    role_suffix="egg-group-comp",
                    material_copies=1,
                )

    # Virtual Ditto only when allow_ditto is enabled and a pure-male leaf exists
    # (so owned pure-male stock can still breed with a purchased Ditto if optimal).
    has_pure_male = any(
        not s.is_virtual
        and not is_ditto(s.species)
        and _state_profile(s).allowed_genders == ("M",)
        for s in existing_leaves
    )
    if allow_ditto and has_pure_male:
        for shape in base_shapes:
            add_material(
                "百变怪",
                "N",
                (),
                shape,
                False,
                state_species="百变怪",
                role_suffix="ditto",
                material_copies=alpha_copies if is_alpha else 2,
            )
        if need_nature:
            nature_shapes = base_shapes if is_alpha or purchase_min or purchase_tier is not None else [()]
            for shape in nature_shapes:
                add_material(
                    "百变怪",
                    "N",
                    (),
                    shape,
                    True,
                    state_species="百变怪",
                    role_suffix="ditto",
                    material_copies=alpha_copies if is_alpha else 2,
                )

    # Cost strategy: include cheaper cross-group male purchases ONLY when a
    # reliable quote exists (manual or fresh market) and is strictly cheaper
    # than the target group (or target group lacks a quote).
    if strategy == "cost" and allow_cross_group and secondary_groups and book is not None:
        target_prices: dict[tuple[tuple[int, ...], bool], int | None] = {}
        for shape in base_shapes:
            for has_nat in ((False, True) if need_nature else (False,)):
                if has_nat and not (is_alpha or purchase_min or purchase_tier is not None) and shape:
                    continue
                probe, _ = build_monster(f"{target_group}组兼容雄性", "M", (target_group,), shape, has_nat, "probe")
                row = material_record(probe, True)
                target_prices[(shape, has_nat)] = book.material_quote(row)[0]

        for sec_group in secondary_groups:
            sec_state_species = f"{sec_group}组兼容素材"
            sec_label = f"{sec_group}组兼容雄性"
            for shape in base_shapes:
                probe, _ = build_monster(sec_label, "M", (sec_group,), shape, False, "probe")
                row = material_record(probe, True)
                sec_price = book.material_quote(row)[0]
                t_price = target_prices.get((shape, False))
                if sec_price is not None and (t_price is None or sec_price < t_price):
                    add_material(
                        sec_label,
                        "M",
                        (sec_group,),
                        shape,
                        False,
                        state_species=sec_state_species,
                        role_suffix="cross-group-cost",
                        material_copies=2,
                    )
            if need_nature:
                nature_shapes = base_shapes if is_alpha or purchase_min or purchase_tier is not None else [()]
                for shape in nature_shapes:
                    probe, _ = build_monster(sec_label, "M", (sec_group,), shape, True, "probe")
                    row = material_record(probe, True)
                    sec_price = book.material_quote(row)[0]
                    t_price = target_prices.get((shape, True))
                    if sec_price is not None and (t_price is None or sec_price < t_price):
                        add_material(
                            sec_label,
                            "M",
                            (sec_group,),
                            shape,
                            True,
                            state_species=sec_state_species,
                            role_suffix="cross-group-cost",
                            material_copies=2,
                        )
    return result


def _egg_group_structured_search(
    leaves: list[ChainState],
    target_group: str,
    target_mask: int,
    need_nature: bool,
    output_gender_req: str,
    species_gender_rule: str,
    beam: int,
    strategy: str,
    preferred_ditto_ids: frozenset[str],
    *,
    secondary_group_keys: frozenset[str] = frozenset(),
    allow_cross_group: bool = True,
    allow_ditto: bool = True,
    exact: bool = False,
) -> list[ChainState]:
    """Unified multi-species DP/beam search for an egg-group target.

    Every step operates on concrete species profiles; subproblem memo tables
    are indexed by egg-group scope rather than running K separate full searches.
    """
    tg_key = normalize_text(target_group)
    book = ACTIVE_BOOK.get()
    ditto_leaves = [s for s in leaves if is_ditto(s.species)] if allow_ditto else []

    # Separate leaves into target-group leaves and single-hop cross-group leaves.
    tg_females: dict[int, list[ChainState]] = {}
    tg_males: dict[int, list[ChainState]] = {}
    pure_males: dict[int, list[ChainState]] = {}
    group_females: dict[tuple[str, int], list[ChainState]] = {}
    group_males: dict[tuple[str, int], list[ChainState]] = {}
    all_seed_masks: set[int] = set()
    group_seed_masks: dict[str, set[int]] = {}

    for state in leaves:
        if is_ditto(state.species) or state.effective_material_v != state.mask.bit_count():
            continue
        profile = _state_profile(state)
        gkeys = _group_key(state.egg_groups)
        in_target = tg_key in gkeys
        if in_target:
            if state.gender == "F":
                # Pure-female can serve as target-group mother ONLY when final species_gender_rule == "F".
                if "M" in profile.allowed_genders or species_gender_rule == "F":
                    tg_females.setdefault(state.mask, []).append(state)
                    all_seed_masks.add(state.mask)
            elif state.gender == "M":
                tg_males.setdefault(state.mask, []).append(state)
                if profile.allowed_genders == ("M",):
                    pure_males.setdefault(state.mask, []).append(state)
                if ditto_leaves:
                    all_seed_masks.add(state.mask)
        for gk in gkeys:
            if gk != tg_key and (not allow_cross_group or gk not in secondary_group_keys):
                continue
            if state.gender == "M":
                group_males.setdefault((gk, state.mask), []).append(state)
            elif state.gender == "F" and "M" in profile.allowed_genders:
                group_females.setdefault((gk, state.mask), []).append(state)
                group_seed_masks.setdefault(gk, set()).add(state.mask)
            if state.gender == "M" and ditto_leaves and "M" in profile.allowed_genders:
                group_seed_masks.setdefault(gk, set()).add(state.mask)

    memo_target: dict[tuple[str, int, bool], list[ChainState]] = {}
    memo_donor: dict[tuple[str, int, bool], list[ChainState]] = {}
    memo_group_f: dict[tuple[str, int, bool], list[ChainState]] = {}
    visiting: set[tuple[str, str, int, bool]] = set()
    profile_cache: dict[int, SpeciesProfile] = {}
    fee_cache: dict[int, tuple[bool, int]] = {}
    baby_flag_cache: dict[int, bool] = {}
    cross_count_cache: dict[int, int] = {}
    baby_count_cache: dict[int, int] = {}
    target_bits_total = target_mask.bit_count()
    target_beam = min(beam, 20)
    tg_donor_beam = min(beam, 14)
    sec_donor_beam = min(beam, 8)
    sec_female_beam = min(beam, 6)

    def fast_profile(state: ChainState) -> SpeciesProfile:
        sid = id(state)
        prof = profile_cache.get(sid)
        if prof is None:
            prof = _state_profile(state)
            profile_cache[sid] = prof
        return prof

    def fast_fee(state: ChainState) -> tuple[bool, int]:
        sid = id(state)
        fk = fee_cache.get(sid)
        if fk is None:
            fk = _state_gender_fee_key(state, book)
            fee_cache[sid] = fk
        return fk

    def fast_needs_baby(state: ChainState) -> bool:
        sid = id(state)
        nb = baby_flag_cache.get(sid)
        if nb is None:
            nb = _state_needs_baby(state)
            baby_flag_cache[sid] = nb
        return nb

    def fast_cross_count(state: ChainState) -> int:
        sid = id(state)
        val = cross_count_cache.get(sid)
        if val is not None:
            return val
        if state.action is None:
            val = 0 if (is_ditto(state.species) or tg_key in _group_key(state.egg_groups)) else 1
        else:
            val = fast_cross_count(state.action.parent_a) + fast_cross_count(state.action.parent_b)
        cross_count_cache[sid] = val
        return val

    def fast_baby_count(state: ChainState) -> int:
        sid = id(state)
        val = baby_count_cache.get(sid)
        if val is not None:
            return val
        if state.action is None:
            val = 0
        else:
            pa, pb = state.action.parent_a, state.action.parent_b
            val = (
                fast_baby_count(pa)
                + fast_baby_count(pb)
                + (1 if pa.action is not None and fast_needs_baby(pa) else 0)
                + (1 if pb.action is not None and fast_needs_baby(pb) else 0)
            )
        baby_count_cache[sid] = val
        return val

    def rank(state: ChainState, required_mask: int, require_nature: bool) -> tuple[object, ...]:
        ditto_penalty = int(bool(preferred_ditto_ids) and not bool(state.used_ids & preferred_ditto_ids))
        return (
            ditto_penalty,
            *_search_rank(state, strategy, required_mask, require_nature),
            fast_cross_count(state),
            fast_baby_count(state),
        )

    def trim(candidates: list[ChainState], required_mask: int, require_nature: bool, limit: int) -> list[ChainState]:
        unique: dict[tuple[object, ...], ChainState] = {}
        ranks: dict[tuple[object, ...], tuple[object, ...]] = {}
        for state in candidates:
            if not _fits_exact_subproblem(state, required_mask):
                continue
            if require_nature and not state.has_nature:
                continue
            profile = fast_profile(state)
            key = (
                (state.used_ids, ()) if state.purchases == 0 else _material_usage_signature(state.used_ids),
                _group_key(state.egg_groups),
                profile.allowed_genders,
                fast_fee(state),
                fast_needs_baby(state),
                state.gender,
                state.mask,
                state.has_nature,
                state.is_alpha,
                cosmetic_signature(state),
            )
            r = rank(state, required_mask, require_nature)
            if key not in unique or r < ranks[key]:
                unique[key] = state
                ranks[key] = r
        ranked = [unique[k] for k in sorted(unique, key=ranks.__getitem__)]
        if exact or len(ranked) <= limit:
            return ranked
        chosen: list[ChainState] = []
        seen_ids: set[int] = set()
        buckets: dict[tuple[object, ...], list[ChainState]] = {}
        for s in ranked:
            bkey = (_group_key(s.egg_groups), fast_fee(s), cosmetic_signature(s), s.purchases == 0)
            buckets.setdefault(bkey, []).append(s)
        per_bucket = max(2, limit // max(1, min(len(buckets), 6)))
        for items in buckets.values():
            for s in items[:per_bucket]:
                if id(s) not in seen_ids and len(chosen) < limit:
                    seen_ids.add(id(s))
                    chosen.append(s)
        for s in ranked:
            if id(s) not in seen_ids and len(chosen) < limit:
                seen_ids.add(id(s))
                chosen.append(s)
        return _feature_diverse_beam(chosen, limit)

    @lru_cache(maxsize=None)
    def ditto_for(required_mask: int, require_nature: bool) -> list[ChainState]:
        return [
            s for s in ditto_leaves
            if _fits_exact_subproblem(s, required_mask) and (not require_nature or s.has_nature)
        ]

    def build_donor_male(group_key: str, required_mask: int, require_nature: bool) -> list[ChainState]:
        """Build a male donor (or Ditto) usable for a mother in ``group_key``."""
        cache_key = (group_key, required_mask, require_nature)
        if cache_key in memo_donor:
            return memo_donor[cache_key]
        base = [
            s for s in group_males.get((group_key, required_mask), ())
            if not require_nature or s.has_nature
        ]
        # Single-hop rule: cross-group female branches only use seeds within ``group_key``.
        seeds = group_seed_masks.get(group_key, ())
        donor_limit = tg_donor_beam if group_key == tg_key else sec_donor_beam
        if not any(m & ~required_mask == 0 for m in seeds):
            memo_donor[cache_key] = trim(base, required_mask, require_nature, donor_limit)
            return memo_donor[cache_key]
        visit_key = ("donor", group_key, required_mask, require_nature)
        if visit_key in visiting:
            return trim(base, required_mask, require_nature, donor_limit)
        visiting.add(visit_key)
        candidates = list(base)
        bits = [i for i in range(6) if required_mask & (1 << i)]

        def build_group_female(req: int, nat: bool) -> list[ChainState]:
            if group_key == tg_key:
                # Target-group females can themselves be built recursively!
                return [
                    s for s in build_target("F", req, nat)
                    if "M" in fast_profile(s).allowed_genders
                ]
            fkey = (group_key, req, nat)
            if fkey in memo_group_f:
                return memo_group_f[fkey]
            f_base = [
                s for s in group_females.get((group_key, req), ())
                if not nat or s.has_nature
            ]
            f_visit = ("donor_f", group_key, req, nat)
            if f_visit in visiting:
                return trim(f_base, req, nat, sec_female_beam)
            visiting.add(f_visit)
            f_cands = list(f_base)
            f_bits = [i for i in range(6) if req & (1 << i)]

            def pair_group_f(ra: int, na: bool, rb: int, nb: bool, ba: int | None, bb: int | None) -> None:
                mothers = build_group_female(ra, na)
                if not mothers:
                    return
                mates = build_donor_male(group_key, rb, nb) + ditto_for(rb, nb)
                for fem in mothers:
                    prof = fast_profile(fem)
                    if "F" not in prof.allowed_genders or "M" not in prof.allowed_genders:
                        continue
                    for mate in mates:
                        if not is_ditto(mate.species) and group_key not in _group_key(mate.egg_groups):
                            continue
                        child = _forced_child(fem, mate, prof, "F", ba, bb, na, nb)
                        if child is not None:
                            f_cands.append(child)

            if nat:
                if not f_bits:
                    pair_group_f(0, True, 0, False, None, None)
                    pair_group_f(0, False, 0, True, None, None)
                else:
                    for st in f_bits:
                        hm = req & ~(1 << st)
                        pair_group_f(hm, True, req, False, None, st)
                        pair_group_f(req, False, hm, True, st, None)
            elif len(f_bits) == 1:
                st = f_bits[0]
                pair_group_f(0, False, req, False, None, st)
                pair_group_f(req, False, 0, False, st, None)
            elif len(f_bits) >= 2:
                for sa, sb in _ordered_stat_pairs(f_bits):
                    pair_group_f(req & ~(1 << sb), False, req & ~(1 << sa), False, sa, sb)

            visiting.remove(f_visit)
            memo_group_f[fkey] = trim(f_cands, req, nat, sec_female_beam)
            return memo_group_f[fkey]

        def pair_donor(req_a: int, nat_a: bool, req_b: int, nat_b: bool, ba: int | None, bb: int | None) -> None:
            females = build_group_female(req_a, nat_a)
            if females:
                males = build_donor_male(group_key, req_b, nat_b)
                dittos = ditto_for(req_b, nat_b)
                mates = males + dittos
                for fem in females:
                    prof = fast_profile(fem)
                    if "M" not in prof.allowed_genders:
                        continue
                    for mate in mates:
                        if not is_ditto(mate.species) and group_key not in _group_key(mate.egg_groups):
                            continue
                        child = _forced_child(fem, mate, prof, "M", ba, bb, nat_a, nat_b)
                        if child is not None:
                            candidates.append(child)
            if ditto_leaves:
                dittos = ditto_for(req_b, nat_b)
                if dittos:
                    males = build_donor_male(group_key, req_a, nat_a)
                    for male in males:
                        prof = fast_profile(male)
                        if "M" not in prof.allowed_genders:
                            continue
                        for ditto in dittos:
                            child = _forced_child(male, ditto, prof, "M", ba, bb, nat_a, nat_b)
                            if child is not None:
                                candidates.append(child)

        if require_nature:
            if not bits:
                pair_donor(0, True, 0, False, None, None)
                pair_donor(0, False, 0, True, None, None)
            else:
                for stat in bits:
                    hmask = required_mask & ~(1 << stat)
                    pair_donor(hmask, True, required_mask, False, None, stat)
                    pair_donor(required_mask, False, hmask, True, stat, None)
        elif len(bits) == 1:
            stat = bits[0]
            pair_donor(0, False, required_mask, False, None, stat)
            pair_donor(required_mask, False, 0, False, stat, None)
        elif len(bits) >= 2:
            for sa, sb in _ordered_stat_pairs(bits):
                pair_donor(required_mask & ~(1 << sb), False, required_mask & ~(1 << sa), False, sa, sb)

        visiting.remove(visit_key)
        memo_donor[cache_key] = trim(candidates, required_mask, require_nature, donor_limit)
        return memo_donor[cache_key]

    def mates_for_mother(mother: ChainState, req_b: int, nat_b: bool) -> list[ChainState]:
        result: list[ChainState] = list(ditto_for(req_b, nat_b))
        m_groups = _group_key(mother.egg_groups)
        for gk in m_groups:
            if gk == tg_key or (allow_cross_group and gk in secondary_group_keys):
                result.extend(build_donor_male(gk, req_b, nat_b))
        return result

    def build_target(output_gender: str, required_mask: int, require_nature: bool) -> list[ChainState]:
        """Build a concrete target-egg-group state of ``output_gender``."""
        cache_key = (output_gender, required_mask, require_nature)
        if cache_key in memo_target:
            return memo_target[cache_key]
        if output_gender == "F":
            base = [s for s in tg_females.get(required_mask, ()) if not require_nature or s.has_nature]
        elif output_gender == "M":
            base = [s for s in tg_males.get(required_mask, ()) if not require_nature or s.has_nature]
        else:
            base = []
        step_beam = beam if required_mask == target_mask else target_beam
        if not any(m & ~required_mask == 0 for m in all_seed_masks):
            memo_target[cache_key] = trim(base, required_mask, require_nature, step_beam)
            return memo_target[cache_key]
        visit_key = ("target", output_gender, required_mask, require_nature)
        if visit_key in visiting:
            return trim(base, required_mask, require_nature, step_beam)
        visiting.add(visit_key)
        candidates = list(base)
        bits = [i for i in range(6) if required_mask & (1 << i)]

        def combine_split(req_a: int, nat_a: bool, req_b: int, nat_b: bool, ba: int | None, bb: int | None) -> None:
            # 1) Regular breeding: target-group Female + compatible Male (same group or single-hop cross-group) or Ditto
            mothers = build_target("F", req_a, nat_a)
            mate_cache: dict[tuple[str, ...], list[ChainState]] = {}
            for mother in mothers:
                prof = fast_profile(mother)
                if output_gender not in prof.allowed_genders:
                    continue
                mg = _group_key(mother.egg_groups)
                mates = mate_cache.get(mg)
                if mates is None:
                    mates = trim(mates_for_mother(mother, req_b, nat_b), req_b, nat_b, tg_donor_beam)
                    mate_cache[mg] = mates
                for mate in mates:
                    child = _forced_child(mother, mate, prof, output_gender, ba, bb, nat_a, nat_b)
                    if child is not None:
                        candidates.append(child)
            # 2) Ditto breeding from target-group Male (supports two-sex male + Ditto AND pure-male + Ditto!)
            if ditto_leaves:
                dittos = ditto_for(req_b, nat_b)
                if dittos:
                    males = build_target("M", req_a, nat_a)
                    for male in males:
                        prof = fast_profile(male)
                        if output_gender not in prof.allowed_genders:
                            continue
                        for ditto in dittos:
                            child = _forced_child(male, ditto, prof, output_gender, ba, bb, nat_a, nat_b)
                            if child is not None:
                                candidates.append(child)

        if require_nature:
            if not bits:
                combine_split(0, True, 0, False, None, None)
                combine_split(0, False, 0, True, None, None)
            else:
                for stat in bits:
                    hmask = required_mask & ~(1 << stat)
                    combine_split(hmask, True, required_mask, False, None, stat)
                    combine_split(required_mask, False, hmask, True, stat, None)
        elif len(bits) == 1:
            stat = bits[0]
            combine_split(0, False, required_mask, False, None, stat)
            combine_split(required_mask, False, 0, False, stat, None)
        elif len(bits) >= 2:
            for sa, sb in _ordered_stat_pairs(bits):
                combine_split(required_mask & ~(1 << sb), False, required_mask & ~(1 << sa), False, sa, sb)

        visiting.remove(visit_key)
        memo_target[cache_key] = trim(candidates, required_mask, require_nature, step_beam)
        return memo_target[cache_key]

    desired_genders = (output_gender_req,) if output_gender_req in {"F", "M"} else ("F", "M")
    goals: list[ChainState] = []
    for g in desired_genders:
        for state in build_target(g, target_mask, need_nature):
            if goal_species_allowed(state.output_species, state.egg_groups, target_group, species_gender_rule):
                goals.append(state)
    return trim(goals, target_mask, need_nature, beam)


def _egg_group_pyramid_search(
    leaves: list[ChainState],
    target_group: str,
    target_mask: int,
    need_nature: bool,
    output_gender_req: str,
    species_gender_rule: str,
    target_alpha: bool,
    max_results: int,
    strategy: str,
    preferred_ditto_ids: frozenset[str],
    *,
    secondary_group_keys: frozenset[str] = frozenset(),
    allow_cross_group: bool = True,
    allow_ditto: bool = True,
) -> list[ChainState]:
    """Fast deterministic pyramid allocator for 1V–6V egg-group routes (including market completion).

    Keeps diverse options per subproblem across distinct (egg_groups, gender_fee,
    baby_flag, particles) so dual-egg-group mothers and cheaper 50/50 lines compete
    directly without multiplying across all 175 species.
    """
    stat_bits = tuple(i for i in range(6) if target_mask & (1 << i))
    if not stat_bits:
        return []
    tg_key = normalize_text(target_group)
    book = ACTIVE_BOOK.get()

    tg_index: dict[tuple[str, int], list[ChainState]] = {}
    donor_index: dict[tuple[str, str, int], list[ChainState]] = {}
    ditto_index: dict[int, list[ChainState]] = {}

    for state in leaves:
        if is_ditto(state.species):
            if allow_ditto:
                ditto_index.setdefault(state.mask, []).append(state)
            continue
        prof = _state_profile(state)
        gkeys = _group_key(state.egg_groups)
        if tg_key in gkeys:
            if state.gender == "F":
                if "M" in prof.allowed_genders or species_gender_rule == "F":
                    tg_index.setdefault(("F", state.mask), []).append(state)
            elif state.gender == "M":
                tg_index.setdefault(("M", state.mask), []).append(state)
        for gk in gkeys:
            if gk != tg_key and (not allow_cross_group or gk not in secondary_group_keys):
                continue
            if state.gender == "M" or (state.gender == "F" and "M" in prof.allowed_genders):
                donor_index.setdefault((gk, state.gender, state.mask), []).append(state)

    def rank(state: ChainState, required_mask: int, require_nature: bool) -> tuple[object, ...]:
        ditto_penalty = int(bool(preferred_ditto_ids) and not bool(state.used_ids & preferred_ditto_ids))
        return (
            ditto_penalty,
            *_search_rank(state, strategy, required_mask, require_nature),
            _cross_group_leaf_count(state, tg_key),
            _baby_step_count(state),
        )

    actual_states = [s for s in leaves if not s.is_virtual]
    all_orders = list(permutations(stat_bits))
    if not actual_states:
        candidate_orders = [stat_bits]
    else:
        def order_score(order: tuple[int, ...]) -> tuple[int, int, int]:
            seg_masks = {
                sum(1 << stat for stat in order[a:b])
                for a in range(len(order))
                for b in range(a + 1, len(order) + 1)
            }
            p_ditto = sum(
                20 * s.mask.bit_count()
                for s in actual_states
                if s.used_ids & preferred_ditto_ids and s.mask in seg_masks
            )
            nat_score = sum(
                s.mask.bit_count() ** 2
                for s in actual_states
                if s.has_nature and s.mask in seg_masks
            ) if need_nature else 0
            inv_score = sum(
                max(1, s.mask.bit_count()) ** 2
                for s in actual_states
                if s.mask in seg_masks
            )
            return p_ditto, nat_score, inv_score

        limit_orders = (
            12 if len(actual_states) <= 4
            else (32 if len(stat_bits) == 6 else 40)
        )
        candidate_orders = sorted(all_orders, key=order_score, reverse=True)[:limit_orders]

    desired_genders = (output_gender_req,) if output_gender_req in {"F", "M"} else ("F", "M")
    goals: list[ChainState] = []

    for order in candidate_orders:
        memo: dict[tuple, list[ChainState]] = {}
        visiting: set[tuple] = set()

        def keep_diverse(
            items: list[ChainState],
            required_mask: int,
            require_nature: bool,
            cap: int = 2,
            *,
            group_by_eggs: bool = True,
        ) -> list[ChainState]:
            best_by_bucket: dict[tuple[object, ...], ChainState] = {}
            best_rank: dict[tuple[object, ...], tuple[object, ...]] = {}
            for s in items:
                if not _fits_exact_subproblem(s, required_mask):
                    continue
                if require_nature and not s.has_nature:
                    continue
                if group_by_eggs:
                    bkey: tuple[object, ...] = (
                        _group_key(s.egg_groups),
                        s.is_alpha,
                        cosmetic_signature(s),
                    )
                else:
                    bkey = (s.is_alpha, cosmetic_signature(s))
                r = rank(s, required_mask, require_nature)
                if bkey not in best_by_bucket or r < best_rank[bkey]:
                    best_by_bucket[bkey] = s
                    best_rank[bkey] = r
            ordered = [best_by_bucket[k] for k in sorted(best_by_bucket, key=best_rank.__getitem__)]
            return ordered[:cap]

        def direct(role: str, stats: tuple[int, ...], require_nature: bool, gender: str, used: frozenset[str]) -> list[ChainState]:
            rmask = sum(1 << s for s in stats)
            if role == "target":
                pool = tg_index.get((gender, rmask), ())
            else:
                gk = role.removeprefix("donor:")
                pool = donor_index.get((gk, gender, rmask), ())
            found = [
                s for s in pool
                if not s.used_ids & used
                and _fits_exact_subproblem(s, rmask)
                and (not require_nature or s.has_nature)
            ]
            is_target_f = role == "target" and gender == "F"
            return keep_diverse(found, rmask, require_nature, cap=(2 if is_target_f else 1), group_by_eggs=is_target_f)

        def direct_dittos(stats: tuple[int, ...], require_nature: bool, used: frozenset[str]) -> list[ChainState]:
            rmask = sum(1 << s for s in stats)
            found = [
                s for s in ditto_index.get(rmask, ())
                if not s.used_ids & used
                and _fits_exact_subproblem(s, rmask)
                and (not require_nature or s.has_nature)
            ]
            return sorted(found, key=lambda s: rank(s, rmask, require_nature))[:1]

        def build(role: str, stats: tuple[int, ...], require_nature: bool, gender: str, used: frozenset[str]) -> list[ChainState]:
            key = (role, stats, require_nature, gender, used)
            if key in memo:
                return memo[key]
            rmask = sum(1 << s for s in stats)
            options = direct(role, stats, require_nature, gender, used)
            # Fast short-circuit: a 0-purchase real leaf with no particles already dominates building from scratch
            # unless we need diversity across dual-egg-group mothers.
            if options and all(o.purchases == 0 and not o.is_virtual for o in options) and not (role == "target" and gender == "F"):
                memo[key] = options
                return options
            if key in visiting:
                return options
            visiting.add(key)

            def mate_options(mother: ChainState, mate_stats: tuple[int, ...], mate_nat: bool, u: frozenset[str]) -> list[ChainState]:
                mates: list[ChainState] = list(direct_dittos(mate_stats, mate_nat, u))
                if role == "target":
                    for gk in _group_key(mother.egg_groups):
                        if gk == tg_key or (allow_cross_group and gk in secondary_group_keys):
                            mates.extend(build(f"donor:{gk}", mate_stats, mate_nat, "M", u))
                else:
                    gk = role.removeprefix("donor:")
                    mates.extend(build(f"donor:{gk}", mate_stats, mate_nat, "M", u))
                return keep_diverse(mates, sum(1 << s for s in mate_stats), mate_nat, cap=1, group_by_eggs=False)

            def try_breed(
                left_stats: tuple[int, ...],
                left_nat: bool,
                right_stats: tuple[int, ...],
                right_nat: bool,
                ba: int | None,
                bb: int | None,
                *,
                direct_only: bool = False,
            ) -> None:
                mothers = (
                    direct(role, left_stats, left_nat, "F", used)
                    if direct_only
                    else build(role, left_stats, left_nat, "F", used)
                )
                for mother in mothers:
                    prof = _state_profile(mother)
                    if gender not in prof.allowed_genders:
                        continue
                    if direct_only:
                        allowed_gks = (
                            [
                                gk for gk in _group_key(mother.egg_groups)
                                if gk == tg_key or (allow_cross_group and gk in secondary_group_keys)
                            ]
                            if role == "target"
                            else [role.removeprefix("donor:")]
                        )
                        mates = direct_dittos(right_stats, right_nat, used | mother.used_ids) + [
                            m for gk in allowed_gks
                            for m in direct(f"donor:{gk}", right_stats, right_nat, "M", used | mother.used_ids)
                        ]
                    else:
                        mates = mate_options(mother, right_stats, right_nat, used | mother.used_ids)
                    for mate in mates:
                        if not is_ditto(mate.species) and not (set(_group_key(mother.egg_groups)) & set(_group_key(mate.egg_groups))):
                            continue
                        child = _forced_child(mother, mate, prof, gender, ba, bb, left_nat, right_nat)
                        if child is not None:
                            options.append(child)
                if allow_ditto and role == "target":
                    dittos = direct_dittos(right_stats, right_nat, used)
                    if dittos:
                        males = (
                            direct("target", left_stats, left_nat, "M", used)
                            if direct_only
                            else build("target", left_stats, left_nat, "M", used)
                        )
                        for male in males:
                            prof = _state_profile(male)
                            if gender not in prof.allowed_genders:
                                continue
                            for ditto in dittos:
                                if male.used_ids & ditto.used_ids:
                                    continue
                                child = _forced_child(male, ditto, prof, gender, ba, bb, left_nat, right_nat)
                                if child is not None:
                                    options.append(child)

            if require_nature:
                if not stats:
                    try_breed((), True, (), False, None, None, direct_only=True)
                    try_breed((), False, (), True, None, None, direct_only=True)
                else:
                    missing = stats[-1]
                    holder = stats[:-1]
                    try_breed(holder, True, stats, False, None, missing)
                    try_breed(stats, False, holder, True, missing, None)
            elif len(stats) == 1:
                stat = stats[0]
                try_breed((), False, stats, False, None, stat, direct_only=True)
                try_breed(stats, False, (), False, stat, None, direct_only=True)
            elif len(stats) >= 2:
                try_breed(stats[:-1], False, stats[1:], False, stats[0], stats[-1])

            visiting.remove(key)
            is_target_f = role == "target" and gender == "F"
            res = keep_diverse(options, rmask, require_nature, cap=(2 if is_target_f else 1), group_by_eggs=is_target_f)
            memo[key] = res
            return res

        for g in desired_genders:
            for state in build("target", order, need_nature, g, frozenset()):
                if (
                    state.is_alpha == target_alpha
                    and goal_species_allowed(state.output_species, state.egg_groups, target_group, species_gender_rule)
                ):
                    goals.append(state)

    return goals


def _egg_group_one_breed_market_goals(
    leaves: list[ChainState],
    target_group: str,
    target_ivs: list[int | None],
    mask: int,
    output_gender_req: str,
    species_gender_rule: str,
    target_alpha: bool,
    allow_ditto: bool,
    need_nature: bool,
    nature_label: str,
    *,
    secondary_groups: tuple[str, ...] = (),
    strategy: str = "inventory",
    allow_cross_group: bool = True,
) -> list[ChainState]:
    """One-egg market shortcuts for egg-group mode (actual eggs only)."""
    ivs = [v if mask & (1 << i) else None for i, v in enumerate(target_ivs)]
    level = mask.bit_count()
    tg_key = normalize_text(target_group)
    market = _egg_group_virtual_materials(
        target_group, ivs, need_nature, nature_label, target_alpha, allow_ditto, leaves,
        secondary_groups=secondary_groups, strategy=strategy, allow_cross_group=allow_cross_group,
        purchase_tier=level - 1,
    )
    full_tier = getattr(ACTIVE_BOOK.get(), "purchase_min_v", 0) == ivs.count(31) > 0
    if need_nature or full_tier:
        market += _egg_group_virtual_materials(
            target_group, ivs, full_tier and need_nature, nature_label, target_alpha, allow_ditto, leaves,
            secondary_groups=secondary_groups, strategy=strategy, allow_cross_group=allow_cross_group,
            purchase_tier=level,
        )
    pool = [s for s in leaves + market if s.is_alpha == target_alpha]
    indexed: dict[int, list[ChainState]] = {}
    seen: set[tuple[object, ...]] = set()
    for s in pool:
        key = (_material_usage_signature(s.used_ids), s.species, s.gender, s.mask, s.has_nature, cosmetic_signature(s))
        if key not in seen and _fits_exact_subproblem(s, s.mask):
            seen.add(key)
            indexed.setdefault(s.mask, []).append(s)

    bits = [i for i in range(6) if mask & (1 << i)]
    specs = (
        [(mask & ~(1 << stat), mask, None, stat, True, False) for stat in bits]
        + [(mask, mask & ~(1 << stat), stat, None, False, True) for stat in bits]
        if need_nature
        else [(mask & ~(1 << b), mask & ~(1 << a), a, b, False, False) for a, b in _ordered_stat_pairs(bits)]
    )
    if full_tier:
        specs += [(mask, mask, None, None, True, False), (mask, mask, None, None, False, True)] if need_nature else [(mask, mask, None, None, False, False)]

    desired_genders = (output_gender_req,) if output_gender_req in {"F", "M"} else ("F", "M")
    results: list[ChainState] = []
    for left_m, right_m, ba, bb, sa, sb in specs:
        for parent_a in indexed.get(left_m, ()):
            if is_ditto(parent_a.species) or tg_key not in _group_key(parent_a.egg_groups):
                continue
            prof = _state_profile(parent_a)
            for parent_b in indexed.get(right_m, ()):
                ditto = is_ditto(parent_b.species)
                if ditto:
                    if not allow_ditto:
                        continue
                else:
                    if parent_a.gender != "F" or parent_b.gender != "M":
                        continue
                    if not (set(_group_key(parent_a.egg_groups)) & set(_group_key(parent_b.egg_groups))):
                        continue
                if (sa and not parent_a.has_nature) or (sb and not parent_b.has_nature):
                    continue
                for out_g in desired_genders:
                    if out_g not in prof.allowed_genders:
                        continue
                    child = _forced_child(parent_a, parent_b, prof, out_g, ba, bb, sa, sb)
                    if (
                        child is not None
                        and child.mask & mask == mask
                        and child.is_alpha == target_alpha
                        and (not need_nature or child.has_nature)
                        and goal_species_allowed(child.output_species, child.egg_groups, target_group, species_gender_rule)
                    ):
                        results.append(child)
    return results


def _egg_group_direct_ditto_complements(
    leaves: list[ChainState],
    target_group: str,
    target_mask: int,
    need_nature: bool,
    output_gender_req: str,
    species_gender_rule: str,
    target_alpha: bool,
) -> list[ChainState]:
    tg_key = normalize_text(target_group)
    dittos = [s for s in leaves if is_ditto(s.species) and s.is_alpha == target_alpha]
    if not dittos:
        return []
    sources = [
        s for s in leaves
        if not is_ditto(s.species)
        and s.is_alpha == target_alpha
        and tg_key in _group_key(s.egg_groups)
    ]
    desired_genders = (output_gender_req,) if output_gender_req in {"F", "M"} else ("F", "M")
    results: list[ChainState] = []
    for source in sources:
        prof = _state_profile(source)
        for ditto in dittos:
            if source.used_ids & ditto.used_ids:
                continue
            for stone_a, stone_b in _stone_choices(source, ditto, required=need_nature):
                needed = target_mask & ~(source.mask & ditto.mask)
                if needed == 0:
                    brace_pairs = [(None, None)]
                else:
                    missing = [i for i in range(6) if needed & (1 << i)]
                    if len(missing) > 2:
                        continue
                    brace_pairs = []
                    if len(missing) == 1:
                        s0 = missing[0]
                        if not stone_a and source.mask & (1 << s0):
                            brace_pairs.append((s0, None))
                        if not stone_b and ditto.mask & (1 << s0):
                            brace_pairs.append((None, s0))
                    elif len(missing) == 2 and not stone_a and not stone_b:
                        s0, s1 = missing
                        if source.mask & (1 << s0) and ditto.mask & (1 << s1):
                            brace_pairs.append((s0, s1))
                        if source.mask & (1 << s1) and ditto.mask & (1 << s0):
                            brace_pairs.append((s1, s0))
                for ba, bb in brace_pairs:
                    for out_g in desired_genders:
                        if out_g not in prof.allowed_genders:
                            continue
                        child = _forced_child(source, ditto, prof, out_g, ba, bb, stone_a, stone_b)
                        if (
                            child is not None
                            and child.mask & target_mask == target_mask
                            and child.is_alpha == target_alpha
                            and (not need_nature or child.has_nature)
                            and goal_species_allowed(child.output_species, child.egg_groups, target_group, species_gender_rule)
                        ):
                            results.append(child)
    return results


@cost_search
def find_egg_group_candidates(
    inventory: list[Monster],
    target_egg_group: str,
    target_gender: str,
    nature_key: str,
    target_ivs: list[int | None],
    nature_label: str = "",
    max_results: int = 3,
    beam_per_signature: int = 48,
    target_alpha: bool = False,
    allow_ditto: bool = True,
    strategy: str = "inventory",
    nature_strategy: str = "late",
    allow_alpha_materials: bool = False,
    intermediate_gender_strategy: str = GENDER_STRATEGY_LOCK_ALL,
    prefer_ditto: bool = False,
    convert_maternal_with_ditto: bool = False,
    preferred_material_ids: frozenset[str] = frozenset(),
    max_purchase_v: int | None = None,
    min_inventory_v: int = 0,
    min_purchase_v: int = 0,
    allow_lower_ditto: bool = False,
    allow_cross_group: bool = True,
) -> tuple[list[ChainCandidate], list[str]]:
    group = normalize_breedable_egg_group(target_egg_group)
    if not group:
        return [], [f"不支持的蛋组：{target_egg_group or '未选择'}（仅支持 13 个可繁殖蛋组）。"]

    strategy = _normalize_strategy(strategy)
    book = ACTIVE_BOOK.get()
    if book is not None:
        book.optimizing = strategy == "cost"
        if max_purchase_v is not None and (type(max_purchase_v) is not int or not 1 <= max_purchase_v <= 6):
            raise ValueError("补购最高 V 数须为 1 至 6。")
        for name, value in (("库存", min_inventory_v), ("补购", min_purchase_v)):
            if type(value) is not int or not 0 <= value <= 6:
                raise ValueError(f"{name}最低 V 数须为 0 至 6，0 表示不限。")
        if max_purchase_v is not None and min_purchase_v > max_purchase_v:
            raise ValueError("补购最低 V 数不能高于补购最高 V 数。")
        if type(allow_lower_ditto) is not bool:
            raise ValueError("转母低一档开关须为布尔值。")
        book.purchase_min_v = min_purchase_v
        book.purchase_max_v = max_purchase_v
        book.planning_strategy = strategy

    tg_key = normalize_text(group)
    target_gender = normalize_gender(target_gender)
    target_mask = sum(1 << i for i, v in enumerate(target_ivs) if v is not None)
    nature_key = _normalize_nature_for_chain(nature_key)
    requested_need_nature = bool(nature_key)
    nature_strategy_key = "chain" if str(nature_strategy).strip().lower() == "chain" else "late"
    need_nature = requested_need_nature

    confirmed_inventory = [
        monster for monster in inventory
        if not leaf_block_reason(
            monster, target_ivs,
            target_alpha=target_alpha, allow_alpha_materials=allow_alpha_materials,
            allow_ditto=allow_ditto, convert_maternal_with_ditto=convert_maternal_with_ditto,
            min_inventory_v=min_inventory_v, allow_lower_ditto=allow_lower_ditto,
        )
    ]

    missing_particles = ACTIVE_COSMETICS.get().target_particles.difference(
        *(m.particles for m in confirmed_inventory)
    )
    if missing_particles:
        return [], [f"目标粒子 {particle_names(missing_particles)} 没有可参与本次规划的库存携带者，已跳过路线搜索。"]

    def make_leaf(index: int, monster: Monster) -> tuple[ChainState | None, SpeciesBreedingInfo | None]:
        info = species_breeding_info(monster.species, tuple(monster.egg_groups))
        if info is None:
            if not (
                monster.egg_groups
                and (monster.breeding_role == "nature_hand" or monster.source.startswith("孵化方案 "))
            ):
                return None, None
            info = SpeciesBreedingInfo(
                monster.species, monster.species, tuple(monster.egg_groups), ("F", "M"), (), 50.0, False
            )
        if not is_ditto(monster.species) and info.output_genders == ("N",):
            return None, info
        mask = 0
        for stat_idx, required in enumerate(target_ivs):
            if required is not None and monster.ivs[stat_idx] == required:
                mask |= 1 << stat_idx
        has_nature = need_nature and _nature_matches(nature_key, monster.nature)
        leaf_id = monster.id or f"inventory-{index}"
        state = ChainState(
            species=info.offspring_species,
            gender=normalize_gender(monster.gender),
            egg_groups=info.egg_groups,
            mask=mask,
            has_nature=has_nature,
            preserve_nature=has_nature and (
                monster.nature_attempt_result == "hit" or leaf_id in preferred_material_ids
            ),
            nature=monster.nature if has_nature else "",
            is_alpha=monster.is_alpha,
            used_ids=frozenset({leaf_id}),
            generation=0,
            breeds=0,
            braces=0,
            everstones=0,
            purchases=0,
            material_v=max(
                2 if monster.is_alpha else 0,
                mask.bit_count(),
                sum(v == 31 for v in monster.ivs if v is not None),
            ),
            breeding_species=info.breeding_species,
            is_virtual=False,
            leaf=monster,
            has_hidden_ability=monster.has_hidden_ability,
            particles=frozenset(monster.particles),
            has_unknown_particles=monster.has_particles and not monster.particles,
            costume_id="",
            costume_lineage="",
            gender_species=info.gender_species,
        )
        return state, info

    # Pass 1: Collect target-group leaves and Ditto leaves (plus reserved lower-tier Dittos).
    target_leaves: list[ChainState] = []
    ditto_leaves: list[ChainState] = []
    conversion_only: list[ChainState] = []
    non_target_candidates: list[tuple[ChainState, SpeciesBreedingInfo]] = []
    excluded_female_only_count = 0

    for idx, monster in enumerate(confirmed_inventory):
        state, info = make_leaf(idx, monster)
        if state is None or info is None:
            continue
        if is_ditto(monster.species):
            if monster.v_count < min_inventory_v:
                conversion_only.append(state)
            else:
                ditto_leaves.append(state)
            continue
        gkeys = _group_key(state.egg_groups)
        in_target = tg_key in gkeys
        if in_target:
            if state.gender == "F" and info.output_genders == ("F",) and target_gender != "F":
                excluded_female_only_count += 1
                continue
            if state.gender not in {"F", "M"}:
                continue
            if not (state.mask or state.has_nature or state.particles):
                # Keep 0V target-group females as fallback seeds only if no IV/nature/particle leaves exist
                if state.gender == "F":
                    target_leaves.append(state)
                continue
            target_leaves.append(state)
        else:
            if state.gender == "M" or (state.gender == "F" and "M" in info.output_genders):
                if state.mask or state.has_nature or state.particles:
                    non_target_candidates.append((state, info))

    # Optional Ditto maternal conversion for owned target-group two-sex males.
    # Also discovers dual-egg-group mothers created via legal Ditto conversion!
    convertible_males = [
        s for s in target_leaves
        if s.gender == "M" and "F" in _state_profile(s).allowed_genders and "M" in _state_profile(s).allowed_genders
    ]
    conversion_states: list[ChainState] = []
    if convert_maternal_with_ditto and convertible_males:
        ditto_sources = ditto_leaves + conversion_only
        by_species: dict[str, list[ChainState]] = {}
        for m in convertible_males:
            by_species.setdefault(normalize_text(m.species), []).append(m)

        def virtual_conversion_dittos(males: list[ChainState]) -> list[ChainState]:
            shapes = set()
            for male in males:
                shapes.add(male.mask)
                if allow_lower_ditto and _conversion_v(male) >= 2:
                    shapes.update(
                        male.mask ^ (1 << i)
                        for i in range(6)
                        if target_ivs[i] == 31 and male.mask & (1 << i)
                    )
            out: list[ChainState] = []
            for mask in sorted(shapes, key=lambda m: (m.bit_count(), m)):
                ivs = [target_ivs[i] if mask & (1 << i) else None for i in range(6)]
                if ivs.count(31) < (2 if target_alpha else 1):
                    continue
                with_nat = requested_need_nature and nature_strategy_key == "chain"
                for lock_nat in ((False, True) if with_nat else (False,)):
                    dm = Monster(
                        id=f"buy:mother-conversion:{int(lock_nat)}:百变怪:N:{mask}",
                        species="百变怪", gender="N", ivs=ivs, is_alpha=target_alpha,
                        nature=(nature_label.strip() or nature_key) if lock_nat else "",
                        account="待采购", source="仅用于百变怪转换母体", verified=True,
                    )
                    if not _special_purchase_allowed(dm, lower_ditto=allow_lower_ditto):
                        continue
                    out.append(ChainState(
                        species="百变怪", gender="N", egg_groups=(), mask=mask,
                        has_nature=lock_nat, nature=dm.nature, is_alpha=target_alpha,
                        used_ids=frozenset({dm.id}), generation=0, breeds=0, braces=0,
                        everstones=0, purchases=1, material_v=mask.bit_count(),
                        breeding_species="百变怪", is_virtual=True, leaf=dm,
                    ))
            return out

        for _sp_key, sp_males in by_species.items():
            prof = _state_profile(sp_males[0])
            converted = _maternal_conversion_candidates(
                sp_males, ditto_sources, prof, target_mask, strategy,
                preserve_nature=requested_need_nature and nature_strategy_key == "chain",
                allow_lower_ditto=allow_lower_ditto,
                min_inventory_v=min_inventory_v, min_purchase_v=min_purchase_v,
            )
            conversion_states.extend(converted)
            covered = {s.action.parent_a.used_ids for s in converted if s.action is not None}
            unmet = [s for s in sp_males if s.used_ids not in covered]
            # Allow virtual conversion Dittos for top unmet males (dual-group or high-V first)
            # so converted mothers compete fairly even when weak single-group females exist.
            if unmet:
                ranked_unmet = sorted(
                    unmet,
                    key=lambda s: (len(_group_key(s.egg_groups)) < 2, -s.mask.bit_count(), not s.has_nature),
                )[:6]
                conversion_states.extend(_maternal_conversion_candidates(
                    ranked_unmet, virtual_conversion_dittos(ranked_unmet), prof, target_mask, strategy,
                    preserve_nature=requested_need_nature and nature_strategy_key == "chain",
                    allow_lower_ditto=allow_lower_ditto,
                    min_inventory_v=min_inventory_v, min_purchase_v=min_purchase_v,
                ))

    # Pass 2: Single-hop cross-group material discovery (from owned dual-group mothers
    # AND legally Ditto-converted dual-group mothers!).
    secondary_groups_ordered: list[str] = []
    secondary_group_keys: set[str] = set()
    if allow_cross_group:
        for state in [*target_leaves, *conversion_states]:
            if state.gender != "F":
                continue
            prof = _state_profile(state)
            if target_gender != "F" and "M" not in prof.allowed_genders:
                continue
            for g in state.egg_groups:
                gk = normalize_text(g)
                if gk and gk != tg_key and g in BREEDABLE_EGG_GROUPS and gk not in secondary_group_keys:
                    secondary_group_keys.add(gk)
                    secondary_groups_ordered.append(g)

    cross_group_leaves: list[ChainState] = []
    if allow_cross_group and secondary_group_keys:
        for state, _info in non_target_candidates:
            if set(_group_key(state.egg_groups)) & secondary_group_keys:
                cross_group_leaves.append(state)

    all_leaf_states: list[ChainState] = list(target_leaves) + list(cross_group_leaves)
    if allow_ditto:
        all_leaf_states.extend(ditto_leaves)
    all_leaf_states.extend(conversion_states)

    # Audit counts (before pruning).
    audit_pool = [s for s in [*target_leaves, *cross_group_leaves, *(ditto_leaves if allow_ditto else [])] if s.leaf is not None]
    audit_histogram = [0] * 7
    for s in audit_pool:
        assert s.leaf is not None
        actual_v = sum(v == 31 for v in s.leaf.ivs if v is not None)
        audit_histogram[max(2 if s.leaf.is_alpha else 0, actual_v)] += 1
    audit_nature_count = sum(s.has_nature for s in audit_pool) if need_nature else 0
    audit_target_female_count = sum(s.gender == "F" and tg_key in _group_key(s.egg_groups) for s in audit_pool)
    audit_compatible_male_count = sum(s.gender == "M" for s in audit_pool)
    audit_other_female_count = sum(s.gender == "F" and tg_key not in _group_key(s.egg_groups) for s in audit_pool)

    if book is not None:
        for s in all_leaf_states:
            book.remember(s)
    if strategy == "cost":
        all_leaf_states.sort(key=lambda s: _state_rank(s, strategy))

    # Smart pruning: keep all preferred/particle/ditto/conversion leaves; bound
    # interchangeable leaves per (egg_groups, allowed_genders, fee_pair, baby, gender, mask, nature, alpha)
    # so large 400+ egg-group boxes stay sub-second without losing any distinct egg-group combo or fee tier.
    tb = max(1, target_mask.bit_count())
    per_sig_limit = max(3, min(6, tb))
    pruned: list[ChainState] = []
    exact_counts: Counter[tuple[object, ...]] = Counter()
    bucket_counts: Counter[tuple[object, ...]] = Counter()
    # Sort so standard 50/50 non-baby and preferred/higher-V leaves enter buckets first.
    all_leaf_states.sort(
        key=lambda s: (
            not bool(s.used_ids & preferred_material_ids),
            not bool(s.particles),
            not s.has_nature,
            -s.mask.bit_count(),
            len(_group_key(s.egg_groups)) < 2,
            _state_gender_fee_key(s, book),
            _state_needs_baby(s),
            s.purchases,
        )
    )
    for state in all_leaf_states:
        prof = _state_profile(state)
        sig = (
            normalize_text(state.species),
            state.gender,
            _group_key(state.egg_groups),
            state.mask,
            state.has_nature,
            state.is_alpha,
            cosmetic_signature(state),
            is_ditto(state.species),
        )
        if exact_counts[sig] >= per_sig_limit:
            continue
        is_pinned = (
            bool(state.used_ids & preferred_material_ids)
            or bool(state.particles)
            or state.maternal_conversion
            or is_ditto(state.species)
        )
        if not is_pinned:
            bkey = (
                _group_key(state.egg_groups),
                prof.allowed_genders,
                _species_fee_pair(state.species, state.egg_groups, book),
                _state_needs_baby(state),
                state.gender,
                state.mask,
                state.has_nature,
                state.is_alpha,
            )
            bcap = per_sig_limit if state.mask.bit_count() <= 1 else max(2, min(4, tb - state.mask.bit_count() + 1))
            if bucket_counts[bkey] >= bcap:
                continue
            bucket_counts[bkey] += 1
        exact_counts[sig] += 1
        pruned.append(state)
    all_leaf_states = pruned
    all_leaf_states.extend(_particle_seed_states(all_leaf_states, strategy))

    preferred_inventory_ditto_ids = (
        frozenset(
            identifier
            for s in all_leaf_states
            if s.leaf is not None and not s.is_virtual and is_ditto(s.species)
            for identifier in s.used_ids
        )
        if prefer_ditto
        else frozenset()
    )
    available_preferred_material_ids = frozenset(
        preferred_material_ids
        & frozenset(identifier for s in all_leaf_states for identifier in s.used_ids)
    )

    nature_target_key = _nature_target_signature(
        f"egg_group:{tg_key}",
        nature_key,
        target_ivs,
        target_alpha,
        False,
        (),
    )

    # Generic profile used only for staged nature hand helper compatibility.
    generic_profile = SpeciesProfile(
        species=f"{group}组兼容素材",
        species_key=normalize_text(f"{group}组兼容素材"),
        egg_groups=(group,),
        genderless=False,
        allowed_genders=("F", "M"),
        material_species=f"{group}组兼容素材",
    )

    # ---- Staged Nature Hand (nature_strategy == "late") ----
    exact_target_count = target_mask.bit_count()
    nature_checkpoint = max(1, exact_target_count - 1)

    def is_group_compatible_hand(state: ChainState) -> bool:
        if allow_ditto and is_ditto(state.species):
            return True
        gkeys = _group_key(state.egg_groups)
        if tg_key in gkeys:
            return True
        if allow_cross_group and secondary_group_keys and set(gkeys) & secondary_group_keys:
            return True
        return False

    full_body_states = [
        s for s in all_leaf_states
        if (
            s.leaf is not None and not s.is_virtual
            and ACTIVE_COSMETICS.get().accepts_goal(s)
            and goal_species_allowed(s.output_species, s.egg_groups, group, target_gender)
            and s.mask & target_mask == target_mask
            and s.is_alpha == target_alpha
        )
    ]
    female_full_bodies = [s for s in full_body_states if s.gender == "F"]
    male_full_bodies = [s for s in full_body_states if s.gender == "M"]
    female_full_bodies.sort(key=lambda s: (
        not bool(s.used_ids & available_preferred_material_ids),
        not bool(s.leaf and s.leaf.breeding_target_key == nature_target_key),
    ))
    checkpoint_nature_states = [
        s for s in all_leaf_states
        if s.has_nature
        and s.mask.bit_count() >= nature_checkpoint
        and s.effective_material_v == s.mask.bit_count()
        and s.is_alpha == target_alpha
        and is_group_compatible_hand(s)
    ]

    upper_level = max(1, exact_target_count - 1)
    lower_level = max(1, exact_target_count - 2)

    def attempt_states(level: int, result: str, gender: str) -> list[ChainState]:
        return [
            s for s in all_leaf_states
            if s.leaf is not None
            and s.leaf.breeding_target_key == nature_target_key
            and s.leaf.breeding_role == "nature_hand"
            and s.leaf.nature_attempt_level == level
            and s.leaf.nature_attempt_result == result
            and s.gender == gender
            and s.mask.bit_count() == level
            and s.is_alpha == target_alpha
            and is_group_compatible_hand(s)
        ]

    failed_upper = attempt_states(upper_level, "miss", "M")
    failed_lower = attempt_states(lower_level, "miss", "F")
    hit_lower = attempt_states(lower_level, "hit", "F")
    available_upper_plain = list(failed_upper) + [
        s for s in all_leaf_states
        if s.gender == "M" and not s.has_nature and s.mask.bit_count() == upper_level
        and s.effective_material_v == upper_level and s.is_alpha == target_alpha
        and is_group_compatible_hand(s) and s not in failed_upper
    ]
    available_lower_nature = list(hit_lower) + [
        s for s in all_leaf_states
        if s.gender == "F" and s.has_nature and s.mask.bit_count() == lower_level
        and s.effective_material_v == lower_level and s.is_alpha == target_alpha
        and is_group_compatible_hand(s) and s not in hit_lower
    ]
    available_lower_plain = list(failed_lower) + [
        s for s in all_leaf_states
        if s.gender == "F" and not s.has_nature and s.mask.bit_count() == lower_level
        and s.effective_material_v == lower_level and s.is_alpha == target_alpha
        and is_group_compatible_hand(s) and s not in failed_lower
    ]

    def hand_can_merge_body(hand: ChainState, body: ChainState) -> bool:
        return bool(
            hand.gender == "M" and body.gender == "F"
            and (not ACTIVE_COSMETICS.get().unique or not hand.particles & body.particles)
            and not hand.used_ids & body.used_ids
            and not hand.mask & ~target_mask
            and (target_mask & ~hand.mask).bit_count() == 1
            and set(_group_key(hand.egg_groups)) & set(_group_key(body.egg_groups))
        )

    def lower_can_merge_upper(lower: ChainState, upper: ChainState) -> bool:
        return bool(
            lower.gender == "F" and upper.gender == "M"
            and (not ACTIVE_COSMETICS.get().unique or not lower.particles & upper.particles)
            and not lower.used_ids & upper.used_ids
            and not lower.mask & ~upper.mask
            and (upper.mask & ~lower.mask).bit_count() == 1
            and set(_group_key(lower.egg_groups)) & set(_group_key(upper.egg_groups))
            and "M" in _state_profile(lower).allowed_genders
        )

    if female_full_bodies:
        available_upper_plain = [u for u in available_upper_plain if any(hand_can_merge_body(u, b) for b in female_full_bodies)]
        available_lower_nature = [l for l in available_lower_nature if any(lower_can_merge_upper(l, u) for u in available_upper_plain)]
        available_lower_plain = [l for l in available_lower_plain if any(lower_can_merge_upper(l, u) for u in available_upper_plain)]

    perfect_target_mask = sum(1 << i for i, v in enumerate(target_ivs) if v == 31)
    nature_floor_level = max(2 if target_alpha else 1, exact_target_count - 3, min_purchase_v)
    upper_can_be_gambled = upper_level > nature_floor_level and upper_level >= min_inventory_v
    lower_can_be_gambled = lower_level > nature_floor_level and lower_level >= min_inventory_v
    nature_phase = ""
    nature_attempt_level = 0
    custom_goals: list[ChainState] | None = None
    staged_supported = requested_need_nature and nature_strategy_key == "late" and exact_target_count >= 3

    # Check direct existing finished goal BEFORE deciding staged phases!
    # An already-owned full-IV target-nature monster (including pure-male even with allow_ditto=False)
    # wins immediately with 0 breeds.
    direct_existing_goals = [
        s for s in all_leaf_states
        if (
            s.leaf is not None and not s.is_virtual
            and ACTIVE_COSMETICS.get().accepts_goal(s)
            and goal_species_allowed(s.output_species, s.egg_groups, group, target_gender)
            and s.mask & target_mask == target_mask
            and (not requested_need_nature or s.has_nature)
            and s.is_alpha == target_alpha
            and (not target_gender or s.gender == target_gender)
        )
    ]

    if direct_existing_goals:
        nature_phase = "strict" if requested_need_nature else ""
        need_nature = requested_need_nature
    elif requested_need_nature and nature_strategy_key == "late":
        if checkpoint_nature_states or (female_full_bodies and (
            min_purchase_v >= exact_target_count or min_inventory_v > upper_level
        )):
            nature_phase = "finish"
            need_nature = True
        elif staged_supported and female_full_bodies:
            if available_upper_plain and available_lower_nature:
                nature_phase = "promote"
                need_nature = True
            elif available_upper_plain and upper_can_be_gambled:
                if lower_can_be_gambled and not available_lower_plain:
                    nature_phase = "gamble_lower"
                    nature_attempt_level = lower_level
                    need_nature = False
                else:
                    nature_phase = "guarantee"
                    need_nature = True
            elif upper_can_be_gambled:
                nature_phase = "gamble_upper"
                nature_attempt_level = upper_level
                need_nature = False
            else:
                nature_phase = "guarantee"
                need_nature = True
        elif male_full_bodies:
            # Egg-group bonus: an owned full-IV Male can pair directly with an
            # (N-1)V target-group Female nature hand!
            nature_phase = "finish"
            need_nature = True
        else:
            nature_phase = "maternal"
            need_nature = False
    else:
        nature_phase = "strict" if requested_need_nature else ""
        need_nature = requested_need_nature

    search_target_gender = target_gender
    if nature_phase == "maternal":
        search_target_gender = "F"
    elif nature_phase == "gamble_upper":
        search_target_gender = "M"
    elif nature_phase == "gamble_lower":
        search_target_gender = "F"

    # ``search_target_gender`` is the required output sex for THIS phase's root
    # (e.g. "F" during maternal phase); ``species_gender_rule`` enforces the final
    # target's species-gender legality (so maternal phase still rejects pure-female
    # species when final target gender is unspecified or "M").
    species_gender_rule = target_gender
    required_stats = [i for i in range(6) if target_mask & (1 << i)]
    parked_context: dict[int, tuple[ChainState, ChainState | None]] = {}
    parked_body_ids = frozenset(i for b in female_full_bodies for i in b.used_ids)
    hand_leaves = [s for s in all_leaf_states if not s.used_ids & parked_body_ids]
    if ACTIVE_COSMETICS.get().unique and female_full_bodies:
        common_p = frozenset.intersection(*(b.particles for b in female_full_bodies))
        hand_leaves = [s for s in hand_leaves if not s.particles & common_p]

    def remember_context(goal: ChainState, upper: ChainState | None = None) -> bool:
        if (goal.mask & perfect_target_mask).bit_count() < min_inventory_v:
            return False
        hand = upper or goal
        for body in female_full_bodies:
            if ACTIVE_COSMETICS.get().unique and body.particles & (goal.particles | (upper.particles if upper else frozenset())):
                continue
            if hand_can_merge_body(hand, body) and not goal.used_ids & (body.used_ids | (upper.used_ids if upper else frozenset())):
                parked_context[id(goal)] = (body, upper)
                return True
        return False

    desired_final_genders = (target_gender,) if target_gender in {"F", "M"} else ("F", "M")

    def finish_from_nature_upper(nature_upper: ChainState, body: ChainState) -> list[ChainState]:
        if nature_upper.gender != "M" or body.gender != "F":
            return []
        if not set(_group_key(body.egg_groups)) & set(_group_key(nature_upper.egg_groups)):
            return []
        missing_final = [i for i in range(6) if target_mask & (1 << i) and not nature_upper.mask & (1 << i)]
        if len(missing_final) != 1:
            return []
        prof = _state_profile(body)
        roots: list[ChainState] = []
        for out_g in desired_final_genders:
            if out_g not in prof.allowed_genders:
                continue
            root = _forced_child(body, nature_upper, prof, out_g, brace_a=missing_final[0], everstone_b=True)
            if root is not None and goal_species_allowed(root.output_species, root.egg_groups, group, target_gender):
                roots.append(root)
        return roots

    def finish_from_lower_nature(lower_nat: ChainState, upper_plain: ChainState, body: ChainState) -> list[ChainState]:
        if lower_nat.gender != "F" or upper_plain.gender != "M" or body.gender != "F":
            return []
        if not set(_group_key(lower_nat.egg_groups)) & set(_group_key(upper_plain.egg_groups)):
            return []
        if lower_nat.mask & ~upper_plain.mask:
            return []
        missing_up = [i for i in range(6) if upper_plain.mask & (1 << i) and not lower_nat.mask & (1 << i)]
        if len(missing_up) != 1:
            return []
        lprof = _state_profile(lower_nat)
        if "M" not in lprof.allowed_genders:
            return []
        nat_up = _forced_child(lower_nat, upper_plain, lprof, "M", brace_b=missing_up[0], everstone_a=True)
        if nat_up is None:
            return []
        nat_up.force_gender_lock = True
        return finish_from_nature_upper(nat_up, body)

    if nature_phase == "gamble_upper":
        upper_masks = [sum(1 << s for s in shape) for shape in combinations(required_stats, upper_level)]
        custom_goals = _plain_nature_hand_goals(
            hand_leaves, generic_profile, target_ivs, upper_masks, "M", target_alpha,
            allow_ditto, strategy, beam_per_signature, preferred_inventory_ditto_ids,
        )
        custom_goals = [g for g in custom_goals if remember_context(g)]
    elif nature_phase == "gamble_lower":
        custom_goals = []
        seen_shapes: set[tuple[object, ...]] = set()
        for upper in sorted(available_upper_plain, key=lambda s: (
            not bool(s.used_ids & available_preferred_material_ids), *_state_rank(s, strategy)
        )):
            sh = (upper.mask, _group_key(upper.egg_groups))
            if sh in seen_shapes:
                continue
            seen_shapes.add(sh)
            lmasks = [sum(1 << s for s in shape) for shape in combinations(
                [i for i in range(6) if upper.mask & (1 << i)], lower_level
            )]
            lgoals = _plain_nature_hand_goals(
                [s for s in hand_leaves if not s.used_ids & upper.used_ids],
                generic_profile, target_ivs, lmasks, "F", target_alpha,
                allow_ditto, strategy, beam_per_signature, preferred_inventory_ditto_ids,
                mate_groups=frozenset(_group_key(upper.egg_groups)),
            )
            custom_goals.extend(g for g in lgoals if lower_can_merge_upper(g, upper) and remember_context(g, upper))
    elif nature_phase == "promote":
        custom_goals = []
        for ln in available_lower_nature:
            for up in available_upper_plain:
                for body in female_full_bodies:
                    custom_goals.extend(finish_from_lower_nature(ln, up, body))
    elif nature_phase == "guarantee":
        custom_goals = []
        if available_upper_plain and lower_can_be_gambled and available_lower_plain:
            for lp in available_lower_plain:
                lprof = _state_profile(lp)
                for np in _nature_floor_parents(
                    all_leaf_states, lp, target_ivs, nature_label.strip() or nature_key,
                    nature_floor_level, allow_ditto, target_alpha, strategy,
                ):
                    if np.mask & ~lp.mask:
                        continue
                    ml = [i for i in range(6) if lp.mask & (1 << i) and not np.mask & (1 << i)]
                    if len(ml) != 1:
                        continue
                    nl = _forced_child(lp, np, lprof, "F", brace_a=ml[0], everstone_b=True)
                    if nl is None:
                        continue
                    nl.force_gender_lock = True
                    for up in available_upper_plain:
                        for body in female_full_bodies:
                            custom_goals.extend(finish_from_lower_nature(nl, up, body))
        elif available_upper_plain and upper_can_be_gambled:
            for up in available_upper_plain:
                uprof = _state_profile(up)
                for np in _nature_floor_parents(
                    all_leaf_states, up, target_ivs, nature_label.strip() or nature_key,
                    upper_level - 1, allow_ditto, target_alpha, strategy, regular_gender="F",
                ):
                    if np.mask & ~up.mask:
                        continue
                    mu = [i for i in range(6) if up.mask & (1 << i) and not np.mask & (1 << i)]
                    if len(mu) != 1:
                        continue
                    if is_ditto(np.species):
                        nu = _forced_child(up, np, uprof, "M", brace_a=mu[0], everstone_b=True)
                    else:
                        nprof = _state_profile(np)
                        if (
                            np.gender != "F"
                            or "M" not in nprof.allowed_genders
                            or not (set(_group_key(np.egg_groups)) & set(_group_key(up.egg_groups)))
                        ):
                            continue
                        nu = _forced_child(np, up, nprof, "M", brace_b=mu[0], everstone_a=True)
                    if nu is None:
                        continue
                    nu.force_gender_lock = True
                    for body in female_full_bodies:
                        custom_goals.extend(finish_from_nature_upper(nu, body))
        else:
            for body in female_full_bodies:
                for np in _nature_floor_parents(
                    all_leaf_states, body, target_ivs, nature_label.strip() or nature_key,
                    upper_level, allow_ditto, target_alpha, strategy,
                ):
                    if np.mask & ~target_mask:
                        continue
                    mf = [i for i in range(6) if target_mask & (1 << i) and not np.mask & (1 << i)]
                    if len(mf) != 1:
                        continue
                    if not is_ditto(np.species) and (
                        np.gender != "M"
                        or not (set(_group_key(body.egg_groups)) & set(_group_key(np.egg_groups)))
                    ):
                        continue
                    bprof = _state_profile(body)
                    for out_g in desired_final_genders:
                        if out_g not in bprof.allowed_genders:
                            continue
                        root = _forced_child(body, np, bprof, out_g, brace_a=mf[0], everstone_b=True)
                        if root is not None and goal_species_allowed(root.output_species, root.egg_groups, group, target_gender):
                            custom_goals.append(root)

    # ---- Main Search Execution ----
    stage_requires_final_features = nature_phase not in {"gamble_upper", "gamble_lower"}
    sec_groups_tuple = tuple(secondary_groups_ordered)
    sec_keys_frozen = frozenset(secondary_group_keys)

    def filter_valid_goals(states: list[ChainState]) -> list[ChainState]:
        out: list[ChainState] = []
        for s in states:
            if s.is_alpha != target_alpha:
                continue
            if stage_requires_final_features:
                if not ACTIVE_COSMETICS.get().accepts_goal(s):
                    continue
                if not goal_species_allowed(s.output_species, s.egg_groups, group, species_gender_rule):
                    continue
                if search_target_gender and s.gender != search_target_gender:
                    continue
            out.append(s)
        return out

    if custom_goals is not None:
        goals = custom_goals
    elif direct_existing_goals:
        goals = direct_existing_goals
    else:
        existing_phase_goals = [
            s for s in all_leaf_states
            if (
                s.leaf is not None and not s.is_virtual
                and ACTIVE_COSMETICS.get().accepts_goal(s)
                and goal_species_allowed(s.output_species, s.egg_groups, group, species_gender_rule)
                and s.mask & target_mask == target_mask
                and (not need_nature or s.has_nature)
                and s.is_alpha == target_alpha
                and (not search_target_gender or s.gender == search_target_gender)
            )
        ]
        if existing_phase_goals:
            goals = existing_phase_goals
        else:
            # 1) Pure-inventory search first (fast & exact over real stock).
            if target_mask.bit_count() == 6:
                goals = _egg_group_pyramid_search(
                    all_leaf_states, group, target_mask, need_nature, search_target_gender, species_gender_rule,
                    target_alpha, max_results, strategy, preferred_inventory_ditto_ids,
                    secondary_group_keys=sec_keys_frozen, allow_cross_group=allow_cross_group,
                    allow_ditto=allow_ditto,
                )
            else:
                goals = _egg_group_structured_search(
                    all_leaf_states, group, target_mask, need_nature, search_target_gender, species_gender_rule,
                    beam_per_signature, strategy, preferred_inventory_ditto_ids,
                    secondary_group_keys=sec_keys_frozen, allow_cross_group=allow_cross_group,
                    allow_ditto=allow_ditto,
                )
            goals = filter_valid_goals(goals)

            # 2) Market completion when inventory alone cannot finish (or when cost/preferred-ditto wants alternatives).
            needs_market = (
                not goals
                or strategy == "cost"
                or (bool(preferred_inventory_ditto_ids) and not any(g.used_ids & preferred_inventory_ditto_ids for g in goals))
            )
            if needs_market:
                purchase_leaves = _egg_group_virtual_materials(
                    group, target_ivs, need_nature, nature_label.strip() or nature_key,
                    target_alpha, allow_ditto, all_leaf_states,
                    secondary_groups=sec_groups_tuple, strategy=strategy, allow_cross_group=allow_cross_group,
                )
                pool_with_purchases = all_leaf_states + purchase_leaves
                pool_with_purchases.extend(_particle_seed_states(pool_with_purchases, strategy))
                market_goals = _egg_group_pyramid_search(
                    pool_with_purchases, group, target_mask, need_nature, search_target_gender, species_gender_rule,
                    target_alpha, max_results, strategy, preferred_inventory_ditto_ids,
                    secondary_group_keys=sec_keys_frozen, allow_cross_group=allow_cross_group,
                    allow_ditto=allow_ditto,
                )
                goals.extend(filter_valid_goals(market_goals))
                if not goals and target_mask.bit_count() < 6:
                    goals.extend(filter_valid_goals(_egg_group_structured_search(
                        pool_with_purchases, group, target_mask, need_nature, search_target_gender, species_gender_rule,
                        max(16, beam_per_signature // 2), strategy, preferred_inventory_ditto_ids,
                        secondary_group_keys=sec_keys_frozen, allow_cross_group=allow_cross_group,
                        allow_ditto=allow_ditto,
                    )))

            full_tier = min_purchase_v == target_ivs.count(31) > 0
            if (strategy in {"steps", "cost"} or full_tier) and stage_requires_final_features:
                goals.extend(filter_valid_goals(_egg_group_one_breed_market_goals(
                    all_leaf_states, group, target_ivs, target_mask, search_target_gender, species_gender_rule,
                    target_alpha, allow_ditto, need_nature, nature_label.strip() or nature_key,
                    secondary_groups=sec_groups_tuple, strategy=strategy, allow_cross_group=allow_cross_group,
                )))
            if allow_ditto and stage_requires_final_features:
                goals.extend(filter_valid_goals(_egg_group_direct_ditto_complements(
                    all_leaf_states, group, target_mask, need_nature, search_target_gender, species_gender_rule, target_alpha,
                )))
            if full_tier:
                goals = [
                    g for g in goals
                    if not g.is_virtual or (book and book.remember(g)["key"] in book.prices)
                ]

    goals = filter_valid_goals(goals)

    def preferred_material_penalty(state: ChainState) -> int:
        relevant = state.used_ids
        if id(state) in parked_context:
            body, upper = parked_context[id(state)]
            relevant |= body.used_ids | (upper.used_ids if upper else frozenset())
        return int(bool(available_preferred_material_ids) and not bool(relevant & available_preferred_material_ids))

    def final_goal_rank(state: ChainState) -> tuple[object, ...]:
        exact_cost = cost_state_rank(
            state, search_target_gender, intermediate_gender_strategy, target_egg_group=group
        )
        ditto_penalty = int(
            bool(preferred_inventory_ditto_ids) and not bool(state.used_ids & preferred_inventory_ditto_ids)
        )
        cross_penalty = _cross_group_leaf_count(state, tg_key)
        baby_penalty = _baby_step_count(state)
        if strategy == "cost":
            base = (*exact_cost, state.breeds, state.purchases, cross_penalty, baby_penalty)
        elif strategy == "steps":
            base = (state.breeds, state.purchases, -state.inventory_breeds, -state.existing_leaves, *exact_cost, cross_penalty, baby_penalty)
        else:
            base = (state.purchases, state.breeds, -state.inventory_breeds, -state.existing_leaves, *exact_cost, cross_penalty, baby_penalty)
        return (preferred_material_penalty(state), ditto_penalty, *base)

    goals.sort(key=final_goal_rank)

    unique: list[ChainState] = []
    seen_sigs: set[tuple[object, ...]] = set()
    for goal in goals:
        actual_ids = tuple(sorted(i for i in goal.used_ids if not i.startswith("buy:")))
        virtual_shapes = Counter(
            ":".join(i.split(":", 2)[2:]) for i in goal.used_ids if i.startswith("buy:")
        )
        sig = (
            actual_ids,
            tuple(sorted(virtual_shapes.items())),
            normalize_text(goal.output_species),
            goal.mask,
            goal.has_nature,
            goal.is_alpha,
            goal.gender if search_target_gender else "",
            cosmetic_signature(goal),
        )
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        unique.append(goal)
        if len(unique) >= max_results:
            break

    missing: list[str] = []
    if not unique:
        if not target_leaves and not ditto_leaves:
            missing.append(f"库存中没有可用于「{group}组」的已确认素材")
        if need_nature and not any(s.has_nature for s in all_leaf_states):
            missing.append(f"缺少目标性格 {nature_label or nature_key} 的同组或百变怪素材")
        if not missing:
            missing.append(f"「{group}组」现有素材数量或性别组合不足；请补充兼容素材或调整 V 数门槛")

    target_label = f"{group}组"
    candidates = [
        ChainCandidate(
            root=state,
            target_ivs=target_ivs,
            target_nature=nature_label.strip() or nature_key,
            target_gender=target_gender,
            working_gender=search_target_gender,
            target_alpha=target_alpha,
            target_species=target_label,
            offspring_species=state.output_species,
            breeding_species=state.breeding_species or state.output_species,
            nature_strategy=nature_strategy_key,
            gender_strategy=normalize_intermediate_gender_strategy(intermediate_gender_strategy),
            inventory_pool_size=len(audit_pool),
            inventory_iv_histogram=tuple(audit_histogram),
            inventory_nature_count=audit_nature_count,
            inventory_target_female_count=audit_target_female_count,
            inventory_compatible_male_count=audit_compatible_male_count,
            inventory_other_female_count=audit_other_female_count,
            inventory_excluded_female_only_count=excluded_female_only_count,
            target_hidden_ability=False,
            target_moves=(),
            nature_phase=nature_phase,
            nature_attempt_level=nature_attempt_level,
            nature_target_key=nature_target_key,
            retained_body_id=(parked_context[id(state)][0].leaf.id if id(state) in parked_context else ""),
            retained_upper_id=(
                parked_context[id(state)][1].leaf.id
                if id(state) in parked_context and parked_context[id(state)][1] is not None
                else ""
            ),
            target_egg_group=group,
            allow_cross_group=allow_cross_group,
        )
        for state in unique
    ]
    if candidates and candidates[0].root.purchases:
        missing = candidates[0].purchase_requirements()
    return candidates, missing
