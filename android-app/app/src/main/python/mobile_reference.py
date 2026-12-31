"""JSON bridge for the Android 资料 pages (精灵图鉴 / 群怪分布 / 努力值).

Mirrors the Windows pages in qt_ui/guide_workspace.py: the same guide.json.gz snapshot, filters,
pure-EV rules and season/time conditions from guide_data and dex_data, with the same card colours.
Conditions are [season, period] pairs; the app marks them against the current game clock.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

import dex_data
from dex_data import (ALL_PERIODS, ALL_SEASONS, GENERATIONS, METHOD_COLORS, REGION_COLORS, STAT_COLORS, TYPE_COLORS,
                      TYPE_KEYS, row_conditions, species_types, type_label)
from guide_data import PERIOD_KEYS, REGIONS, SEASONS, STAT_LABELS, ev_values, get_guide_database, group_hordes

GREY = "#A8A8B0"
YELLOW = "#F8C030"
INK = "#283040"
QUANTITIES = ("全部群怪", "3只", "5只")
SORTS = ("图鉴编号", "种族值合计", *STAT_LABELS.values())


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _db():
    return get_guide_database()


def _chip(text: str, color: str, ink: str | None = None) -> dict:
    return {"text": text, "color": color, **({"ink": ink} if ink else {})}


def _type_chips(record: dict) -> list[dict]:
    return [_chip(type_label(key), TYPE_COLORS.get(key, GREY)) for key in species_types(record)]


def _tone(record: dict) -> str:
    types = species_types(record)
    return TYPE_COLORS.get(types[0], TYPE_COLORS["NORMAL"]) if types else TYPE_COLORS["NORMAL"]


def _ev_chips(record: dict, quantity: int = 1) -> list[dict]:
    return [_chip(f"{STAT_LABELS[key]} +{value * quantity}", STAT_COLORS[key]) for key, value in ev_values(record).items() if value]


def _quantity_text(quantities) -> str:
    sizes = [size for size in quantities if size > 1]
    return ("×" + "/".join(str(size) for size in sizes)) if sizes else "单只"


def _conditions(conditions) -> list[list[str]]:
    conditions = set(conditions)
    return [[season, period] for season in ALL_SEASONS for period in ALL_PERIODS if (season, period) in conditions]


def _place(region: str, location: str, method: str) -> dict:
    return {"region": region, "regionColor": REGION_COLORS.get(region, GREY), "location": location,
            "method": method, "methodColor": METHOD_COLORS.get(method, GREY)}


def _species(record: dict) -> dict:
    return {"id": record["id"], "name": record["name"], "types": _type_chips(record), "tone": _tone(record)}


def _filters(request: dict) -> dict:
    return {"region": request.get("region") or "全部地区", "season": request.get("season") or "全部季节",
            "period": request.get("period") or "全部时段", "quantity": request.get("quantity") or "全部群怪",
            "method": request.get("method") or "全部方式"}


@lru_cache(maxsize=1)
def _horde_conditions() -> dict[int, frozenset]:
    """Every season/time each species hordes anywhere, regardless of filters (for the now-mark)."""
    result: dict[int, set] = {}
    for row in _db().hordes:
        result.setdefault(row.species_id, set()).update(row_conditions(row))
    return {key: frozenset(value) for key, value in result.items()}


def reference_options() -> str:
    db = _db()
    present = {row.region for row in db.encounters}
    return _dump({
        "speciesCount": len(db.species),
        "generations": ["全部世代", *(label for label, _low, _high in GENERATIONS)],
        "eggGroups": ["全部蛋组", *sorted({group for record in db.species for group in record["egg_groups"]})],
        "types": [{"key": key, "label": type_label(key), "color": TYPE_COLORS[key]} for key in TYPE_KEYS],
        "sorts": list(SORTS),
        "regions": [region for region in REGIONS if region == "全部地区" or region in present],
        "seasons": list(SEASONS),
        "periods": ["全部时段", *PERIOD_KEYS],
        "quantities": list(QUANTITIES),
        "methods": ["全部方式", *sorted({row.method for row in db.hordes})],
        "stats": [{"key": key, "label": label, "color": STAT_COLORS[key]} for key, label in STAT_LABELS.items()],
    })


# ---------------------------------------------------------------- 精灵图鉴
def dex_list(request_json: str) -> str:
    request = json.loads(request_json or "{}")
    db = _db()
    records = db.find_species(request.get("query", ""), egg_group=request.get("eggGroup") or "全部蛋组",
                              ability=request.get("ability", ""))
    generation = int(request.get("generation") or 0)
    if 0 < generation <= len(GENERATIONS):
        _label, low, high = GENERATIONS[generation - 1]
        records = [record for record in records if low <= record["id"] <= high]
    wanted = set(request.get("types") or ())
    if wanted:
        records = [record for record in records if wanted <= set(species_types(record))]
    sort = request.get("sort") or SORTS[0]
    value = None
    if sort == "种族值合计":
        value = lambda record: sum(record["stats"].values())
    elif sort in STAT_LABELS.values():
        key = dex_data.stat_key(sort)
        value = lambda record: record["stats"].get(key, 0)
    if value:
        records.sort(key=lambda record: (-value(record), record["id"]))
    items = [{**_species(record), **({"value": value(record)} if value else {})} for record in records]
    return _dump({"items": items, "count": f"{len(records)} / {len(db.species)} 只"})


def _wild_items(species_id: int) -> list[dict]:
    rows = _db().find_encounters(quantity="全部遭遇", species_id=species_id)
    grouped: dict[tuple, list] = {}
    for row in rows:
        grouped.setdefault((row.point_key, row.quantity), []).append(row)
    items = []
    for (_key, quantity), group in grouped.items():
        by_chance: dict[str, set] = {}
        for row in group:
            for period, chance in row.chances:
                by_chance.setdefault(chance, set()).add(period)
        chances = ["全天 " + chance if len(periods) == 3 else "/".join(p for p in PERIOD_KEYS if p in periods) + " " + chance
                   for chance, periods in by_chance.items()]
        items.append({**_place(group[0].region, group[0].location, group[0].method),
                      "quantity": f"×{quantity} 群" if quantity > 1 else "单只", "horde": quantity > 1,
                      "level": dex_data.level_text(group), "chances": "出现率：" + ("；".join(chances) or "时段未标注"),
                      "conditions": _conditions(frozenset().union(*(row_conditions(row) for row in group)))})
    items.sort(key=lambda item: (not item["horde"], item["region"], item["location"]))
    return items


def dex_detail(species_id: int) -> str:
    db = _db()
    record = db.by_id.get(int(species_id))
    if record is None:
        return _dump({"ok": False})
    identifier = record["id"]
    abilities = list(dict.fromkeys(value["name"] for value in record["abilities"][:2]))
    tree = dex_data.evolution_tree(db, identifier)
    evolution = [[{"id": node.species_id, "name": node.name, "condition": node.condition} for node in stage]
                 for stage in (tree.stages() if tree else [])]
    moves = []
    for label, entries in dex_data.learnset(record).items():
        texts = [(f"Lv.{level} " if level else "") + name for level, name in entries] if label == "升级" else [name for _l, name in entries]
        moves.append({"label": label, "items": texts})
    matchups = [{"label": ("弱点 " if value > 1 else "抵抗 " if value else "无效 ") + dex_data.multiplier_text(value),
                 "types": [_chip(type_label(key), TYPE_COLORS[key]) for key in keys]}
                for value, keys in dex_data.matchup_groups(species_types(record))]
    split = dex_data.gender_split(record["gender_ratio"])
    return _dump({
        "ok": True, **_species(record), "english": dex_data.english_name(identifier),
        "eggGroups": record["egg_groups"], "gender": list(split) if split else None,
        "abilities": " / ".join(abilities) or "未标注",
        "hidden": record["abilities"][2]["name"] if len(record["abilities"]) > 2 else "未标注",
        "catchRate": record["catch_rate"], "ev": _ev_chips(record),
        "stats": [{"label": STAT_LABELS[key], "value": record["stats"].get(key, 0), "color": STAT_COLORS[key]} for key in STAT_LABELS],
        "statTotal": sum(record["stats"].values()), "matchups": matchups, "evolution": evolution, "moves": moves,
        "wild": _wild_items(identifier), "hasHordes": identifier in _horde_conditions(),
    })


# ---------------------------------------------------------------- 群怪分布
def horde_species(request_json: str) -> str:
    request = json.loads(request_json or "{}")
    db = _db()
    rows = db.find_encounters(request.get("query", ""), **_filters(request))
    groups = group_hordes(rows)
    conditions = _horde_conditions()
    items = [{**_species(db.by_id[group.species_id]), "note": f"{group.location_count}处",
              "badge": _quantity_text(sorted({row.quantity for row in group.encounters})),
              "conditions": _conditions(conditions.get(group.species_id, ()))} for group in groups]
    points = {row.point_key for row in rows}
    return _dump({"items": items, "count": f"{len(groups)} 种精灵 · {len(points)} 个地点"})


def horde_species_detail(species_id: int, request_json: str) -> str:
    request = json.loads(request_json or "{}")
    db = _db()
    record = db.by_id.get(int(species_id))
    if record is None:
        return _dump({"ok": False})
    spots = dex_data.species_horde_spots(db, record["id"], **_filters(request))
    return _dump({
        "ok": True, **_species(record), "ev": [_chip("单只努力值", "#E4E4EC", INK), *_ev_chips(record)],
        "note": (f"{len(spots)} 个群怪地点；“同群”是同一地点、季节和时段还可能遇到的其他群怪，点小图标切换过去。"
                 if spots else "这只精灵没有群怪记录，或当前筛选下没有群怪地点。"),
        "spots": [{**_place(spot.region, spot.location, spot.method), "quantity": _quantity_text(spot.quantities) + " 群",
                   "level": spot.level, "conditions": _conditions(spot.conditions), "companions": list(spot.companions)}
                  for spot in spots],
    })


def horde_locations(request_json: str) -> str:
    request = json.loads(request_json or "{}")
    db = _db()
    spots = dex_data.horde_spots(db, request.get("query", ""), **_filters(request))
    items = []
    for spot in spots:
        members = []
        for member in sorted(spot.members, key=lambda member: not member.highlighted):
            record = db.by_id[member.species_id]
            members.append({**_species(record), "quantity": _quantity_text(member.quantities), "level": member.level,
                            "ev": _ev_chips(record, max(member.quantities)), "highlighted": member.highlighted,
                            "conditions": _conditions(member.conditions)})
        items.append({**_place(spot.region, spot.location, spot.method), "quantity": _quantity_text(spot.quantities) + " 群",
                      "summary": dex_data.condition_summary(spot.conditions), "conditions": _conditions(spot.conditions),
                      "members": members})
    return _dump({"items": items, "count": f"{len(spots)} 个群怪地点"})


# ---------------------------------------------------------------- 努力值
def effort_spots(stat: str, request_json: str) -> str:
    request = json.loads(request_json or "{}")
    stat = stat if stat in STAT_LABELS else "hp"
    filters = _filters(request)
    filters.pop("method")
    spots = dex_data.effort_spots(_db(), stat, request.get("query", ""), **filters)
    species = {member.species_id for spot in spots for member in spot.members}
    items = [{**_place(spot.region, spot.location, spot.method), "best": spot.best, "lowest": spot.lowest,
              "badge": f"{STAT_LABELS[stat]}/群" if spot.best == spot.lowest else f"最低 +{spot.lowest}",
              "conditions": _conditions(spot.conditions),
              "members": [{"id": member.species_id, "name": member.name,
                           "label": f"{_quantity_text(member.quantities)} · " + "/".join(f"+{total}" for total in member.totals)
                                    + f" · {member.level}"} for member in spot.members]}
             for spot in spots]
    return _dump({"items": items, "color": STAT_COLORS[stat],
                  "count": f"{STAT_LABELS[stat]} · {len(spots)} 个纯点 · {len(species)} 种精灵"})
