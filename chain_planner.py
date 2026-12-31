from __future__ import annotations

from dataclasses import dataclass, field, replace
from collections import Counter
from itertools import combinations, permutations, product
from functools import lru_cache
from typing import Iterable

from models import Monster, normalize_gender
from cosmetics import ACTIVE_COSMETICS, cosmetic_signature, inherit_costume, monster_costume, particle_names
from reference_data import get_reference_database
from species_data import get_species_database
from breeding_cost import ACTIVE_BOOK, PriceBook, cost_search, cost_state_rank, material_record


STAT_NAMES = ("HP", "攻击", "防御", "特攻", "特防", "速度")
BRACE_COST = 10_000
DITTO_NAMES = {"ditto", "百变怪"}
NEUTRAL_NATURE_KEYS = {"hardy", "docile", "serious", "bashful", "quirky"}
GENDER_STRATEGY_SMART = "smart"
GENDER_STRATEGY_LOCK_ALL = "lock_all"
GENDER_STRATEGY_MINIMAL = "minimal"


@lru_cache(maxsize=4096)
def normalize_text(value: str) -> str:
    return "".join((value or "").strip().lower().split())


def is_ditto(species: str) -> bool:
    return normalize_text(species) in DITTO_NAMES


@dataclass
class ChainAction:
    parent_a: "ChainState"
    parent_b: "ChainState"
    item_a: str = ""
    item_b: str = ""


@dataclass
class ChainState:
    species: str
    gender: str
    egg_groups: tuple[str, ...]
    mask: int
    has_nature: bool
    nature: str
    is_alpha: bool
    used_ids: frozenset[str]
    generation: int
    breeds: int
    braces: int
    everstones: int
    purchases: int = 0
    inventory_breeds: int = 0
    # Number of perfect IVs carried by an original material. ``mask`` only
    # tracks IVs relevant to the requested target, so it cannot detect that a
    # 2V breeder is being consumed as a 1V branch. Generated children use the
    # number of guaranteed target IVs.
    material_v: int = 0
    breeding_species: str = ""
    is_virtual: bool = False
    leaf: Monster | None = None
    action: ChainAction | None = None
    has_hidden_ability: bool = False
    inherited_moves: frozenset[str] = field(default_factory=frozenset)
    particles: frozenset[str] = field(default_factory=frozenset)
    costume_id: str = ""
    costume_lineage: str = ""
    has_unknown_particles: bool = False
    # A recorded nature hit must remain guaranteed along its entire lineage.
    preserve_nature: bool = False
    # Selected egg moves that enter the target maternal line at this breed.
    # This is presentation metadata for the mind map, not an extra mechanic.
    introduced_moves: frozenset[str] = field(default_factory=frozenset)
    # Certain staged nature-hand children must be a specific sex even when
    # the user's general intermediate-gender strategy allows random results.
    force_gender_lock: bool = False
    # True once this branch was bootstrapped from a target-line male + Ditto
    # specifically to establish the female maternal spine.
    maternal_conversion: bool = False
    # PokeMMO has gender-linked families whose child species name changes with
    # the chosen gender (currently Nidoran♀/Nidoran♂). ``species`` remains the
    # canonical planner identity; this mapping is the real hatch result.
    gender_species: tuple[tuple[str, str], ...] = ()
    # Local preparation AFTER producing this state and BEFORE using it as a
    # parent. Descendants do not copy these fees or pretend it knew them at birth.
    move_preparations: tuple[tuple[str, str, str], ...] = ()

    @property
    def output_species(self) -> str:
        return dict(self.gender_species).get(self.gender, self.species) if self.gender_species else self.species

    @property
    def item_cost(self) -> int:
        return self.braces * BRACE_COST

    @property
    def existing_leaves(self) -> int:
        return len(self.used_ids) - self.purchases

    @property
    def effective_material_v(self) -> int:
        return max(self.material_v, self.mask.bit_count())

    def to_dict(self) -> dict[str, object]:
        return {
            "species": self.species,
            "gender": self.gender,
            "egg_groups": list(self.egg_groups),
            "mask": self.mask,
            "has_nature": self.has_nature,
            "nature": self.nature,
            "is_alpha": self.is_alpha,
            "used_ids": sorted(self.used_ids),
            "generation": self.generation,
            "breeds": self.breeds,
            "braces": self.braces,
            "everstones": self.everstones,
            "purchases": self.purchases,
            "inventory_breeds": self.inventory_breeds,
            "material_v": self.material_v,
            "breeding_species": self.breeding_species,
            "is_virtual": self.is_virtual,
            "leaf": self.leaf.to_dict() if self.leaf is not None else None,
            "action": (
                {
                    "parent_a": self.action.parent_a.to_dict(),
                    "parent_b": self.action.parent_b.to_dict(),
                    "item_a": self.action.item_a,
                    "item_b": self.action.item_b,
                }
                if self.action is not None
                else None
            ),
            "preserve_nature": self.preserve_nature,
            "has_hidden_ability": self.has_hidden_ability,
            "inherited_moves": sorted(self.inherited_moves),
            "particles": sorted(self.particles),
            "costume_id": self.costume_id,
            "costume_lineage": self.costume_lineage,
            "has_unknown_particles": self.has_unknown_particles,
            "introduced_moves": sorted(self.introduced_moves),
            "force_gender_lock": self.force_gender_lock,
            "maternal_conversion": self.maternal_conversion,
            "gender_species": [list(item) for item in self.gender_species],
            "move_preparations": [list(item) for item in self.move_preparations],
        }

    @classmethod
    def from_dict(cls, value: dict[str, object]) -> "ChainState":
        leaf_value = value.get("leaf")
        state = cls(
            species=str(value.get("species", "")),
            gender=str(value.get("gender", "")),
            egg_groups=tuple(str(item) for item in value.get("egg_groups", []) or []),
            mask=int(value.get("mask", 0) or 0),
            has_nature=bool(value.get("has_nature", False)),
            nature=str(value.get("nature", "")),
            is_alpha=bool(value.get("is_alpha", False)),
            used_ids=frozenset(str(item) for item in value.get("used_ids", []) or []),
            generation=int(value.get("generation", 0) or 0),
            breeds=int(value.get("breeds", 0) or 0),
            braces=int(value.get("braces", 0) or 0),
            everstones=int(value.get("everstones", 0) or 0),
            purchases=int(value.get("purchases", 0) or 0),
            inventory_breeds=int(value.get("inventory_breeds", 0) or 0),
            material_v=int(value.get("material_v", 0) or 0),
            breeding_species=str(value.get("breeding_species", "")),
            is_virtual=bool(value.get("is_virtual", False)),
            leaf=Monster.from_dict(leaf_value) if isinstance(leaf_value, dict) else None,
            preserve_nature=bool(value.get("preserve_nature", False)),
            has_hidden_ability=bool(value.get("has_hidden_ability", False)),
            inherited_moves=frozenset(str(item) for item in value.get("inherited_moves", []) or []),
            particles=frozenset(str(item) for item in value.get("particles", []) or []),
            has_unknown_particles=bool(value.get("has_unknown_particles", False)),
            costume_id=str(value.get("costume_id", "")),
            costume_lineage=str(value.get("costume_lineage", "")),
            introduced_moves=frozenset(str(item) for item in value.get("introduced_moves", []) or []),
            force_gender_lock=bool(value.get("force_gender_lock", False)),
            maternal_conversion=bool(value.get("maternal_conversion", False)),
            gender_species=tuple(
                (str(item[0]), str(item[1]))
                for item in value.get("gender_species", []) or []
                if isinstance(item, (list, tuple)) and len(item) >= 2
            ),
            move_preparations=tuple(tuple(str(part) for part in item) for item in value.get("move_preparations", [])
                                    if isinstance(item, (list, tuple)) and len(item) == 3),
        )
        action_value = value.get("action")
        if isinstance(action_value, dict):
            parent_a = action_value.get("parent_a")
            parent_b = action_value.get("parent_b")
            if isinstance(parent_a, dict) and isinstance(parent_b, dict):
                state.action = ChainAction(
                    cls.from_dict(parent_a),
                    cls.from_dict(parent_b),
                    str(action_value.get("item_a", "")),
                    str(action_value.get("item_b", "")),
                )
        return state


def normalize_intermediate_gender_strategy(value: str) -> str:
    key = normalize_text(value)
    aliases = {
        "smart": GENDER_STRATEGY_SMART,
        "智能": GENDER_STRATEGY_SMART,
        "智能锁定": GENDER_STRATEGY_SMART,
        "lockall": GENDER_STRATEGY_LOCK_ALL,
        "全程锁定": GENDER_STRATEGY_LOCK_ALL,
        "全锁": GENDER_STRATEGY_LOCK_ALL,
        "minimal": GENDER_STRATEGY_MINIMAL,
        "尽量不锁": GENDER_STRATEGY_MINIMAL,
        "最少锁定": GENDER_STRATEGY_MINIMAL,
    }
    return aliases.get(key, GENDER_STRATEGY_LOCK_ALL)


def intermediate_gender_strategy_name(value: str) -> str:
    return {
        GENDER_STRATEGY_SMART: "智能锁定",
        GENDER_STRATEGY_LOCK_ALL: "全程锁定",
        GENDER_STRATEGY_MINIMAL: "尽量不锁",
    }[normalize_intermediate_gender_strategy(value)]


def child_gender_policy(
    state: ChainState,
    root: ChainState,
    target_gender: str,
    strategy: str,
    sibling: ChainState | None = None,
    *,
    target_egg_group: str = "",
) -> str:
    """Return ``fixed``, ``locked``, ``random`` or ``irrelevant``.

    The search tree keeps a concrete gender so it can prove that a route is
    feasible.  This policy is an execution overlay: a random low-tier child is
    recorded with its actual gender and the remaining route is then rebuilt.
    """
    # If this child feeds directly into Ditto, either sex is mechanically
    # valid.  Recording a made-up proof-state gender here used to trigger an
    # unnecessary global replan and could discard the child just produced.
    if sibling is not None and is_ditto(sibling.species):
        return "irrelevant"
    if state.force_gender_lock:
        return "locked"
    if state.costume_id and state is not root and state.gender == "F":
        return "locked"
    if state is root:
        return "locked" if normalize_gender(target_gender) in {"F", "M"} else "random"

    species_db = get_species_database()
    record = species_db.get(state.output_species, fuzzy=True)
    if not state.gender_species and record is not None:
        output_genders = species_db.breeding_output_genders(record) or record.allowed_genders
        if output_genders != ("F", "M"):
            return "fixed"

    normalized = normalize_intermediate_gender_strategy(strategy)
    if target_egg_group:
        if normalized == GENDER_STRATEGY_LOCK_ALL:
            return "locked"
        if sibling is None:
            return "locked"
        tg_key = normalize_text(target_egg_group)
        state_in_group = tg_key in _group_key(state.egg_groups)
        sibling_in_group = tg_key in _group_key(sibling.egg_groups)
        # If this branch is the sole carrier of the target egg group in its
        # pairing (e.g. a dual-egg-group mother paired with an out-of-group
        # cross-group father), or if this branch is itself the cross-group
        # auxiliary father, its sex is fixed by downstream legality.
        if state.gender == "F" and not sibling_in_group:
            return "locked"
        if state.gender == "M" and not state_in_group:
            return "locked"
        sibling_record = species_db.get(sibling.output_species, fuzzy=True)
        sibling_genders = (
            tuple(gender for gender, _name in sibling.gender_species)
            if sibling.gender_species
            else (
                (species_db.breeding_output_genders(sibling_record) or sibling_record.allowed_genders)
                if sibling_record is not None
                else ("F", "M")
            )
        )
        if sibling_genders != ("F", "M"):
            return "locked"
        # An existing concrete mate already has a fixed sex, so lock to match it.
        if sibling.action is None and sibling.leaf is not None and not sibling.is_virtual:
            if normalize_gender(sibling.leaf.gender) in {"F", "M"}:
                return "locked"
        # Both sides are unbuilt (or unbought virtual) two-sex branches inside
        # the target egg group: either random outcome (F or M) remains valid
        # because the counterpart can take the opposite sex.
        if normalized == GENDER_STRATEGY_MINIMAL:
            return "random"
        if state.mask.bit_count() >= 5:
            return "locked"
        return "random"

    # A normal two-sex target is raised through one maternal spine.  Every
    # intermediate child on that spine must remain female so the next
    # same-egg-group male donor still produces the requested species.  Donor
    # branches can continue to use the selected smart/minimal locking policy.
    if (
        normalize_text(state.species) == normalize_text(root.species)
        and normalize_gender(state.gender) == "F"
    ):
        return "locked"

    # The direct donor half that joins a normal female branch must be male.
    # This applies even under the smart/minimal overlays: leaving it random
    # would make the already-built female spine unusable half of the time.
    if (
        sibling is not None
        and not is_ditto(sibling.species)
        and normalize_gender(sibling.gender) == "F"
        and normalize_gender(state.gender) == "M"
    ):
        return "locked"

    if normalized == GENDER_STRATEGY_LOCK_ALL:
        return "locked"
    if sibling is not None and sibling.leaf is not None and not sibling.is_virtual:
        if normalize_gender(sibling.leaf.gender) in {"F", "M"}:
            return "locked"
    # The male branch paired with this female is locked above. Do not randomize
    # its counterpart and invalidate an already determined pair.
    if (sibling is not None and normalize_gender(sibling.gender) == "M"
            and normalize_gender(state.gender) == "F" and not is_ditto(sibling.species)):
        return "locked"
    if normalized == GENDER_STRATEGY_MINIMAL:
        return "random"

    # Five-IV and other top-tier bridge nodes are expensive enough that their
    # gender should remain deterministic.  At lower tiers, hatch the first
    # branch at random; once that real child exists in inventory, lock only the
    # counterpart needed to mate with it.
    if state.mask.bit_count() >= 5:
        return "locked"
    if (
        sibling is not None
        and sibling.action is None
        and sibling.leaf is not None
        and not sibling.is_virtual
        and normalize_gender(sibling.leaf.gender) in {"F", "M"}
    ):
        return "locked"
    return "random"


@dataclass
class ChainCandidate:
    root: ChainState
    target_ivs: list[int | None]
    target_nature: str
    target_gender: str
    # The IV-first phase may deliberately keep a female breeding body even
    # when the finished Pokemon has no requested gender (or must eventually
    # be male).  ``target_gender`` remains the user's final requirement;
    # ``working_gender`` controls only this candidate's generated root.
    working_gender: str = ""
    target_alpha: bool = False
    target_species: str = ""
    offspring_species: str = ""
    breeding_species: str = ""
    nature_strategy: str = "late"
    gender_strategy: str = GENDER_STRATEGY_LOCK_ALL
    inventory_pool_size: int = 0
    inventory_iv_histogram: tuple[int, ...] = ()
    inventory_nature_count: int = 0
    inventory_target_female_count: int = 0
    inventory_compatible_male_count: int = 0
    inventory_other_female_count: int = 0
    inventory_excluded_female_only_count: int = 0
    target_hidden_ability: bool = False
    target_moves: tuple[str, ...] = ()
    # ``maternal`` raises the target female body. ``gamble_upper`` and
    # ``gamble_lower`` are conditional nature-hand attempts. ``promote`` and
    # ``guarantee`` finish an already resolved nature branch with Everstones.
    nature_phase: str = ""
    nature_attempt_level: int = 0
    nature_target_key: str = ""
    # Explicit parked inventory references, separate from consumable root leaves.
    # None means a legacy snapshot without this metadata.
    retained_body_id: str | None = None
    retained_upper_id: str | None = None
    cost_pricing: dict = field(default_factory=dict)
    cost_materials: list[dict] = field(default_factory=list, repr=False)
    cosmetic_options: dict = field(default_factory=dict)
    target_egg_group: str = ""
    allow_cross_group: bool = True

    def cost_report(self):
        return PriceBook(self.cost_pricing).report(
            self.root,
            self.working_gender or self.target_gender,
            self.gender_strategy,
            target_egg_group=self.target_egg_group,
        )

    def cross_group_materials(self) -> list[Monster]:
        if not self.target_egg_group:
            return []
        tg_key = normalize_text(self.target_egg_group)
        found: list[Monster] = []
        seen: set[str] = set()

        def visit(state: ChainState) -> None:
            if state.action is not None:
                visit(state.action.parent_a)
                visit(state.action.parent_b)
                return
            if state.leaf is None or is_ditto(state.species):
                return
            if tg_key not in _group_key(state.egg_groups):
                key = state.leaf.id or f"{state.leaf.species}:{state.leaf.iv_string}"
                if key not in seen:
                    seen.add(key)
                    found.append(state.leaf)

        visit(self.root)
        return found

    def final_evolution_from(self, species: str, gender: str = "") -> bool:
        if self.target_egg_group:
            return False
        if self.nature_phase in {"maternal", "gamble_upper", "gamble_lower"}:
            return False
        db = get_species_database()
        source = db.get(species, fuzzy=False)
        target = db.get(self.target_species, fuzzy=False)
        required_gender = db.required_evolution_gender(self.target_species)
        return bool(
            source and target and source.id != target.id
            and source.id in {record.id for record in db.ancestry(target)}
            and (not required_gender or not gender or gender == required_gender)
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "root": self.root.to_dict(),
            "target_ivs": self.target_ivs,
            "target_nature": self.target_nature,
            "target_gender": self.target_gender,
            "working_gender": self.working_gender,
            "target_alpha": self.target_alpha,
            "target_species": self.target_species,
            "offspring_species": self.offspring_species,
            "breeding_species": self.breeding_species,
            "nature_strategy": self.nature_strategy,
            "gender_strategy": self.gender_strategy,
            "inventory_pool_size": self.inventory_pool_size,
            "inventory_iv_histogram": list(self.inventory_iv_histogram),
            "inventory_nature_count": self.inventory_nature_count,
            "inventory_target_female_count": self.inventory_target_female_count,
            "inventory_compatible_male_count": self.inventory_compatible_male_count,
            "inventory_other_female_count": self.inventory_other_female_count,
            "inventory_excluded_female_only_count": self.inventory_excluded_female_only_count,
            "target_hidden_ability": self.target_hidden_ability,
            "target_moves": list(self.target_moves),
            "nature_phase": self.nature_phase,
            "nature_attempt_level": self.nature_attempt_level,
            "nature_target_key": self.nature_target_key,
            "retained_body_id": self.retained_body_id,
            "retained_upper_id": self.retained_upper_id,
            "cost_pricing": self.cost_pricing,
            "cosmetic_options": self.cosmetic_options,
            "target_egg_group": self.target_egg_group,
            "allow_cross_group": self.allow_cross_group,
        }

    @classmethod
    def from_dict(cls, value: dict[str, object]) -> "ChainCandidate":
        root_value = value.get("root")
        if not isinstance(root_value, dict):
            raise ValueError("孵化路线快照缺少根节点。")
        return cls(
            root=ChainState.from_dict(root_value),
            target_ivs=[item if item is None else int(item) for item in value.get("target_ivs", []) or []],
            target_nature=str(value.get("target_nature", "")),
            target_gender=str(value.get("target_gender", "")),
            working_gender=str(value.get("working_gender", "")),
            target_alpha=bool(value.get("target_alpha", False)),
            target_species=str(value.get("target_species", "")),
            offspring_species=str(value.get("offspring_species", "")),
            breeding_species=str(value.get("breeding_species", "")),
            nature_strategy=str(value.get("nature_strategy", "late")),
            gender_strategy=str(value.get("gender_strategy", GENDER_STRATEGY_LOCK_ALL)),
            inventory_pool_size=int(value.get("inventory_pool_size", 0) or 0),
            inventory_iv_histogram=tuple(int(item) for item in value.get("inventory_iv_histogram", []) or []),
            inventory_nature_count=int(value.get("inventory_nature_count", 0) or 0),
            inventory_target_female_count=int(value.get("inventory_target_female_count", 0) or 0),
            inventory_compatible_male_count=int(value.get("inventory_compatible_male_count", 0) or 0),
            inventory_other_female_count=int(value.get("inventory_other_female_count", 0) or 0),
            inventory_excluded_female_only_count=int(value.get("inventory_excluded_female_only_count", 0) or 0),
            target_hidden_ability=bool(value.get("target_hidden_ability", False)),
            target_moves=tuple(str(item) for item in value.get("target_moves", []) or []),
            nature_phase=str(value.get("nature_phase", "")),
            nature_attempt_level=int(value.get("nature_attempt_level", 0) or 0),
            nature_target_key=str(value.get("nature_target_key", "")),
            retained_body_id=value.get("retained_body_id"),
            retained_upper_id=value.get("retained_upper_id"),
            cost_pricing=dict(value.get("cost_pricing") or {}),
            cosmetic_options=dict(value.get("cosmetic_options") or {}),
            target_egg_group=str(value.get("target_egg_group", "")),
            allow_cross_group=bool(value.get("allow_cross_group", True)),
        )

    def inventory_audit_text(self) -> str:
        buckets = [
            f"{index}V {count}只"
            for index, count in enumerate(self.inventory_iv_histogram)
            if count and index > 0
        ]
        bucket_text = "、".join(buckets) if buckets else "没有可计入的满 IV 素材"
        nature_text = f"；其中目标性格 {self.inventory_nature_count}只" if self.target_nature else ""
        roles = (
            f"目标母系 {self.inventory_target_female_count}只、"
            f"兼容雄性父本 {self.inventory_compatible_male_count}只、"
            f"其他同组雌性 {self.inventory_other_female_count}只"
        )
        excluded = (
            f"；已排除非目标纯母 {self.inventory_excluded_female_only_count}只"
            if self.inventory_excluded_female_only_count
            else ""
        )
        return f"同进化线/同组可用 {self.inventory_pool_size}只（{roles}）{excluded}｜{bucket_text}{nature_text}"

    def description(self) -> str:
        steps: list[str] = []
        leaf_numbers: dict[str, int] = {}

        def leaf_label(state: ChainState) -> str:
            assert state.leaf is not None
            key = next(iter(state.used_ids))
            if key not in leaf_numbers:
                leaf_numbers[key] = len(leaf_numbers) + 1
            monster = state.leaf
            alpha_text = "头目 " if monster.is_alpha else "普通 "
            features = "；必须保留梦特潜力" if state.has_hidden_ability else ""
            known_moves = state.inherited_moves - {move for _species, move, _method in state.move_preparations}
            if known_moves:
                features += ("；必须已携带技能：" if state.is_virtual else "；已携带技能：") + "、".join(sorted(known_moves))
            for species, move, method in state.move_preparations:
                features += f"；配种前准备 {species} · {move}：{method}"
            if state.is_virtual:
                groups = "/".join(state.egg_groups) or "蛋组待确认"
                return (
                    f"需补充素材 {leaf_numbers[key]}：{alpha_text}{monster.species} {gender_name(monster.gender)} "
                    f"{monster.iv_string} {monster.nature or ''}（蛋组 {groups}）{features}"
                )
            where = f"（{monster.position_label}）" if monster.position_label else ""
            return (
                f"素材 {leaf_numbers[key]}：{alpha_text}{monster.species} {monster.gender or '性别未知'} "
                f"{monster.iv_string} {monster.nature or '性格未知'}{where}{features}"
            )

        gender_locks = 0

        def emit(state: ChainState, sibling: ChainState | None = None) -> str:
            nonlocal gender_locks
            if state.action is None:
                return leaf_label(state)
            action = state.action
            left = emit(action.parent_a, action.parent_b)
            right = emit(action.parent_b, action.parent_a)
            number = len(steps) + 1
            item_parts = []
            if action.item_a:
                item_parts.append(f"父母 A 携带 {action.item_a}")
            if action.item_b:
                item_parts.append(f"父母 B 携带 {action.item_b}")
            item_text = "；".join(item_parts) if item_parts else "无需锁定道具"
            guaranteed = _mask_text(state.mask, self.target_ivs)
            nature_text = f"，性格 {state.nature}" if state.has_nature and state.nature else ""
            stage_note = ""
            output_species = state.output_species
            if state is self.root:
                if self.nature_phase in {"gamble_upper", "gamble_lower"}:
                    stage_note = "；这是独立性格手，确认性格后再与已保留素材合流"
                elif self.nature_phase == "maternal":
                    stage_note = "；这是母体主线，确认性格后决定是否制作性格手"
                elif self.final_evolution_from(output_species, state.gender):
                    stage_note = f"；孵化后进化为最终目标 {self.target_species}"
            elif state is not self.root and state.breeding_species and state.breeding_species != output_species:
                stage_note = f"；再次参与孵化前进化为 {state.breeding_species}"
            gender_policy = child_gender_policy(
                state,
                self.root,
                self.working_gender or self.target_gender,
                self.gender_strategy,
                sibling,
                target_egg_group=self.target_egg_group,
            )
            if gender_policy == "locked":
                gender_locks += 1
                gender_text = f"指定{gender_name(state.gender)}"
            elif gender_policy == "fixed":
                gender_text = f"固定{gender_name(state.gender)}"
            elif gender_policy == "irrelevant":
                gender_text = "无需确认性别（下一步与百变怪孵化）"
            else:
                gender_text = "不指定性别（孵出后记录实际结果并重算）"
            steps.append(
                f"步骤 {number}\n"
                f"  父母 A：{left}\n"
                f"  父母 B：{right}\n"
                f"  道具：{item_text}\n"
                f"  子代：{gender_text}，得到 {'头目' if state.is_alpha else '普通'} {output_species}；"
                f"保证 {guaranteed}{nature_text}{stage_note}"
            )
            return f"步骤 {number} 的子代"

        final_ref = emit(self.root)
        if self.root.action is None:
            evolution_text = ""
            if self.root.leaf and self.final_evolution_from(self.root.leaf.species, self.root.gender):
                evolution_text = f"\n该素材需进化为最终目标 {self.target_species}。"
            availability = (
                "可直接补购满足目标的精灵（尚不在库存，无需再孵化）："
                if self.root.is_virtual else "库存中已经有满足目标的精灵："
            )
            return f"{availability}\n{final_ref}{evolution_text}"

        summary = (
            f"使用现有素材 {self.root.existing_leaves} 只，需要补充 {self.root.purchases} 只；"
            f"共 {self.root.breeds} 次孵化，{self.root.braces} 个护腕"
            f"（固定费用 {self.root.item_cost:,}），{self.root.everstones} 个不变之石；"
            f"按“{intermediate_gender_strategy_name(self.gender_strategy)}”执行，"
            f"当前路线最多 {gender_locks} 次需要指定子代性别。\n"
            "不变之石市价和不同性别比例的指定费用未计入固定费用。"
        )
        if self.final_evolution_from(self.root.output_species, self.root.gender):
            summary += f"\n最终一代实际孵出 {self.root.output_species}，之后进化为 {self.target_species}。"
        if self.target_nature:
            target_exact = sum(value is not None for value in self.target_ivs)
            target_v = sum(value == 31 for value in self.target_ivs)
            custom_values = [
                f"{STAT_NAMES[index]}={value}"
                for index, value in enumerate(self.target_ivs)
                if value is not None and value != 31
            ]
            if self.nature_strategy == "late" and target_exact >= 2:
                checkpoint = target_exact
                target_label = (
                    f"{target_v}V + {'、'.join(custom_values)}（共 {target_exact} 项精确）"
                    if custom_values
                    else f"{target_v}V"
                )
                if self.nature_phase == "gamble_upper":
                    summary += (
                        f"\n性格策略：主动赌性格手第 1 轮；{target_label} 雌性母体已经完成但未命中"
                        f" {self.target_nature}，本轮先制作 {self.nature_attempt_level} 项精确的雄性性格手，"
                        "孵出后必须确认性格，再决定是否继续降级。"
                    )
                elif self.nature_phase == "gamble_lower":
                    summary += (
                        f"\n性格策略：主动赌性格手第 2 轮；上一档雄性性格手未命中，"
                        f"本轮制作 {self.nature_attempt_level} 项精确的雌性性格手并再次确认。"
                    )
                elif self.nature_phase == "promote":
                    summary += (
                        "\n性格策略：低一档雌性性格手已经命中；用不变之石逐级升档，"
                        f"最后与 {target_label} 母体合成目标性格成品。"
                    )
                elif self.nature_phase == "guarantee":
                    summary += (
                        "\n性格策略：可制造的逐级随机性格手均未命中，或已经到达头目 2V/普通最低档；"
                        "现进入最终保底。仅在这一阶段购买最低档对性素材或百变怪，"
                        "再用不变之石逐级升档。"
                    )
                elif self.nature_phase == "maternal" or not self.root.has_nature:
                    summary += (
                        f"\n性格策略：母体优先；先完成 {target_label} 雌性母体主线，"
                        f"仅从 {checkpoint} 项精确起记录是否爆出 {self.target_nature}。"
                        "命中后立即重算；最终仍未命中时，再按雄性、雌性、最低档保底逐级赌性格手。"
                    )
                elif custom_values:
                    summary += (
                        f"\n性格策略：后置性格收尾；使用现有 {target_label} 主线 + "
                        f"少一项精确的 {self.target_nature} 性格手合成，最后一步使用不变之石。"
                    )
                else:
                    summary += (
                        f"\n性格策略：已经命中可用的 {self.target_nature} 性格素材；"
                        f"与现有 {target_v}V 母体主线逐级合成，后续只使用不变之石保留性格。"
                    )
            else:
                summary += f"\n性格策略：不变石链；沿性格支线逐级锁定 {self.target_nature}。"
        sources = self.egg_move_sources()
        if sources:
            summary += "\n遗传技能实际路线：\n" + "\n".join(sources)
        return summary + "\n\n" + "\n\n".join(steps)

    def egg_move_sources(self, *, include_steps: bool = True) -> list[str]:
        """Explain the selected action tree, never an unrelated shortest route."""
        def paths(state: ChainState, move: str) -> list[str]:
            if move not in state.inherited_moves:
                return []
            prepared = [f"配种前准备 {species}：{method}" for species, skill, method in state.move_preparations if skill == move]
            if prepared:
                return prepared
            if state.action is None:
                species = state.leaf.species if state.leaf else state.output_species
                origin = "补购已携带" if state.is_virtual else "库存已携带"
                return [f"{origin} {species} {gender_name(state.gender)}"]
            result: list[str] = []
            for parent in (state.action.parent_a, state.action.parent_b):
                if is_ditto(parent.species):
                    continue
                result.extend(
                    f"{route} → {state.output_species} {gender_name(state.gender)}" if include_steps else route
                    for route in paths(parent, move)
                )
            return list(dict.fromkeys(result))

        return [
            f"{move}：{'；'.join(paths(self.root, move))}"
            for move in self.target_moves if move in self.root.inherited_moves
        ]

    def purchase_requirements(self) -> list[str]:
        counter: Counter[tuple[object, ...]] = Counter()

        def visit(state: ChainState) -> None:
            if state.action is not None:
                visit(state.action.parent_a)
                visit(state.action.parent_b)
                return
            if not state.is_virtual or state.leaf is None:
                return
            monster = state.leaf
            counter[(
                monster.species, monster.gender, monster.iv_string, monster.nature,
                tuple(state.egg_groups), monster.is_alpha, state.has_hidden_ability,
                tuple(sorted(state.inherited_moves - {move for _species, move, _method in state.move_preparations})),
            )] += 1

        visit(self.root)
        result: list[str] = []
        for (species, gender, ivs, nature, groups, is_alpha, hidden, moves), count in counter.items():
            nature_text = f"，性格 {nature}" if nature else ""
            feature_text = "，必须保留梦特潜力" if hidden else ""
            if moves:
                feature_text += "，必须已携带技能：" + "、".join(moves)
            group_text = "/".join(groups) or "待确认"
            iv_values = str(ivs).split("/")
            guaranteed = "、".join(
                f"{STAT_NAMES[index]} IV={value}"
                for index, value in enumerate(iv_values[:6])
                if value != "x"
            ) or "无指定 IV"
            result.append(
                f"{count}× {'头目' if is_alpha else '普通'} {species} {gender_name(str(gender))}，"
                f"{guaranteed}{nature_text}{feature_text}（蛋组 {group_text}）"
            )
        return result


@dataclass(frozen=True)
class SpeciesProfile:
    species: str
    species_key: str
    egg_groups: tuple[str, ...]
    genderless: bool = False
    allowed_genders: tuple[str, ...] = ("F", "M")
    material_species: str = ""
    gender_species: tuple[tuple[str, str], ...] = ()

    def species_for_gender(self, gender: str) -> str:
        return dict(self.gender_species).get(gender, self.species)

    def breeding_species_for_gender(self, gender: str) -> str:
        if self.gender_species:
            return self.species_for_gender(gender)
        return self.material_species or self.species


def gender_name(gender: str) -> str:
    return {"M": "雄性", "F": "雌性", "N": "无性别"}.get(gender, "任意性别")


def _mask_text(mask: int, target_ivs: list[int | None]) -> str:
    parts = [f"{STAT_NAMES[index]}={value}" for index, value in enumerate(target_ivs) if value is not None and mask & (1 << index)]
    return "、".join(parts) if parts else "目标种类"


def _group_key(groups: Iterable[str]) -> tuple[str, ...]:
    return _cached_group_key(tuple(groups))


@lru_cache(maxsize=512)
def _cached_group_key(groups: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(sorted({normalize_text(group) for group in groups if normalize_text(group)}))


def _fits_exact_subproblem(state: ChainState, required_mask: int) -> bool:
    """Whether a state can enter this branch without losing IV value."""
    return (
        state.mask == required_mask
        and state.effective_material_v == required_mask.bit_count()
    )


def _ordered_stats(bits: list[int]) -> tuple[int, ...]:
    if not bits:
        return ()
    return tuple(dict.fromkeys([bits[-1], bits[0], *bits]))


def _ordered_stat_pairs(bits: list[int]) -> tuple[tuple[int, int], ...]:
    """All valid pyramid splits, with the conventional edge split first."""
    if len(bits) < 2:
        return ()
    preferred = [(bits[0], bits[-1]), (bits[-1], bits[0])]
    remaining = [
        (left, right)
        for left in bits
        for right in bits
        if left != right
    ]
    return tuple(dict.fromkeys(preferred + remaining))


@lru_cache(maxsize=32)
def _normalize_strategy(value: str) -> str:
    if str(value).strip().lower() in {"cost", "省钱规划", "最省钱", "总消耗价值"}:
        return "cost"
    return "steps" if str(value).strip().lower() in {"steps", "step", "步骤优先", "孵化次数优先"} else "inventory"


def _state_rank(state: ChainState, strategy: str = "inventory") -> tuple[object, ...]:
    if _normalize_strategy(strategy) == "cost":
        return (*cost_state_rank(state), state.breeds, state.purchases, tuple(sorted(state.used_ids)))
    if _normalize_strategy(strategy) == "steps":
        return (
            state.breeds,
            state.purchases,
            -state.inventory_breeds,
            -state.existing_leaves,
            *cost_state_rank(state),
            state.item_cost,
            tuple(sorted(state.used_ids)),
        )
    return (
        state.purchases,
        state.breeds,
        -state.inventory_breeds,
        -state.existing_leaves,
        *cost_state_rank(state),
        state.item_cost,
        tuple(sorted(state.used_ids)),
    )


def _search_rank(
    state: ChainState,
    strategy: str = "inventory",
    required_mask: int | None = None,
    require_nature: bool = False,
) -> tuple[object, ...]:
    if required_mask is None:
        extra_ivs = 0
    else:
        extra_ivs = (state.mask & ~required_mask).bit_count()
    unused_nature = int(state.has_nature and not require_nature)
    if _normalize_strategy(strategy) == "cost":
        return (*cost_state_rank(state), extra_ivs, unused_nature, state.breeds,
                state.purchases, tuple(sorted(state.used_ids)))
    if _normalize_strategy(strategy) == "steps":
        return (
            state.breeds,
            state.purchases,
            extra_ivs,
            unused_nature,
            -state.inventory_breeds,
            -state.existing_leaves,
            *cost_state_rank(state),
            state.item_cost,
            tuple(sorted(state.used_ids)),
        )
    # Inventory-first planning should not quietly throw a 5V or natured
    # breeder into a 1V subproblem merely because doing so saves one breed.
    # Purchases remain the first priority, then preservation of surplus value.
    return (
        state.purchases,
        extra_ivs,
        unused_nature,
        state.breeds,
        -state.inventory_breeds,
        -state.existing_leaves,
        *cost_state_rank(state),
        state.item_cost,
        tuple(sorted(state.used_ids)),
    )


@lru_cache(maxsize=8192)
def _material_usage_signature(used_ids: frozenset[str]) -> tuple[object, ...]:
    """Collapse interchangeable market copies without merging real inventory.

    Virtual material IDs contain a sequence number so separate copies can be
    consumed safely. That sequence is not mechanically meaningful when the
    beam search deduplicates candidate routes; keeping it there lets dozens of
    equivalent purchase permutations crowd out a distinct inventory route.
    """
    actual_ids = tuple(sorted(identifier for identifier in used_ids if not identifier.startswith("buy:")))
    if len(actual_ids) == len(used_ids):
        return actual_ids, ()
    virtual_shapes = Counter(
        ":".join(identifier.split(":", 2)[2:])
        for identifier in used_ids
        if identifier.startswith("buy:")
    )
    return actual_ids, tuple(sorted(virtual_shapes.items()))


def _is_goal(
    state: ChainState,
    species_key: str,
    target_mask: int,
    need_nature: bool,
    target_gender: str,
    target_alpha: bool,
    need_hidden_ability: bool = False,
    target_moves: frozenset[str] = frozenset(),
) -> bool:
    if not ACTIVE_COSMETICS.get().accepts_goal(state):
        return False
    if normalize_text(state.species) != species_key:
        return False
    if state.mask & target_mask != target_mask:
        return False
    if need_nature and not state.has_nature:
        return False
    if state.is_alpha != target_alpha:
        return False
    if need_hidden_ability and not state.has_hidden_ability:
        return False
    if not target_moves.issubset(state.inherited_moves):
        return False
    return not target_gender or state.gender == target_gender


def _conversion_v(state: ChainState) -> int:
    # A target mask may include 0 Atk, 0 Spe or 30. These still need to be
    # inherited, but cannot stand in for a perfect IV in a material limit.
    return state.leaf.v_count if state.leaf is not None else state.effective_material_v


def _matching_lower_ditto(source: ChainState, ditto: ChainState) -> bool:
    if source.gender != "M" or not is_ditto(ditto.species):
        return False
    source_v, ditto_v = _conversion_v(source), _conversion_v(ditto)
    if source_v < 2 or ditto_v != source_v - 1 or (ditto.is_alpha and ditto_v < 2):
        return False
    # Every Ditto V must already be present on the male. His only missing
    # match consumes the one item slot available for an IV brace.
    missing = source.mask & ~ditto.mask
    if missing.bit_count() != 1:
        return False
    if source.leaf is not None and ditto.leaf is not None:
        for i, (left, right) in enumerate(zip(source.leaf.ivs, ditto.leaf.ivs)):
            if right == 31 and (left != 31 or not ditto.mask & (1 << i)):
                return False
            if missing & (1 << i) and left != 31:
                return False
    return True


def _stone_choices(a: ChainState, b: ChainState, *, required: bool):
    # Both may have the requested nature. Choosing the first holder blindly
    # can occupy the only slot that can brace the unshared stat.
    if not required:
        yield False, False
    if a.has_nature:
        yield True, False
    if b.has_nature:
        yield False, True


def _forced_child(
    parent_a: ChainState,
    parent_b: ChainState,
    profile: SpeciesProfile,
    output_gender: str,
    brace_a: int | None = None,
    brace_b: int | None = None,
    everstone_a: bool = False,
    everstone_b: bool = False,
    *, allow_lower_ditto: bool = False,
) -> ChainState | None:
    if parent_a.used_ids & parent_b.used_ids:
        return None
    if ACTIVE_COSMETICS.get().unique and parent_a.particles & parent_b.particles:
        return None
    costume = inherit_costume(parent_a, parent_b, profile.species_for_gender(output_gender))
    if costume is None:
        return None
    if (everstone_a and not parent_a.has_nature) or (everstone_b and not parent_b.has_nature):
        return None
    if everstone_a and everstone_b or (brace_a is not None and brace_a == brace_b):
        return None
    if (parent_a.preserve_nature or parent_b.preserve_nature) and not (everstone_a or everstone_b):
        return None
    if (everstone_a and brace_a is not None) or (everstone_b and brace_b is not None):
        # One parent has one item slot; an Everstone cannot also lock an IV.
        return None
    if brace_a is not None and not parent_a.mask & (1 << brace_a):
        return None
    if brace_b is not None and not parent_b.mask & (1 << brace_b):
        return None
    mask = parent_a.mask & parent_b.mask
    if brace_a is not None:
        mask |= 1 << brace_a
    if brace_b is not None:
        mask |= 1 << brace_b
    # Only the explicit maternal bootstrap can opt into one tier lower.
    # A higher-tier Ditto is reserved for an upgrade with the requested nature
    # with an Everstone. This is a material-use policy, not mating legality.
    # A selected costume may combine conversion with a guaranteed IV upgrade;
    # it must still preserve the source mask and both material tiers.
    # Enforce it here so direct, maternal and nature searches agree.
    if is_ditto(parent_a.species) != is_ditto(parent_b.species):
        source, ditto = (parent_b, parent_a) if is_ditto(parent_a.species) else (parent_a, parent_b)
        if source.gender in {"F", "M"} and output_gender in {"F", "M"} and source.gender != output_gender:
            preserves_target_nature = (
                (everstone_a and parent_a.has_nature)
                or (everstone_b and parent_b.has_nature)
            )
            costume_upgrade = bool(source.costume_id and ACTIVE_COSMETICS.get().target_costume)
            source_v, ditto_v = _conversion_v(source), _conversion_v(ditto)
            if (
                (ditto_v < source_v and not (
                    allow_lower_ditto and output_gender == "F" and _matching_lower_ditto(source, ditto)
                ))
                or (ditto_v > source_v and not preserves_target_nature and not costume_upgrade)
                or mask & source.mask != source.mask
                or mask.bit_count() < max(source.effective_material_v, ditto.effective_material_v)
            ):
                return None
    item_a = "不变之石" if everstone_a else (f"{STAT_NAMES[brace_a]}护腕" if brace_a is not None else "")
    item_b = "不变之石" if everstone_b else (f"{STAT_NAMES[brace_b]}护腕" if brace_b is not None else "")
    # A shared egg group establishes mating compatibility, not learnset
    # compatibility. In particular, Smeargle cannot pass a sketched move
    # through an arbitrary intermediate species (or through a Ditto).
    parent_moves = (
        (parent_a.inherited_moves if not is_ditto(parent_a.species) else frozenset())
        | (parent_b.inherited_moves if not is_ditto(parent_b.species) else frozenset())
    ) if parent_a.inherited_moves or parent_b.inherited_moves else frozenset()
    child_species = profile.species_for_gender(output_gender)
    inherited_moves = (
        parent_moves & get_reference_database().inheritable_moves(child_species)
        if parent_moves else frozenset()
    )
    # Level-up moves use a different rule from egg moves: both parents must
    # know them (or the non-Ditto parent in a Ditto breed). Native tutoring or
    # Sketch capability alone does not make a move inheritable at birth.
    if parent_moves - inherited_moves:
        shared_moves = (
            parent_moves if is_ditto(parent_a.species) or is_ditto(parent_b.species)
            else parent_a.inherited_moves & parent_b.inherited_moves
        )
        inherited_moves |= frozenset(move for move in shared_moves - inherited_moves
                                     if get_reference_database().move_preparation_sources(move).get(child_species, "").startswith("升级至"))
    target_line_moves = (
        (parent_a.inherited_moves if normalize_text(parent_a.species) == profile.species_key else frozenset())
        | (parent_b.inherited_moves if normalize_text(parent_b.species) == profile.species_key else frozenset())
    ) if inherited_moves else frozenset()
    child = ChainState(
        species=profile.species,
        gender=output_gender,
        egg_groups=profile.egg_groups,
        mask=mask,
        preserve_nature=parent_a.preserve_nature or parent_b.preserve_nature,
        has_nature=everstone_a or everstone_b,
        nature=parent_a.nature if everstone_a else (parent_b.nature if everstone_b else ""),
        is_alpha=parent_a.is_alpha and parent_b.is_alpha,
        used_ids=parent_a.used_ids | parent_b.used_ids,
        generation=max(parent_a.generation, parent_b.generation) + 1,
        breeds=parent_a.breeds + parent_b.breeds + 1,
        braces=parent_a.braces + parent_b.braces + int(brace_a is not None) + int(brace_b is not None),
        everstones=parent_a.everstones + parent_b.everstones + int(everstone_a) + int(everstone_b),
        purchases=parent_a.purchases + parent_b.purchases,
        inventory_breeds=(
            parent_a.inventory_breeds
            + parent_b.inventory_breeds
            + int(parent_a.purchases + parent_b.purchases == 0)
        ),
        material_v=mask.bit_count(),
        breeding_species=profile.breeding_species_for_gender(output_gender),
        # PokeMMO treats HA potential as a species-line attribute, independently
        # from Alpha status.  States are canonicalized to their hatch species
        # before reaching this function, so an HA parent passes the attribute
        # only when it belongs to the child's evolution line.  This covers both
        # directions of the real rule:
        #   HA female + regular same-egg-group male -> HA child
        #   HA male + regular same-line female/Ditto -> HA child
        # while rejecting an unrelated same-group HA father.  Alpha inheritance
        # remains the separate ``parent_a.is_alpha and parent_b.is_alpha`` rule
        # above; a parent does not need both attributes merely to be compatible.
        has_hidden_ability=(
            (parent_a.has_hidden_ability and normalize_text(parent_a.species) == profile.species_key)
            or (parent_b.has_hidden_ability and normalize_text(parent_b.species) == profile.species_key)
        ),
        inherited_moves=inherited_moves,
        particles=parent_a.particles | parent_b.particles,
        has_unknown_particles=parent_a.has_unknown_particles or parent_b.has_unknown_particles,
        costume_id=costume[0],
        costume_lineage=costume[1],
        introduced_moves=inherited_moves - target_line_moves,
        maternal_conversion=parent_a.maternal_conversion or parent_b.maternal_conversion,
        gender_species=profile.gender_species,
    )
    child.action = ChainAction(parent_a, parent_b, item_a, item_b)
    return child


def _maternal_conversion_candidates(
    males: list[ChainState], dittos: list[ChainState], profile: SpeciesProfile,
    target_mask: int, strategy: str = "inventory", *, preserve_nature: bool = False,
    allow_lower_ditto: bool = False, min_inventory_v: int = 0, min_purchase_v: int = 0,
) -> list[ChainState]:
    """Build male-to-female eggs, optionally upgrading IVs, with valid held items."""
    def diverse_sources(states: list[ChainState]) -> list[ChainState]:
        counts = Counter()
        result = []
        for state in sorted(states, key=lambda s: _search_rank(s, strategy, target_mask, preserve_nature)):
            key = (state.mask, _conversion_v(state), state.is_alpha, state.has_nature,
                   state.has_hidden_ability, state.inherited_moves, cosmetic_signature(state))
            if counts[key] < 3:
                result.append(state)
                counts[key] += 1
        return result

    candidates = []
    sources = diverse_sources(dittos)
    for male in diverse_sources(males):
        if _conversion_v(male) < min_inventory_v:
            continue
        for ditto in sources:
            lower = allow_lower_ditto and _matching_lower_ditto(male, ditto)
            floor = min_purchase_v if ditto.is_virtual else min_inventory_v
            if _conversion_v(ditto) < max(floor, _conversion_v(male)) - int(lower):
                continue
            missing = male.mask & ~ditto.mask
            if missing.bit_count() > 1:
                continue
            brace_male = missing.bit_length() - 1 if missing else None
            extra = ditto.mask & ~male.mask & target_mask
            choices = [None, *(i for i in range(6) if extra & (1 << i))]
            required = preserve_nature and (male.has_nature or ditto.has_nature)
            for lock_male, lock_ditto in _stone_choices(male, ditto, required=required):
                for brace_ditto in choices:
                    child = _forced_child(
                        male, ditto, profile, "F", brace_male, brace_ditto,
                        everstone_a=lock_male, everstone_b=lock_ditto, allow_lower_ditto=lower,
                    )
                    if child is not None:
                        child.force_gender_lock = True
                        child.maternal_conversion = True
                        candidates.append(child)
    candidates.sort(key=lambda s: _search_rank(s, strategy, target_mask, preserve_nature))
    result = []
    seen = set()
    counts = Counter()
    for state in candidates:
        shape = (state.mask, state.has_nature, state.has_hidden_ability, state.inherited_moves, cosmetic_signature(state))
        signature = (state.used_ids, *shape)
        if signature in seen or counts[shape] >= 4:
            continue
        seen.add(signature)
        counts[shape] += 1
        result.append(state)
    return result


def _egg_move_seed_states(
    leaves: list[ChainState],
    required_moves: frozenset[str],
    strategy: str = "inventory",
    *,
    max_states: int = 256,
) -> list[ChainState]:
    """Add bounded, real breeding steps which import skills without an IV upgrade.

    The IV pyramids decrease the required IV mask on every recursive call;
    they cannot express 1V + 1V -> 1V (or 0V + 0V -> 0V) skill preparation.
    These states remain full action trees, with disjoint consumed IDs and real
    item costs. No source's level-up/BP/Sketch annotation grants a free move.
    Up to eight expansion rounds and four alternatives per mechanical shape
    keep large boxes/virtual market copies from exploding the search space.
    """
    if not required_moves or len(leaves) < 2:
        return []
    reference = get_reference_database()
    species_db = get_species_database()

    def shape(state: ChainState) -> tuple[object, ...]:
        return (
            state.species, state.gender, state.egg_groups, state.mask,
            state.has_nature, state.is_alpha, state.has_hidden_ability,
            state.inherited_moves, cosmetic_signature(state), state.effective_material_v, state.gender_species,
        )

    def retain(states: list[ChainState]) -> list[ChainState]:
        buckets: dict[tuple[object, ...], list[ChainState]] = {}
        seen: set[tuple[object, ...]] = set()
        for state in sorted(states, key=lambda item: _state_rank(item, strategy)):
            key = shape(state)
            identity = (key, state.used_ids)
            if identity in seen:
                continue
            seen.add(identity)
            bucket = buckets.setdefault(key, [])
            if len(bucket) < 4:
                bucket.append(state)
        return [state for bucket in buckets.values() for state in bucket]

    base = retain(leaves)
    known = list(base)
    frontier = {id(state) for state in known}
    added: list[ChainState] = []
    seen = {(shape(state), state.used_ids) for state in base}
    for _round in range(min(8, len(leaves) - 1)):
        pending: list[ChainState] = []
        for mother in known:
            if is_ditto(mother.species):
                continue
            allowed_moves = reference.inheritable_moves(mother.species) & required_moves
            if not allowed_moves:
                continue
            record = species_db.get(mother.species)
            if record is None:
                continue
            genders = (
                tuple(gender for gender, _species in mother.gender_species)
                if mother.gender_species else record.allowed_genders
            )
            profile = SpeciesProfile(
                mother.species, normalize_text(mother.species), mother.egg_groups,
                genders == ("N",), genders, mother.breeding_species, mother.gender_species,
            )
            for father in known:
                if id(mother) not in frontier and id(father) not in frontier:
                    continue
                if mother.used_ids & father.used_ids:
                    continue
                ditto = is_ditto(father.species)
                if not ditto and not (
                    mother.gender == "F" and father.gender == "M"
                    and set(_group_key(mother.egg_groups)) & set(_group_key(father.egg_groups))
                ):
                    continue
                moves = (mother.inherited_moves | (father.inherited_moves if not ditto else frozenset())) & allowed_moves
                if not moves:
                    continue
                new_moves = moves - mother.inherited_moves
                needs_hatch_form = mother.leaf is not None and normalize_text(mother.leaf.species) != normalize_text(mother.species)
                output_genders = [
                    gender for gender in genders
                    if new_moves or needs_hatch_form or (
                        gender != mother.gender
                        and (ditto or (mother.gender == "F" and gender == "M"))
                    )
                ]
                if not output_genders:
                    continue
                common = mother.mask & father.mask

                def items(state: ChainState) -> list[tuple[int | None, bool]]:
                    result = [(None, False)]
                    result.extend((stat, False) for stat in range(6) if state.mask & ~common & (1 << stat))
                    if state.has_nature:
                        result.append((None, True))
                    return result

                for (brace_a, stone_a), (brace_b, stone_b) in product(items(mother), items(father)):
                    if stone_a and stone_b:
                        continue
                    mask = common | (0 if brace_a is None else 1 << brace_a) | (0 if brace_b is None else 1 << brace_b)
                    if mask.bit_count() != max(mother.mask.bit_count(), father.mask.bit_count()):
                        continue
                    if mask & mother.mask != mother.mask:
                        # Skill-only preparation must not trade away one of
                        # the mother's established target IVs for another stat.
                        continue
                    if mask.bit_count() < max(mother.effective_material_v, father.effective_material_v):
                        continue
                    for gender in output_genders:
                        child = _forced_child(mother, father, profile, gender, brace_a, brace_b, stone_a, stone_b)
                        if child is None or not child.inherited_moves:
                            continue
                        identity = (shape(child), child.used_ids)
                        # The same pair may have more than one item assignment;
                        # retain() below picks the cheapest, not the first seen.
                        if identity not in seen:
                            pending.append(child)
        pending = retain(pending)
        pending.sort(key=lambda state: (-len(state.inherited_moves), *_state_rank(state, strategy)))
        pending = pending[:max_states - len(added)]
        if not pending:
            break
        added.extend(pending)
        seen.update((shape(state), state.used_ids) for state in pending)
        known = retain(base + added)
        frontier = {id(state) for state in pending}
        if len(added) >= max_states:
            break
    return added


def _particle_seed_states(leaves: list[ChainState], strategy: str) -> list[ChainState]:
    """Attach useful low-IV particles before raising IVs, with real parents/items.

    These are ordinary proof trees, exactly like egg-move preparation trees;
    neither particles nor IVs are magically attached to an existing specimen.
    """
    policy = ACTIVE_COSMETICS.get()
    required = policy.target_particles
    zero_costume = policy.target_costume and any(state.costume_id and not state.mask for state in leaves)
    if not (required or zero_costume) or not required.issubset(set().union(*(state.particles for state in leaves)) if leaves else set()):
        return []
    base = [state for state in leaves if state.mask.bit_count() <= 2 or state.particles or state.costume_id]
    buckets = {}
    for state in sorted(base, key=lambda s: (s.is_virtual, s.purchases, s.breeds, -s.mask.bit_count())):
        key = (state.species, state.gender, state.mask, state.has_nature, state.is_alpha,
               state.inherited_moves, cosmetic_signature(state))
        bucket = buckets.setdefault(key, [])
        if len(bucket) < 2:
            bucket.append(state)
    known = [state for bucket in buckets.values() for state in bucket]
    added = []
    seen = set()
    for _ in range(max(1, min(len(required), 6))):
        pending = {}
        for mother in known:
            if is_ditto(mother.species):
                continue
            profile = _profile_for_hand_state(mother)
            for father in known:
                if (not ((mother.particles | father.particles) & required) and not (mother.costume_id and not mother.mask)) or mother.used_ids & father.used_ids:
                    continue
                ditto = is_ditto(father.species)
                if not ditto and not (mother.gender == "F" and father.gender == "M"
                                      and set(_group_key(mother.egg_groups)) & set(_group_key(father.egg_groups))):
                    continue
                common = mother.mask & father.mask
                def items(state):
                    result = [(None, False)]
                    result.extend((stat, False) for stat in range(6) if (state.mask & ~common) & (1 << stat))
                    if state.has_nature:
                        result.append((None, True))
                    return result
                for (brace_a, stone_a), (brace_b, stone_b) in product(items(mother), items(father)):
                    if stone_a and stone_b:
                        continue
                    mask = common | (0 if brace_a is None else 1 << brace_a) | (0 if brace_b is None else 1 << brace_b)
                    if mask & mother.mask != mother.mask or mask.bit_count() < max(mother.effective_material_v, father.effective_material_v):
                        continue
                    if not ((father.particles - mother.particles) & required) and mask == mother.mask:
                        continue
                    for gender in profile.allowed_genders:
                        child = _forced_child(mother, father, profile, gender, brace_a, brace_b, stone_a, stone_b)
                        if child is None:
                            continue
                        key = (child.used_ids, child.species, child.gender, child.mask, child.has_nature,
                               child.inherited_moves, cosmetic_signature(child))
                        if key in seen:
                            continue
                        old = pending.get(key)
                        if old is None or _state_rank(child, strategy) < _state_rank(old, strategy):
                            pending[key] = child
        if not pending:
            break
        ranked = sorted(pending.values(), key=lambda s: (-len(s.particles & required), *_state_rank(s, strategy)))
        fresh = _feature_diverse_beam(ranked, 128)
        added.extend(fresh)
        seen.update((s.used_ids, s.species, s.gender, s.mask, s.has_nature,
                     s.inherited_moves, cosmetic_signature(s)) for s in fresh)
        known = [state for bucket in buckets.values() for state in bucket] + fresh
        if len(added) >= 512:
            break
    return added


def _feature_diverse_beam(states: list[ChainState], limit: int) -> list[ChainState]:
    """Do not let cheaper skill-less copies evict every required-move variant."""
    if len(states) <= limit or not any(state.inherited_moves or state.particles or state.costume_id for state in states):
        return states[:limit]
    buckets: dict[tuple[object, ...], list[ChainState]] = {}
    for state in states:
        key = (state.is_alpha, state.has_hidden_ability, state.inherited_moves, cosmetic_signature(state))
        buckets.setdefault(key, []).append(state)
    selected: list[ChainState] = []
    for depth in range(limit):
        for bucket in buckets.values():
            if depth < len(bucket):
                selected.append(bucket[depth])
        if len(selected) >= max(limit, len(buckets)):
            break
    selected_ids = {id(state) for state in selected[:max(limit, len(buckets))]}
    return [state for state in states if id(state) in selected_ids]


def _structured_search(
    leaves: list[ChainState],
    target_profile: SpeciesProfile,
    target_mask: int,
    need_nature: bool,
    target_gender: str,
    beam: int,
    strategy: str = "inventory",
    preferred_ditto_ids: frozenset[str] = frozenset(),
    *,
    exact: bool = False,
    independent_hand: bool = False,
) -> list[ChainState]:
    species_db = get_species_database()
    profile_map: dict[tuple[object, ...], SpeciesProfile] = {}
    for state in leaves:
        if is_ditto(state.species):
            continue
        key = (normalize_text(state.species), _group_key(state.egg_groups))
        existing = profile_map.get(key)
        # Never infer that a species can produce both sexes merely because the
        # box contains one female or one male. Female-only lines such as Jynx
        # can never create the male bridge needed to leave their maternal line;
        # male-only lines such as Tauros/Hitmon remain valid father material.
        record = species_db.get(state.species, fuzzy=True)
        if state.gender_species:
            allowed = tuple(gender for gender, _species in state.gender_species)
        elif record is not None:
            allowed = record.allowed_genders
        else:
            observed = set(existing.allowed_genders if existing else ())
            if state.gender in {"F", "M", "N"}:
                observed.add(state.gender)
            allowed = tuple(gender for gender in ("F", "M", "N") if gender in observed) or (state.gender,)
        genderless = allowed == ("N",)
        profile_map[key] = SpeciesProfile(
            state.species,
            key[0],
            tuple(state.egg_groups),
            genderless,
            allowed,
            state.breeding_species or state.species,
            state.gender_species,
        )
    profile_map[(target_profile.species_key, _group_key(target_profile.egg_groups))] = target_profile
    profiles = list(profile_map.values())
    ditto_leaves = [state for state in leaves if is_ditto(state.species)]
    leaf_index: dict[tuple[object, ...], list[ChainState]] = {}
    seed_masks: dict[tuple[object, ...], set[int]] = {}
    for state in leaves:
        if is_ditto(state.species) or state.effective_material_v != state.mask.bit_count():
            continue
        identity = (normalize_text(state.species), _group_key(state.egg_groups))
        leaf_index.setdefault((*identity, state.gender, state.mask), []).append(state)
        if state.gender == "F" or ditto_leaves:
            seed_masks.setdefault(identity, set()).add(state.mask)
    memo: dict[tuple[object, ...], list[ChainState]] = {}
    visiting: set[tuple[object, ...]] = set()
    mate_memo: dict[tuple[SpeciesProfile, int, bool], list[ChainState]] = {}

    def rank(state: ChainState, required_mask: int, require_nature: bool) -> tuple[object, ...]:
        # Treat an explicitly preferred inventory Ditto as a planning
        # constraint.  This preserves multi-stage bridges such as
        # 2V same-group -> 3V -> Ditto -> 4V during beam pruning.
        ditto_penalty = int(
            bool(preferred_ditto_ids)
            and not bool(state.used_ids & preferred_ditto_ids)
        )
        return (
            ditto_penalty,
            *_search_rank(state, strategy, required_mask, require_nature),
        )

    def trim(candidates: list[ChainState], required_mask: int, require_nature: bool) -> list[ChainState]:
        unique: dict[tuple[object, ...], ChainState] = {}
        ranks: dict[tuple[object, ...], tuple[object, ...]] = {}
        for state in candidates:
            if not _fits_exact_subproblem(state, required_mask):
                continue
            if require_nature and not state.has_nature:
                continue
            key = (
                # Real IDs already have an order-independent hash. Only
                # market copies need their IDs normalized to material shapes.
                (state.used_ids, ()) if state.purchases == 0 else _material_usage_signature(state.used_ids),
                normalize_text(state.species),
                state.gender,
                _group_key(state.egg_groups),
                state.mask,
                state.has_nature,
                state.is_alpha,
                state.has_hidden_ability,
                state.inherited_moves, cosmetic_signature(state),
            )
            state_rank = rank(state, required_mask, require_nature)
            if key not in unique or state_rank < ranks[key]:
                unique[key] = state
                ranks[key] = state_rank
        ranked = [unique[key] for key in sorted(unique, key=ranks.__getitem__)]
        return ranked if exact else _feature_diverse_beam(ranked, beam)

    @lru_cache(maxsize=None)
    def leaf_candidates(profile: SpeciesProfile, gender: str, required_mask: int, require_nature: bool) -> list[ChainState]:
        return [
            state
            for state in leaf_index.get((profile.species_key, _group_key(profile.egg_groups), gender, required_mask), ())
            if not require_nature or state.has_nature
        ]

    @lru_cache(maxsize=None)
    def compatible_profiles(profile: SpeciesProfile) -> list[SpeciesProfile]:
        groups = set(_group_key(profile.egg_groups))
        if not groups:
            return []
        return [
            candidate for candidate in profiles
            if "M" in candidate.allowed_genders and groups & set(_group_key(candidate.egg_groups))
        ]

    @lru_cache(maxsize=None)
    def ditto_candidates(required_mask: int, require_nature: bool) -> list[ChainState]:
        return [
            state for state in ditto_leaves
            if _fits_exact_subproblem(state, required_mask) and (not require_nature or state.has_nature)
        ]

    @lru_cache(maxsize=None)
    def direct_compatible_males(
        profile: SpeciesProfile,
        required_mask: int,
        require_nature: bool,
    ) -> list[ChainState]:
        groups = set(_group_key(profile.egg_groups))
        if not groups:
            return []
        return [
            state for state in leaves
            if not is_ditto(state.species)
            and state.gender == "M"
            and bool(groups & set(_group_key(state.egg_groups)))
            and _fits_exact_subproblem(state, required_mask)
            and (not require_nature or state.has_nature)
        ]

    def mate_candidates(profile: SpeciesProfile, required_mask: int, require_nature: bool) -> list[ChainState]:
        # A target child follows its female parent.  Existing target-line males
        # may be used directly, but recursively manufacturing every donor as
        # another target-line male creates several unnecessary target maternal
        # pyramids.  Recurse only through non-target compatible lines; this
        # leaves one target female spine and builds the other branches from any
        # compatible egg-group species.
        cache_key = (profile, required_mask, require_nature)
        if cache_key in mate_memo:
            return mate_memo[cache_key]
        result = list(ditto_candidates(required_mask, require_nature))
        result.extend(direct_compatible_males(profile, required_mask, require_nature))
        complete = True
        for mate_profile in compatible_profiles(profile):
            if mate_profile.species_key == target_profile.species_key and not independent_hand:
                continue
            branch = build(mate_profile, "M", required_mask, require_nature)
            result.extend(branch)
            build_key = (mate_profile.species_key, _group_key(mate_profile.egg_groups), "M", required_mask, require_nature)
            # A cycle returns only the current leaves. Never cache that partial
            # result: subsequent calls must see the completed donor branch.
            complete = complete and memo.get(build_key) is branch
        result = trim(result, required_mask, require_nature)
        if complete:
            mate_memo[cache_key] = result
        return result

    def combine_regular(
        profile: SpeciesProfile,
        output_gender: str,
        req_a: int,
        nature_a: bool,
        req_b: int,
        nature_b: bool,
        brace_a: int | None,
        brace_b: int | None,
    ) -> list[ChainState]:
        results: list[ChainState] = []
        if "F" not in profile.allowed_genders or output_gender not in profile.allowed_genders:
            return results
        parents_a = build(profile, "F", req_a, nature_a)
        # Mates do not depend on parent_a. Resolve and trim once per split;
        # inventory conflicts are still checked by _forced_child for each pair.
        parents_b = mate_candidates(profile, req_b, nature_b) if parents_a else ()
        for parent_a in parents_a:
            for parent_b in parents_b:
                child = _forced_child(
                    parent_a,
                    parent_b,
                    profile,
                    output_gender,
                    brace_a,
                    brace_b,
                    nature_a,
                    nature_b,
                )
                if child is not None:
                    results.append(child)
        return results

    def combine_with_ditto(
        profile: SpeciesProfile,
        output_gender: str,
        req_a: int,
        nature_a: bool,
        req_b: int,
        nature_b: bool,
        brace_a: int | None,
        brace_b: int | None,
    ) -> list[ChainState]:
        results: list[ChainState] = []
        if output_gender not in profile.allowed_genders:
            return results
        source_genders = profile.allowed_genders
        for source_gender in source_genders:
            for parent_a in build(profile, source_gender, req_a, nature_a):
                for parent_b in ditto_candidates(req_b, nature_b):
                    child = _forced_child(
                        parent_a,
                        parent_b,
                        profile,
                        output_gender,
                        brace_a,
                        brace_b,
                        nature_a,
                        nature_b,
                    )
                    if child is not None:
                        results.append(child)
        return results

    def build(profile: SpeciesProfile, gender: str, required_mask: int, require_nature: bool) -> list[ChainState]:
        if gender not in profile.allowed_genders:
            return []
        key = (profile.species_key, _group_key(profile.egg_groups), gender, required_mask, require_nature)
        if key in memo:
            return memo[key]
        base = leaf_candidates(profile, gender, required_mask, require_nature)
        # Every generated branch must start with a same-line maternal seed
        # (or a same-line parent converted with Ditto). Exact subproblems never
        # discard a seed's perfect IVs. If none fits inside the requested mask,
        # recursion cannot produce a child; direct donor leaves still survive.
        masks = seed_masks.get((profile.species_key, _group_key(profile.egg_groups)), ())
        if not any(mask & ~required_mask == 0 for mask in masks):
            memo[key] = trim(base, required_mask, require_nature)
            return memo[key]
        if key in visiting:
            return trim(base, required_mask, require_nature)
        visiting.add(key)
        candidates = list(base)
        bits = [index for index in range(6) if required_mask & (1 << index)]

        if require_nature:
            if not bits:
                candidates.extend(combine_regular(profile, gender, 0, True, 0, False, None, None))
                candidates.extend(combine_regular(profile, gender, 0, False, 0, True, None, None))
                candidates.extend(combine_with_ditto(profile, gender, 0, True, 0, False, None, None))
                candidates.extend(combine_with_ditto(profile, gender, 0, False, 0, True, None, None))
            else:
                for stat in bits:
                    holder_mask = required_mask & ~(1 << stat)
                    candidates.extend(combine_regular(profile, gender, holder_mask, True, required_mask, False, None, stat))
                    candidates.extend(combine_regular(profile, gender, required_mask, False, holder_mask, True, stat, None))
                    candidates.extend(combine_with_ditto(profile, gender, holder_mask, True, required_mask, False, None, stat))
                    candidates.extend(combine_with_ditto(profile, gender, required_mask, False, holder_mask, True, stat, None))
        elif len(bits) == 1:
            stat = bits[0]
            candidates.extend(combine_regular(profile, gender, 0, False, required_mask, False, None, stat))
            candidates.extend(combine_regular(profile, gender, required_mask, False, 0, False, stat, None))
            candidates.extend(combine_with_ditto(profile, gender, 0, False, required_mask, False, None, stat))
            candidates.extend(combine_with_ditto(profile, gender, required_mask, False, 0, False, stat, None))
        elif len(bits) >= 2:
            # Explore every valid overlap so an existing non-adjacent 2V/3V
            # material can enter at its real level instead of being projected
            # down to one of the conventional edge branches.
            for stat_a, stat_b in _ordered_stat_pairs(bits):
                req_a = required_mask & ~(1 << stat_b)
                req_b = required_mask & ~(1 << stat_a)
                candidates.extend(combine_regular(profile, gender, req_a, False, req_b, False, stat_a, stat_b))
                candidates.extend(combine_with_ditto(profile, gender, req_a, False, req_b, False, stat_a, stat_b))

        visiting.remove(key)
        memo[key] = trim(candidates, required_mask, require_nature)
        return memo[key]

    desired_genders = (target_gender,) if target_gender else target_profile.allowed_genders
    goals: list[ChainState] = []
    for gender in desired_genders:
        goals.extend(build(target_profile, gender, target_mask, need_nature))
    return trim(goals, target_mask, need_nature)


def _genderless_line_pyramid(
    leaves: list[ChainState],
    target_profile: SpeciesProfile,
    target_mask: int,
    need_nature: bool,
    max_results: int,
    strategy: str = "inventory",
) -> list[ChainState]:
    """Fast deterministic allocator for genderless same-line parents."""
    species_leaves = [
        state for state in leaves
        if normalize_text(state.species) == target_profile.species_key
        and state.gender == "N"
    ]
    if not species_leaves:
        return []
    bits = tuple(index for index in range(6) if target_mask & (1 << index))
    orders = list(permutations(bits))[:48]
    goals: list[ChainState] = []

    for order in orders:
        memo: dict[tuple[tuple[int, ...], bool, frozenset[str]], ChainState | None] = {}

        def build(stats: tuple[int, ...], require_nature: bool, used: frozenset[str]) -> ChainState | None:
            key = (stats, require_nature, used)
            if key in memo:
                return memo[key]
            required_mask = sum(1 << stat for stat in stats)
            direct = sorted(
                (
                    state for state in species_leaves
                    if not state.used_ids & used
                    and _fits_exact_subproblem(state, required_mask)
                    and (not require_nature or state.has_nature)
                ),
                key=lambda state: _search_rank(state, strategy, required_mask, require_nature),
            )
            options: list[ChainState] = direct[:1]
            if require_nature and stats:
                missing_stat = stats[-1]
                holder = build(stats[:-1], True, used)
                if holder is not None:
                    donor = build(stats, False, used | holder.used_ids)
                    if donor is not None:
                        child = _forced_child(
                            holder,
                            donor,
                            target_profile,
                            "N",
                            brace_b=missing_stat,
                            everstone_a=True,
                        )
                        if child is not None:
                            options.append(child)
            elif not require_nature and len(stats) >= 2:
                stat_a, stat_b = stats[0], stats[-1]
                left = build(stats[:-1], False, used)
                if left is not None:
                    right = build(stats[1:], False, used | left.used_ids)
                    if right is not None:
                        child = _forced_child(
                            left, right, target_profile, "N", stat_a, stat_b
                        )
                        if child is not None:
                            options.append(child)
            result = min(
                options,
                key=lambda state: _search_rank(state, strategy, required_mask, require_nature),
                default=None,
            )
            memo[key] = result
            return result

        goal = build(order, need_nature, frozenset())
        if goal is not None:
            goals.append(goal)

    goals.sort(key=lambda state: _state_rank(state, strategy))
    unique: list[ChainState] = []
    seen: set[tuple[object, ...]] = set()
    for goal in goals:
        signature = (tuple(sorted(goal.used_ids)), goal.has_nature, goal.is_alpha)
        if signature in seen:
            continue
        seen.add(signature)
        unique.append(goal)
        if len(unique) >= max_results:
            break
    return unique


def _same_species_pyramid(
    leaves: list[ChainState],
    target_profile: SpeciesProfile,
    target_mask: int,
    need_nature: bool,
    target_gender: str,
    max_results: int,
    strategy: str = "inventory",
    preferred_ditto_ids: frozenset[str] = frozenset(),
) -> list[ChainState]:
    """Build one target maternal spine plus compatible donor branches.

    For two-sex species the target line is always carried by a female parent.
    Every recursively manufactured mate belongs to a compatible egg-group
    line, so the tree does not incorrectly duplicate the target species across
    both halves.  Direct target-line males already in inventory remain usable.
    """
    target_groups = set(_group_key(target_profile.egg_groups))
    target_key = target_profile.species_key
    if not any(normalize_text(state.species) == target_key for state in leaves):
        return []
    # Inventory-only combinations are handled by the generic beam search,
    # which is better at sparse boxes.  This allocator is the deterministic
    # market-completion path where reusable virtual copies are available.
    if not any(state.is_virtual for state in leaves):
        return []

    species_db = get_species_database()
    # Two alternatives per recursive subproblem are enough to preserve an
    # inventory-first and a purchase fallback route.  Larger beams multiply
    # rapidly because each branch carries a distinct used-material set.
    branch_limit = 2
    memo: dict[tuple[str, int, bool, str, frozenset[str]], list[ChainState]] = {}

    def groups_overlap(left: ChainState, right: ChainState) -> bool:
        return bool(set(_group_key(left.egg_groups)) & set(_group_key(right.egg_groups)))

    def profile_for_maternal_state(state: ChainState) -> SpeciesProfile:
        record = species_db.get(state.species, fuzzy=True)
        allowed = (
            tuple(gender for gender, _species in state.gender_species)
            if state.gender_species
            else record.allowed_genders if record is not None else ("F", "M")
        )
        return SpeciesProfile(
            state.species,
            normalize_text(state.species),
            tuple(state.egg_groups),
            allowed == ("N",),
            allowed,
            state.breeding_species or state.species,
            state.gender_species,
        )

    def rank(state: ChainState, required_mask: int, require_nature: bool) -> tuple[object, ...]:
        ditto_penalty = int(
            bool(preferred_ditto_ids)
            and not bool(state.used_ids & preferred_ditto_ids)
        )
        return (
            ditto_penalty,
            *_search_rank(state, strategy, required_mask, require_nature),
        )

    def split_pairs(required_mask: int, role: str, used: frozenset[str]) -> tuple[tuple[int, int], ...]:
        bits = [index for index in range(6) if required_mask & (1 << index)]
        pairs = list(_ordered_stat_pairs(bits))

        def usefulness(pair: tuple[int, int]) -> int:
            stat_a, stat_b = pair
            req_a = required_mask & ~(1 << stat_b)
            req_b = required_mask & ~(1 << stat_a)
            score = 0
            for state in leaves:
                if state.is_virtual or state.used_ids & used:
                    continue
                if state.mask not in {req_a, req_b} or state.effective_material_v != state.mask.bit_count():
                    continue
                state_key = normalize_text(state.species)
                if role == "line" and state_key == target_key:
                    score += 8
                elif is_ditto(state.species):
                    score += 10 if state.used_ids & preferred_ditto_ids else 5
                elif target_groups & set(_group_key(state.egg_groups)):
                    score += 6
            return score

        return tuple(sorted(pairs, key=lambda pair: -usefulness(pair)))

    def trim(candidates: list[ChainState], required_mask: int, require_nature: bool) -> list[ChainState]:
        unique: dict[tuple[object, ...], ChainState] = {}
        for state in candidates:
            if not _fits_exact_subproblem(state, required_mask):
                continue
            if require_nature and not state.has_nature:
                continue
            key = (
                state.used_ids,
                normalize_text(state.species),
                state.gender,
                state.has_nature,
                state.is_alpha,
                state.has_hidden_ability,
                state.inherited_moves, cosmetic_signature(state),
            )
            current = unique.get(key)
            if current is None or rank(state, required_mask, require_nature) < rank(
                current, required_mask, require_nature
            ):
                unique[key] = state
        return sorted(
            unique.values(),
            key=lambda state: rank(state, required_mask, require_nature),
        )[:branch_limit]

    def direct(
        role: str,
        required_mask: int,
        require_nature: bool,
        gender: str,
        used: frozenset[str],
    ) -> list[ChainState]:
        result: list[ChainState] = []
        for state in leaves:
            if state.used_ids & used or is_ditto(state.species):
                continue
            if state.gender != gender or not _fits_exact_subproblem(state, required_mask):
                continue
            if require_nature and not state.has_nature:
                continue
            state_key = normalize_text(state.species)
            if role == "line":
                if state_key != target_key:
                    continue
            else:
                if not target_groups & set(_group_key(state.egg_groups)):
                    continue
                # The only recursively preserved target maternal line belongs
                # to role=line.  A target male already in the box is still a
                # perfectly valid direct donor.
                if gender == "F" and state_key == target_key:
                    continue
            result.append(state)
        return result

    def direct_ditto(
        required_mask: int,
        require_nature: bool,
        used: frozenset[str],
    ) -> list[ChainState]:
        return [
            state for state in leaves
            if is_ditto(state.species)
            and not state.used_ids & used
            and _fits_exact_subproblem(state, required_mask)
            and (not require_nature or state.has_nature)
        ]

    def regular_child(
        role: str,
        parent_a: ChainState,
        parent_b: ChainState,
        output_gender: str,
        brace_a: int | None = None,
        brace_b: int | None = None,
        everstone_a: bool = False,
        everstone_b: bool = False,
    ) -> ChainState | None:
        if parent_a.gender != "F" or parent_b.gender != "M" or not groups_overlap(parent_a, parent_b):
            return None
        profile = target_profile if role == "line" else profile_for_maternal_state(parent_a)
        if output_gender not in profile.allowed_genders:
            return None
        return _forced_child(
            parent_a,
            parent_b,
            profile,
            output_gender,
            brace_a,
            brace_b,
            everstone_a,
            everstone_b,
        )

    def ditto_child(
        source: ChainState,
        ditto: ChainState,
        output_gender: str,
        brace_source: int | None = None,
        brace_ditto: int | None = None,
        everstone_source: bool = False,
        everstone_ditto: bool = False,
    ) -> ChainState | None:
        profile = target_profile if normalize_text(source.species) == target_key else profile_for_maternal_state(source)
        if output_gender not in profile.allowed_genders:
            return None
        return _forced_child(
            source,
            ditto,
            profile,
            output_gender,
            brace_source,
            brace_ditto,
            everstone_source,
            everstone_ditto,
        )

    def build(
        role: str,
        required_mask: int,
        require_nature: bool,
        gender: str,
        used: frozenset[str],
    ) -> list[ChainState]:
        memo_key = (role, required_mask, require_nature, gender, used)
        if memo_key in memo:
            return memo[memo_key]
        candidates = trim(
            direct(role, required_mask, require_nature, gender, used),
            required_mask,
            require_nature,
        )
        if len(candidates) >= branch_limit:
            memo[memo_key] = candidates
            return candidates
        bits = [index for index in range(6) if required_mask & (1 << index)]

        if require_nature and bits:
            for stat in _ordered_stats(bits):
                holder_mask = required_mask & ~(1 << stat)
                if role == "line" and target_profile.allowed_genders in {("N",), ("M",)}:
                    source_genders = target_profile.allowed_genders
                    for source_gender in source_genders:
                        for holder in build("line", holder_mask, True, source_gender, used):
                            for ditto in direct_ditto(required_mask, False, used | holder.used_ids):
                                child = ditto_child(
                                    holder, ditto, gender, brace_ditto=stat, everstone_source=True
                                )
                                if child is not None:
                                    candidates.append(child)
                                    if len(candidates) >= branch_limit:
                                        result = trim(candidates, required_mask, require_nature)
                                        memo[memo_key] = result
                                        return result
                        for source in build("line", required_mask, False, source_gender, used):
                            for ditto in direct_ditto(holder_mask, True, used | source.used_ids):
                                child = ditto_child(
                                    source, ditto, gender, brace_source=stat, everstone_ditto=True
                                )
                                if child is not None:
                                    candidates.append(child)
                                    if len(candidates) >= branch_limit:
                                        result = trim(candidates, required_mask, require_nature)
                                        memo[memo_key] = result
                                        return result
                else:
                    left_role = role
                    for holder in build(left_role, holder_mask, True, "F", used):
                        for donor in build("donor", required_mask, False, "M", used | holder.used_ids):
                            child = regular_child(
                                role, holder, donor, gender, brace_b=stat, everstone_a=True
                            )
                            if child is not None:
                                candidates.append(child)
                                if len(candidates) >= branch_limit:
                                    result = trim(candidates, required_mask, require_nature)
                                    memo[memo_key] = result
                                    return result
                    for holder in build("donor", holder_mask, True, "M", used):
                        for source in build(left_role, required_mask, False, "F", used | holder.used_ids):
                            child = regular_child(
                                role, source, holder, gender, brace_a=stat, everstone_b=True
                            )
                            if child is not None:
                                candidates.append(child)
                                if len(candidates) >= branch_limit:
                                    result = trim(candidates, required_mask, require_nature)
                                    memo[memo_key] = result
                                    return result

                    # Ditto can convert either sex of a compatible line into
                    # the requested donor sex while preserving the same IV
                    # overlap and nature rules.
                    if role == "donor":
                        for source_gender in ("F", "M"):
                            for holder in build("donor", holder_mask, True, source_gender, used):
                                for ditto in direct_ditto(required_mask, False, used | holder.used_ids):
                                    child = ditto_child(
                                        holder, ditto, gender, brace_ditto=stat, everstone_source=True
                                    )
                                    if child is not None:
                                        candidates.append(child)
                                        if len(candidates) >= branch_limit:
                                            result = trim(candidates, required_mask, require_nature)
                                            memo[memo_key] = result
                                            return result
                            for source in build("donor", required_mask, False, source_gender, used):
                                for ditto in direct_ditto(holder_mask, True, used | source.used_ids):
                                    child = ditto_child(
                                        source, ditto, gender, brace_source=stat, everstone_ditto=True
                                    )
                                    if child is not None:
                                        candidates.append(child)
                                        if len(candidates) >= branch_limit:
                                            result = trim(candidates, required_mask, require_nature)
                                            memo[memo_key] = result
                                            return result
        elif not require_nature and len(bits) >= 2:
            for stat_a, stat_b in split_pairs(required_mask, role, used):
                req_a = required_mask & ~(1 << stat_b)
                req_b = required_mask & ~(1 << stat_a)
                left_role = role
                for parent_a in build(left_role, req_a, False, "F", used):
                    for parent_b in build("donor", req_b, False, "M", used | parent_a.used_ids):
                        child = regular_child(role, parent_a, parent_b, gender, stat_a, stat_b)
                        if child is not None:
                            candidates.append(child)
                            if len(candidates) >= branch_limit:
                                result = trim(candidates, required_mask, require_nature)
                                memo[memo_key] = result
                                return result

                source_role = "line" if role == "line" else "donor"
                source_genders = target_profile.allowed_genders if role == "line" else ("F", "M")
                for source_gender in source_genders:
                    for source in build(source_role, req_a, False, source_gender, used):
                        for ditto in direct_ditto(req_b, False, used | source.used_ids):
                            child = ditto_child(source, ditto, gender, stat_a, stat_b)
                            if child is not None:
                                candidates.append(child)
                                if len(candidates) >= branch_limit:
                                    result = trim(candidates, required_mask, require_nature)
                                    memo[memo_key] = result
                                    return result
                    for source in build(source_role, req_b, False, source_gender, used):
                        for ditto in direct_ditto(req_a, False, used | source.used_ids):
                            child = ditto_child(source, ditto, gender, stat_b, stat_a)
                            if child is not None:
                                candidates.append(child)
                                if len(candidates) >= branch_limit:
                                    result = trim(candidates, required_mask, require_nature)
                                    memo[memo_key] = result
                                    return result

        result = trim(candidates, required_mask, require_nature)
        memo[memo_key] = result
        return result

    genders = (target_gender,) if target_gender else target_profile.allowed_genders
    goals: list[ChainState] = []
    for gender in genders:
        goals.extend(build("line", target_mask, need_nature, gender, frozenset()))
    return sorted(
        goals,
        key=lambda state: rank(state, target_mask, need_nature),
    )[:max_results]


def _with_prepared_moves(state: ChainState, required_moves: frozenset[str]) -> ChainState | None:
    """Return an explicit learning plan; never edit the underlying inventory."""
    missing = required_moves - state.inherited_moves
    if not missing:
        return state
    reference = get_reference_database()
    preparations = []
    for move in sorted(missing):
        sources = reference.move_preparation_sources(move)
        # Preserve a real parent's form. Generated children start in hatch form.
        forms = (state.leaf.species,) if state.leaf else (state.breeding_species, state.output_species)
        species = next((name for name in forms if name in sources), "")
        if not species:
            return None
        preparations.append((species, move, sources[species]))
    return replace(state, inherited_moves=state.inherited_moves | missing,
                   move_preparations=state.move_preparations + tuple(preparations))


def _maternal_spine_pyramid(
    leaves: list[ChainState],
    target_profile: SpeciesProfile,
    target_mask: int,
    need_nature: bool,
    target_gender: str,
    max_results: int,
    strategy: str = "inventory",
    preferred_ditto_ids: frozenset[str] = frozenset(),
    need_hidden_ability: bool = False,
    target_moves: frozenset[str] = frozenset(),
    require_cosmetics: bool = False,
) -> list[ChainState]:
    """Deterministically build one target-female spine and donor pyramids.

    A finite set of stat orders is evaluated instead of recursively comparing
    every equivalent purchase-copy permutation.  Each donor route stays in one
    shared egg group, so arbitrary compatible inventory species can be used
    without pretending that their offspring are already the target species.
    """
    if "F" not in target_profile.allowed_genders or not (require_cosmetics or target_moves or any(state.is_virtual for state in leaves)):
        return []
    cosmetic_policy = ACTIVE_COSMETICS.get()

    def cosmetic_rank(state: ChainState, role: str) -> tuple:
        return (-len(state.particles & cosmetic_policy.target_particles),) if require_cosmetics and role == "line" else ()
    target_key = target_profile.species_key
    stat_bits = tuple(index for index in range(6) if target_mask & (1 << index))
    if not stat_bits:
        return []
    route_groups = tuple(dict.fromkeys(group for group in target_profile.egg_groups if group.strip()))
    if not route_groups:
        return []
    species_db = get_species_database()
    line_index: dict[tuple[str, int], list[ChainState]] = {}
    donor_index: dict[tuple[str, str, int], list[ChainState]] = {}
    ditto_index: dict[int, list[ChainState]] = {}
    route_group_keys = {normalize_text(group) for group in route_groups}
    for state in leaves:
        if is_ditto(state.species):
            ditto_index.setdefault(state.mask, []).append(state)
            continue
        state_key = normalize_text(state.species)
        if state_key == target_key:
            line_index.setdefault((state.gender, state.mask), []).append(state)
        for group_key in route_group_keys & set(_group_key(state.egg_groups)):
            if state.gender == "F" and state_key == target_key and state.is_virtual:
                continue
            donor_index.setdefault((group_key, state.gender, state.mask), []).append(state)

    def state_rank(state: ChainState, required_mask: int, require_nature: bool) -> tuple[object, ...]:
        ditto_penalty = int(
            bool(preferred_ditto_ids)
            and not bool(state.used_ids & preferred_ditto_ids)
        )
        return (
            ditto_penalty,
            *_search_rank(state, strategy, required_mask, require_nature),
        )

    actual_states = [state for state in leaves if not state.is_virtual]
    gradual_skills = bool(target_moves) and any(
        normalize_text(state.species) == target_key and state.existing_leaves > 0 for state in leaves
    )
    all_orders = list(permutations(stat_bits))

    def order_score(order: tuple[int, ...]) -> tuple[int, int, int]:
        segment_masks = {
            sum(1 << stat for stat in order[start:end])
            for start in range(len(order))
            for end in range(start + 1, len(order) + 1)
        }
        preferred_ditto_score = sum(
            20 * state.mask.bit_count()
            for state in actual_states
            if state.used_ids & preferred_ditto_ids and state.mask in segment_masks
        )
        nature_score = sum(
            state.mask.bit_count() ** 2
            for state in actual_states
            if state.has_nature and state.mask in segment_masks
        ) if need_nature else 0
        inventory_score = sum(
            max(1, state.mask.bit_count()) ** 2
            for state in actual_states
            if state.mask in segment_masks
        )
        return preferred_ditto_score, nature_score, inventory_score

    candidate_orders = sorted(all_orders, key=order_score, reverse=True)[:(40 if target_moves and len(stat_bits) == 6 else 120)]
    goals: list[ChainState] = []

    for route_group in route_groups:
        route_group_key = normalize_text(route_group)
        memo: dict[tuple, ChainState | None] = {}
        preparation_species = tuple(dict.fromkeys(
            state.species for state in leaves
            if route_group_key in _group_key(state.egg_groups) and any(
                (state.breeding_species or state.species) in get_reference_database().move_preparation_sources(move)
                for move in target_moves
            )
        )) if target_moves else ()

        def in_route_group(state: ChainState) -> bool:
            return route_group_key in _group_key(state.egg_groups)

        def profile_for_source(state: ChainState) -> SpeciesProfile:
            record = species_db.get(state.species, fuzzy=False)
            breedable = species_db.breeding_parent(record) if record else None
            if state.gender_species:
                allowed = tuple(gender for gender, _species in state.gender_species)
            elif state.species.endswith("组兼容素材"):
                allowed = ("F", "M")
            else:
                record = species_db.get(state.species, fuzzy=True)
                allowed = record.allowed_genders if record is not None else ("F", "M")
            return SpeciesProfile(
                state.species,
                normalize_text(state.species),
                tuple(state.egg_groups),
                allowed == ("N",),
                allowed,
                breedable.display_name if breedable else state.breeding_species or state.species,
                state.gender_species,
            )

        def direct_candidates(
            role: str,
            stats: tuple[int, ...],
            require_nature: bool,
            gender: str,
            used: frozenset[str],
            needed_moves: frozenset[str],
        ) -> list[ChainState]:
            required_mask = sum(1 << stat for stat in stats)
            source = (
                line_index.get((gender, required_mask), [])
                if role == "line"
                else donor_index.get((route_group_key, gender, required_mask), [])
            )
            result: list[ChainState] = []
            for state in source:
                if role.startswith("source:") and normalize_text(state.species) != role.removeprefix("source:"):
                    continue
                if state.used_ids & used or not _fits_exact_subproblem(state, required_mask):
                    continue
                if require_nature and not state.has_nature:
                    continue
                if role == "line" and need_hidden_ability and not state.has_hidden_ability:
                    continue
                if role == "line" and require_cosmetics and cosmetic_policy.target_costume and not state.costume_id:
                    continue
                if role != "line" and require_cosmetics and state.costume_id:
                    continue
                prepared = (state if needed_moves.issubset(state.inherited_moves) else None) if role == "line" else _with_prepared_moves(state, needed_moves)
                if prepared is None:
                    continue
                result.append(prepared)
            return sorted(
                result,
                key=lambda state: (*cosmetic_rank(state, role), *state_rank(state, required_mask, require_nature)),
            )

        def direct_dittos(
            stats: tuple[int, ...],
            require_nature: bool,
            used: frozenset[str],
        ) -> list[ChainState]:
            required_mask = sum(1 << stat for stat in stats)
            result = [
                state for state in ditto_index.get(required_mask, [])
                if not state.used_ids & used
                and _fits_exact_subproblem(state, required_mask)
                and (not require_nature or state.has_nature)
            ]
            return sorted(
                result,
                key=lambda state: state_rank(state, required_mask, require_nature),
            )

        def make_regular(
            role: str,
            female: ChainState,
            male: ChainState,
            output_gender: str,
            brace_female: int | None = None,
            brace_male: int | None = None,
            everstone_female: bool = False,
            everstone_male: bool = False,
        ) -> ChainState | None:
            if female.gender != "F" or male.gender != "M":
                return None
            if not set(_group_key(female.egg_groups)) & set(_group_key(male.egg_groups)):
                return None
            profile = target_profile if role == "line" else profile_for_source(female)
            if output_gender not in profile.allowed_genders:
                return None
            return _forced_child(
                female,
                male,
                profile,
                output_gender,
                brace_female,
                brace_male,
                everstone_female,
                everstone_male,
            )

        def make_with_ditto(
            role: str,
            source: ChainState,
            ditto: ChainState,
            output_gender: str,
            brace_source: int | None = None,
            brace_ditto: int | None = None,
            everstone_source: bool = False,
            everstone_ditto: bool = False,
        ) -> ChainState | None:
            profile = target_profile if role == "line" else profile_for_source(source)
            if output_gender not in profile.allowed_genders:
                return None
            return _forced_child(
                source,
                ditto,
                profile,
                output_gender,
                brace_source,
                brace_ditto,
                everstone_source,
                everstone_ditto,
            )

        def choose(
            candidates: list[ChainState | None],
            role: str,
            stats: tuple[int, ...],
            require_nature: bool,
            needed_moves: frozenset[str],
        ) -> ChainState | None:
            required_mask = sum(1 << stat for stat in stats)
            # Native learning can finish a donor after its auxiliary IV/egg-
            # move breed. It is an explicit action on that child, not birth.
            if role != "line" and needed_moves:
                candidates = [_with_prepared_moves(state, needed_moves) if state else None for state in candidates]
            valid = [
                state for state in candidates
                if state is not None
                and _fits_exact_subproblem(state, required_mask)
                and (not require_nature or state.has_nature)
                and (role != "line" or not need_hidden_ability or state.has_hidden_ability)
                and (role != "line" or not require_cosmetics or not cosmetic_policy.target_costume or state.costume_id)
                and (role != "line" or not require_cosmetics or required_mask != target_mask or cosmetic_policy.accepts_goal(state))
                and needed_moves.issubset(state.inherited_moves)
            ]
            return min(
                valid,
                key=lambda state: (*cosmetic_rank(state, role), *state_rank(state, required_mask, require_nature)),
                default=None,
            )

        def build(
            role: str,
            stats: tuple[int, ...],
            require_nature: bool,
            gender: str,
            used: frozenset[str],
            needed_moves: frozenset[str] = frozenset(),
        ) -> ChainState | None:
            key = (role, stats, require_nature, gender, used, needed_moves)
            if key in memo:
                return memo[key]
            if target_moves and len(memo) >= 40000:
                return None
            options: list[ChainState | None] = direct_candidates(
                role, stats, require_nature, gender, used, needed_moves
            )[:2]

            # Native skills may be learned on the finished donor. In particular,
            # a 3V Vulpix can learn Extrasensory after its IV breed instead of
            # forcing every ancestor to carry a non-egg move through breeding.
            if role == "donor" and needed_moves:
                for species in preparation_species:
                    native_moves = frozenset(move for move in needed_moves
                                             if species in get_reference_database().move_preparation_sources(move))
                    if not native_moves:
                        continue
                    plain = build("source:" + normalize_text(species), stats, require_nature, gender, used,
                                  needed_moves - native_moves)
                    if plain is not None:
                        options.append(_with_prepared_moves(plain, needed_moves))

            moves = tuple(sorted(needed_moves))
            partitions = [(frozenset(moves[i] for i in range(len(moves)) if bits & (1 << i)),
                           frozenset(moves[i] for i in range(len(moves)) if not bits & (1 << i)))
                          for bits in range(1 << len(moves))]
            if not gradual_skills:
                partitions = [(needed_moves, frozenset())]

            # A body which is ALREADY at the final IV tier cannot gain another
            # V while importing missing moves. Keep that owned body and attach
            # an N-1V skill/nature sire instead of rebuilding the maternal line.
            if role == "line" and needed_moves and sum(1 << stat for stat in stats) == target_mask:
                bodies = []
                for raw_body in line_index.get(("F", target_mask), ()):
                    if raw_body.is_virtual or raw_body.used_ids & used or not _fits_exact_subproblem(raw_body, target_mask):
                        continue
                    bodies.append(raw_body)
                    form = raw_body.leaf.species if raw_body.leaf else raw_body.breeding_species or raw_body.output_species
                    native = frozenset(move for move in needed_moves
                                       if form in get_reference_database().move_preparation_sources(move))
                    prepared_body = _with_prepared_moves(raw_body, native)
                    if prepared_body is not None and prepared_body is not raw_body:
                        bodies.append(prepared_body)
                for body in bodies:
                    missing_moves = needed_moves - body.inherited_moves
                    if not missing_moves and not require_nature:
                        continue
                    for donor in direct_candidates("donor", stats, require_nature, "M", used | body.used_ids, missing_moves)[:2]:
                        options.append(make_regular(role, body, donor, gender, everstone_male=require_nature))
                    for missing_stat in stats:
                        donor_stats = tuple(stat for stat in stats if stat != missing_stat)
                        donor = build("donor", donor_stats, require_nature, "M", used | body.used_ids, missing_moves)
                        if donor is not None:
                            options.append(make_regular(role, body, donor, gender, brace_female=missing_stat,
                                                        everstone_male=require_nature))

            if require_nature and stats:
                missing_stat = stats[-1]
                holder_stats = stats[:-1]
                for female_moves, male_moves in partitions:
                    holder = build(role, holder_stats, True, "F", used, female_moves)
                    if holder is not None:
                        donor = build("donor", stats, False, "M", used | holder.used_ids, male_moves)
                        if donor is not None:
                            options.append(make_regular(role, holder, donor, gender,
                                                        brace_male=missing_stat, everstone_female=True))
                    # Reserve the nature sire before building the IV mother.
                    # Otherwise the cheapest plain mother can consume that
                    # sire, then force us to manufacture a second nature hand.
                    nature_donor = build("donor", holder_stats, True, "M", used, male_moves)
                    if nature_donor is not None:
                        source = build(role, stats, False, "F", used | nature_donor.used_ids, female_moves)
                        if source is not None:
                            options.append(make_regular(role, source, nature_donor, gender,
                                                        brace_female=missing_stat, everstone_male=True))
                if role != "line":
                    for source_gender in ("F", "M"):
                        holder = build(role, holder_stats, True, source_gender, used, needed_moves)
                        if holder is not None:
                            for ditto in direct_dittos(stats, False, used | holder.used_ids)[:2]:
                                options.append(make_with_ditto(
                                    role,
                                    holder,
                                    ditto,
                                    gender,
                                    brace_ditto=missing_stat,
                                    everstone_source=True,
                                ))
                        source = build(role, stats, False, source_gender, used, needed_moves)
                        if source is not None:
                            for ditto in direct_dittos(holder_stats, True, used | source.used_ids)[:2]:
                                options.append(make_with_ditto(
                                    role,
                                    source,
                                    ditto,
                                    gender,
                                    brace_source=missing_stat,
                                    everstone_ditto=True,
                                ))
            elif not require_nature and len(stats) >= 2:
                stat_a, stat_b = stats[0], stats[-1]
                left_stats = stats[:-1]
                right_stats = stats[1:]
                for female_moves, male_moves in partitions:
                    female = build(role, left_stats, False, "F", used, female_moves)
                    if female is not None:
                        male = build("donor", right_stats, False, "M", used | female.used_ids, male_moves)
                        if male is not None:
                            options.append(make_regular(role, female, male, gender, stat_a, stat_b))

                source_role = role
                source_genders = target_profile.allowed_genders if role == "line" else ("F", "M")
                for source_gender in source_genders:
                    source = build(source_role, left_stats, False, source_gender, used, needed_moves)
                    if source is not None:
                        for ditto in direct_dittos(right_stats, False, used | source.used_ids)[:2]:
                            options.append(make_with_ditto(
                                role, source, ditto, gender, stat_a, stat_b
                            ))
                    source = build(source_role, right_stats, False, source_gender, used, needed_moves)
                    if source is not None:
                        for ditto in direct_dittos(left_stats, False, used | source.used_ids)[:2]:
                            options.append(make_with_ditto(
                                role, source, ditto, gender, stat_b, stat_a
                            ))

            result = choose(options, role, stats, require_nature, needed_moves)
            memo[key] = result
            return result

        for order in candidate_orders:
            desired_genders = (target_gender,) if target_gender else target_profile.allowed_genders
            for gender in desired_genders:
                goal = build("line", order, need_nature, gender, frozenset(), target_moves)
                if goal is not None:
                    goals.append(goal)

    goals.sort(key=lambda state: state_rank(state, target_mask, need_nature))
    unique: list[ChainState] = []
    seen: set[tuple[object, ...]] = set()
    for goal in goals:
        signature = (
            tuple(sorted(goal.used_ids)),
            goal.gender,
            goal.is_alpha,
            goal.has_nature,
            goal.has_hidden_ability,
            goal.inherited_moves, cosmetic_signature(goal),
        )
        if signature in seen:
            continue
        seen.add(signature)
        unique.append(goal)
        if len(unique) >= max_results:
            break
    return unique


def _canonical_six_iv_pyramid(
    leaves: list[ChainState],
    target_profile: SpeciesProfile,
    target_mask: int,
    need_nature: bool,
    target_gender: str,
    target_alpha: bool,
    max_results: int,
    strategy: str = "inventory",
    *,
    target_moves: frozenset[str] = frozenset(),
    need_hidden_ability: bool = False,
) -> list[ChainState]:
    """Build a six-value IV route without the combinatorial generic search.

    Six explicitly requested IV values use the same 32-leaf pyramid whether
    the values are 31, 0, 16, or any other exact number.  The generic planner
    deliberately protects exact multi-IV materials and therefore becomes
    expensive when it explores every equivalent market-copy permutation.  A
    six-stat target has only 720 meaningful stat orders, so this allocator
    evaluates those deterministic pyramids while still preferring exact-level
    inventory leaves over purchases.
    """
    if target_mask.bit_count() != 6:
        return []

    target_key = target_profile.species_key
    target_groups = set(_group_key(target_profile.egg_groups))
    Role = tuple[str, str]

    if target_profile.allowed_genders == ("N",):
        parent_roles: tuple[Role, Role] = (("line", "N"), ("ditto", "N"))
    elif target_profile.allowed_genders == ("M",):
        parent_roles = (("line", "M"), ("ditto", "N"))
    else:
        parent_roles = (("line", "F"), ("compatible", "M"))

    def role_matches(state: ChainState, role: Role) -> bool:
        kind, gender = role
        if state.gender != gender:
            return False
        if kind == "ditto":
            return is_ditto(state.species)
        if kind == "line":
            return normalize_text(state.species) == target_key
        if kind == "compatible":
            return (
                normalize_text(state.species) == target_key
                or bool(target_groups & set(_group_key(state.egg_groups)))
            )
        return False

    desired_genders = (target_gender,) if target_gender else target_profile.allowed_genders
    roles: set[Role] = set(parent_roles)
    roles.update(("line", gender) for gender in desired_genders)
    indexed: dict[tuple[Role, int], list[ChainState]] = {}
    for role in roles:
        for state in leaves:
            # Explicit prepared market bundles have the same modeled price
            # (one purchase) as a partial-move donor. Preserve all real stock,
            # but omit dominated partial virtual bundles in this six-IV
            # allocator; otherwise 16 move subsets multiply at all 31 joins.
            if state.is_virtual and state.inherited_moves and target_moves and not target_moves.issubset(state.inherited_moves):
                continue
            if not role_matches(state, role):
                continue
            if state.effective_material_v != state.mask.bit_count():
                continue
            indexed.setdefault((role, state.mask), []).append(state)

    def state_rank(state: ChainState, required_mask: int, require_nature: bool) -> tuple[object, ...]:
        return _search_rank(state, strategy, required_mask, require_nature)

    def direct_variants(
        stats: tuple[int, ...],
        role: Role,
        require_nature: bool,
        used: frozenset[str],
    ) -> dict[tuple[bool, bool, frozenset[str]], ChainState]:
        required_mask = sum(1 << stat for stat in stats)
        result: dict[tuple[bool, bool, frozenset[str]], ChainState] = {}
        for state in indexed.get((role, required_mask), []):
            if state.used_ids & used:
                continue
            if require_nature and not state.has_nature:
                continue
            variant_key = (state.is_alpha, state.has_hidden_ability, state.inherited_moves, cosmetic_signature(state))
            current = result.get(variant_key)
            if current is None or state_rank(state, required_mask, require_nature) < state_rank(
                current, required_mask, require_nature
            ):
                result[variant_key] = state
        return result

    def keep_best(
        result: dict[tuple[bool, bool, frozenset[str]], ChainState],
        state: ChainState | None,
        required_mask: int,
        require_nature: bool,
    ) -> None:
        if state is None:
            return
        variant_key = (state.is_alpha, state.has_hidden_ability, state.inherited_moves, cosmetic_signature(state))
        current = result.get(variant_key)
        if current is None or state_rank(state, required_mask, require_nature) < state_rank(
            current, required_mask, require_nature
        ):
            result[variant_key] = state

    def can_generate(role: Role) -> bool:
        kind, gender = role
        if kind == "ditto":
            return False
        return gender in target_profile.allowed_genders

    def build_plain(
        stats: tuple[int, ...],
        role: Role,
        used: frozenset[str],
    ) -> dict[tuple[bool, bool, frozenset[str]], ChainState]:
        required_mask = sum(1 << stat for stat in stats)
        result = direct_variants(stats, role, False, used)
        if len(stats) < 2 or not can_generate(role):
            return result

        stat_a, stat_b = stats[0], stats[-1]
        left_variants = build_plain(stats[:-1], parent_roles[0], used)
        for left in left_variants.values():
            right_variants = build_plain(stats[1:], parent_roles[1], used | left.used_ids)
            for right in right_variants.values():
                child = _forced_child(
                    left,
                    right,
                    target_profile,
                    role[1],
                    brace_a=stat_a,
                    brace_b=stat_b,
                )
                keep_best(result, child, required_mask, False)
        return result

    def build_nature(
        stats: tuple[int, ...],
        role: Role,
        used: frozenset[str],
    ) -> dict[tuple[bool, bool, frozenset[str]], ChainState]:
        required_mask = sum(1 << stat for stat in stats)
        result = direct_variants(stats, role, True, used)
        if not stats or not can_generate(role):
            return result

        missing_stat = stats[-1]
        holder_stats = stats[:-1]

        holders_a = build_nature(holder_stats, parent_roles[0], used)
        for holder in holders_a.values():
            donors_b = build_plain(stats, parent_roles[1], used | holder.used_ids)
            for donor in donors_b.values():
                child = _forced_child(
                    holder,
                    donor,
                    target_profile,
                    role[1],
                    brace_b=missing_stat,
                    everstone_a=True,
                )
                keep_best(result, child, required_mask, True)

        donors_a = build_plain(stats, parent_roles[0], used)
        for donor in donors_a.values():
            holders_b = build_nature(holder_stats, parent_roles[1], used | donor.used_ids)
            for holder in holders_b.values():
                child = _forced_child(
                    donor,
                    holder,
                    target_profile,
                    role[1],
                    brace_a=missing_stat,
                    everstone_b=True,
                )
                keep_best(result, child, required_mask, True)
        return result

    all_orders = list(permutations(tuple(range(6))))
    actual_states = [state for state in leaves if not state.is_virtual]
    if not actual_states:
        candidate_orders = [tuple(range(6))]
    else:
        actual_masks = Counter(state.mask for state in actual_states)
        nature_masks = Counter(state.mask for state in actual_states if state.has_nature)

        def order_score(order: tuple[int, ...]) -> tuple[int, int]:
            segment_masks = {
                sum(1 << stat for stat in order[start:end])
                for start in range(6)
                for end in range(start + 1, 7)
            }
            inventory_score = sum(
                actual_masks[mask] * max(1, mask.bit_count()) ** 2
                for mask in segment_masks
            )
            nature_score = sum(
                nature_masks[sum(1 << stat for stat in order[:end])] * end ** 2
                for end in range(7)
            ) if need_nature else 0
            return nature_score, inventory_score

        candidate_orders = sorted(all_orders, key=order_score, reverse=True)[:48]

    goals: list[ChainState] = []
    for stat_order in candidate_orders:
        for gender in desired_genders:
            root_role = ("line", gender)
            variants = (
                build_nature(stat_order, root_role, frozenset())
                if need_nature
                else build_plain(stat_order, root_role, frozenset())
            )
            goals.extend(
                state for key, state in variants.items()
                if key[0] == target_alpha
                and (not need_hidden_ability or state.has_hidden_ability)
                and target_moves.issubset(state.inherited_moves)
            )

    goals.sort(key=lambda state: _state_rank(state, strategy))
    unique: list[ChainState] = []
    seen: set[tuple[object, ...]] = set()
    for goal in goals:
        signature = (
            tuple(sorted(goal.used_ids)),
            goal.gender,
            goal.is_alpha,
            goal.has_nature,
            goal.has_hidden_ability,
            goal.inherited_moves, cosmetic_signature(goal),
        )
        if signature in seen:
            continue
        seen.add(signature)
        unique.append(goal)
        if len(unique) >= max_results:
            break
    return unique


def _purchase_v_allowed(count: int, alpha: bool, *, lower_ditto: bool = False) -> bool:
    book = ACTIVE_BOOK.get()
    minimum = getattr(book, "purchase_min_v", 0)
    maximum = getattr(book, "purchase_max_v", None)
    # An Alpha has an intrinsic 2V floor. Never manufacture unknown 31s to
    # satisfy a selected minimum, and never relax an upper bound.
    return (count >= minimum - int(lower_ditto)
            and (maximum is None or max(2 if alpha else 0, count) <= maximum))


def _special_purchase_allowed(monster: Monster, *, lower_ditto: bool = False) -> bool:
    """Special purchases bypass the regular market generator, not its limits."""
    if not _purchase_v_allowed(monster.v_count, monster.is_alpha, lower_ditto=lower_ditto):
        return False
    book = ACTIVE_BOOK.get()
    if book is None or not book.require_market_availability:
        return True
    book.ensure_purchase_market()
    row = material_record(monster, True)
    book.materials[row["key"]] = row
    return book.purchase_available(row)


def _virtual_materials(
    target_profile: SpeciesProfile,
    target_ivs: list[int | None],
    need_nature: bool,
    nature_label: str,
    is_alpha: bool,
    allow_ditto: bool = True,
    existing_leaves: list[ChainState] | None = None,
    need_hidden_ability: bool = False,
    target_moves: frozenset[str] = frozenset(),
    egg_move_donors: dict[str, tuple[str, ...]] | None = None,
    *,
    purchase_tier: int | None = None,
) -> list[ChainState]:
    """Create conservative purchase placeholders.

    Normal routes start with 1V/nature-only material. Alpha routes start with
    actual 2V material because PokeMMO alpha encounters have a 2V floor; they
    must never be represented as 1V leaves. A complementary multi-IV nature
    holder is added only when the user already owns a full target-IV breeder.
    """
    required_stats = [index for index, value in enumerate(target_ivs) if value is not None]
    book = ACTIVE_BOOK.get()
    if book is not None:
        book.ensure_purchase_market()
    purchase_limit = getattr(book, "purchase_max_v", None)
    purchase_min = getattr(book, "purchase_min_v", 0)
    if purchase_min > target_ivs.count(31):
        return []
    if purchase_tier is not None and purchase_limit is not None and purchase_tier > purchase_limit + sum(target_ivs[i] != 31 for i in required_stats):
        return []
    target_mask = sum(1 << index for index in required_stats)
    copies = max(4, 2 ** max(0, len(required_stats) - 1))
    alpha_copies = max(2, 2 ** max(0, len(required_stats) - 4))
    base_shapes = (
        [tuple(shape) for shape in combinations(required_stats, 2)]
        if is_alpha and len(required_stats) >= 2
        else [(stat_index,) for stat_index in required_stats]
    )
    if purchase_min:
        # Start the pyramid with real V combinations, not a filtered-out 1V
        # layer. Also offer specified 0/30 alongside (not instead of) them.
        width = max(2 if is_alpha else 1, purchase_min)
        perfect = [i for i in required_stats if target_ivs[i] == 31]
        extras = [i for i in required_stats if target_ivs[i] != 31]
        base_shapes = [tuple(sorted((*fixed, *special))) for fixed in combinations(perfect, width)
                       for length in range(len(extras) + 1) for special in combinations(extras, length)]
        copies = max(2, 2 ** max(0, len(required_stats) - width))
    if purchase_tier is not None:
        if purchase_tier < max(2 if is_alpha else 1, purchase_min) or purchase_tier > len(required_stats):
            return []
        base_shapes = list(combinations(required_stats, purchase_tier))
        copies = alpha_copies = 2
    result: list[ChainState] = []
    sequence = 0

    def add_material(
        species: str,
        gender: str,
        groups: tuple[str, ...],
        stat_indices: tuple[int, ...],
        has_nature: bool,
        material_copies: int | None = None,
        state_species: str | None = None,
        state_breeding_species: str | None = None,
        state_gender_species: tuple[tuple[str, str], ...] = (),
        has_hidden_ability: bool = False,
        inherited_moves: frozenset[str] = frozenset(),
        role_suffix: str = "",
    ) -> None:
        nonlocal sequence
        if not _purchase_v_allowed(sum(target_ivs[i] == 31 for i in stat_indices), is_alpha):
            return
        for _copy in range(copies if material_copies is None else material_copies):
            sequence += 1
            ivs: list[int | None] = [None] * 6
            mask = 0
            for stat_index in stat_indices:
                ivs[stat_index] = target_ivs[stat_index]
                mask |= 1 << stat_index
            shape = "-".join(str(index) for index in stat_indices) or "none"
            role = "nature" if has_nature else "plain"
            if role_suffix:
                role = f"{role}-{role_suffix}"
            preparation_sources = {move: get_reference_database().move_preparation_sources(move).get(species)
                                   for move in inherited_moves}
            preparations = tuple((species, move, method) for move, method in sorted(preparation_sources.items()) if method)
            purchased_moves = inherited_moves - {move for _species, move, _method in preparations}
            monster = Monster(
                id=f"buy:{sequence}:{species}:{gender}:{shape}:{role}",
                species=species,
                gender=gender,
                nature=nature_label if has_nature else "",
                ivs=ivs,
                egg_groups=list(groups),
                is_alpha=is_alpha,
                has_hidden_ability=has_hidden_ability,
                moves=sorted(purchased_moves),
                account="待采购",
                source="需要补充",
                verified=True,
            )
            if book is not None and (book.require_market_availability or is_alpha or inherited_moves):
                row = material_record(monster, True)
                book.materials[row["key"]] = row
                if not book.purchase_available(row):
                    continue
                # Aggregate family prices do not prove a ready-made egg-move
                # listing. Such a specification needs explicit user pricing.
                if book.require_market_availability and purchased_moves and row["key"] not in book.prices:
                    continue
            result.append(
                ChainState(
                    species=state_species or species,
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
                    breeding_species=state_breeding_species or state_species or species,
                    is_virtual=True,
                    leaf=monster,
                    has_hidden_ability=has_hidden_ability,
                    inherited_moves=inherited_moves,
                    gender_species=state_gender_species,
                    move_preparations=preparations,
                )
            )

    generic_profiles = [
        (f"{group}组兼容素材", (group,))
        for group in target_profile.egg_groups
        if group.strip()
    ]
    owned_anchor = any(normalize_text(state.species) == target_profile.species_key and state.existing_leaves > 0
                       for state in existing_leaves or ())
    owned_mother = bool(target_moves) and any(normalize_text(state.species) == target_profile.species_key and state.gender == "F"
                       and state.existing_leaves > 0 and (not need_hidden_ability or state.has_hidden_ability)
                       for state in existing_leaves or ())

    # For ordinary two-sex species, only the female purchase belongs to the
    # target maternal line.  The donor side is a separate compatible egg-group
    # line and may use either sex while it is being raised to the required IV
    # level.  Male-only and genderless targets still use their own line with
    # Ditto, handled below.
    line_genders = (
        (() if owned_mother else ("F",))
        if "F" in target_profile.allowed_genders
        else target_profile.allowed_genders
    )
    for gender in line_genders:
        target_material_species = target_profile.breeding_species_for_gender(gender)
        for shape in base_shapes:
            add_material(
                target_material_species,
                gender,
                target_profile.egg_groups,
                shape,
                False,
                material_copies=alpha_copies if is_alpha else None,
                state_species=target_profile.species,
                state_breeding_species=target_material_species,
                state_gender_species=target_profile.gender_species,
                # A market placeholder for a requested HA route represents a
                # target-line parent whose HA has already been verified.  For
                # alpha targets this is also the normal game state: alpha
                # parents carry their hidden-ability potential by default.
                has_hidden_ability=need_hidden_ability,
            )
        if need_nature:
            nature_shapes = base_shapes if is_alpha or purchase_min or purchase_tier is not None else [()]
            for shape in nature_shapes:
                add_material(
                    target_material_species,
                    gender,
                    target_profile.egg_groups,
                    shape,
                    True,
                    material_copies=alpha_copies if is_alpha else None,
                    state_species=target_profile.species,
                    state_breeding_species=target_material_species,
                    state_gender_species=target_profile.gender_species,
                    has_hidden_ability=need_hidden_ability,
                )

    if "F" in target_profile.allowed_genders:
        for generic_name, generic_groups in generic_profiles:
            for gender in ("F", "M"):
                material_label = (
                    f"{'/'.join(target_profile.egg_groups)}组兼容雄性"
                    if gender == "M"
                    else f"{'/'.join(target_profile.egg_groups)}组兼容雌性"
                )
                for shape in base_shapes:
                    add_material(
                        material_label,
                        gender,
                        generic_groups,
                        shape,
                        False,
                        material_copies=alpha_copies if is_alpha else None,
                        state_species=generic_name,
                        state_breeding_species=generic_name,
                        role_suffix="egg-group-branch",
                    )
                if need_nature:
                    for shape in (base_shapes if is_alpha or purchase_min or purchase_tier is not None else [()]):
                        add_material(
                            material_label,
                            gender,
                            generic_groups,
                            shape,
                            True,
                            material_copies=alpha_copies if is_alpha else None,
                            state_species=generic_name,
                            state_breeding_species=generic_name,
                            role_suffix="egg-group-branch",
                        )

    # A full-target IV breeder with the wrong nature should be paired directly
    # with a complementary nature holder from the market.  The holder omits one
    # edge stat so the existing breeder can lock that stat while the holder
    # carries the Everstone, guaranteeing the requested child in one breed.
    has_full_target_breeder = any(
        normalize_text(state.species) == target_profile.species_key
        and _fits_exact_subproblem(state, target_mask)
        and not state.has_nature
        for state in (existing_leaves or [])
    )
    if need_nature and len(required_stats) >= 2 and has_full_target_breeder:
        for missing_stat in dict.fromkeys((required_stats[-1], required_stats[0])):
            complementary_stats = tuple(index for index in required_stats if index != missing_stat)
            if is_alpha and len(complementary_stats) < 2:
                continue
            if "F" in target_profile.allowed_genders:
                target_material_species = target_profile.breeding_species_for_gender("F")
                add_material(
                    target_material_species,
                    "F",
                    target_profile.egg_groups,
                    complementary_stats,
                    True,
                    material_copies=1,
                    state_species=target_profile.species,
                    state_breeding_species=target_material_species,
                    state_gender_species=target_profile.gender_species,
                    has_hidden_ability=need_hidden_ability,
                )
                for generic_name, generic_groups in generic_profiles:
                    add_material(
                        f"{'/'.join(target_profile.egg_groups)}组兼容雄性",
                        "M",
                        generic_groups,
                        complementary_stats,
                        True,
                        material_copies=1,
                        state_species=generic_name,
                        state_breeding_species=generic_name,
                        role_suffix="egg-group-branch",
                    )

    # Genderless and male-only species require Ditto. Female-only species need
    # a male from a compatible egg group; the exact species can be chosen after
    # consulting the user's market/box and does not affect the child species.
    if allow_ditto and target_profile.allowed_genders in {("N",), ("M",)}:
        for shape in base_shapes:
            add_material(
                "百变怪", "N", (), shape, False,
                material_copies=alpha_copies if is_alpha else None,
            )
        if need_nature:
            for shape in (base_shapes if is_alpha or purchase_min or purchase_tier is not None else [()]):
                add_material(
                    "百变怪", "N", (), shape, True,
                    material_copies=alpha_copies if is_alpha else None,
                )
    if need_hidden_ability:
        feature_shape = base_shapes[0] if base_shapes else ()
        feature_genders = (
            ("F",)
            if "F" in target_profile.allowed_genders
            else tuple(
                gender for gender in target_profile.allowed_genders if gender in {"M", "N"}
            )
        ) or ("F",)
        for gender in feature_genders:
            target_material_species = target_profile.breeding_species_for_gender(gender)
            add_material(
                target_material_species,
                gender,
                target_profile.egg_groups,
                feature_shape,
                False,
                material_copies=max(2, alpha_copies if is_alpha else 2),
                state_species=target_profile.species,
                state_breeding_species=target_material_species,
                state_gender_species=target_profile.gender_species,
                has_hidden_ability=need_hidden_ability,
                role_suffix="hidden-ability",
            )
    if target_moves:
        species_db = get_species_database()
        reference = get_reference_database()
        donor_map = egg_move_donors or {}
        feature_shapes = list(base_shapes or [()])
        if not is_alpha and () not in feature_shapes:
            feature_shapes.append(())
        for move in sorted(target_moves):
            donor_names = tuple(dict.fromkeys((donor_map.get(move) or tuple(
                route.direct_donor.species
                for route in reference.egg_move_routes(target_profile.species, move)
            )) + tuple(reference.move_preparation_sources(move))))
            for donor_name in donor_names:
                donor_record = species_db.get(donor_name)
                if donor_record is None:
                    continue
                # Keep the actual workbook source form: Blaziken's level-up
                # move must not silently turn into an unprepared Torchic.
                donor_parent = (
                    species_db.breeding_parent(donor_record)
                    if "未发现" in donor_record.egg_groups else donor_record
                )
                donor_offspring = species_db.breeding_offspring(donor_record)
                if donor_parent is None or donor_offspring is None or "M" not in donor_parent.allowed_genders:
                    continue
                donor_groups = tuple(donor_parent.egg_groups)
                if not set(_group_key(donor_groups)) & set(_group_key(target_profile.egg_groups)):
                    continue
                for shape in feature_shapes:
                    add_material(
                        donor_parent.display_name, "M", donor_groups, shape, False,
                        material_copies=1,
                        state_species=donor_offspring.display_name,
                        state_breeding_species=donor_parent.display_name,
                        inherited_moves=frozenset({move}),
                        role_suffix=f"egg-move-{move}",
                    )
                    if "F" in donor_parent.allowed_genders:
                        add_material(
                            donor_parent.display_name, "F", donor_groups, shape, False,
                            material_copies=1, state_species=donor_offspring.display_name,
                            state_breeding_species=donor_parent.display_name,
                            inherited_moves=frozenset({move}), role_suffix=f"egg-move-{move}",
                        )

        # A real native/Sketch source may prepare multiple selected moves.
        # Keep the concrete form and all preparation actions; availability is
        # checked by add_material just as for a single-move donor.
        if len(target_moves) > 1:
            combined_sources = set.intersection(*(set(reference.move_preparation_sources(move)) for move in target_moves))
            for name in sorted(combined_sources):
                record = species_db.get(name)
                offspring = species_db.breeding_offspring(record) if record else None
                if not record or not offspring or "未发现" in record.egg_groups:
                    continue
                if not set(_group_key(record.egg_groups)) & set(_group_key(target_profile.egg_groups)):
                    continue
                for gender in record.allowed_genders:
                    if gender not in {"F", "M"}:
                        continue
                    for shape in feature_shapes:
                        add_material(name, gender, tuple(record.egg_groups), shape, False, material_copies=1,
                                     state_species=offspring.display_name, state_breeding_species=name,
                                     inherited_moves=target_moves, role_suffix="native-moves-" + "-".join(sorted(target_moves)))

        # Explicitly prepared same-line material is a valid market alternative
        # for combinations of moves and male-/female-only families. It is a
        # purchase specification, NOT a claim that these skills appear for free.
        for prepared_gender in target_profile.allowed_genders:
            if prepared_gender not in {"M", "F"}:
                continue
            prepared_species = target_profile.breeding_species_for_gender(prepared_gender)
            for shape in feature_shapes:
                add_material(
                    prepared_species, prepared_gender, target_profile.egg_groups, shape, False,
                    material_copies=1, state_species=target_profile.species,
                    state_breeding_species=prepared_species,
                    state_gender_species=target_profile.gender_species,
                    has_hidden_ability=need_hidden_ability,
                    inherited_moves=target_moves,
                    role_suffix="egg-move-prepared-" + "-".join(sorted(target_moves)),
                )
        if owned_anchor:
            # The market feed has no proof of a same-line, all-skills bundle.
            # With a maternal anchor, it is an opt-in, explicitly priced option.
            result = [state for state in result if not (
                state.leaf and "egg-move-prepared-" in state.leaf.id
                and (book is None or book.remember(state)["key"] not in book.prices)
            )]
    book = ACTIVE_BOOK.get()
    if book is not None:
        for state in result:
            book.remember(state)
        # Higher-IV purchases participate only when the user has supplied a
        # matching price. Keep their specifications available for price entry.
        bounded_steps = purchase_limit is not None and getattr(book, "planning_strategy", "") in {"steps", "inventory"}
        if purchase_tier is None and (getattr(book, "optimizing", False) or bounded_steps):
            for tier in range(max(3 if is_alpha else 2, purchase_min + 1), min(len(required_stats), (purchase_limit or 6) + sum(target_ivs[i] != 31 for i in required_stats)) + 1):
                prepared = _virtual_materials(
                    target_profile, target_ivs, need_nature, nature_label, is_alpha,
                    allow_ditto, existing_leaves, need_hidden_ability, target_moves,
                    egg_move_donors, purchase_tier=tier,
                )
                for state in prepared:
                    row = book.remember(state)
                    if row and (bounded_steps or row["key"] in book.prices):
                        # Base and tier-specific copies have independent IDs.
                        state.leaf.id = f"buy:tier{tier}:" + state.leaf.id[4:]
                        state.used_ids = frozenset({state.leaf.id})
                        result.append(state)
    return result


def _direct_market_complements(
    existing_leaves: list[ChainState],
    purchase_leaves: list[ChainState],
    target_profile: SpeciesProfile,
    target_mask: int,
    target_gender: str,
    target_alpha: bool,
    strategy: str,
    max_results: int,
) -> list[ChainState]:
    """Pair a full-IV inventory breeder with a one-stat-short nature holder."""
    desired_genders = (target_gender,) if target_gender else target_profile.allowed_genders
    goals: list[ChainState] = []
    for existing in existing_leaves:
        if normalize_text(existing.species) != target_profile.species_key:
            continue
        if existing.gender not in {"F", "M"} or not _fits_exact_subproblem(existing, target_mask):
            continue
        for purchase in purchase_leaves:
            if not purchase.is_virtual or not purchase.has_nature:
                continue
            if {existing.gender, purchase.gender} != {"F", "M"}:
                continue
            if not set(_group_key(existing.egg_groups)) & set(_group_key(purchase.egg_groups)):
                continue
            # The female determines the egg species. A target-line female may
            # use any compatible male; a target-line male still needs a
            # target-line female from the market.
            if existing.gender == "M" and normalize_text(purchase.species) != target_profile.species_key:
                continue
            missing_stats = [
                index
                for index in range(6)
                if target_mask & (1 << index) and not purchase.mask & (1 << index)
            ]
            if len(missing_stats) != 1:
                continue
            missing_stat = missing_stats[0]
            for output_gender in desired_genders:
                if output_gender not in target_profile.allowed_genders:
                    continue
                if existing.gender == "F":
                    child = _forced_child(
                        existing,
                        purchase,
                        target_profile,
                        output_gender,
                        brace_a=missing_stat,
                        everstone_b=True,
                    )
                else:
                    child = _forced_child(
                        purchase,
                        existing,
                        target_profile,
                        output_gender,
                        brace_b=missing_stat,
                        everstone_a=True,
                    )
                if child is not None and _is_goal(
                    child,
                    target_profile.species_key,
                    target_mask,
                    True,
                    target_gender,
                    target_alpha,
                ):
                    goals.append(child)
    goals.sort(key=lambda state: _state_rank(state, strategy))
    return goals[:max_results]


def _direct_ditto_complements(
    leaves: list[ChainState],
    target_profile: SpeciesProfile,
    target_mask: int,
    need_nature: bool,
    target_gender: str,
    target_alpha: bool,
    target_moves: frozenset[str],
    need_hidden_ability: bool,
) -> list[ChainState]:
    """Surface one-breed target-line + Ditto routes explicitly.

    The general pyramid search aggressively deduplicates equivalent IV states;
    without this pass an enabled inventory Ditto can disappear behind an
    otherwise identical female/male pair before the final preference sort.
    """
    target_leaves = [
        state for state in leaves
        if normalize_text(state.species) == target_profile.species_key and not is_ditto(state.species)
    ]
    dittos = [state for state in leaves if is_ditto(state.species)]
    desired_genders = (target_gender,) if target_gender else target_profile.allowed_genders
    goals: list[ChainState] = []
    stats = [index for index in range(6) if target_mask & (1 << index)]
    for target_parent in target_leaves:
        for ditto in dittos:
            if target_parent.used_ids & ditto.used_ids or target_parent.is_alpha != ditto.is_alpha:
                continue
            for output_gender in desired_genders:
                for everstone_target, everstone_ditto in _stone_choices(target_parent, ditto, required=need_nature):
                    left = [None] if everstone_target else [None, *(i for i in stats if target_parent.mask & ~ditto.mask & (1 << i))]
                    right = [None] if everstone_ditto else [None, *(i for i in stats if ditto.mask & ~target_parent.mask & (1 << i))]
                    for selected_target_brace, selected_ditto_brace in product(left, right):
                        child = _forced_child(
                            target_parent,
                            ditto,
                            target_profile,
                            output_gender,
                            brace_a=selected_target_brace,
                            brace_b=selected_ditto_brace,
                            everstone_a=everstone_target,
                            everstone_b=everstone_ditto,
                        )
                        if child is not None and _is_goal(
                            child,
                            target_profile.species_key,
                            target_mask,
                            need_nature,
                            target_gender,
                            target_alpha,
                            need_hidden_ability,
                            target_moves,
                        ):
                            goals.append(child)
    return goals


def _nature_target_signature(
    species_key: str,
    nature_key: str,
    target_ivs: list[int | None],
    target_alpha: bool,
    need_hidden_ability: bool,
    target_moves: frozenset[str],
) -> str:
    """Stable key used to resume one staged nature-hand route."""
    iv_key = "/".join("x" if value is None else str(value) for value in target_ivs)
    move_key = ",".join(sorted(normalize_text(move) for move in target_moves))
    return "|".join(
        (
            species_key,
            normalize_text(nature_key),
            iv_key,
            "alpha" if target_alpha else "normal",
            "ha" if need_hidden_ability else "regular",
            move_key,
        )
    )


def _profile_for_hand_state(state: ChainState) -> SpeciesProfile:
    """Return a breeding profile for a concrete or generic compatible hand."""
    if state.gender_species:
        allowed = tuple(gender for gender, _species in state.gender_species)
        return SpeciesProfile(
            state.species,
            normalize_text(state.species),
            tuple(state.egg_groups),
            False,
            allowed,
            state.breeding_species or state.output_species,
            state.gender_species,
        )
    record = get_species_database().get(state.species, fuzzy=True)
    if record is not None:
        offspring = get_species_database().breeding_offspring(record)
        parent = get_species_database().breeding_parent(record)
        allowed = offspring.allowed_genders if offspring is not None else record.allowed_genders
        species = offspring.display_name if offspring is not None else state.species
        material_species = parent.display_name if parent is not None else (state.breeding_species or state.species)
    else:
        allowed = ("F", "M") if state.gender in {"F", "M"} else (state.gender,)
        species = state.species
        material_species = state.breeding_species or state.species
    return SpeciesProfile(
        species,
        normalize_text(species),
        tuple(state.egg_groups),
        allowed == ("N",),
        allowed,
        material_species,
    )


def _one_breed_market_goals(
    leaves: list[ChainState], profile: SpeciesProfile, target_ivs: list[int | None],
    mask: int, gender: str, alpha: bool, allow_ditto: bool,
    need_nature: bool = False, nature: str = "", hidden: bool = False,
    moves: frozenset[str] = frozenset(),
    egg_move_donors: dict[str, tuple[str, ...]] | None = None,
) -> list[ChainState]:
    """One-egg shortcuts are actual eggs, never purchased finished goals.

    Only immediate parent tiers are generated. Index by exact mask, so this
    does not expand the recursive market search or multiply low-tier copies.
    """
    ivs = [value if mask & (1 << index) else None for index, value in enumerate(target_ivs)]
    level = mask.bit_count()
    market = _virtual_materials(profile, ivs, need_nature, nature, alpha, allow_ditto,
                                leaves, hidden, moves, egg_move_donors, purchase_tier=level - 1)
    # When the configured floor equals the target V count, neither
    # normal N-1 parent can be bought. Two matching parents still work.
    full_tier = getattr(ACTIVE_BOOK.get(), "purchase_min_v", 0) == ivs.count(31) > 0
    if need_nature or full_tier:
        market += _virtual_materials(profile, ivs, full_tier and need_nature, nature, alpha, allow_ditto,
                                     leaves, hidden, moves, egg_move_donors, purchase_tier=level)
    pool = [state for state in leaves + market if state.is_alpha == alpha]
    indexed: dict[int, list[ChainState]] = {}
    seen: set[tuple[object, ...]] = set()
    for state in pool:
        # Keep real identities; equivalent market copies have identical
        # species, IVs, gender and nature role, so one of each is enough.
        key = (_material_usage_signature(state.used_ids), state.species, state.gender,
               state.mask, state.has_nature, state.has_hidden_ability, state.inherited_moves, cosmetic_signature(state))
        if key not in seen and _fits_exact_subproblem(state, state.mask):
            seen.add(key)
            indexed.setdefault(state.mask, []).append(state)
    results: list[ChainState] = []
    bits = [index for index in range(6) if mask & (1 << index)]
    specs = (
        [(mask & ~(1 << stat), mask, None, stat, True, False) for stat in bits]
        + [(mask, mask & ~(1 << stat), stat, None, False, True) for stat in bits]
        if need_nature else
        [(mask & ~(1 << b), mask & ~(1 << a), a, b, False, False)
         for a, b in _ordered_stat_pairs(bits)]
    )
    if full_tier:
        if need_nature:
            specs += [(mask, mask, None, None, True, False), (mask, mask, None, None, False, True)]
        else:
            specs += [(mask, mask, None, None, False, False)]
    if (moves or full_tier) and not need_nature:
        # A completed high-IV body may lack only its skills. Preserve its full
        # IV mask with one brace while importing from an N-1V skill parent;
        # do not force the user to rebuild the entire maternal pyramid.
        specs += [(mask, mask & ~(1 << stat), stat, None, False, False) for stat in bits]
        specs += [(mask & ~(1 << stat), mask, None, stat, False, False) for stat in bits]
    for left, right, brace_a, brace_b, stone_a, stone_b in specs:
        for mother in indexed.get(left, ()):
            if normalize_text(mother.species) != profile.species_key:
                continue
            for father in indexed.get(right, ()):
                ditto = is_ditto(father.species)
                if not ditto and (mother.gender != "F" or father.gender != "M"):
                    continue
                if not ditto and not set(_group_key(mother.egg_groups)) & set(_group_key(father.egg_groups)):
                    continue
                if ditto and not allow_ditto:
                    continue
                if stone_a and not mother.has_nature or stone_b and not father.has_nature:
                    continue
                for output_gender in ((gender,) if gender else profile.allowed_genders):
                    child = _forced_child(mother, father, profile, output_gender,
                                          brace_a, brace_b, stone_a, stone_b)
                    if child is not None and _is_goal(child, profile.species_key, mask,
                            need_nature, gender, alpha, hidden, moves):
                        results.append(child)
    return results


def _plain_nature_hand_goals(
    existing_leaves: list[ChainState],
    target_profile: SpeciesProfile,
    target_ivs: list[int | None],
    candidate_masks: Iterable[int],
    output_gender: str,
    target_alpha: bool,
    allow_ditto: bool,
    strategy: str,
    beam: int,
    preferred_ditto_ids: frozenset[str],
    *,
    mate_groups: frozenset[str] = frozenset(),
) -> list[ChainState]:
    """Build a random-nature compatible hand without consuming a nature hit.

    The current goal is intentionally a donor branch, not the final species.
    Existing same-group lines are considered first; conservative virtual
    materials supply any missing base layer.
    """
    purchase_leaves = _virtual_materials(
        target_profile,
        target_ivs,
        False,
        "",
        target_alpha,
        allow_ditto,
        existing_leaves,
    )
    pool = [state for state in existing_leaves if not state.has_nature] + purchase_leaves
    target_groups = set(_group_key(target_profile.egg_groups))
    profiles: dict[tuple[object, ...], tuple[int, SpeciesProfile]] = {}
    for state in pool:
        if is_ditto(state.species) or not target_groups & set(_group_key(state.egg_groups)):
            continue
        profile = _profile_for_hand_state(state)
        if mate_groups and not mate_groups & set(_group_key(profile.egg_groups)):
            continue
        if output_gender not in profile.allowed_genders or not {"F", "M"}.issubset(profile.allowed_genders):
            continue
        key = (profile.species_key, _group_key(profile.egg_groups))
        actual_priority = 0 if state.leaf is not None and not state.is_virtual else 1
        target_penalty = int(profile.species_key == target_profile.species_key)
        priority = actual_priority * 2 + target_penalty
        current = profiles.get(key)
        if current is None or priority < current[0]:
            profiles[key] = (priority, profile)

    ordered_profile_entries = sorted(
        profiles.values(),
        key=lambda value: (value[0], value[1].species_key, value[1].egg_groups),
    )
    # Evaluate every actual line before ranking complete hands. Alphabetical
    # profile cutoffs can discard the only bridge through a dual egg group.
    # Keep the market fallback profiles even when inventory has many species.
    actual_profiles = [entry for entry in ordered_profile_entries if entry[0] < 2]
    fallback_profiles = [entry for entry in ordered_profile_entries if entry[0] >= 2]
    goals: list[ChainState] = []
    for mask in dict.fromkeys(int(value) for value in candidate_masks if int(value)):
        useful = [
            state for state in pool
            if not state.is_virtual and state.is_alpha == target_alpha
            and state.mask and not state.mask & ~mask
            and state.effective_material_v == state.mask.bit_count()
        ]

        def opportunity(entry: tuple[int, SpeciesProfile]) -> tuple[object, ...]:
            priority, profile = entry
            groups = set(_group_key(profile.egg_groups))
            mothers = [
                state for state in useful
                if normalize_text(state.species) == profile.species_key and state.gender == "F"
            ]
            donors = [
                state for state in useful
                if (allow_ditto and is_ditto(state.species))
                or (state.gender == "M" and groups & set(_group_key(state.egg_groups)))
            ]
            # A real, directly breedable inventory pair outranks alphabetical
            # species order. Rank per IV shape, not once for all subproblems.
            direct = any(
                mother.mask | donor.mask == mask
                and (mother.mask ^ donor.mask).bit_count() == 2
                and mother.mask.bit_count() == donor.mask.bit_count() == mask.bit_count() - 1
                and not mother.used_ids & donor.used_ids
                for mother in mothers for donor in donors
            )
            return (
                not direct, not bool(mothers),
                -max((state.mask.bit_count() for state in mothers), default=0),
                -len({state.mask for state in mothers + donors}),
                priority, profile.species_key, profile.egg_groups,
            )

        selected_entries = [*sorted(actual_profiles, key=opportunity), *fallback_profiles]
        ordered_profiles = [profile for _priority, profile in selected_entries]
        for profile in ordered_profiles:
            actual = [state for state in pool if not state.is_virtual and state.is_alpha == target_alpha
                      and state.mask and not state.mask & ~mask]
            # Compare all IV splits before trimming; the market allocator's
            # first-two-candidates exit must not hide inventory-built mates.
            inventory_goals = _structured_search(
                actual, profile, mask, False, output_gender, max(4, min(beam, 12)),
                strategy, preferred_ditto_ids, exact=len(actual) <= 12, independent_hand=True,
            ) if any(normalize_text(s.species) == profile.species_key for s in actual) else []
            candidates = inventory_goals or _same_species_pyramid(
                pool,
                profile,
                mask,
                False,
                output_gender,
                max(4, min(beam, 12)),
                strategy,
                preferred_ditto_ids,
            )
            if _normalize_strategy(strategy) == "steps":
                candidates += _one_breed_market_goals(
                    actual, profile, target_ivs, mask, output_gender, target_alpha, allow_ditto,
                )
            for goal in candidates:
                # A direct inventory leaf has a known nature already and is
                # not a new gamble. Staged attempts must end in an actual egg.
                if goal.action is None or goal.is_alpha != target_alpha:
                    continue
                goal.force_gender_lock = True
                goals.append(goal)

    def rank(state: ChainState) -> tuple[object, ...]:
        ditto_penalty = int(
            bool(preferred_ditto_ids)
            and not bool(state.used_ids & preferred_ditto_ids)
        )
        target_penalty = int(normalize_text(state.species) == target_profile.species_key)
        base = _state_rank(state, strategy)
        return (ditto_penalty, base[0], base[1], target_penalty, *base[2:])

    unique: list[ChainState] = []
    seen: set[tuple[object, ...]] = set()
    for goal in sorted(goals, key=rank):
        signature = (
            _material_usage_signature(goal.used_ids),
            normalize_text(goal.species),
            goal.gender,
            goal.mask,
            goal.is_alpha,
        )
        if signature in seen:
            continue
        seen.add(signature)
        unique.append(goal)
        if len(unique) >= 12:
            break
    return unique


def _nature_floor_parents(
    leaves: list[ChainState],
    lower_state: ChainState,
    target_ivs: list[int | None],
    target_nature: str,
    floor_count: int,
    allow_ditto: bool,
    target_alpha: bool,
    strategy: str,
    regular_gender: str = "M",
) -> list[ChainState]:
    """Find or create the final low-tier desired-nature parent."""
    lower_bits = [index for index in range(6) if lower_state.mask & (1 << index)]
    floor_count = min(max(1, floor_count), len(lower_bits))
    masks = [sum(1 << stat for stat in shape) for shape in combinations(lower_bits, floor_count)]
    lower_groups = set(_group_key(lower_state.egg_groups))
    candidates: list[ChainState] = []
    for state in leaves:
        if not state.has_nature or state.mask not in masks:
            continue
        if state.effective_material_v != state.mask.bit_count():
            continue
        if target_alpha and not state.is_alpha:
            continue
        if is_ditto(state.species):
            if allow_ditto:
                candidates.append(state)
            continue
        if state.gender == regular_gender and lower_groups & set(_group_key(state.egg_groups)):
            candidates.append(state)

    # A purchased female determines the resulting donor's species/group.
    # Keep every group option: the first group may not overlap the saved body.
    groups = tuple(dict.fromkeys(lower_state.egg_groups)) or ("兼容",)
    for sequence, (mask, group) in enumerate(product(masks, groups), 1):
        ivs = [target_ivs[index] if mask & (1 << index) else None for index in range(6)]
        if not _purchase_v_allowed(ivs.count(31), target_alpha):
            continue
        monster = Monster(
            id=f"buy:nature-floor:{sequence}:{group}:{regular_gender}:{mask}",
            species=f"{group}组对性{gender_name(regular_gender)}",
            gender=regular_gender,
            nature=target_nature,
            ivs=ivs,
            egg_groups=[group],
            is_alpha=target_alpha,
            account="待采购",
            source="性格手最终保底",
            verified=True,
        )
        if _special_purchase_allowed(monster):
            candidates.append(
                ChainState(
                    species=monster.species,
                    gender=regular_gender,
                    egg_groups=(group,),
                    mask=mask,
                    has_nature=True,
                    nature=target_nature,
                    is_alpha=target_alpha,
                    used_ids=frozenset({monster.id}),
                    generation=0,
                    breeds=0,
                    braces=0,
                    everstones=0,
                    purchases=1,
                    material_v=max(2 if target_alpha else 0, mask.bit_count()),
                    breeding_species=monster.species,
                    is_virtual=True,
                    leaf=monster,
                )
            )
        if allow_ditto:
            ditto = Monster(
                id=f"buy:nature-floor:{sequence}:百变怪:N:{mask}",
                species="百变怪",
                gender="N",
                nature=target_nature,
                ivs=ivs,
                is_alpha=target_alpha,
                account="待采购",
                source="性格手最终保底",
                verified=True,
            )
            if not _special_purchase_allowed(ditto):
                continue
            candidates.append(
                ChainState(
                    species="百变怪",
                    gender="N",
                    egg_groups=(),
                    mask=mask,
                    has_nature=True,
                    nature=target_nature,
                    is_alpha=target_alpha,
                    used_ids=frozenset({ditto.id}),
                    generation=0,
                    breeds=0,
                    braces=0,
                    everstones=0,
                    purchases=1,
                    material_v=max(2 if target_alpha else 0, mask.bit_count()),
                    breeding_species="百变怪",
                    is_virtual=True,
                    leaf=ditto,
                )
            )

    candidates.sort(
        key=lambda state: (
            state.purchases,
            int(is_ditto(state.species)),
            *_state_rank(state, strategy),
        )
    )
    return candidates


def leaf_block_reason(
    monster: Monster, target_ivs: list[int | None], *, target_alpha: bool, allow_alpha_materials: bool,
    allow_ditto: bool, convert_maternal_with_ditto: bool,
    min_inventory_v: int = 0, allow_lower_ditto: bool = False,
) -> str:
    """Why an inventory record cannot become a planning leaf ("" = usable)."""
    if not monster.planner_usable:
        return "未确认，暂不可用"
    reason = ACTIVE_COSMETICS.get().block_reason(monster)
    if reason:
        return reason
    if monster.gender_unconfirmed:
        return "性别待确认"
    if monster.has_unrequested_perfect_iv(target_ivs):
        return "目标 X 项为 31 受保护"
    if monster.is_alpha != target_alpha and (target_alpha or not allow_alpha_materials):
        return "普通（头目目标不能用）" if target_alpha else "头目（未允许使用头目素材）"
    if is_ditto(monster.species) and not (allow_ditto or convert_maternal_with_ditto):
        return "百变怪（未启用百变怪）"
    if monster.v_count < min_inventory_v and not (
        allow_lower_ditto and convert_maternal_with_ditto and is_ditto(monster.species)
        and monster.v_count == min_inventory_v - 1 and monster.v_count >= (2 if monster.is_alpha else 1)
    ):
        return f"低于库存最低 {min_inventory_v}V"
    return ""


@cost_search
def find_chain_candidates(
    inventory: list[Monster],
    species: str,
    target_gender: str,
    nature_key: str,
    target_ivs: list[int | None],
    egg_groups: list[str],
    nature_label: str = "",
    max_results: int = 3,
    beam_per_signature: int = 64,
    target_allowed_genders: tuple[str, ...] | None = None,
    target_gender_species: tuple[tuple[str, str], ...] | None = None,
    target_alpha: bool = False,
    allow_ditto: bool = True,
    strategy: str = "inventory",
    target_family_species: tuple[str, ...] | None = None,
    target_goal_species: tuple[str, ...] | None = None,
    offspring_species: str = "",
    breeding_species: str = "",
    nature_strategy: str = "late",
    allow_alpha_materials: bool = False,
    intermediate_gender_strategy: str = GENDER_STRATEGY_LOCK_ALL,
    need_hidden_ability: bool = False,
    target_moves: tuple[str, ...] | list[str] | None = None,
    egg_move_donors: dict[str, tuple[str, ...]] | None = None,
    prefer_ditto: bool = False,
    convert_maternal_with_ditto: bool = False,
    preferred_material_ids: frozenset[str] = frozenset(),
    max_purchase_v: int | None = None,
    min_inventory_v: int = 0, min_purchase_v: int = 0, allow_lower_ditto: bool = False,
) -> tuple[list[ChainCandidate], list[str]]:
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
    requested_species = species.strip()
    planning_species = offspring_species.strip() or requested_species
    species_key = normalize_text(planning_species)
    family_keys = {
        normalize_text(value)
        for value in (target_family_species or (requested_species,))
        if normalize_text(value)
    }
    goal_keys = {
        normalize_text(value)
        for value in (target_goal_species or (requested_species,))
        if normalize_text(value)
    }
    target_gender = normalize_gender(target_gender)
    target_mask = sum(1 << index for index, value in enumerate(target_ivs) if value is not None)
    requested_need_nature = bool(nature_key)
    nature_strategy_key = "chain" if str(nature_strategy).strip().lower() == "chain" else "late"
    # Leaves keep their real target-nature marker even when the first planning
    # phase intentionally ignores nature and raises the IV mother first.
    need_nature = requested_need_nature
    reference_db = get_reference_database()
    try:
        required_moves = frozenset(reference_db.normalize_egg_move_selection(planning_species, target_moves))
    except ValueError as exc:
        return [], [f"遗传技能设置无效：{exc}"]
    species_db = get_species_database()
    gender_species = tuple(target_gender_species or ())

    def breeding_output_genders(monster: Monster) -> tuple[str, ...]:
        record = species_db.get(monster.species, fuzzy=True)
        return species_db.breeding_output_genders(record) if record is not None else ()

    def reusable_outside_target_line(monster: Monster) -> bool:
        gender = normalize_gender(monster.gender)
        if is_ditto(monster.species):
            return allow_ditto or convert_maternal_with_ditto
        if gender == "M":
            return True
        if gender != "F":
            return False
        output_genders = breeding_output_genders(monster)
        # Unknown imported species retain the previous permissive behavior;
        # built-in 1-649 data is strict. A female is a reusable bridge only if
        # her offspring line can actually produce a male for the target chain.
        return not output_genders or "M" in output_genders

    inferred_groups = list(egg_groups)
    if not inferred_groups:
        for monster in inventory:
            if normalize_text(monster.species) in family_keys:
                inferred_groups.extend(monster.egg_groups)
    inferred_groups = list(dict.fromkeys(group.strip() for group in inferred_groups if group.strip()))

    confirmed_inventory = [
        monster for monster in inventory
        if not leaf_block_reason(
            monster, target_ivs, target_alpha=target_alpha, allow_alpha_materials=allow_alpha_materials,
            allow_ditto=allow_ditto, convert_maternal_with_ditto=convert_maternal_with_ditto,
            min_inventory_v=min_inventory_v, allow_lower_ditto=allow_lower_ditto,
        )
    ]
    # Particles exist only on owned specimens (market leaves carry none), so a
    # target particle without a usable carrier can never be satisfied.
    missing_particles = ACTIVE_COSMETICS.get().target_particles.difference(
        *(monster.particles for monster in confirmed_inventory))
    if missing_particles:
        return [], [f"目标粒子 {particle_names(missing_particles)} 没有可参与本次规划的库存携带者，已跳过路线搜索。"]
    target_group_keys = set(_group_key(inferred_groups))
    audit_scope = [
        monster for monster in confirmed_inventory
        if (
            normalize_text(monster.species) in family_keys
            or ((allow_ditto or convert_maternal_with_ditto) and is_ditto(monster.species))
            or bool(target_group_keys & set(_group_key(monster.egg_groups)))
        )
    ]
    audit_inventory = [
        monster for monster in audit_scope
        if normalize_text(monster.species) in family_keys
        or ((allow_ditto or convert_maternal_with_ditto) and is_ditto(monster.species))
        or reusable_outside_target_line(monster)
    ]
    audit_excluded_female_only_count = sum(
        normalize_gender(monster.gender) == "F"
        and normalize_text(monster.species) not in family_keys
        and breeding_output_genders(monster) == ("F",)
        for monster in audit_scope
    )
    audit_histogram = [0] * 7
    for monster in audit_inventory:
        actual_v = sum(value == 31 for value in monster.ivs if value is not None)
        audit_histogram[max(2 if monster.is_alpha else 0, actual_v)] += 1
    audit_nature_count = sum(
        _nature_matches(nature_key, monster.nature)
        for monster in audit_inventory
    ) if need_nature else 0
    audit_target_female_count = sum(
        normalize_gender(monster.gender) == "F" and normalize_text(monster.species) in family_keys
        for monster in audit_inventory
    )
    audit_compatible_male_count = sum(
        normalize_gender(monster.gender) == "M"
        for monster in audit_inventory
    )
    audit_other_female_count = sum(
        normalize_gender(monster.gender) == "F" and normalize_text(monster.species) not in family_keys
        for monster in audit_inventory
    )
    all_leaf_states: list[ChainState] = []
    conversion_only: list[ChainState] = []
    for index, monster in enumerate(confirmed_inventory):
        mask = 0
        for stat_index, required in enumerate(target_ivs):
            if required is not None and monster.ivs[stat_index] == required:
                mask |= 1 << stat_index
        has_nature = need_nature and _nature_matches(nature_key, monster.nature)
        monster_moves = frozenset(
            reference_db.canonical_move(move, fuzzy=False) for move in monster.moves
        ) if required_moves else frozenset()
        carries_required_move = bool(required_moves & monster_moves)
        # A 0V intermediate mother can be essential to a cross-group egg
        # chain even though she does not know the requested move yet.
        can_receive_move = bool(required_moves & reference_db.inheritable_moves(monster.species))
        # An owned donor whose own form learns the move (level-up / Move
        # Reminder / Sketch / BP tutor) may be prepared in game before mating
        # (user rule). It is added below as an explicit preparation variant.
        preparable_moves = frozenset(
            move for move in required_moves - monster_moves
            if monster.species in reference_db.move_preparation_sources(move)
        ) if required_moves and not is_ditto(monster.species) else frozenset()
        monster_key = normalize_text(monster.species)
        is_target_family = monster_key in family_keys
        is_goal_form = monster_key in goal_keys
        if not is_target_family and not is_goal_form and not reusable_outside_target_line(monster):
            continue
        if not (mask or has_nature or carries_required_move or can_receive_move or preparable_moves or monster.particles or is_target_family or is_goal_form or is_ditto(monster.species)):
            continue
        state_species = planning_species if is_target_family else monster.species
        state_breeding_species = (
            breeding_species.strip() or planning_species
            if is_target_family
            else monster.species
        )
        groups = tuple(inferred_groups if is_target_family and inferred_groups else monster.egg_groups)
        if not is_target_family and not is_ditto(monster.species):
            record = species_db.get(monster.species, fuzzy=True)
            breedable = species_db.breeding_parent(record) if record else None
            offspring = species_db.breeding_offspring(record) if record else None
            if breedable is None or offspring is None:
                # Generic same-group children produced by a planner purchase
                # placeholder do not have a Pokédex species ID. Keep them as a
                # compatible breeding line so staged nature-hand replans can
                # resume after the app is closed or the gender/nature changes.
                if not (
                    monster.egg_groups
                    and (
                        monster.breeding_role == "nature_hand"
                        or monster.source.startswith("孵化方案 ")
                    )
                ):
                    continue
            else:
                state_species = offspring.display_name
                actual_parent = record if "未发现" not in record.egg_groups else breedable
                state_breeding_species = actual_parent.display_name
                groups = tuple(actual_parent.egg_groups)
        leaf_id = monster.id or f"inventory-{index}"
        state = ChainState(
            species=state_species,
            gender=normalize_gender(monster.gender),
            egg_groups=groups,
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
                0 if ACTIVE_COSMETICS.get().target_costume else sum(value == 31 for value in monster.ivs if value is not None),
            ),
            breeding_species=state_breeding_species,
            is_virtual=False,
            leaf=monster,
            has_hidden_ability=monster.has_hidden_ability,
            inherited_moves=monster_moves & required_moves,
            particles=frozenset(monster.particles),
            has_unknown_particles=monster.has_particles and not monster.particles,
            costume_id=monster_costume(monster),
            costume_lineage=(monster.costume_lineage or leaf_id) if monster.is_costume else "",
            gender_species=gender_species if is_target_family else (),
        )
        if monster.v_count < min_inventory_v:
            # Reserved Dittos must never enter a regular donor / nature pool,
            # even when general Ditto use or a preferred ID is enabled.
            conversion_only.append(state)
            continue
        all_leaf_states.append(state)
        if (
            preparable_moves and not is_target_family and not is_goal_form
            and not set(_group_key(state.egg_groups)) & target_group_keys
        ):
            # Only cross-group chain donors: the IV searches already prepare
            # same-group donors and the target line on the spot. Same used_ids
            # as the plain leaf, so a route can consume only one of the two.
            all_leaf_states.append(replace(
                state,
                inherited_moves=state.inherited_moves | preparable_moves,
                move_preparations=tuple(
                    (monster.species, move, reference_db.move_preparation_sources(move)[monster.species])
                    for move in sorted(preparable_moves)
                ),
            ))

    if book is not None:
        for state in all_leaf_states:
            book.remember(state)
    if strategy == "cost":
        all_leaf_states.sort(key=lambda state: _state_rank(state, strategy))

    # Large breeder boxes often contain dozens of mechanically identical 1V
    # materials. Keep enough interchangeable copies for a full 5V pyramid but
    # avoid making the recursive search compare hundreds of equivalent IDs.
    per_signature_limit = max(8, 2 ** max(0, target_mask.bit_count() - 1))
    pruned: list[ChainState] = []
    signature_counts: Counter[tuple[object, ...]] = Counter()
    for state in all_leaf_states:
        signature = (
            normalize_text(state.species),
            state.breeding_species,
            state.gender,
            _group_key(state.egg_groups),
            state.mask,
            state.has_nature,
            state.is_alpha,
            state.has_hidden_ability,
            state.inherited_moves,
            is_ditto(state.species),
        )
        if signature_counts[signature] >= per_signature_limit:
            continue
        signature_counts[signature] += 1
        pruned.append(state)
    all_leaf_states = pruned
    preferred_inventory_ditto_ids = (
        frozenset(
            identifier
            for state in all_leaf_states
            if state.leaf is not None and not state.is_virtual and is_ditto(state.species)
            for identifier in state.used_ids
        )
        if prefer_ditto
        else frozenset()
    )

    target_states = [state for state in all_leaf_states if normalize_text(state.species) == species_key]
    target_genderless = bool(target_states) and all(state.gender == "N" for state in target_states)
    allowed_genders = target_allowed_genders or (("N",) if target_genderless else ("F", "M"))
    target_profile = SpeciesProfile(
        planning_species,
        species_key,
        tuple(inferred_groups),
        allowed_genders == ("N",),
        allowed_genders,
        breeding_species.strip() or planning_species,
        gender_species,
    )

    # Optional one-time maternal bootstrap.  Raw Ditto leaves are removed
    # again when the global Ditto switch is off, so only the explicit
    # target-male + Ditto -> target-female action can consume one.
    actual_target_states = [
        state
        for state in all_leaf_states
        if not state.is_virtual and normalize_text(state.species) == species_key
    ]
    actual_target_females = [state for state in actual_target_states if state.gender == "F"]
    actual_target_males = [state for state in actual_target_states if state.gender == "M"]
    conversion_requested = bool(
        convert_maternal_with_ditto
        and target_profile.allowed_genders == ("F", "M")
        and actual_target_males
    )
    conversion_states: list[ChainState] = []

    def virtual_conversion_dittos(males: list[ChainState]) -> list[ChainState]:
        # Match each unmet male's actual shape. An unrelated owned Ditto is
        # not a substitute for these specs. Do not buy a finished female.
        shapes = set()
        for male in males:
            shapes.add(male.mask)
            if allow_lower_ditto and _conversion_v(male) >= 2:
                shapes.update(male.mask ^ (1 << i) for i in range(6)
                              if target_ivs[i] == 31 and male.mask & (1 << i))
        result = []
        for mask in sorted(shapes, key=lambda m: (m.bit_count(), m)):
            ivs = [target_ivs[i] if mask & (1 << i) else None for i in range(6)]
            if ivs.count(31) < (2 if target_alpha else 1):
                continue
            with_nature = requested_need_nature and nature_strategy_key == "chain"
            for lock_nature in ((False, True) if with_nature else (False,)):
                monster = Monster(
                    id=f"buy:mother-conversion:{int(lock_nature)}:百变怪:N:{mask}",
                    species="百变怪", gender="N", ivs=ivs, is_alpha=target_alpha,
                    nature=(nature_label.strip() or nature_key) if lock_nature else "",
                    account="待采购", source="仅用于百变怪转换母体", verified=True,
                )
                # A below-floor spec can be consumed only by the matching
                # one-tier pair, never by a different, equal-tier male.
                if not _special_purchase_allowed(monster, lower_ditto=allow_lower_ditto):
                    continue
                result.append(ChainState(
                    species="百变怪", gender="N", egg_groups=(), mask=mask,
                    has_nature=lock_nature, nature=monster.nature, is_alpha=target_alpha,
                    used_ids=frozenset({monster.id}), generation=0, breeds=0, braces=0,
                    everstones=0, purchases=1, material_v=mask.bit_count(),
                    breeding_species="百变怪", is_virtual=True, leaf=monster,
                ))
        return result

    if conversion_requested:
        ditto_sources = [s for s in all_leaf_states if is_ditto(s.species)] + conversion_only

        def convert(males, sources):
            return _maternal_conversion_candidates(
                males, sources, target_profile, target_mask, strategy,
                preserve_nature=requested_need_nature and nature_strategy_key == "chain",
                allow_lower_ditto=allow_lower_ditto, min_inventory_v=min_inventory_v,
                min_purchase_v=min_purchase_v,
            )

        conversion_states = convert(actual_target_males, ditto_sources)
        covered = {s.action.parent_a.used_ids for s in conversion_states}
        unmet = [s for s in actual_target_males if s.used_ids not in covered]
        if unmet:
            conversion_states.extend(convert(unmet, virtual_conversion_dittos(unmet)))
        all_leaf_states.extend(conversion_states)

    if not allow_ditto:
        # Merely enabling the one-time conversion option must never leak raw
        # Ditto leaves into unrelated donor/nature branches.
        all_leaf_states = [state for state in all_leaf_states if not is_ditto(state.species)]

    # Existing females and converted females compete on route cost. Presence
    # of a weak female must neither disable conversion nor force consumption.
    conversion_required = any(not s.purchases for s in conversion_states) and not actual_target_females

    # If neither sex of the target line exists, buying a target female is the
    # only sensible way to establish species inheritance.  Steps-first may
    # buy it near the top of the IV pyramid; inventory-first keeps the regular
    # low-tier market leaves generated later.
    if (
        target_profile.allowed_genders == ("F", "M")
        and not actual_target_females
        and not actual_target_males
        and strategy == "steps"
        and (max_purchase_v is None or max_purchase_v >= (2 if target_alpha else 1))
        and target_mask
    ):
        required_stats = [index for index in range(6) if target_mask & (1 << index)]
        useful_tier = max(2 if target_alpha else 1, min_purchase_v, len(required_stats) - 1)
        useful_tier = min(len(required_stats), useful_tier)
        if max_purchase_v is not None:
            useful_tier = min(useful_tier, max_purchase_v + sum(target_ivs[i] != 31 for i in required_stats))
        female_material_species = target_profile.breeding_species_for_gender("F")
        for sequence, shape in enumerate(combinations(required_stats, useful_tier), 1):
            mask = sum(1 << stat for stat in shape)
            ivs = [target_ivs[index] if mask & (1 << index) else None for index in range(6)]
            monster = Monster(
                id=f"buy:direct-mother:{sequence}:{planning_species}:F:{mask}",
                species=female_material_species,
                gender="F",
                ivs=ivs,
                egg_groups=list(target_profile.egg_groups),
                is_alpha=target_alpha,
                has_hidden_ability=need_hidden_ability,
                account="待采购",
                source="步骤优先直接采购目标母体",
                verified=True,
            )
            if (min_purchase_v and mask == target_mask) or not _special_purchase_allowed(monster):
                continue
            all_leaf_states.append(
                ChainState(
                    species=planning_species,
                    gender="F",
                    egg_groups=target_profile.egg_groups,
                    mask=mask,
                    has_nature=False,
                    nature="",
                    is_alpha=target_alpha,
                    used_ids=frozenset({monster.id}),
                    generation=0,
                    breeds=0,
                    braces=0,
                    everstones=0,
                    purchases=1,
                    material_v=max(2 if target_alpha else 0, mask.bit_count()),
                    breeding_species=female_material_species,
                    is_virtual=True,
                    leaf=monster,
                    has_hidden_ability=need_hidden_ability,
                    gender_species=target_profile.gender_species,
                )
            )

    all_leaf_states.extend(_egg_move_seed_states(all_leaf_states, required_moves, strategy))
    all_leaf_states.extend(_particle_seed_states(all_leaf_states, strategy))

    available_preferred_material_ids = frozenset(
        preferred_material_ids
        & frozenset(identifier for state in all_leaf_states for identifier in state.used_ids)
    )

    nature_target_key = _nature_target_signature(
        species_key,
        nature_key,
        target_ivs,
        target_alpha,
        need_hidden_ability,
        required_moves,
    )

    # Late nature planning is a persisted state machine:
    #   maternal -> gamble N-1 male -> gamble N-2 female -> guaranteed floor.
    # Incidental low-tier natures on the maternal pyramid remain ignored;
    # lower tiers are checked only after the full-IV mother has missed and the
    # user is deliberately manufacturing a nature hand.
    exact_target_count = target_mask.bit_count()
    nature_checkpoint = max(1, exact_target_count - 1)
    target_hand_groups = set(_group_key(target_profile.egg_groups))

    def is_target_compatible_hand(state: ChainState) -> bool:
        """Whether a staged nature hand can ultimately merge with the body."""
        return (
            (allow_ditto and is_ditto(state.species))
            or bool(target_hand_groups & set(_group_key(state.egg_groups)))
        )

    full_body_states = [
        state
        for state in all_leaf_states
        if (
        state.leaf is not None and not state.is_virtual
        and ACTIVE_COSMETICS.get().accepts_goal(state)
        and normalize_text(state.species) == species_key
        and state.mask & target_mask == target_mask
        and state.is_alpha == target_alpha
        and (not need_hidden_ability or state.has_hidden_ability)
        and required_moves.issubset(state.inherited_moves)
        )
    ]
    female_full_bodies = [state for state in full_body_states if state.gender == "F"]
    female_full_bodies.sort(key=lambda state: (
        not bool(state.used_ids & available_preferred_material_ids),
        not bool(state.leaf and state.leaf.breeding_target_key == nature_target_key),
    ))
    checkpoint_nature_states = [
        state
        for state in all_leaf_states
        if state.has_nature
        and state.mask.bit_count() >= nature_checkpoint
        and state.effective_material_v == state.mask.bit_count()
        and state.is_alpha == target_alpha
        and is_target_compatible_hand(state)
    ]

    upper_level = max(1, exact_target_count - 1)
    lower_level = max(1, exact_target_count - 2)

    def attempt_states(level: int, result: str, gender: str) -> list[ChainState]:
        return [
            state
            for state in all_leaf_states
            if state.leaf is not None
            and state.leaf.breeding_target_key == nature_target_key
            and state.leaf.breeding_role == "nature_hand"
            and state.leaf.nature_attempt_level == level
            and state.leaf.nature_attempt_result == result
            and state.gender == gender
            and state.mask.bit_count() == level
            and state.is_alpha == target_alpha
            and is_target_compatible_hand(state)
        ]

    failed_upper_states = attempt_states(upper_level, "miss", "M")
    failed_lower_states = attempt_states(lower_level, "miss", "F")
    hit_lower_states = attempt_states(lower_level, "hit", "F")
    available_upper_plain_states = list(failed_upper_states)
    available_upper_plain_states.extend(
        state
        for state in all_leaf_states
        if state.gender == "M"
        and not state.has_nature
        and state.mask.bit_count() == upper_level
        and state.effective_material_v == upper_level
        and state.is_alpha == target_alpha
        and is_target_compatible_hand(state)
        and state not in available_upper_plain_states
    )
    available_lower_nature_states = list(hit_lower_states)
    available_lower_nature_states.extend(
        state
        for state in all_leaf_states
        if state.gender == "F"
        and state.has_nature
        and state.mask.bit_count() == lower_level
        and state.effective_material_v == lower_level
        and state.is_alpha == target_alpha
        and is_target_compatible_hand(state)
        and state not in available_lower_nature_states
    )
    available_lower_plain_states = list(failed_lower_states)
    available_lower_plain_states.extend(
        state
        for state in all_leaf_states
        if state.gender == "F"
        and not state.has_nature
        and state.mask.bit_count() == lower_level
        and state.effective_material_v == lower_level
        and state.is_alpha == target_alpha
        and is_target_compatible_hand(state)
        and state not in available_lower_plain_states
    )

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
            and "M" in _profile_for_hand_state(lower).allowed_genders
        )

    # Existence is not feasibility: an unrelated IV shape must not advance
    # the state machine into an empty promote/guarantee phase.
    if female_full_bodies:
        available_upper_plain_states = [
            upper for upper in available_upper_plain_states
            if any(hand_can_merge_body(upper, body) for body in female_full_bodies)
        ]
        available_lower_nature_states = [
            lower for lower in available_lower_nature_states
            if any(lower_can_merge_upper(lower, upper) for upper in available_upper_plain_states)
        ]
        available_lower_plain_states = [
            lower for lower in available_lower_plain_states
            if any(lower_can_merge_upper(lower, upper) for upper in available_upper_plain_states)
        ]
    # A random hand is saved and re-selected as inventory at the next
    # checkpoint. Never manufacture one that the next search must exclude.
    # Purchased nature holders used inside a single plan obey only the
    # purchase range, not the inventory floor.
    perfect_target_mask = sum(1 << i for i, value in enumerate(target_ivs) if value == 31)
    nature_floor_level = max(2 if target_alpha else 1, exact_target_count - 3, min_purchase_v)
    upper_can_be_gambled = upper_level > nature_floor_level and upper_level >= min_inventory_v
    lower_can_be_gambled = lower_level > nature_floor_level and lower_level >= min_inventory_v
    nature_phase = ""
    nature_attempt_level = 0
    custom_goals: list[ChainState] | None = None
    staged_supported = (
        requested_need_nature
        and nature_strategy_key == "late"
        and "F" in allowed_genders
        and exact_target_count >= 3
    )

    if requested_need_nature and nature_strategy_key == "late":
        if checkpoint_nature_states or (female_full_bodies and (
            min_purchase_v >= exact_target_count or min_inventory_v > upper_level
        )):
            nature_phase = "finish"
            need_nature = True
        elif staged_supported and female_full_bodies:
            if available_upper_plain_states and available_lower_nature_states:
                nature_phase = "promote"
                need_nature = True
            elif available_upper_plain_states and upper_can_be_gambled:
                if lower_can_be_gambled and not available_lower_plain_states:
                    nature_phase = "gamble_lower"
                    nature_attempt_level = lower_level
                    need_nature = False
                else:
                    # Either the lower random hand has already missed, or the
                    # alpha/material floor has been reached. Only now may the
                    # planner buy the lowest useful desired-nature material.
                    nature_phase = "guarantee"
                    need_nature = True
            elif upper_can_be_gambled:
                nature_phase = "gamble_upper"
                nature_attempt_level = upper_level
                need_nature = False
            else:
                # Example: a 3V alpha target. Its N-1 tier is already the 2V
                # alpha floor, so manufacturing a random 2V egg is impossible
                # and wasteful; go straight to the 2V nature guarantee.
                nature_phase = "guarantee"
                need_nature = True
        elif full_body_states:
            # Male-only/genderless and very low-IV targets keep the previous
            # strict finish because they do not have a normal female spine.
            nature_phase = "finish"
            need_nature = True
        else:
            nature_phase = "maternal"
            need_nature = False
    else:
        nature_phase = "strict" if requested_need_nature else ""
        need_nature = requested_need_nature

    # During the IV-first phase the 5V/4V body is still breeding stock rather
    # than the final product. Keep it female so it can accept the later nature
    # hand; an explicit final-gender request is enforced by the next replan.
    search_target_gender = target_gender
    if nature_phase == "maternal" and "F" in allowed_genders:
        search_target_gender = "F"
    elif nature_phase == "gamble_upper":
        search_target_gender = "M"
    elif nature_phase == "gamble_lower":
        search_target_gender = "F"

    required_stats = [index for index in range(6) if target_mask & (1 << index)]
    parked_context: dict[int, tuple[ChainState, ChainState | None]] = {}
    parked_body_ids = frozenset(identifier for body in female_full_bodies for identifier in body.used_ids)
    hand_leaves = [state for state in all_leaf_states if not state.used_ids & parked_body_ids]
    if ACTIVE_COSMETICS.get().unique and female_full_bodies:
        common_body_particles = frozenset.intersection(*(body.particles for body in female_full_bodies))
        hand_leaves = [state for state in hand_leaves if not state.particles & common_body_particles]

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

    if nature_phase == "gamble_upper":
        upper_masks = [
            sum(1 << stat for stat in shape)
            for shape in combinations(required_stats, upper_level)
        ]
        custom_goals = _plain_nature_hand_goals(
            hand_leaves,
            target_profile,
            target_ivs,
            upper_masks,
            "M",
            target_alpha,
            allow_ditto,
            strategy,
            beam_per_signature,
            preferred_inventory_ditto_ids,
        )
        custom_goals = [goal for goal in custom_goals if remember_context(goal)]
    elif nature_phase == "gamble_lower":
        custom_goals = []
        seen_upper_shapes: set[tuple[object, ...]] = set()
        for upper in sorted(available_upper_plain_states, key=lambda state: (
            not bool(state.used_ids & available_preferred_material_ids), *_state_rank(state, strategy)
        )):
            shape = (upper.mask, _group_key(upper.egg_groups))
            if shape in seen_upper_shapes:
                continue
            seen_upper_shapes.add(shape)
            lower_masks = [
                sum(1 << stat for stat in shape)
                for shape in combinations(
                    [index for index in range(6) if upper.mask & (1 << index)], lower_level
                )
            ]
            lower_goals = _plain_nature_hand_goals(
                [state for state in hand_leaves if not state.used_ids & upper.used_ids],
                target_profile, target_ivs, lower_masks, "F", target_alpha,
                allow_ditto, strategy, beam_per_signature, preferred_inventory_ditto_ids,
                mate_groups=frozenset(_group_key(upper.egg_groups)),
            )
            custom_goals.extend(
                goal for goal in lower_goals
                if lower_can_merge_upper(goal, upper) and remember_context(goal, upper)
            )

    desired_final_genders = (
        (target_gender,)
        if target_gender in target_profile.allowed_genders
        else tuple(gender for gender in target_profile.allowed_genders if gender in {"F", "M"})
    ) or ("F",)

    def finish_from_lower_nature(
        lower_nature: ChainState,
        upper_plain: ChainState,
        body: ChainState,
    ) -> list[ChainState]:
        if lower_nature.gender != "F" or upper_plain.gender != "M" or body.gender != "F":
            return []
        if not set(_group_key(lower_nature.egg_groups)) & set(_group_key(upper_plain.egg_groups)):
            return []
        if lower_nature.mask & ~upper_plain.mask:
            return []
        missing_upper = [
            index
            for index in range(6)
            if upper_plain.mask & (1 << index) and not lower_nature.mask & (1 << index)
        ]
        if len(missing_upper) != 1:
            return []
        lower_profile = _profile_for_hand_state(lower_nature)
        if "M" not in lower_profile.allowed_genders:
            return []
        nature_upper = _forced_child(
            lower_nature,
            upper_plain,
            lower_profile,
            "M",
            brace_b=missing_upper[0],
            everstone_a=True,
        )
        if nature_upper is None:
            return []
        nature_upper.force_gender_lock = True
        return finish_from_nature_upper(nature_upper, body)

    def finish_from_nature_upper(
        nature_upper: ChainState,
        body: ChainState,
    ) -> list[ChainState]:
        if nature_upper.gender != "M" or body.gender != "F":
            return []
        if not set(_group_key(body.egg_groups)) & set(_group_key(nature_upper.egg_groups)):
            return []
        missing_final = [
            index
            for index in range(6)
            if target_mask & (1 << index) and not nature_upper.mask & (1 << index)
        ]
        if len(missing_final) != 1:
            return []
        roots: list[ChainState] = []
        for output_gender in desired_final_genders:
            root = _forced_child(
                body,
                nature_upper,
                target_profile,
                output_gender,
                brace_a=missing_final[0],
                everstone_b=True,
            )
            if root is not None:
                roots.append(root)
        return roots

    if nature_phase == "finish" and "F" in target_profile.allowed_genders:
        # An early male hit is a reserved finishing sire. Plan the mother
        # independently, so neither a greedy IV branch nor a purchase-shaped
        # pyramid can consume him or unnecessarily replace an owned mother.
        reserved_sires = sorted((
            state for state in checkpoint_nature_states
            if state.gender == "M" and state.preserve_nature
            and (target_mask & ~state.mask).bit_count() == 1
        ), key=lambda state: (
            not bool(state.used_ids & available_preferred_material_ids),
            *_state_rank(state, strategy),
        ))[:max_results]
        reserved_goals = []
        for sire in reserved_sires:
            sire_passes_hidden = (sire.has_hidden_ability
                                  and normalize_text(sire.species) == species_key)
            mothers, _ = find_chain_candidates(
                [monster for monster in inventory if monster.id not in sire.used_ids],
                species=requested_species, target_gender="F", nature_key="",
                target_ivs=target_ivs, egg_groups=egg_groups,
                max_results=max_results, beam_per_signature=beam_per_signature,
                target_allowed_genders=target_allowed_genders,
                target_gender_species=target_gender_species,
                target_alpha=target_alpha, allow_ditto=allow_ditto, strategy=strategy,
                target_family_species=target_family_species, target_goal_species=target_goal_species,
                offspring_species=offspring_species, breeding_species=breeding_species,
                allow_alpha_materials=allow_alpha_materials,
                intermediate_gender_strategy=intermediate_gender_strategy,
                need_hidden_ability=need_hidden_ability and not sire_passes_hidden,
                target_moves=tuple(required_moves - sire.inherited_moves),
                egg_move_donors=egg_move_donors, prefer_ditto=prefer_ditto,
                convert_maternal_with_ditto=convert_maternal_with_ditto,
                preferred_material_ids=available_preferred_material_ids - sire.used_ids,
                max_purchase_v=max_purchase_v, cost_pricing=book,
                min_inventory_v=min_inventory_v, min_purchase_v=min_purchase_v,
                allow_lower_ditto=allow_lower_ditto,
            )
            for mother in mothers:
                reserved_goals.extend(finish_from_nature_upper(sire, mother.root))
        if reserved_goals:
            custom_goals = reserved_goals

    if nature_phase == "promote":
        custom_goals = []
        for lower_nature in available_lower_nature_states:
            for upper_plain in available_upper_plain_states:
                for body in female_full_bodies:
                    custom_goals.extend(finish_from_lower_nature(lower_nature, upper_plain, body))
    elif nature_phase == "guarantee":
        custom_goals = []
        if available_upper_plain_states and lower_can_be_gambled and available_lower_plain_states:
            # Normal staged finish: N-2 female already missed, so buy only the
            # N-3 desired-nature male/Ditto, promote it twice, then finish.
            for lower_plain in available_lower_plain_states:
                lower_profile = _profile_for_hand_state(lower_plain)
                for nature_parent in _nature_floor_parents(
                    all_leaf_states,
                    lower_plain,
                    target_ivs,
                    nature_label.strip() or nature_key,
                    nature_floor_level,
                    allow_ditto,
                    target_alpha,
                    strategy,
                ):
                    if nature_parent.mask & ~lower_plain.mask:
                        continue
                    missing_lower = [
                        index
                        for index in range(6)
                        if lower_plain.mask & (1 << index) and not nature_parent.mask & (1 << index)
                    ]
                    if len(missing_lower) != 1:
                        continue
                    nature_lower = _forced_child(
                        lower_plain,
                        nature_parent,
                        lower_profile,
                        "F",
                        brace_a=missing_lower[0],
                        everstone_b=True,
                    )
                    if nature_lower is None:
                        continue
                    nature_lower.force_gender_lock = True
                    for upper_plain in available_upper_plain_states:
                        for body in female_full_bodies:
                            custom_goals.extend(finish_from_lower_nature(nature_lower, upper_plain, body))
        elif available_upper_plain_states and upper_can_be_gambled:
            # The next lower tier is already the minimum useful tier (notably
            # 4V alpha -> 3V male -> 2V floor). Buy a desired-nature female or
            # Ditto at that floor and promote directly to the saved upper hand.
            for upper_plain in available_upper_plain_states:
                upper_profile = _profile_for_hand_state(upper_plain)
                for nature_parent in _nature_floor_parents(
                    all_leaf_states,
                    upper_plain,
                    target_ivs,
                    nature_label.strip() or nature_key,
                    upper_level - 1,
                    allow_ditto,
                    target_alpha,
                    strategy,
                    regular_gender="F",
                ):
                    if nature_parent.mask & ~upper_plain.mask:
                        continue
                    missing_upper = [
                        index
                        for index in range(6)
                        if upper_plain.mask & (1 << index) and not nature_parent.mask & (1 << index)
                    ]
                    if len(missing_upper) != 1:
                        continue
                    if is_ditto(nature_parent.species):
                        nature_upper = _forced_child(
                            upper_plain,
                            nature_parent,
                            upper_profile,
                            "M",
                            brace_a=missing_upper[0],
                            everstone_b=True,
                        )
                    else:
                        nature_profile = _profile_for_hand_state(nature_parent)
                        if (
                            nature_parent.gender != "F"
                            or "M" not in nature_profile.allowed_genders
                            or not set(_group_key(nature_parent.egg_groups))
                            & set(_group_key(upper_plain.egg_groups))
                        ):
                            continue
                        nature_upper = _forced_child(
                            nature_parent,
                            upper_plain,
                            nature_profile,
                            "M",
                            brace_b=missing_upper[0],
                            everstone_a=True,
                        )
                    if nature_upper is None:
                        continue
                    nature_upper.force_gender_lock = True
                    for body in female_full_bodies:
                        custom_goals.extend(finish_from_nature_upper(nature_upper, body))
        else:
            # N-1 itself is the floor (for example a 3V alpha target). There
            # is no meaningful random-hand tier left: buy that one final
            # desired-nature male/Ditto and combine it with the finished body.
            for body in female_full_bodies:
                for nature_parent in _nature_floor_parents(
                    all_leaf_states,
                    body,
                    target_ivs,
                    nature_label.strip() or nature_key,
                    upper_level,
                    allow_ditto,
                    target_alpha,
                    strategy,
                ):
                    if nature_parent.mask & ~target_mask:
                        continue
                    missing_final = [
                        index
                        for index in range(6)
                        if target_mask & (1 << index) and not nature_parent.mask & (1 << index)
                    ]
                    if len(missing_final) != 1:
                        continue
                    if not is_ditto(nature_parent.species) and (
                        nature_parent.gender != "M"
                        or not set(_group_key(body.egg_groups)) & set(_group_key(nature_parent.egg_groups))
                    ):
                        continue
                    for output_gender in desired_final_genders:
                        root = _forced_child(
                            body,
                            nature_parent,
                            target_profile,
                            output_gender,
                            brace_a=missing_final[0],
                            everstone_b=True,
                        )
                        if root is not None:
                            custom_goals.append(root)

    existing_goals = [
        state for state in all_leaf_states
        if (state.leaf is not None or state.action is not None)
        and ACTIVE_COSMETICS.get().accepts_goal(state)
        and (
            normalize_text(state.leaf.species) in goal_keys
            if state.leaf is not None
            else normalize_text(state.species) == species_key
        )
        and state.mask & target_mask == target_mask
        and (not need_nature or state.has_nature)
        and state.is_alpha == target_alpha
        and (not search_target_gender or state.gender == search_target_gender)
        and (not need_hidden_ability or state.has_hidden_ability)
        and required_moves.issubset(state.inherited_moves)
    ]

    # A staged random-nature hand is an independent donor branch, not the final
    # product.  It must satisfy its own IV/gender/Alpha job, but it does not need
    # to carry species-line features already preserved on the completed mother.
    # Requiring HA or egg moves here incorrectly rejects every ordinary
    # same-group hand (and even the market fallback).  The promote/guarantee/
    # finish phases call ``_forced_child`` with the saved mother, then this same
    # filter validates those features on the actual merged child.
    stage_requires_final_features = nature_phase not in {"gamble_upper", "gamble_lower"}

    def feature_goals(states: list[ChainState]) -> list[ChainState]:
        return [
            state for state in states
            if (
                not stage_requires_final_features
                or (
                    (not need_hidden_ability or state.has_hidden_ability)
                    and ACTIVE_COSMETICS.get().accepts_goal(state)
                    and required_moves.issubset(state.inherited_moves)
                )
            )
        ]
    skill_goals = []
    cosmetic_goal = bool(ACTIVE_COSMETICS.get().target_particles or ACTIVE_COSMETICS.get().target_costume)
    if (required_moves or cosmetic_goal) and custom_goals is None and not existing_goals and "F" in allowed_genders:
        skill_goals = _maternal_spine_pyramid(
            all_leaf_states, target_profile, target_mask, need_nature, search_target_gender,
            max_results, strategy, preferred_inventory_ditto_ids, need_hidden_ability, required_moves,
            require_cosmetics=cosmetic_goal,
        )
        skill_goals = feature_goals([goal for goal in skill_goals if goal.is_alpha == target_alpha])
    def six_iv_goals(pool):
        if (required_moves or cosmetic_goal) and any(normalize_text(state.species) == species_key and state.existing_leaves > 0 for state in pool):
            return _maternal_spine_pyramid(
                pool, target_profile, target_mask, need_nature, search_target_gender,
                max_results, strategy, preferred_inventory_ditto_ids, need_hidden_ability, required_moves,
                require_cosmetics=cosmetic_goal,
            )
        return _canonical_six_iv_pyramid(
            pool, target_profile, target_mask, need_nature, search_target_gender,
            target_alpha, max_results, strategy, target_moves=required_moves, need_hidden_ability=need_hidden_ability,
        )

    if custom_goals is not None:
        goals = custom_goals
    elif existing_goals:
        goals = existing_goals
    elif skill_goals:
        goals = skill_goals
    elif target_mask.bit_count() == 6:
        goals = six_iv_goals(all_leaf_states)
        goals = feature_goals(goals)
        if not goals:
            purchase_leaves = _virtual_materials(
                target_profile,
                target_ivs,
                need_nature,
                nature_label.strip() or nature_key,
                target_alpha,
                allow_ditto,
                all_leaf_states,
                need_hidden_ability,
                required_moves,
                egg_move_donors,
            )
            six_pool = all_leaf_states + purchase_leaves
            six_pool.extend(_particle_seed_states(six_pool, strategy))
            goals = six_iv_goals(six_pool)
            goals = feature_goals(goals)
    else:
        goals = (
            _genderless_line_pyramid(
                all_leaf_states,
                target_profile,
                target_mask,
                need_nature,
                max_results,
                strategy,
            )
            if target_profile.genderless
            else _same_species_pyramid(
                all_leaf_states,
                target_profile,
                target_mask,
                need_nature,
                search_target_gender,
                max_results,
                strategy,
            )
        )
        goals = feature_goals([goal for goal in goals if goal.is_alpha == target_alpha])
        if not goals:
            goals = _structured_search(
                all_leaf_states,
                target_profile,
                target_mask,
                need_nature,
                search_target_gender,
                beam_per_signature,
                strategy,
                preferred_inventory_ditto_ids,
            )
            goals = feature_goals([goal for goal in goals if goal.is_alpha == target_alpha])

        if not goals:
            purchase_leaves = _virtual_materials(
                target_profile,
                target_ivs,
                need_nature,
                nature_label.strip() or nature_key,
                target_alpha,
                allow_ditto,
                all_leaf_states,
                need_hidden_ability,
                required_moves,
                egg_move_donors,
            )
            leaves_with_purchases = all_leaf_states + purchase_leaves
            leaves_with_purchases.extend(_egg_move_seed_states(leaves_with_purchases, required_moves, strategy))
            leaves_with_purchases.extend(_particle_seed_states(leaves_with_purchases, strategy))
            goals = _direct_market_complements(
                all_leaf_states,
                purchase_leaves,
                target_profile,
                target_mask,
                search_target_gender,
                target_alpha,
                strategy,
                max_results,
            ) if need_nature else []
            goals = feature_goals(goals)
            if not goals:
                goals = (
                    _genderless_line_pyramid(
                        leaves_with_purchases,
                        target_profile,
                        target_mask,
                        need_nature,
                        max_results,
                        strategy,
                    )
                    if target_profile.genderless
                    else _maternal_spine_pyramid(
                        leaves_with_purchases,
                        target_profile,
                        target_mask,
                        need_nature,
                        search_target_gender,
                        max_results,
                        strategy,
                        preferred_inventory_ditto_ids,
                        need_hidden_ability,
                        required_moves,
                        require_cosmetics=cosmetic_goal,
                    )
                )
                goals = feature_goals([goal for goal in goals if goal.is_alpha == target_alpha])
                target_group_key = set(_group_key(target_profile.egg_groups))
                has_compatible_actual = any(
                    is_ditto(state.species)
                    or (
                        normalize_text(state.species) != target_profile.species_key
                        and bool(target_group_key & set(_group_key(state.egg_groups)))
                    )
                    for state in all_leaf_states
                )
                has_compatible_market_parent = any(
                    state.is_virtual
                    and normalize_text(state.species) != target_profile.species_key
                    and (
                        is_ditto(state.species)
                        or bool(target_group_key & set(_group_key(state.egg_groups)))
                    )
                    for state in purchase_leaves
                )
                needs_structured_fallback = not goals or (
                    bool(preferred_inventory_ditto_ids)
                    and not any(
                        goal.used_ids & preferred_inventory_ditto_ids
                        for goal in goals
                    )
                )
                if needs_structured_fallback and (
                    has_compatible_actual
                    or has_compatible_market_parent
                    or target_profile.allowed_genders != ("F", "M")
                ):
                    goals.extend(_structured_search(
                        leaves_with_purchases,
                        target_profile,
                        target_mask,
                        need_nature,
                        search_target_gender,
                        beam_per_signature,
                        strategy,
                        preferred_inventory_ditto_ids,
                    ))
                    goals = feature_goals([goal for goal in goals if goal.is_alpha == target_alpha])

    if strategy == "cost" and not existing_goals and custom_goals is None:
        alternatives = _virtual_materials(
            target_profile, target_ivs, need_nature, nature_label.strip() or nature_key,
            target_alpha, allow_ditto, all_leaf_states, need_hidden_ability,
            required_moves, egg_move_donors,
        )
        priced = [state for state in alternatives if book.material_quote(book.remember(state))[0] is not None]
        if priced:
            goals.extend(_structured_search(
                all_leaf_states + priced, target_profile, target_mask, need_nature,
                search_target_gender, beam_per_signature, strategy, preferred_inventory_ditto_ids,
            ))

    has_skill_body = bool(required_moves) and any(
        not state.is_virtual and normalize_text(state.species) == target_profile.species_key
        and state.mask == target_mask for state in all_leaf_states
    )
    full_tier = min_purchase_v == target_ivs.count(31) > 0
    if (strategy in {"steps", "cost"} or has_skill_body or full_tier) and stage_requires_final_features and not existing_goals and custom_goals is None:
        goals.extend(_one_breed_market_goals(
            all_leaf_states, target_profile, target_ivs, target_mask, search_target_gender,
            target_alpha, allow_ditto, need_nature, nature_label.strip() or nature_key,
            need_hidden_ability, required_moves, egg_move_donors,
        ))
    if allow_ditto and stage_requires_final_features:
        goals.extend(_direct_ditto_complements(
            all_leaf_states,
            target_profile,
            target_mask,
            need_nature,
            search_target_gender,
            target_alpha,
            required_moves,
            need_hidden_ability,
        ))
    if full_tier:
        # The floor is not permission to skip the egg and buy a finished
        # target. Preserve the existing explicit-quote shortcut.
        goals = [goal for goal in goals if not goal.is_virtual
                 or (book and book.remember(goal)["key"] in book.prices)]
    goals = feature_goals([goal for goal in goals if goal.is_alpha == target_alpha])

    def preferred_material_penalty(state: ChainState) -> int:
        relevant_ids = state.used_ids
        if id(state) in parked_context:
            body, upper = parked_context[id(state)]
            relevant_ids |= body.used_ids | (upper.used_ids if upper else frozenset())
        return int(bool(available_preferred_material_ids) and not bool(relevant_ids & available_preferred_material_ids))

    def final_goal_rank(state: ChainState) -> tuple[object, ...]:
        base = (
            (*cost_state_rank(state, search_target_gender, intermediate_gender_strategy), state.breeds, state.purchases)
            if strategy == "cost" else _state_rank(state, strategy)
        )
        # The checkbox is an explicit request to consume an existing Ditto.
        # First choose among routes that actually use one, then optimize
        # purchases/breeds normally inside that constrained set.
        ditto_penalty = int(
            bool(preferred_inventory_ditto_ids)
            and not bool(state.used_ids & preferred_inventory_ditto_ids)
        )
        conversion_penalty = int(conversion_required and not state.maternal_conversion)
        return (conversion_penalty, preferred_material_penalty(state), ditto_penalty, *base)

    goals.sort(key=final_goal_rank)
    if goals and strategy != "cost":
        if _normalize_strategy(strategy) == "steps":
            best_quality = (
                int(conversion_required and not goals[0].maternal_conversion),
                preferred_material_penalty(goals[0]),
                int(bool(preferred_inventory_ditto_ids) and not bool(goals[0].used_ids & preferred_inventory_ditto_ids)),
                goals[0].breeds,
                goals[0].purchases,
            )
            goals = [
                goal for goal in goals
                if (
                    int(conversion_required and not goal.maternal_conversion),
                    preferred_material_penalty(goal),
                    int(bool(preferred_inventory_ditto_ids) and not bool(goal.used_ids & preferred_inventory_ditto_ids)),
                    goal.breeds,
                    goal.purchases,
                ) == best_quality
            ]
        else:
            best_quality = (
                int(conversion_required and not goals[0].maternal_conversion),
                preferred_material_penalty(goals[0]),
                int(bool(preferred_inventory_ditto_ids) and not bool(goals[0].used_ids & preferred_inventory_ditto_ids)),
                goals[0].purchases,
                goals[0].breeds,
            )
            goals = [
                goal for goal in goals
                if (
                    int(conversion_required and not goal.maternal_conversion),
                    preferred_material_penalty(goal),
                    int(bool(preferred_inventory_ditto_ids) and not bool(goal.used_ids & preferred_inventory_ditto_ids)),
                    goal.purchases,
                    goal.breeds,
                ) == best_quality
            ]
    unique: list[ChainState] = []
    seen_signatures: set[tuple[object, ...]] = set()
    for goal in goals:
        actual_ids = tuple(sorted(identifier for identifier in goal.used_ids if not identifier.startswith("buy:")))
        virtual_shapes = Counter(
            ":".join(identifier.split(":", 2)[2:])
            for identifier in goal.used_ids
            if identifier.startswith("buy:")
        )
        signature = (
            actual_ids,
            tuple(sorted(virtual_shapes.items())),
            goal.mask,
            goal.has_nature,
            goal.is_alpha,
            goal.gender,
            goal.has_hidden_ability,
            goal.inherited_moves, cosmetic_signature(goal),
        )
        if signature in seen_signatures:
            continue
        unique.append(goal)
        seen_signatures.add(signature)
        if len(unique) >= max_results:
            break

    missing = _missing_requirements(
        all_leaf_states,
        confirmed_inventory,
        requested_species,
        species_key,
        family_keys,
        (nature_label.strip() or nature_key) if need_nature else "",
        target_ivs,
        inferred_groups,
        target_alpha,
        allow_ditto,
        allow_alpha_materials,
        need_hidden_ability,
        required_moves,
    )
    if not unique and not allow_ditto and allowed_genders == ("M",):
        missing.append("该目标的当前孵化规则需要百变怪；请勾选“允许使用百变怪”")
    if not unique and not missing:
        missing.append("现有素材数量或性别/蛋组组合不足；需要补充可兼容素材，或检查库存中的性别和蛋组是否填写完整")
    candidates = [
        ChainCandidate(
            root=state,
            target_ivs=target_ivs,
            target_nature=nature_label.strip() or nature_key,
            target_gender=target_gender,
            working_gender=search_target_gender,
            target_alpha=target_alpha,
            target_species=requested_species,
            offspring_species=planning_species,
            breeding_species=breeding_species.strip() or planning_species,
            nature_strategy=nature_strategy_key,
            gender_strategy=normalize_intermediate_gender_strategy(intermediate_gender_strategy),
            inventory_pool_size=len(audit_inventory),
            inventory_iv_histogram=tuple(audit_histogram),
            inventory_nature_count=audit_nature_count,
            inventory_target_female_count=audit_target_female_count,
            inventory_compatible_male_count=audit_compatible_male_count,
            inventory_other_female_count=audit_other_female_count,
            inventory_excluded_female_only_count=audit_excluded_female_only_count,
            target_hidden_ability=need_hidden_ability,
            target_moves=tuple(sorted(required_moves)),
            nature_phase=nature_phase,
            nature_attempt_level=nature_attempt_level,
            nature_target_key=nature_target_key,
            retained_body_id=(
                parked_context[id(state)][0].leaf.id if id(state) in parked_context else ""
            ),
            retained_upper_id=(
                parked_context[id(state)][1].leaf.id
                if id(state) in parked_context and parked_context[id(state)][1] is not None else ""
            ),
        )
        for state in unique
    ]
    if candidates and candidates[0].root.purchases:
        missing = candidates[0].purchase_requirements()
    return candidates, missing


def _normalize_nature_for_chain(value: str) -> str:
    # Kept local to avoid a circular import with planner.py.
    aliases = {
        "固执": "adamant", "大胆": "bold", "勇敢": "brave", "温和": "calm", "沉着": "calm",
        "慎重": "careful", "坦率": "docile", "温顺": "gentle",
        "勤奋": "hardy", "急躁": "hasty", "淘气": "impish", "爽朗": "jolly",
        "乐天": "lax", "松懈": "lax", "孤独": "lonely", "怕寂寞": "lonely", "慢吞吞": "mild",
        "内敛": "modest", "天真": "naive", "顽皮": "naughty", "冷静": "quiet",
        "马虎": "rash", "悠闲": "relaxed", "自大": "sassy", "认真": "serious",
        "胆小": "timid", "浮躁": "quirky", "害羞": "bashful",
        "无修正": "neutral", "无修正（任一）": "neutral", "无属性增减": "neutral",
    }
    compact = normalize_text(value)
    return aliases.get(compact, compact)


def _nature_matches(target_key: str, value: str) -> bool:
    candidate_key = _normalize_nature_for_chain(value)
    if target_key == "neutral":
        return candidate_key in NEUTRAL_NATURE_KEYS
    return bool(target_key) and candidate_key == target_key


def _missing_requirements(
    leaves: list[ChainState],
    inventory: list[Monster],
    species: str,
    species_key: str,
    family_keys: set[str],
    nature_key: str,
    target_ivs: list[int | None],
    groups: list[str],
    target_alpha: bool = False,
    allow_ditto: bool = True,
    allow_alpha_materials: bool = False,
    need_hidden_ability: bool = False,
    target_moves: frozenset[str] = frozenset(),
) -> list[str]:
    missing: list[str] = []
    if not any(normalize_text(monster.species) in family_keys for monster in inventory):
        kind = "头目" if target_alpha else ("普通或头目" if allow_alpha_materials else "普通")
        missing.append(f"至少一只{kind}目标种类 {species}，用于保留子代种类")
    if not groups and not (allow_ditto and any(is_ditto(monster.species) for monster in inventory)):
        missing.append("目标种类的蛋组信息" + ("，或一只百变怪" if allow_ditto else ""))
    for index, required in enumerate(target_ivs):
        if required is not None and not any(state.mask & (1 << index) for state in leaves):
            missing.append(f"{STAT_NAMES[index]} IV={required} 的素材")
    if nature_key and not any(state.has_nature for state in leaves):
        missing.append(f"性格为 {nature_key} 的素材")
    if need_hidden_ability and not any(state.has_hidden_ability for state in leaves):
        missing.append(f"同进化线且梦特已解锁的 {species} 素材（可从头目或交易行取得）")
    for move in sorted(target_moves):
        if not any(move in state.inherited_moves for state in leaves):
            missing.append(f"携带遗传技能“{move}”的同进化线素材；可先按遗传链制作后录入库存")
    if inventory and not any(normalize_gender(monster.gender) in {"M", "F", "N"} for monster in inventory):
        missing.append("素材性别信息")
    return missing
