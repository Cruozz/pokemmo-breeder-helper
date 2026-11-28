"""Import PokeMMO's own owned-Pokémon export (设置 → 工具 → 转存可编辑资源 → 已拥有的宝可梦).

The client writes ``dump/resources/dump.zip`` containing ``data/monsters.json`` with exact game
records, so imported rows count as reviewed data rather than OCR guesses.  A PC ``slot`` is a
global index over 60-cell boxes laid out row first (10 per row): box = slot // 60 + 1 and
cell = slot % 60 + 1.  The box number is the box's original one: reordering box tabs in the game
changes the page the player sees but not the export, so ``infer_box_pages`` learns the displayed
page of each box from rows already in the inventory and ``remap_boxes`` applies the user-checked
order.  ``party`` and ``battleBox`` have no PC cell; they are only used so those monsters are not
reported as gone from the game.  The export does not name the character, so the caller chooses
the account (``suggest_account`` compares known monsters).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any
import uuid
import zipfile

from cosmetics import COSTUME_NAMES, normalize_particles, particle_names
from models import Monster
from nature_data import NATURE_BY_CHINESE, NATURE_BY_ENGLISH

BOX_SIZE = 60
SOURCE = "游戏导出：已拥有的宝可梦"
MONSTERS_ENTRY = "data/monsters.json"
PC_SECTIONS = ("pc", "accountPC")
LOOSE_SECTIONS = ("party", "battleBox")
GENDERS = {0: "M", 1: "F", -1: "N"}
NO_MONSTERS = ("没有找到已拥有的宝可梦数据。请在 PokeMMO 设置 → 工具 → 转存可编辑资源 中勾选“已拥有的宝可梦”后重新导出，"
               "再选择游戏目录下的 dump\\resources\\dump.zip。")
# Visible game facts the export overrides. Planner progress, notes and costume lineage stay local.
GAME_FIELDS = ("species", "gender", "nature", "ivs", "ability", "held_item", "moves", "egg_groups",
               "is_alpha", "has_hidden_ability", "has_particles", "particles", "is_costume", "costume_id")
FIELD_LABELS = {"species": "种类", "gender": "性别", "nature": "性格", "ivs": "个体值", "ability": "特性", "held_item": "道具",
                "moves": "技能", "egg_groups": "蛋组", "is_alpha": "头目", "has_hidden_ability": "梦特", "has_particles": "粒子",
                "particles": "粒子", "is_costume": "时装", "costume_id": "时装"}


@dataclass
class GameDump:
    path: str
    stored: list[Monster] = field(default_factory=list)
    loose: list[Monster] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class MatchedRecord:
    existing: Monster
    merged: Monster
    changes: tuple[str, ...]


@dataclass
class ImportPlan:
    account: str
    matched: list[MatchedRecord] = field(default_factory=list)
    added: list[Monster] = field(default_factory=list)
    conflicts: list[tuple[Monster, Monster]] = field(default_factory=list)
    missing: list[Monster] = field(default_factory=list)

    @property
    def updated(self) -> list[MatchedRecord]:
        return [item for item in self.matched if item.changes]

    @property
    def unchanged(self) -> list[MatchedRecord]:
        return [item for item in self.matched if not item.changes]

    def apply(self, inventory: list[Monster], *, replace_conflicts: bool = False,
              remove_missing: bool = False) -> tuple[list[Monster], list[Monster]]:
        """Return the new inventory and the rows it drops; conflicts are skipped unless replaced."""
        merged = {item.existing.id: item.merged for item in self.matched}
        removed = {item.id for item in self.missing} if remove_missing else set()
        if replace_conflicts:
            removed |= {existing.id for existing, _incoming in self.conflicts}
        result = [merged.get(item.id, item) for item in inventory if item.id not in removed]
        now = _utc_now()
        for incoming in [*self.added, *(incoming for _existing, incoming in self.conflicts if replace_conflicts)]:
            data = incoming.to_dict()
            data.update(id=str(uuid.uuid4()), account=self.account, created_at=now, updated_at=now)
            result.append(Monster.from_dict(data))
        return result, [item for item in inventory if item.id in removed]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_monsters_json(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                if MONSTERS_ENTRY not in archive.namelist():
                    raise ValueError(NO_MONSTERS)
                raw = archive.read(MONSTERS_ENTRY)
        else:
            raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, zipfile.BadZipFile) as exc:
        raise ValueError(f"无法读取游戏导出：{exc}") from exc
    if not isinstance(data, dict) or not any(name in data for name in PC_SECTIONS + LOOSE_SECTIONS):
        raise ValueError(NO_MONSTERS)
    return data


def _section(data: dict[str, Any], name: str) -> list[dict[str, Any]]:
    value = data.get(name) or []
    values = value.values() if isinstance(value, dict) else value
    return [item for item in values if isinstance(item, dict)]


def _nature(value: Any) -> str:
    # Chinese clients and mods decorate names, e.g. "◆爽朗◆(Jolly)"; the English name is the stable key.
    text = str(value or "")
    for english in re.findall(r"[A-Za-z]+", text):
        if english.lower() in NATURE_BY_ENGLISH:
            return NATURE_BY_ENGLISH[english.lower()].chinese
    return next((name for name in NATURE_BY_CHINESE if name in text), "")


def _ivs(value: Any) -> list[int | None]:
    parts = value if isinstance(value, list) else str(value or "").split("/")
    return [int(part) if str(part).strip().isdigit() else None for part in parts[:6]]


def _costume(form_name: Any) -> str:
    text = str(form_name or "").casefold()
    return next((key for key, name in COSTUME_NAMES.items() if key in text or name in text), "") if text else ""


def _cell(slot: Any) -> tuple[str, str]:
    index = int(slot)
    if index < 0:
        raise ValueError(f"仓位编号无效：{slot}")
    page, cell = divmod(index, BOX_SIZE)
    return str(page + 1), str(cell + 1)


def monster_from_game(raw: dict[str, Any], *, species_db=None, reference_db=None) -> Monster:
    if species_db is None:
        from species_data import get_species_database
        species_db = get_species_database()
    if reference_db is None:
        from reference_data import get_reference_database
        reference_db = get_reference_database()
    record = species_db.get_by_id(raw.get("species_id")) if raw.get("species_id") is not None else None
    if record is None:
        record = species_db.get(re.sub(r"\s+", "", str(raw.get("species_name") or "").split("'")[0]), fuzzy=False)
    if record is None:
        raise ValueError(f"无法识别精灵编号 {raw.get('species_id')}")
    particles = normalize_particles([
        *(str(item.get("particle_name") or "") for item in raw.get("particles") or () if isinstance(item, dict)),
        *(["shiny"] if raw.get("shiny") else ()), *(["secret_shiny"] if raw.get("secret_shiny") else ()),
    ])
    costume = _costume(raw.get("form_name"))
    moves = [reference_db.canonical_move(str(item.get("move_name") or ""), fuzzy=False)
             for item in raw.get("moves") or () if isinstance(item, dict) and str(item.get("move_name") or "").strip()]
    held_item = str(raw.get("held_item_name") or "").strip() if raw.get("held_item_id") else ""
    return Monster(
        id="", species=record.display_name, gender=GENDERS.get(raw.get("gender"), ""), nature=_nature(raw.get("nature_name")),
        ivs=_ivs(raw.get("ivs")), ability=reference_db.canonical_ability(str(raw.get("ability_name") or "")),
        held_item="" if held_item == "-" else held_item, moves=moves, egg_groups=list(record.egg_groups),
        is_alpha=bool(raw.get("alpha")), has_hidden_ability=bool(raw.get("hidden_ability")),
        has_particles=bool(particles), particles=particles, is_costume=bool(costume), costume_id=costume,
        source=SOURCE, verified=True, game_object_id=str(raw.get("object_id") or ""),
    )


def load_game_dump(path: str | Path, *, species_db=None, reference_db=None) -> GameDump:
    data = read_monsters_json(path)
    dump = GameDump(path=str(path))
    seen_objects: set[str] = set()
    seen_cells: dict[tuple[str, str], str] = {}
    for section in PC_SECTIONS + LOOSE_SECTIONS:
        for raw in _section(data, section):
            object_id = str(raw.get("object_id") or "")
            if object_id and object_id in seen_objects:
                continue  # accountPC currently repeats the character PC record for record.
            try:
                monster = monster_from_game(raw, species_db=species_db, reference_db=reference_db)
                if section in PC_SECTIONS:
                    monster.page, monster.slot = _cell(raw.get("slot"))
            except (TypeError, ValueError) as exc:
                dump.skipped.append(f"{raw.get('species_name') or '未知精灵'}：{exc}")
                continue
            if object_id:
                seen_objects.add(object_id)
            if section in LOOSE_SECTIONS:
                dump.loose.append(monster)
                continue
            cell = (monster.page, monster.slot)
            if cell in seen_cells:
                dump.skipped.append(f"{monster.species}：与{seen_cells[cell]}同在 {monster.position_label}")
                continue
            seen_cells[cell] = monster.species
            dump.stored.append(monster)
    return dump


def _ivs_agree(left: list[int | None], right: list[int | None]) -> bool:
    return all(a is None or b is None or a == b for a, b in zip(left, right))


def _same_specimen(existing: Monster, incoming: Monster) -> bool:
    if existing.game_object_id and incoming.game_object_id:
        return existing.game_object_id == incoming.game_object_id
    return existing.species == incoming.species and _ivs_agree(existing.ivs, incoming.ivs)


def _identity(monster: Monster) -> tuple | None:
    return (monster.species, tuple(monster.ivs)) if monster.species and None not in monster.ivs else None


def _unique_by_identity(items: list[Monster]) -> dict[tuple, Monster]:
    counts = Counter(_identity(item) for item in items)
    return {key: item for item in items if (key := _identity(item)) is not None and counts[key] == 1}


def suggest_account(inventory: list[Monster], dump: GameDump) -> tuple[str, int]:
    """The account holding the most monsters of the export (game id or species + complete IVs), wherever they sit."""
    objects = {item.game_object_id for item in dump.stored if item.game_object_id}
    identities = {_identity(item) for item in dump.stored} - {None}
    scores: Counter[str] = Counter(
        item.account for item in inventory
        if (item.game_object_id and item.game_object_id in objects) or _identity(item) in identities)
    return scores.most_common(1)[0] if scores else ("", 0)


def box_summary(dump: GameDump) -> list[tuple[int, int, Monster]]:
    """(export box, monster count, first monster by cell) for each box in the export."""
    boxes: dict[int, list[Monster]] = defaultdict(list)
    for item in dump.stored:
        boxes[int(item.page)].append(item)
    return [(box, len(items), min(items, key=lambda item: int(item.slot))) for box, items in sorted(boxes.items())]


def infer_box_pages(inventory: list[Monster], dump: GameDump, account: str) -> dict[int, int]:
    """Displayed page of each export box, voted by this account's rows of the same monster in the same cell."""
    own = [item for item in inventory if item.account == account and item.page.isdigit()]
    by_object = {item.game_object_id: item for item in own if item.game_object_id}
    by_identity = _unique_by_identity(own)
    votes: dict[int, Counter[int]] = defaultdict(Counter)
    for incoming in dump.stored:
        existing = by_object.get(incoming.game_object_id) or by_identity.get(_identity(incoming))
        if existing is not None and existing.slot == incoming.slot:
            votes[int(incoming.page)][int(existing.page)] += 1
    pages: dict[int, int] = {}
    for box, counter in sorted(votes.items(), key=lambda entry: -entry[1].most_common(1)[0][1]):
        page = counter.most_common(1)[0][0]
        if page not in pages.values():
            pages[box] = page
    return pages


def remap_boxes(dump: GameDump, pages: dict[int, int]) -> GameDump:
    """Copy of the export with each box moved to the page the player sees."""
    stored = [replace(item, page=str(pages.get(int(item.page), int(item.page)))) for item in dump.stored]
    return replace(dump, stored=stored)


def _describe(name: str, old: Any, new: Any) -> str:
    label = FIELD_LABELS[name]
    if name == "moves":
        removed, added = [move for move in old if move not in new], [move for move in new if move not in old]
        return f"技能 {'、'.join(removed) or '无'}→{'、'.join(added) or '无'}" if removed or added else "技能顺序"
    if name == "particles":
        return f"粒子 {particle_names(old) or '无'}→{particle_names(new) or '无'}"
    if name == "ivs":
        return "个体值 " + "/".join("x" if value is None else str(value) for value in new)
    if isinstance(new, bool):
        return f"{label}{'是' if new else '否'}"
    if isinstance(new, str):
        return f"{label} {old or '无'}→{new or '无'}"
    return label


def _merge(existing: Monster, incoming: Monster, account: str) -> MatchedRecord:
    data, facts = existing.to_dict(), incoming.to_dict()
    data.update({name: facts[name] for name in GAME_FIELDS})
    data.update(account=account, page=incoming.page, slot=incoming.slot, game_object_id=incoming.game_object_id,
                source=SOURCE, confidence=None, verified=True, usable_unreviewed=False, unreviewed_fields=[],
                gender_unconfirmed=False)
    merged = Monster.from_dict(data)
    changes = [_describe(name, getattr(existing, name), getattr(merged, name)) for name in GAME_FIELDS
               if getattr(existing, name) != getattr(merged, name)]
    if existing.account != account:
        changes.append(f"账号 {existing.account}→{account}")
    if (existing.page, existing.slot) != (merged.page, merged.slot):
        changes.append(f"仓位 {existing.position_label or '无'}→{merged.position_label}")
    if not existing.verified or existing.usable_unreviewed or existing.unreviewed_fields or existing.gender_unconfirmed:
        changes.append("核对状态")
    changes = list(dict.fromkeys(changes))
    if changes:
        merged.updated_at = _utc_now()
    return MatchedRecord(existing, merged, tuple(changes))


def plan_import(inventory: list[Monster], dump: GameDump, account: str) -> ImportPlan:
    account = account.strip() or "主账号"
    plan = ImportPlan(account)
    own = [item for item in inventory if item.account == account]
    by_object = {item.game_object_id: item for item in inventory if item.game_object_id}
    by_cell: dict[tuple[str, str], Monster] = {}
    for item in own:
        if item.page and item.slot:
            by_cell.setdefault((item.page, item.slot), item)
    pairs: dict[str, tuple[Monster, Monster]] = {}

    def claim(existing: Monster | None, incoming: Monster) -> bool:
        if existing is None or existing.id in pairs:
            return False
        pairs[existing.id] = (existing, incoming)
        return True

    # 1. Same game object (also follows monsters moved between boxes or characters).
    pending = [item for item in dump.stored if not claim(by_object.get(item.game_object_id) if item.game_object_id else None, item)]
    # 2. Same cell with the same species and compatible IVs: an earlier OCR row of this monster.
    pending = [item for item in pending
               if not ((existing := by_cell.get((item.page, item.slot))) and _same_specimen(existing, item) and claim(existing, item))]
    # 3. Rearranged inside this account: unique species + complete IVs on both sides.
    leftovers = _unique_by_identity([item for item in own if item.id not in pairs and not item.game_object_id])
    moved: set[int] = set()
    for key, incoming in _unique_by_identity(pending).items():
        existing = leftovers.get(key)
        if existing is not None and existing.gender in ("", incoming.gender) and claim(existing, incoming):
            moved.add(id(incoming))
    pending = [item for item in pending if id(item) not in moved]
    # 4. Everything else is new; an occupied cell is a conflict the user must resolve explicitly.
    for incoming in pending:
        occupant = by_cell.get((incoming.page, incoming.slot))
        if occupant is not None and occupant.id not in pairs:
            plan.conflicts.append((occupant, incoming))
        else:
            plan.added.append(incoming)
    plan.matched = [_merge(existing, incoming, account) for existing, incoming in pairs.values()]
    occupied = {existing.id for existing, _incoming in plan.conflicts}
    loose_objects = {item.game_object_id for item in dump.loose if item.game_object_id}
    loose_identities = {_identity(item) for item in dump.loose} - {None}
    plan.missing = [item for item in own if item.id not in pairs and item.id not in occupied
                    and not (item.game_object_id and item.game_object_id in loose_objects)
                    and _identity(item) not in loose_identities]
    return plan
