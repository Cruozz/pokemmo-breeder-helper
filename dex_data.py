"""Read-only helpers for the pixel Pokédex, horde and EV pages (no UI imports).

Everything here is derived from the bundled ``guide.json.gz`` snapshot plus PokeAPI
names; nothing infers game mechanics the snapshot does not state.  PokeMMO has no
Fairy type and Steel still resists Ghost and Dark, so matchups use the Gen 2–5 chart.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import re

from guide_data import PERIOD_KEYS, REGIONS, SEASONS, STAT_LABELS, TYPE_LABELS, Encounter, GuideDatabase, ev_values
from species_data import get_species_database, resource_path

TYPE_KEYS = tuple(key for key in TYPE_LABELS if key != "FAIRY")
ALL_SEASONS = SEASONS[1:]
ALL_PERIODS = tuple(PERIOD_KEYS)
ALL_CONDITIONS = frozenset((season, period) for season in ALL_SEASONS for period in ALL_PERIODS)
GENERATIONS = (
    ("第1世代 · 关都", 1, 151),
    ("第2世代 · 城都", 152, 251),
    ("第3世代 · 丰缘", 252, 386),
    ("第4世代 · 神奥", 387, 493),
    ("第5世代 · 合众", 494, 649),
)
MOVE_METHODS = (("level", "升级"), ("遗传", "遗传"), ("教学", "教学"), ("TM??", "学习器"))
# Card colours shared by the Windows pages (qt_ui/dex_widgets.py) and the Android reference pages.
TYPE_COLORS = {
    "NORMAL": "#A8A878", "FIRE": "#F08030", "WATER": "#6890F0", "ELECTRIC": "#F8D030", "GRASS": "#78C850",
    "ICE": "#98D8D8", "FIGHTING": "#C03028", "POISON": "#A040A0", "GROUND": "#E0C068", "FLYING": "#A890F0",
    "PSYCHIC": "#F85888", "BUG": "#A8B820", "ROCK": "#B8A038", "GHOST": "#705898", "DRAGON": "#7038F8",
    "DARK": "#705848", "STEEL": "#B8B8D0", "FAIRY": "#EE99AC",
}
STAT_COLORS = {"hp": "#FF5959", "attack": "#F5AC78", "defense": "#FAE078",
               "sp_attack": "#9DB7F5", "sp_defense": "#A7DB8D", "speed": "#FA92B2"}
REGION_COLORS = {"关都": "#EE786B", "城都": "#D99A50", "丰缘": "#7ACB67", "神奥": "#9B8BE9", "合众": "#55B7C7"}
PERIOD_COLORS = {"清晨": "#F8A858", "白天": "#F8D030", "夜晚": "#6870C8"}
SEASON_COLORS = {"春": "#F890B8", "夏": "#78C850", "秋": "#E08838", "冬": "#78A8E8"}
METHOD_COLORS = {
    "草地": "#78C850", "深草丛": "#4E9A3A", "山洞": "#B8A070", "内部": "#C8B090", "水面": "#6890F0",
    "破旧钓竿": "#58A8C0", "好钓竿": "#58A8C0", "厉害钓竿": "#3888A8", "钓鱼": "#58A8C0", "岩石": "#A0A0A8",
    "头锤": "#C08850", "影子": "#7868A0", "卷尘地面": "#D8B868", "甜甜香气": "#F890B8", "甜甜蜜树": "#F890B8",
}
GENDER_COLORS = ("#4078C8", "#E8458B")

_CHART = {
    "NORMAL": {"ROCK": .5, "GHOST": 0, "STEEL": .5},
    "FIRE": {"FIRE": .5, "WATER": .5, "GRASS": 2, "ICE": 2, "BUG": 2, "ROCK": .5, "DRAGON": .5, "STEEL": 2},
    "WATER": {"FIRE": 2, "WATER": .5, "GRASS": .5, "GROUND": 2, "ROCK": 2, "DRAGON": .5},
    "ELECTRIC": {"WATER": 2, "ELECTRIC": .5, "GRASS": .5, "GROUND": 0, "FLYING": 2, "DRAGON": .5},
    "GRASS": {"FIRE": .5, "WATER": 2, "GRASS": .5, "POISON": .5, "GROUND": 2, "FLYING": .5, "BUG": .5,
              "ROCK": 2, "DRAGON": .5, "STEEL": .5},
    "ICE": {"FIRE": .5, "WATER": .5, "GRASS": 2, "ICE": .5, "GROUND": 2, "FLYING": 2, "DRAGON": 2, "STEEL": .5},
    "FIGHTING": {"NORMAL": 2, "ICE": 2, "POISON": .5, "FLYING": .5, "PSYCHIC": .5, "BUG": .5, "ROCK": 2,
                 "GHOST": 0, "DARK": 2, "STEEL": 2},
    "POISON": {"GRASS": 2, "POISON": .5, "GROUND": .5, "ROCK": .5, "GHOST": .5, "STEEL": 0},
    "GROUND": {"FIRE": 2, "ELECTRIC": 2, "GRASS": .5, "POISON": 2, "FLYING": 0, "BUG": .5, "ROCK": 2, "STEEL": 2},
    "FLYING": {"ELECTRIC": .5, "GRASS": 2, "FIGHTING": 2, "BUG": 2, "ROCK": .5, "STEEL": .5},
    "PSYCHIC": {"FIGHTING": 2, "POISON": 2, "PSYCHIC": .5, "DARK": 0, "STEEL": .5},
    "BUG": {"FIRE": .5, "GRASS": 2, "FIGHTING": .5, "POISON": .5, "FLYING": .5, "PSYCHIC": 2, "GHOST": .5,
            "DARK": 2, "STEEL": .5},
    "ROCK": {"FIRE": 2, "ICE": 2, "FIGHTING": .5, "GROUND": .5, "FLYING": 2, "BUG": 2, "STEEL": .5},
    "GHOST": {"NORMAL": 0, "PSYCHIC": 2, "GHOST": 2, "DARK": .5, "STEEL": .5},
    "DRAGON": {"DRAGON": 2, "STEEL": .5},
    "DARK": {"FIGHTING": .5, "PSYCHIC": 2, "GHOST": 2, "DARK": .5, "STEEL": .5},
    "STEEL": {"FIRE": .5, "WATER": .5, "ELECTRIC": .5, "ICE": 2, "ROCK": 2, "STEEL": .5},
}
_TRADE_PARTNER = {589: 616, 617: 588}  # evolved species -> the species it must be traded for
_LOCATION_EVOLUTION = {"LEVEL_LOCATION_1": "在特殊磁场升级", "LEVEL_LOCATION_2": "在青苔岩旁升级", "LEVEL_LOCATION_3": "在冰岩旁升级"}


def species_types(record: dict) -> tuple[str, ...]:
    """Source records repeat a single type (e.g. FIRE/FIRE); keep each type once."""
    return tuple(dict.fromkeys(record.get("types", ())))


def type_label(key: str) -> str:
    return TYPE_LABELS.get(key, key)


def damage_multipliers(types: tuple[str, ...]) -> dict[str, float]:
    result = {}
    for attacker in TYPE_KEYS:
        value = 1.0
        for defender in types:
            value *= _CHART[attacker].get(defender, 1)
        result[attacker] = value
    return result


def matchup_groups(types: tuple[str, ...]) -> list[tuple[float, tuple[str, ...]]]:
    """Attacking types grouped by multiplier against this typing, strongest first, neutral omitted."""
    grouped = {}
    for attacker, value in damage_multipliers(types).items():
        if value != 1:
            grouped.setdefault(value, []).append(attacker)
    return [(value, tuple(grouped[value])) for value in sorted(grouped, reverse=True)]


def multiplier_text(value: float) -> str:
    return {4: "×4", 2: "×2", .5: "×½", .25: "×¼", 0: "×0"}.get(value, f"×{value:g}")


def gender_split(ratio: int) -> tuple[float, float] | None:
    """(male %, female %) from the 0–255 female ratio; None when genderless."""
    if ratio == 255:
        return None
    if ratio == 254:
        return 0.0, 100.0
    if ratio == 0:
        return 100.0, 0.0
    female = round((ratio + 1) / 256 * 100, 1)
    return round(100 - female, 1), female


def english_name(species_id: int) -> str:
    record = get_species_database().get_by_id(species_id)
    if record is None:
        return ""
    return next((name for name in record.names if re.fullmatch(r"[A-Z][A-Za-z .'\-♀♂é:]*", name)), "")


@lru_cache(maxsize=1)
def _move_names() -> dict[int, str]:
    payload = json.loads(resource_path("data", "moves.json").read_text(encoding="utf-8"))
    names = {}
    for move in payload["moves"]:
        chinese = next((name for name in move["names"] if re.search(r"[\u3400-\u9fff]", name)), "")
        names[int(move["id"])] = chinese or move["names"][-1]
    return names


def evolution_condition(evolution: dict, database: GuideDatabase | None = None) -> str:
    kind, value, item = evolution.get("type", ""), evolution.get("val"), evolution.get("item_name", "")
    level = f"Lv.{value}" if value else "升级"
    if kind in _LOCATION_EVOLUTION:
        return _LOCATION_EVOLUTION[kind]
    if kind == "TRADE_FOR_OPPOSITE":
        partner = database.by_id.get(_TRADE_PARTNER.get(evolution.get("id"), 0)) if database else None
        return f"与{partner['name']}交换" if partner else "与特定精灵交换"
    if kind == "LEVEL_WITH_SKILL":
        return f"学会{_move_names().get(int(value or 0), '指定招式')}后升级"
    if kind == "LEVEL_WITH_MONSTER":
        partner = database.by_id.get(int(value or 0)) if database else None
        return f"队伍有{partner['name']}时升级" if partner else "队伍有指定精灵时升级"
    return {
        "LEVEL": level,
        "ITEM": f"使用{item}",
        "TRADE": "通信交换",
        "TRADE_WITH_ITEM": f"携带{item}交换",
        "HAPPINESS": "亲密度高时升级",
        "HAPPINESS_DAY": "白天亲密度高时升级",
        "HAPPINESS_NIGHT": "夜晚亲密度高时升级",
        "LEVEL_ITEM_DAY": f"白天携带{item}升级",
        "LEVEL_ITEM_NIGHT": f"夜晚携带{item}升级",
        "LEVEL_FEMALE": f"♀ {level}",
        "LEVEL_MALE": f"♂ {level}",
        "ITEM_FEMALE": f"♀ 使用{item}",
        "ITEM_MALE": f"♂ 使用{item}",
        "ATK_GREATER_THAN_DEF": f"{level} 攻击>防御",
        "ATK_LESS_THAN_DEF": f"{level} 攻击<防御",
        "ATK_EQUAL_TO_DEF": f"{level} 攻击=防御",
        "PERSONALITY_HIGH": f"{level}（随机）",
        "PERSONALITY_LOW": f"{level}（随机）",
        "ALLOW_MONSTER_CREATION": level,
        "CREATE_EXTRA_MONSTER": f"{level} 队伍有空位",
        "MAX_BEAUTY": f"美丽度≥{value}时升级" if value else "美丽度高时升级",
    }.get(kind, kind or "条件未标注")


@dataclass(frozen=True)
class EvolutionNode:
    species_id: int
    name: str
    condition: str
    children: tuple["EvolutionNode", ...] = ()

    def stages(self) -> list[list["EvolutionNode"]]:
        stages, current = [], [self]
        while current:
            stages.append(current)
            current = [child for node in current for child in node.children]
        return stages


def evolution_tree(database: GuideDatabase, species_id: int) -> EvolutionNode | None:
    if species_id not in database.by_id:
        return None
    parents = {}
    for record in database.species:
        for evolution in record["evolutions"]:
            parents.setdefault(evolution["id"], (record["id"], evolution))
    root, seen = species_id, {species_id}
    while root in parents and parents[root][0] not in seen:
        root = parents[root][0]
        seen.add(root)

    def build(identifier: int, condition: str, visited: frozenset) -> EvolutionNode:
        record = database.by_id[identifier]
        children = tuple(
            build(evolution["id"], evolution_condition(evolution, database), visited | {identifier})
            for evolution in sorted(record["evolutions"], key=lambda value: value["id"])
            if evolution["id"] in database.by_id and evolution["id"] not in visited
        )
        return EvolutionNode(identifier, record["name"], condition, children)

    return build(root, "", frozenset())


def learnset(record: dict) -> dict[str, list[tuple[int | None, str]]]:
    """Moves grouped by learn method; anything outside the four main methods goes to 其他."""
    grouped: dict[str, list[tuple[int | None, str]]] = {label: [] for _key, label in MOVE_METHODS}
    grouped["其他"] = []
    labels = dict(MOVE_METHODS)
    seen = set()
    for move in record.get("moves", ()):
        label = labels.get(move.get("type"), "其他")
        level = move.get("level") if label == "升级" else None
        key = (label, level, move["name"])
        if key not in seen:
            seen.add(key)
            grouped[label].append((level, move["name"]))
    grouped["升级"].sort(key=lambda value: (value[0] or 0))
    return grouped


def row_conditions(row: Encounter) -> frozenset[tuple[str, str]]:
    seasons = ALL_SEASONS if row.season == "任意" else (row.season,)
    periods = tuple(period for period, _chance in row.chances) or ALL_PERIODS
    return frozenset((season, period) for season in seasons for period in periods)


def condition_summary(conditions) -> str:
    conditions = frozenset(conditions)
    if not conditions:
        return "无"
    seasons = [season for season in ALL_SEASONS if any(pair[0] == season for pair in conditions)]
    periods = [period for period in ALL_PERIODS if any(pair[1] == period for pair in conditions)]
    if conditions == frozenset((s, p) for s in seasons for p in periods):
        season_text = "全年" if len(seasons) == 4 else "/".join(seasons)
        period_text = "全天" if len(periods) == 3 else "/".join(periods)
        return f"{season_text} · {period_text}"
    parts = []
    for season in seasons:
        own = [period for period in ALL_PERIODS if (season, period) in conditions]
        parts.append(season + ("全天" if len(own) == 3 else "/".join(own)))
    return "；".join(parts)


_REGION_ORDER = {name: index for index, name in enumerate(REGIONS[1:])}


def place_key(spot) -> tuple:
    """Game region order, then natural route order (2号 before 10号), then method."""
    parts = [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", spot.location)]
    return _REGION_ORDER.get(spot.region, len(_REGION_ORDER)), parts, spot.method


def level_text(rows) -> str:
    low, high = min(row.min_level for row in rows), max(row.max_level for row in rows)
    return f"Lv.{low}" if low == high else f"Lv.{low}–{high}"


@dataclass(frozen=True)
class SpotMember:
    species_id: int
    name: str
    quantities: tuple[int, ...]
    level: str
    conditions: frozenset
    highlighted: bool = False


@dataclass(frozen=True)
class HordeSpot:
    key: tuple
    region: str
    location: str
    method: str
    members: tuple[SpotMember, ...]

    @property
    def conditions(self) -> frozenset:
        return frozenset().union(*(member.conditions for member in self.members))

    @property
    def quantities(self) -> tuple[int, ...]:
        return tuple(sorted({size for member in self.members for size in member.quantities}))


def _members(rows, highlighted: set[int] = frozenset()) -> tuple[SpotMember, ...]:
    grouped = {}
    for row in rows:
        grouped.setdefault(row.species_id, []).append(row)
    return tuple(
        SpotMember(species_id, items[0].name, tuple(sorted({row.quantity for row in items})), level_text(items),
                   frozenset().union(*(row_conditions(row) for row in items)), species_id in highlighted)
        for species_id, items in sorted(grouped.items())
    )


def horde_spots(database: GuideDatabase, query: str = "", **filters) -> list[HordeSpot]:
    """Horde locations matching the filters; members list every horde there, not only the searched one."""
    matched = database.find_encounters(query, **filters)
    points = {row.point_key for row in matched}
    highlighted = {row.species_id for row in matched} if query.strip() else set()
    pool = matched if not query.strip() else [row for row in database.find_encounters("", **filters) if row.point_key in points]
    by_point = {}
    for row in pool:
        by_point.setdefault(row.point_key, []).append(row)
    spots = [HordeSpot(key, rows[0].region, rows[0].location, rows[0].method, _members(rows, highlighted))
             for key, rows in by_point.items()]
    spots.sort(key=place_key)
    return spots


def horde_companions(database: GuideDatabase, row: Encounter) -> tuple[int, ...]:
    """Other species whose hordes share this point at any of the row's season/time conditions."""
    others = set()
    for season, period in row_conditions(row):
        others |= database.horde_pools.get((row.point_key, season, period), set())
    others.discard(row.species_id)
    return tuple(sorted(others))


@dataclass(frozen=True)
class SpeciesHordeSpot:
    key: tuple
    region: str
    location: str
    method: str
    quantities: tuple[int, ...]
    level: str
    conditions: frozenset
    companions: tuple[int, ...]


def species_horde_spots(database: GuideDatabase, species_id: int, **filters) -> list[SpeciesHordeSpot]:
    rows = database.find_encounters(species_id=species_id, **filters)
    grouped = {}
    for row in rows:
        grouped.setdefault(row.point_key, []).append(row)
    result = []
    for key, items in grouped.items():
        companions = sorted(set().union(*(horde_companions(database, row) for row in items)))
        result.append(SpeciesHordeSpot(key, items[0].region, items[0].location, items[0].method,
                                       tuple(sorted({row.quantity for row in items})), level_text(items),
                                       frozenset().union(*(row_conditions(row) for row in items)), tuple(companions)))
    result.sort(key=place_key)
    return result


@dataclass(frozen=True)
class EffortMember:
    species_id: int
    name: str
    quantities: tuple[int, ...]
    level: str
    each: int

    @property
    def totals(self) -> tuple[int, ...]:
        return tuple(self.each * size for size in self.quantities)


@dataclass(frozen=True)
class EffortSpot:
    key: tuple
    region: str
    location: str
    method: str
    stat: str
    conditions: frozenset
    members: tuple[EffortMember, ...]

    @property
    def best(self) -> int:
        return max(total for member in self.members for total in member.totals)

    @property
    def lowest(self) -> int:
        return min(total for member in self.members for total in member.totals)


def effort_spots(database: GuideDatabase, stat: str, query: str = "", *, region: str = "全部地区",
                 season: str = "全部季节", period: str = "全部时段", quantity: str = "全部群怪") -> list[EffortSpot]:
    """Horde points where every horde at a season/time yields only ``stat``.

    Purity comes from ``GuideDatabase.pure_effort_conditions`` (all horde sizes and
    species count), so name and size filters never hide a competing EV stat.
    """
    conditions_by_point: dict[tuple, set] = {}
    for key, spot_season, spot_period in database.pure_effort_conditions:
        if region != "全部地区" and key[0] != region:
            continue
        if season != "全部季节" and spot_season != season or period != "全部时段" and spot_period != period:
            continue
        identifier = next(iter(database.horde_pools[(key, spot_season, spot_period)]))
        if not ev_values(database.by_id[identifier]).get(stat):
            continue
        conditions_by_point.setdefault(key, set()).add((spot_season, spot_period))
    rows_by_point: dict[tuple, list] = {}
    for row in database.hordes:
        if row.point_key in conditions_by_point and (quantity == "全部群怪" or row.quantity == int(quantity[0])):
            if row_conditions(row) & conditions_by_point[row.point_key]:
                rows_by_point.setdefault(row.point_key, []).append(row)
    tokens = [token for token in query.replace("、", " ").casefold().split() if token]
    spots = []
    for key, rows in rows_by_point.items():
        names = "".join(database.search_names[row.species_id] for row in rows) + "".join(rows[0].location.casefold().split())
        if any("".join(token.split()) not in names for token in tokens):
            continue
        grouped = {}
        for row in rows:
            grouped.setdefault(row.species_id, []).append(row)
        members = tuple(
            EffortMember(identifier, items[0].name, tuple(sorted({row.quantity for row in items})), level_text(items),
                         ev_values(database.by_id[identifier])[stat])
            for identifier, items in sorted(grouped.items())
        )
        spots.append(EffortSpot(key, rows[0].region, rows[0].location, rows[0].method, stat,
                                frozenset(conditions_by_point[key]), members))
    spots.sort(key=lambda spot: (-spot.best, -spot.lowest, *place_key(spot)))
    return spots


def stat_key(label: str) -> str:
    return next(key for key, value in STAT_LABELS.items() if value == label)
