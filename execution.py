from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from chain_planner import ChainCandidate, ChainState, child_gender_policy, gender_name, is_ditto, normalize_text
from models import Monster, normalize_gender
from cosmetics import monster_costume, particle_names
from species_data import get_species_database, normalize_breedable_egg_group


def cosmetic_text(monster: Monster) -> str:
    return " · ".join(part for part in (
        "时装" if monster.is_costume else "",
        particle_names(monster.particles) if monster.particles else "带粒子" if monster.has_particles else "",
    ) if part)


def is_virtual_species_placeholder(species: str) -> bool:
    """True when ``species`` is a generic egg-group purchase placeholder, not a real Pokédex species."""
    text = (species or "").strip()
    if not text or is_ditto(text):
        return False
    if get_species_database().get(text, fuzzy=False) is not None:
        return False
    return ("兼容" in text) or ("对性" in text) or text.endswith("素材")


def validate_cosmetic_inputs(plan, step, parents) -> None:
    """Refuse to consume a donor whose rare attributes changed after planning."""
    def identity(monster):
        return (monster.has_particles or bool(monster.particles), frozenset(monster.particles),
                monster.is_costume, monster_costume(monster),
                (monster.costume_lineage or monster.id) if monster.is_costume else "")
    expected = dict(plan.materials)
    expected.update({item.child.id: item.child.to_dict() for item in plan.steps})
    for parent in parents:
        if parent.id.startswith("buy:"):
            continue
        snapshot = expected.get(parent.id)
        if snapshot is not None and identity(parent) != identity(Monster.from_dict(snapshot)):
            raise ValueError("父母的粒子或时装登记已改变，请按最新库存重新规划后再核销。")


@dataclass
class ExecutionStep:
    number: int
    parent_a_id: str
    parent_b_id: str
    parent_a_label: str
    parent_b_label: str
    child: Monster
    item_a: str = ""
    item_b: str = ""
    completed: bool = False
    planned_gender: str = ""
    gender_policy: str = "locked"
    gender_override: str = ""
    in_progress: bool = False
    # "maternal" follows the saved checkpoint; "nature_hand" is an
    # intentional lower-tier gamble; "ignore" never prompts for nature.
    nature_check_role: str = ""
    preparations: list[dict[str, str]] = field(default_factory=list)

    @property
    def requires_purchase(self) -> bool:
        return self.parent_a_id.startswith("buy:") or self.parent_b_id.startswith("buy:")

    @property
    def uses_everstone(self) -> bool:
        return "不变之石" in {self.item_a, self.item_b}

    @property
    def effective_gender_policy(self) -> str:
        if self.gender_override == "random":
            return "random"
        if self.gender_override in {"F", "M"}:
            return "locked"
        return self.gender_policy

    @property
    def expected_gender(self) -> str:
        if self.gender_override in {"F", "M"}:
            return self.gender_override
        return self.planned_gender or self.child.gender

    @property
    def gender_instruction(self) -> str:
        policy = self.effective_gender_policy
        if policy == "irrelevant":
            return "本路线无需确认性别；下一步与百变怪孵化"
        if policy == "random":
            return "不锁性别；记录实际结果，符合原计划则继续"
        if policy == "fixed":
            return f"固定{gender_name(self.expected_gender)}"
        return f"锁定{gender_name(self.expected_gender)}"

    @property
    def outcome_changes_plan(self) -> bool:
        return self.effective_gender_policy == "random" or (
            self.gender_override in {"F", "M"}
            and self.gender_override != self.planned_gender
        )

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["child"] = self.child.to_dict()
        return value

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ExecutionStep":
        return cls(
            number=int(value["number"]),
            parent_a_id=str(value["parent_a_id"]),
            parent_b_id=str(value["parent_b_id"]),
            parent_a_label=str(value.get("parent_a_label", "")),
            parent_b_label=str(value.get("parent_b_label", "")),
            child=Monster.from_dict(value["child"]),
            item_a=str(value.get("item_a", "")),
            item_b=str(value.get("item_b", "")),
            completed=bool(value.get("completed", False)),
            planned_gender=str(value.get("planned_gender", value.get("child", {}).get("gender", ""))),
            gender_policy=str(value.get("gender_policy", "locked")),
            gender_override=str(value.get("gender_override", "")),
            in_progress=bool(value.get("in_progress", False)),
            nature_check_role=str(value.get("nature_check_role", "")),
            preparations=[{str(key): str(part) for key, part in item.items()}
                          for item in value.get("preparations", []) if isinstance(item, dict)],
        )


@dataclass
class ExecutionPlan:
    id: str
    target_species: str
    steps: list[ExecutionStep] = field(default_factory=list)
    purchase_requirements: list[str] = field(default_factory=list)
    target_nature: str = ""
    adaptive_nature: bool = False
    target_iv_count: int = 0
    target_gender: str = ""
    gender_strategy: str = "lock_all"
    nature_phase: str = ""
    nature_target_key: str = ""
    nature_attempt_level: int = 0
    candidate_snapshot: dict[str, Any] = field(default_factory=dict)
    materials: dict[str, dict[str, Any]] = field(default_factory=dict)
    needs_replan: bool = False
    replan_reason: str = ""
    planning_options: dict[str, Any] = field(default_factory=dict)
    # Zero retains legacy N-1 prompts. New plans wait for the completed mother.
    maternal_nature_min_ivs: int = 0
    target_egg_group: str = ""
    allow_cross_group: bool = True

    def final_target_monster(self) -> Monster:
        from planner import parse_iv_requirements
        snapshot, options = self.candidate_snapshot, self.planning_options
        raw_ivs = snapshot.get("target_ivs")
        if raw_ivs:
            target_ivs = [v if v is None else int(v) for v in raw_ivs[:6]]
        elif options.get("ivs"):
            target_ivs = parse_iv_requirements("/".join(str(x) for x in options.get("ivs")))
        else:
            target_ivs = [None] * 6
        return Monster(
            id=f"target-{self.id}",
            species=self.target_species,
            gender=self.target_gender,
            nature=self.target_nature,
            ivs=target_ivs,
            egg_groups=[self.target_egg_group] if self.target_egg_group else [],
            is_alpha=bool(snapshot.get("target_alpha", options.get("target_alpha", False))),
            has_hidden_ability=bool(snapshot.get("target_hidden_ability", options.get("need_hidden_ability", False))),
            moves=list(snapshot.get("target_moves") or options.get("target_moves") or ()),
            has_particles=bool(options.get("target_particles")) and options.get("particle_mode") == "target",
            particles=list(options.get("target_particles") or ()) if options.get("particle_mode") == "target" else [],
            is_costume=bool(options.get("target_costume")),
            costume_lineage=str(options.get("costume_lineage") or ""),
        )

    def meets_final_target(self, child: Monster) -> bool:
        """Shared final-product verification used by both desktop and Android."""
        from planner import nature_matches, normalize_nature
        if self.nature_phase in {"gamble_upper", "gamble_lower"}:
            return False
        target = self.final_target_monster()
        database = get_species_database()
        if self.target_egg_group:
            from egg_group_planner import goal_species_allowed
            if is_virtual_species_placeholder(child.species):
                return False
            species_match = goal_species_allowed(
                child.species, child.egg_groups, self.target_egg_group, self.target_gender
            )
        else:
            record = database.get(target.species, fuzzy=False)
            source = database.get(child.species, fuzzy=False)
            species_match = child.species == target.species or bool(
                record and source and source.id in {item.id for item in database.ancestry(record)}
            )
        return bool(
            species_match
            and all(required is None or actual == required for actual, required in zip(child.ivs, target.ivs))
            and sum(value is not None for value in child.ivs) >= self.required_iv_count
            and (not target.nature or nature_matches(normalize_nature(target.nature), child.nature))
            and (not target.gender or child.gender == target.gender)
            and child.is_alpha == target.is_alpha
            and (not target.has_hidden_ability or child.has_hidden_ability)
            and set(target.moves).issubset(child.moves)
            and self.meets_cosmetic_target(child)
        )

    def _maternal_parent_id(self, step: ExecutionStep) -> str:
        """Return the parent ID whose species determines ``step.child.species``."""
        known = {key: Monster.from_dict(val) for key, val in self.materials.items()}
        known.update({s.child.id: s.child for s in self.steps})
        pa = known.get(step.parent_a_id)
        pb = known.get(step.parent_b_id)
        if pa is not None and is_ditto(pa.species):
            return step.parent_b_id
        if pb is not None and is_ditto(pb.species):
            return step.parent_a_id
        if pa is not None and normalize_gender(pa.gender) == "F":
            return step.parent_a_id
        if pb is not None and normalize_gender(pb.gender) == "F":
            return step.parent_b_id
        return step.parent_a_id

    def virtual_mother_steps(self) -> list[ExecutionStep]:
        """Incomplete root steps where a purchased virtual mother introduces a placeholder species."""
        producers = self._producer_by_child_id()
        result: list[ExecutionStep] = []
        for step in self.steps:
            if step.completed or not is_virtual_species_placeholder(step.child.species):
                continue
            mat_id = self._maternal_parent_id(step)
            if mat_id.startswith("buy:") and mat_id not in producers:
                result.append(step)
        return result

    def _maternal_descendant_steps(self, start_step_number: int) -> list[ExecutionStep]:
        """Return ``start_step`` and every downstream step that inherits its maternal species."""
        by_num = {s.number: s for s in self.steps}
        start = by_num.get(start_step_number)
        if start is None:
            return []
        chain = [start]
        tracked_ids = {start.child.id}
        changed = True
        while changed:
            changed = False
            for step in self.steps:
                if step in chain:
                    continue
                if self._maternal_parent_id(step) in tracked_ids:
                    chain.append(step)
                    tracked_ids.add(step.child.id)
                    changed = True
        return chain

    def valid_mother_species_for_step(self, step_number: int) -> list[dict[str, Any]]:
        """List legal Pokédex species for a purchased mother at ``step_number``, recommended first."""
        from egg_group_planner import species_breeding_info
        chain = self._maternal_descendant_steps(step_number)
        if not chain:
            return []
        start = chain[0]
        known = {key: Monster.from_dict(val) for key, val in self.materials.items()}
        known.update({s.child.id: s.child for s in self.steps})

        required_groups: set[str] = set()
        reaches_final = any(self.is_final_step(s) for s in chain)
        if reaches_final and self.target_egg_group:
            tg = normalize_breedable_egg_group(self.target_egg_group)
            if tg:
                required_groups.add(normalize_text(tg))
        for g in start.child.egg_groups:
            ng = normalize_breedable_egg_group(g)
            if ng:
                required_groups.add(normalize_text(ng))

        mate_group_sets: list[set[str]] = []
        required_genders: set[str] = {"F"}
        for s in chain:
            g = normalize_gender(s.expected_gender or s.child.gender)
            if g in {"F", "M"}:
                required_genders.add(g)
            mat_id = self._maternal_parent_id(s)
            other_id = s.parent_b_id if mat_id == s.parent_a_id else s.parent_a_id
            other = known.get(other_id)
            if other is not None and not is_ditto(other.species) and other.egg_groups:
                og = {normalize_text(x) for x in other.egg_groups if normalize_text(x)}
                if og:
                    mate_group_sets.append(og)
        if reaches_final and self.target_egg_group and normalize_gender(self.target_gender) != "F":
            required_genders.add("M")

        db = get_species_database()
        seen_offspring: set[int] = set()
        options: list[tuple[tuple[int, int, int, int], dict[str, Any]]] = []
        for record in db.records:
            if "未发现" in record.egg_groups or is_ditto(record.display_name):
                continue
            if db.requires_incense_for_target(record):
                continue
            info = species_breeding_info(record.display_name, record.egg_groups)
            if info is None or info.output_genders == ("N",):
                continue
            off_rec = db.get(info.offspring_species, fuzzy=False)
            off_id = off_rec.id if off_rec else record.id
            if off_id in seen_offspring:
                continue
            group_keys = {normalize_text(g) for g in info.egg_groups}
            if required_groups and not required_groups.issubset(group_keys):
                continue
            if not all(group_keys & mset for mset in mate_group_sets):
                continue
            if not required_genders.issubset(set(info.output_genders)):
                continue
            seen_offspring.add(off_id)
            is_standard_ratio = info.female_percent in {50.0, 100.0}
            ratio_text = (
                "固定雌性" if info.output_genders == ("F",)
                else f"雌性 {info.female_percent:g}%" if info.female_percent is not None
                else "无性别"
            )
            hints = [ratio_text]
            if info.needs_baby_evolution:
                hints.append(f"需先进化为{info.breeding_species}再继续孵")
            if is_standard_ratio and not info.needs_baby_evolution:
                hints.insert(0, "推荐")
            elif not is_standard_ratio:
                hints.append("特殊性别比，锁性费可能较高")
            rank_key = (
                0 if is_standard_ratio else 1,
                1 if info.needs_baby_evolution else 0,
                0 if len(info.egg_groups) == 1 else 1,
                off_id,
            )
            options.append((
                rank_key,
                {
                    "id": off_id,
                    "species": info.breeding_species,
                    "offspring": info.offspring_species,
                    "egg_groups": list(info.egg_groups),
                    "female_percent": info.female_percent,
                    "needs_baby_evolution": info.needs_baby_evolution,
                    "hint": " · ".join(hints),
                },
            ))
        options.sort(key=lambda item: item[0])
        return [item[1] for item in options]

    def assign_purchased_mother_species(
        self,
        step_number: int,
        actual_species: str,
        price_book=None,
    ) -> dict[str, Any]:
        """Bind a real Pokédex species to a purchased virtual mother, propagate & revalidate."""
        from egg_group_planner import species_breeding_info
        db = get_species_database()
        record = db.get(actual_species, fuzzy=False)
        if record is None or is_ditto(record.display_name):
            raise ValueError(f"「{actual_species}」不是有效的可繁殖宝可梦名称。")
        valid = self.valid_mother_species_for_step(step_number)
        valid_names = {item["species"] for item in valid} | {item["offspring"] for item in valid}
        info = species_breeding_info(record.display_name, record.egg_groups)
        if info is None or (
            record.display_name not in valid_names
            and info.offspring_species not in valid_names
            and info.breeding_species not in valid_names
        ):
            raise ValueError(
                f"「{record.display_name}」不满足本条母线的蛋组或子代性别要求（可能蛋组不匹配，或为纯母/无性别导致后续无法产出所需性别）。"
            )
        chain = self._maternal_descendant_steps(step_number)
        start = chain[0]
        mat_id = self._maternal_parent_id(start)
        warnings: list[str] = []
        if info.female_percent is not None and info.female_percent not in {0.0, 50.0, 100.0}:
            warnings.append(
                f"{info.offspring_species} 雌性比例为 {info.female_percent:g}%，锁性费用与常规 50/50 不同，请核对成本与报价。"
            )
        if info.needs_baby_evolution and len(chain) > 1:
            warnings.append(
                f"{info.offspring_species} 为宝宝形态，中间代再次参与孵化前需先进化为 {info.breeding_species}。"
            )

        # 1) Update purchased mother record in materials & labels
        old_label = start.parent_a_label if mat_id == start.parent_a_id else start.parent_b_label
        if mat_id in self.materials:
            mat_dict = dict(self.materials[mat_id])
            old_species = str(mat_dict.get("species", ""))
            mat_dict["species"] = info.breeding_species
            mat_dict["egg_groups"] = list(info.egg_groups)
            self.materials[mat_id] = mat_dict
            new_label = old_label.replace(old_species, info.breeding_species, 1) if old_species else old_label
            if mat_id == start.parent_a_id:
                start.parent_a_label = new_label
            else:
                start.parent_b_label = new_label
            self.purchase_requirements = [
                new_label if (req == old_label or req.startswith(old_label + "（")) else req
                for req in self.purchase_requirements
            ]

        # 2) Propagate concrete offspring species along the maternal spine
        chain_child_ids = {s.child.id for s in chain}
        for s in chain:
            old_child_species = s.child.species
            out_gender = normalize_gender(s.expected_gender or s.child.gender)
            out_species = dict(info.gender_species).get(out_gender, info.offspring_species) if info.gender_species else info.offspring_species
            s.child.species = out_species
            s.child.egg_groups = list(info.egg_groups)
            if info.output_genders != ("F", "M") and not info.gender_species:
                s.gender_policy = "fixed"
            if info.needs_baby_evolution and not self.is_final_step(s):
                evo_note = f"再次参与孵化前需进化为 {info.breeding_species}"
                if evo_note not in s.child.notes:
                    s.child.notes = "；".join(part for part in (s.child.notes, evo_note) if part)
            # Update downstream parent label references
            for other in self.steps:
                if other.parent_a_id == s.child.id and old_child_species:
                    other.parent_a_label = other.parent_a_label.replace(old_child_species, out_species, 1)
                if other.parent_b_id == s.child.id and old_child_species:
                    other.parent_b_label = other.parent_b_label.replace(old_child_species, out_species, 1)

        # 3) Synchronize candidate_snapshot ChainState tree and recompute cost summary
        cost_summary = ""
        if self.candidate_snapshot:
            try:
                cand = ChainCandidate.from_dict(self.candidate_snapshot)

                def patch_state(node: ChainState) -> bool:
                    if node.action is None:
                        if node.leaf is not None and node.leaf.id == mat_id:
                            node.species = info.offspring_species
                            node.breeding_species = info.breeding_species
                            node.egg_groups = info.egg_groups
                            node.gender_species = info.gender_species
                            node.leaf.species = info.breeding_species
                            node.leaf.egg_groups = list(info.egg_groups)
                            return True
                        return False
                    pa = node.action.parent_a
                    pb = node.action.parent_b
                    hit_a = patch_state(pa)
                    hit_b = patch_state(pb)
                    maternal_hit = (
                        (hit_a and (is_ditto(pb.species) or pa.gender == "F"))
                        or (hit_b and (is_ditto(pa.species) or pb.gender == "F"))
                    )
                    if maternal_hit:
                        node.species = info.offspring_species
                        node.breeding_species = info.breeding_species
                        node.egg_groups = info.egg_groups
                        node.gender_species = info.gender_species
                        return True
                    return False

                if patch_state(cand.root):
                    if any(self.is_final_step(s) for s in chain):
                        cand.offspring_species = cand.root.output_species
                        cand.breeding_species = info.breeding_species
                    self.candidate_snapshot = cand.to_dict()
                book = price_book if price_book is not None else None
                if book is not None:
                    cost_summary = book.report(
                        cand.root,
                        cand.working_gender or cand.target_gender,
                        cand.gender_strategy,
                        target_egg_group=cand.target_egg_group,
                    ).summary()
                else:
                    cost_summary = cand.cost_report().summary()
            except Exception:
                pass
        return {
            "ok": True,
            "species": info.breeding_species,
            "offspring": info.offspring_species,
            "warnings": warnings,
            "cost_summary": cost_summary,
            "updated_steps": [s.number for s in chain],
        }

    def meets_cosmetic_target(self, child: Monster) -> bool:
        options = self.planning_options
        required = set(options.get("target_particles") or ()) if options.get("particle_mode") == "target" else set()
        return required.issubset(child.particles) and (
            not options.get("target_costume") or (child.is_costume and
                (not options.get("costume_lineage") or child.costume_lineage == options["costume_lineage"]))
        )

    @property
    def required_iv_count(self) -> int:
        if self.target_iv_count > 0:
            return self.target_iv_count
        return max(
            (sum(value is not None for value in step.child.ivs) for step in self.steps),
            default=0,
        )

    @property
    def nature_check_min_ivs(self) -> int:
        count = self.required_iv_count
        return self.maternal_nature_min_ivs or (max(1, count - 1) if count else 0)

    def should_check_nature(self, step: ExecutionStep) -> bool:
        """Apply phase-aware nature prompts.

        New maternal routes wait for full target IVs; legacy snapshots retain
        N-1. A staged nature-hand node deliberately overrides the threshold
        after the finished mother has already missed its desired nature.
        """
        if step.nature_check_role == "ignore":
            return False
        if step.nature_check_role == "nature_hand":
            return bool(self.adaptive_nature and self.target_nature and not step.uses_everstone)
        if step.nature_check_role == "maternal":
            return bool(
                self.adaptive_nature
                and self.target_nature
                and not step.uses_everstone
                and self.nature_check_min_ivs
                and sum(value is not None for value in step.child.ivs) >= self.nature_check_min_ivs
            )
        # Legacy plans saved before per-node roles retain the old behavior.
        return bool(
            self.adaptive_nature
            and self.target_nature
            and not step.uses_everstone
            and self.nature_check_min_ivs
            and sum(value is not None for value in step.child.ivs) >= self.nature_check_min_ivs
        )

    def can_record_early_nature(self, step: ExecutionStep) -> bool:
        """An optional observation, independent of the planned maternal checkpoint."""
        return bool(
            self.adaptive_nature and self.target_nature and not step.uses_everstone
            and not step.completed and not self.should_check_nature(step)
            and self.required_iv_count >= 3
            and sum(value is not None for value in step.child.ivs) >= self.required_iv_count - 1
            and step.child.gender in {"F", "M"}
        )

    def _producer_by_child_id(self) -> dict[str, ExecutionStep]:
        return {step.child.id: step for step in self.steps}

    def lock_known_counterparts(self, inventory) -> None:
        """Upgrade legacy random policies when the actual mate already exists."""
        known = {monster.id: monster for monster in inventory}
        known.update({s.child.id: s.child for s in self.steps if s.completed})
        for step in self.steps:
            if step.completed or step.gender_override or step.gender_policy != "random":
                continue
            for consumer in self.steps:
                ids = (consumer.parent_a_id, consumer.parent_b_id)
                if step.child.id not in ids:
                    continue
                mate = known.get(ids[1] if ids[0] == step.child.id else ids[0])
                if (mate and normalize_text(mate.species) not in {"百变怪", "ditto"}
                        and not mate.gender_unconfirmed and mate.gender in {"F", "M"}
                        and step.expected_gender in {"F", "M"} and mate.gender != step.expected_gender):
                    step.gender_policy = "locked"

    def dependencies_completed(self, step: ExecutionStep) -> bool:
        producers = self._producer_by_child_id()
        return all(
            parent_id not in producers or producers[parent_id].completed
            for parent_id in (step.parent_a_id, step.parent_b_id)
        )

    def is_step_ready(self, step: ExecutionStep) -> bool:
        return bool(
            not self.needs_replan
            and
            step in self.steps
            and not step.completed
            and self.dependencies_completed(step)
        )

    def is_final_step(self, step: ExecutionStep) -> bool:
        """Whether this child is the root result and feeds no later step."""
        return bool(
            step in self.steps
            and not any(
                step.child.id in (other.parent_a_id, other.parent_b_id)
                for other in self.steps
                if other is not step
            )
        )

    @property
    def frontier_steps(self) -> list[ExecutionStep]:
        """Incomplete nodes whose direct child dependencies are complete."""
        return [
            step
            for step in self.steps
            if not step.completed and self.dependencies_completed(step)
        ]

    @property
    def ready_steps(self) -> list[ExecutionStep]:
        """All sibling branches that can be executed now, in display order."""
        return [] if self.needs_replan else list(self.frontier_steps)

    @property
    def next_actionable_step(self) -> ExecutionStep | None:
        return next(iter(self.ready_steps), None)

    @property
    def next_step(self) -> ExecutionStep | None:
        return next(iter(self.frontier_steps), None) or next(
            (step for step in self.steps if not step.completed),
            None,
        )

    @property
    def completed(self) -> bool:
        return bool(self.steps) and self.next_step is None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 8,
            "id": self.id,
            "target_species": self.target_species,
            "steps": [step.to_dict() for step in self.steps],
            "purchase_requirements": list(self.purchase_requirements),
            "target_nature": self.target_nature,
            "adaptive_nature": self.adaptive_nature,
            "target_iv_count": self.target_iv_count,
            "target_gender": self.target_gender,
            "gender_strategy": self.gender_strategy,
            "nature_phase": self.nature_phase,
            "nature_target_key": self.nature_target_key,
            "nature_attempt_level": self.nature_attempt_level,
            "candidate_snapshot": self.candidate_snapshot,
            "materials": self.materials,
            "needs_replan": self.needs_replan,
            "replan_reason": self.replan_reason,
            "planning_options": self.planning_options,
            "maternal_nature_min_ivs": self.maternal_nature_min_ivs,
            "target_egg_group": self.target_egg_group,
            "allow_cross_group": self.allow_cross_group,
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ExecutionPlan":
        return cls(
            id=str(value["id"]),
            target_species=str(value.get("target_species", "")),
            steps=[ExecutionStep.from_dict(item) for item in value.get("steps", []) if isinstance(item, dict)],
            purchase_requirements=[str(item) for item in value.get("purchase_requirements", [])],
            target_nature=str(value.get("target_nature", "")),
            adaptive_nature=bool(value.get("adaptive_nature", False)),
            target_iv_count=int(value.get("target_iv_count", 0) or 0),
            target_gender=str(value.get("target_gender", "")),
            gender_strategy=str(value.get("gender_strategy", "lock_all")),
            nature_phase=str(value.get("nature_phase", "")),
            nature_target_key=str(value.get("nature_target_key", "")),
            nature_attempt_level=int(value.get("nature_attempt_level", 0) or 0),
            candidate_snapshot=dict(value.get("candidate_snapshot") or value.get("_candidate_snapshot") or {}),
            materials=dict(value.get("materials") or {}),
            needs_replan=bool(value.get("needs_replan", False)),
            replan_reason=str(value.get("replan_reason", "")),
            planning_options=dict(value.get("planning_options") or {}),
            maternal_nature_min_ivs=int(value.get("maternal_nature_min_ivs", 0) or 0),
            target_egg_group=str(value.get("target_egg_group", "")),
            allow_cross_group=bool(value.get("allow_cross_group", True)),
        )

    def status_text(self) -> str:
        if self.needs_replan:
            return f"执行已暂停：{self.replan_reason}。已完成子代和历史保留；请生成建议并确认后再启用。"
        step = self.next_step
        if step is None:
            return "方案已经全部执行完成。"
        ready = self.ready_steps
        if len(ready) > 1:
            numbers = "、".join(str(value.number) for value in ready)
            purchase_steps = [value for value in ready if value.requires_purchase]
            progressing = [value for value in ready if value.in_progress]
            progress_note = (
                f"\n已标记孵化中：步骤 {'、'.join(str(value.number) for value in progressing)}；"
                "该标记只作备忘，不会核销素材或解锁上层。"
                if progressing
                else ""
            )
            random_note = (
                "\n其中包含不锁性别节点；完成时记录实际性别，符合原计划则继续。"
                if any(value.effective_gender_policy == "random" for value in ready)
                else ""
            )
            purchase_note = (
                f"\n步骤 {'、'.join(str(value.number) for value in purchase_steps)} 含交易行素材；"
                "购买后可直接确认完成，无需 OCR 扫描入库。"
                if purchase_steps
                else ""
            )
            return (
                f"当前有 {len(ready)} 个可并行执行节点：步骤 {numbers}。\n"
                "它们互不依赖，可按任意顺序完成；直接勾选思维导图中的对应节点即可核销。"
                f"{progress_note}"
                f"{random_note}"
                f"{purchase_note}"
            )
        items = "、".join(item for item in (step.item_a, step.item_b) if item) or "无锁定道具"
        note = f"\n注意：{step.child.notes}" if step.child.notes else ""
        nature_note = ""
        if self.should_check_nature(step):
            if step.nature_check_role == "nature_hand":
                nature_note = (
                    f"\n主动赌性格手：本步必须记录是否爆出 {self.target_nature}；"
                    "未命中才会进入下一档或最终保底。"
                )
            else:
                nature_note = f"\n性格机会：本步未锁性格；孵出后请记录是否爆出 {self.target_nature}。"
        progress_note = (
            "\n当前已标记为“孵化中”；这只是备忘，不会提前核销素材。"
            if step.in_progress
            else ""
        )
        purchase_note = (
            "\n交易行素材：请先按规划购买；无需扫描入库，确认本步完成时会直接视为已使用。"
            if step.requires_purchase
            else ""
        )
        return (
            f"下一步 {step.number}/{len(self.steps)}：\n"
            f"父母 A：{step.parent_a_label}\n"
            f"父母 B：{step.parent_b_label}\n"
            f"道具：{items}\n"
            f"子代性别：{step.gender_instruction}\n"
            f"完成后得到：{'头目' if step.child.is_alpha else '普通'} "
            f"{step.child.species} {step.child.iv_string}{purchase_note}{progress_note}{nature_note}{note}"
        )


def _leaf_label(state: ChainState) -> str:
    if state.leaf is None:
        return "未知素材"
    monster = state.leaf
    account = monster.account or "账号未记录"
    suffix = f"（{account} {monster.position_label}）" if monster.position_label else f"（{account} · 未定位）"
    prefix = "需补充" if state.is_virtual else "库存"
    return (
        f"{prefix} {'头目' if monster.is_alpha else '普通'} {monster.species} "
        f"{monster.gender or '性别未知'} {monster.iv_string}{suffix}"
        + (f" · {cosmetic_text(monster)}" if cosmetic_text(monster) else "")
    )


def build_execution_plan(candidate: ChainCandidate) -> ExecutionPlan:
    plan_id = str(uuid.uuid4())
    steps: list[ExecutionStep] = []
    purchase_requirements: list[str] = []
    refs: dict[int, tuple[str, str]] = {}
    account_by_id: dict[str, str] = {}
    materials: dict[str, dict[str, Any]] = {}

    def emit(state: ChainState, sibling: ChainState | None = None) -> tuple[str, str]:
        cached = refs.get(id(state))
        if cached is not None:
            return cached
        if state.action is None:
            if state.leaf is None:
                raise ValueError("孵化树叶节点缺少素材记录。")
            label = _leaf_label(state)
            if state.is_virtual:
                req_label = label
                if (
                    candidate.target_egg_group
                    and state.gender == "F"
                    and is_virtual_species_placeholder(state.leaf.species)
                ):
                    req_label += (
                        "（需选合法母体：仅限双性物种，建议 50/50 性别比、非宝宝形态）"
                        if normalize_gender(candidate.target_gender) != "F"
                        else "（需选合法母体：建议 50/50 性别比、非宝宝形态）"
                    )
                purchase_requirements.append(req_label)
            result = (state.leaf.id, label)
            account_by_id[state.leaf.id] = state.leaf.account
            materials[state.leaf.id] = state.leaf.to_dict()
            refs[id(state)] = result
            return result

        parent_specs = [
            (state.action.parent_a, state.action.item_a),
            (state.action.parent_b, state.action.item_b),
        ]
        parent_specs.sort(
            key=lambda pair: (
                pair[0].purchases > 0,
                pair[0].purchases,
                -pair[0].inventory_breeds,
                pair[0].breeds,
            )
        )
        (parent_a_state, item_a), (parent_b_state, item_b) = parent_specs
        parent_a_id, parent_a_label = emit(parent_a_state, parent_b_state)
        parent_b_id, parent_b_label = emit(parent_b_state, parent_a_state)
        number = len(steps) + 1
        child_id = f"plan-{plan_id}-step-{number}"
        parent_accounts = {
            account_by_id[parent_id]
            for parent_id in (parent_a_id, parent_b_id)
            if parent_id in account_by_id
            and not parent_id.startswith("buy:")
            and account_by_id[parent_id] not in {"", "待采购", "待确认"}
        }
        child_account = next(iter(parent_accounts)) if len(parent_accounts) == 1 else "待确认"
        child_ivs = [
            candidate.target_ivs[index] if state.mask & (1 << index) else None
            for index in range(6)
        ]
        state_iv_count = sum(value is not None for value in child_ivs)
        nature_check_role = "ignore"
        if candidate.target_nature and candidate.nature_strategy == "late":
            if (
                candidate.nature_phase == "maternal"
                and normalize_text(state.species) == normalize_text(candidate.offspring_species)
                and state.gender == "F"
                and state_iv_count >= sum(value is not None for value in candidate.target_ivs)
                and "不变之石" not in {item_a, item_b}
            ):
                nature_check_role = "maternal"
            elif (
                candidate.nature_phase in {"gamble_upper", "gamble_lower"}
                and state is candidate.root
                and "不变之石" not in {item_a, item_b}
            ):
                nature_check_role = "nature_hand"
        notes = [f"由方案步骤 {number} 生成"]
        if state.costume_id:
            notes.append("保留时装母系")
        if state.particles:
            notes.append("粒子：" + particle_names(sorted(state.particles)))
        if state.action is not None and any(
            normalize_text(parent.species) in {"百变怪", "ditto"}
            for parent in (state.action.parent_a, state.action.parent_b)
        ) and state.maternal_conversion:
            notes.append("使用百变怪将目标公体转换为母体主线")
        is_final_step = state is candidate.root
        output_species = state.output_species
        if nature_check_role == "nature_hand":
            notes.append(
                f"主动赌性格手：{state_iv_count} 项精确，孵出后确认是否为 {candidate.target_nature}"
            )
        elif is_final_step and candidate.nature_phase == "maternal":
            notes.append("母体主线：确认性格后决定是否制作性格手")
        elif is_final_step and candidate.final_evolution_from(output_species, state.gender):
            notes.append(f"孵化后需进化为最终目标 {candidate.target_species}")
        elif not is_final_step:
            next_breeding_species = state.breeding_species or candidate.breeding_species
            if next_breeding_species and next_breeding_species != output_species:
                notes.append(f"再次参与孵化前需进化为 {next_breeding_species}")
        child = Monster(
            id=child_id,
            species=output_species,
            gender=state.gender,
            nature=state.nature if state.has_nature else "",
            ivs=child_ivs,
            egg_groups=list(state.egg_groups),
            is_alpha=state.is_alpha,
            has_hidden_ability=state.has_hidden_ability,
            has_particles=bool(state.particles) or state.has_unknown_particles,
            particles=sorted(state.particles),
            is_costume=bool(state.costume_id),
            costume_id=state.costume_id,
            costume_lineage=state.costume_lineage,
            moves=sorted(state.inherited_moves - {move for _species, move, _method in state.move_preparations}),
            account=child_account,
            source=f"孵化方案 {plan_id} 步骤 {number}",
            verified=True,
            notes="；".join(notes),
            breeding_target_key=candidate.nature_target_key if nature_check_role != "ignore" else "",
            breeding_role="nature_hand" if nature_check_role == "nature_hand" else (
                "maternal" if nature_check_role == "maternal" else ""
            ),
            nature_attempt_level=state_iv_count if nature_check_role != "ignore" else 0,
        )
        step = ExecutionStep(
            number=number,
            parent_a_id=parent_a_id,
            parent_b_id=parent_b_id,
            parent_a_label=parent_a_label,
            parent_b_label=parent_b_label,
            child=child,
            item_a=item_a,
            item_b=item_b,
            planned_gender=state.gender,
            gender_policy=child_gender_policy(
                state,
                candidate.root,
                candidate.working_gender or candidate.target_gender,
                candidate.gender_strategy,
                sibling,
                target_egg_group=candidate.target_egg_group,
            ),
            nature_check_role=nature_check_role,
            preparations=[dict(parent_id=identifier, species=species, move=move, method=method)
                          for parent, identifier in ((parent_a_state, parent_a_id), (parent_b_state, parent_b_id))
                          for species, move, method in parent.move_preparations],
        )
        steps.append(step)
        account_by_id[child_id] = child_account
        result = (
            child_id,
            f"步骤 {number} 的子代 {child.species} {child.gender} {child.iv_string}"
            + (f"（{child.notes}）" if len(notes) > 1 else ""),
        )
        refs[id(state)] = result
        return result

    emit(candidate.root)
    return ExecutionPlan(
        id=plan_id,
        target_species=candidate.target_species or candidate.root.output_species,
        steps=steps,
        purchase_requirements=list(dict.fromkeys(purchase_requirements)),
        target_nature=candidate.target_nature,
        adaptive_nature=bool(candidate.target_nature and candidate.nature_strategy == "late"),
        target_iv_count=sum(value is not None for value in candidate.target_ivs),
        target_gender=candidate.target_gender,
        gender_strategy=candidate.gender_strategy,
        nature_phase=candidate.nature_phase,
        nature_target_key=candidate.nature_target_key,
        nature_attempt_level=candidate.nature_attempt_level,
        candidate_snapshot=candidate.to_dict(),
        planning_options=dict(candidate.cosmetic_options),
        materials=materials,
        maternal_nature_min_ivs=sum(value is not None for value in candidate.target_ivs),
        target_egg_group=candidate.target_egg_group,
        allow_cross_group=candidate.allow_cross_group,
    )
