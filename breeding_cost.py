"""Local price book and route accounting. No inventory is sent to the market."""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import time

from models import Monster

STAT_NAMES = ("HP", "攻击", "防御", "特攻", "特防", "速度")
STAT_KEYS = ("hp", "atk", "def", "spa", "spd", "spe")
MAX_PRICE = 10**12
ACTIVE_BOOK = ContextVar("breeding_price_book", default=None)


def _group_name(value):
    value = "".join(str(value).casefold().split()).removesuffix("组")
    return {"人型": "人形"}.get(value, value)


@lru_cache(maxsize=1)
def _market_families():
    from market_data import load_catalog
    catalog = load_catalog()
    index = {member["id"]: family for family, members in catalog["families"].items() for member in members}
    return catalog["families"], index


@lru_cache(maxsize=4096)
def _gender_metadata(species):
    from species_data import get_species_database
    record = get_species_database().get(species, fuzzy=True)
    return (record.id, record.allowed_genders, record.female_percent) if record else (species, (), None)


def amount(value, *, optional=False):
    if optional and (value is None or value == ""):
        return None
    if isinstance(value, str):
        value = value.strip().replace(",", "").replace("，", "")
        if not value.isascii() or not value.isdigit():
            raise ValueError("请输入非负整数金额；留空表示待报价。")
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_PRICE:
        raise ValueError(f"金额须为 0 至 {MAX_PRICE:,} 的整数。")
    return value


def material_record(monster, virtual=False):
    conditions = {
        "species": monster.species, "gender": monster.gender,
        "ivs": list(monster.ivs), "nature": monster.nature,
        "groups": sorted(monster.egg_groups), "alpha": monster.is_alpha,
        "hidden": monster.has_hidden_ability, "moves": sorted(monster.moves),
    }
    signature = hashlib.sha256(json.dumps(conditions, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:24]
    key = ("buy:" if virtual else f"stock:{monster.id}:") + signature
    sex = {"M": "雄", "F": "雌", "N": "无性别"}.get(monster.gender, "性别待确认")
    label = f"{monster.species} · {sex} · {monster.iv_string} · {monster.nature or '不限性格'}"
    if monster.is_alpha:
        label += " · 头目"
    if monster.has_hidden_ability:
        label += " · 梦特"
    if monster.moves:
        label += " · " + "/".join(monster.moves)
    return dict(key=key, label=label, virtual=virtual, conditions=conditions,
                location="待采购" if virtual else f"{monster.account} {monster.position_label}".strip())


def state_record(state):
    return material_record(state.leaf, state.is_virtual) if state.leaf else None


@dataclass
class CostLine:
    label: str
    kind: str
    quantity: int
    unit_price: int | None
    source: str
    key: str = ""

    @property
    def subtotal(self):
        return None if self.unit_price is None else self.quantity * self.unit_price


@dataclass
class CostReport:
    lines: list[CostLine] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    includes_inventory_value: bool = True

    @property
    def missing(self):
        return sum(line.quantity for line in self.lines if line.unit_price is None)

    @property
    def total_known(self):
        return sum(line.subtotal or 0 for line in self.lines)

    @property
    def cash_known(self):
        return sum(line.subtotal or 0 for line in self.lines if line.kind != "库存")

    @property
    def cash_missing(self):
        return sum(line.quantity for line in self.lines if line.kind != "库存" and line.unit_price is None)

    def summary(self):
        total = f"已知 {self.total_known:,}（待报价 {self.missing} 项）" if self.missing else f"{self.total_known:,}"
        cash = f"已知 {self.cash_known:,}（待报价 {self.cash_missing} 项）" if self.cash_missing else f"{self.cash_known:,}"
        title = "总消耗价值" if self.includes_inventory_value else "孵蛋成本"
        return f"{title} {total} · 还需支出 {cash}"

    def rank(self):
        # Incomplete totals are never compared as if their missing terms were free.
        return (bool(self.missing), self.missing, self.total_known)


class PriceBook:
    def __init__(self, value=None, snapshot=None):
        value = value or {}
        # Legacy candidate snapshots keep their original accounting basis.
        self.include_inventory_value = value.get("include_inventory_value", True) is True
        self.brace = amount(value.get("brace", 10000))
        self.gender = amount(value.get("gender", 5000))
        self.everstone = amount(value.get("everstone"), optional=True)
        self.gender_overrides = {str(k): amount(v) for k, v in value.get("gender_overrides", {}).items()}
        self.prices = {str(k): amount(v) for k, v in value.get("prices", {}).items()}
        self.materials = {row["key"]: row for row in value.get("materials", []) if isinstance(row, dict) and isinstance(row.get("key"), str)}
        self.snapshot = snapshot
        # Desktop planning requires a current availability check. Legacy saved
        # routes and explicit offline mechanical searches retain their inputs.
        self.require_market_availability = value.get("require_market_availability", False) is True
        self.market_loader = None
        self._purchase_market_checked = False
        self._stone_checked = False
        self._availability_cache = {}
        self._pricing_revision = 0
        self.frozen = value.get("frozen") is True
        self.auto_everstone = value.get("auto_everstone")
        self.auto_materials = {}
        self._material_lookup = {}
        for key, quote in value.get("auto_materials", {}).items():
            if not isinstance(quote, dict) or not isinstance(quote.get("at"), (int, float)):
                continue
            self.auto_materials[str(key)] = {**{k: quote[k] for k in ("family_id", "query", "quantity") if k in quote},
                                             "price": amount(quote.get("price")), "at": quote["at"],
                                             "source": str(quote.get("source", "行情"))}
        if self.auto_everstone is not None:
            self.auto_everstone = dict(self.auto_everstone)
            self.auto_everstone["price"] = amount(self.auto_everstone.get("price"))
        if snapshot is not None:
            from market_data import load_catalog
            catalog = load_catalog()
            matches = [item for item in catalog["items"] if item["name"] in {"不变之石", "不变石"}]
            usable = [snapshot.items[item["id"]] for item in matches if item["id"] in snapshot.items]
            # Item quotes carry their own time; the snapshot-wide stale flag follows the Pokémon feed.
            usable = [quote for quote in usable if quote.price is not None and not quote.stale and quote.at is not None]
            self.auto_everstone = {"price": usable[0].price, "at": usable[0].at} if len(usable) == 1 else None

    def to_dict(self, *, include_materials=True):
        return dict(schema=1, include_inventory_value=self.include_inventory_value,
                    require_market_availability=self.require_market_availability,
                    brace=self.brace, gender=self.gender, everstone=self.everstone,
                    gender_overrides=dict(self.gender_overrides), prices=dict(self.prices),
                    auto_everstone=self.auto_everstone,
                    auto_materials=dict(self.auto_materials),
                    materials=list(self.materials.values()) if include_materials else [])

    def remember(self, state):
        row = state_record(state)
        if row is not None:
            self.materials[row["key"]] = row
        return row

    def remember_preparation(self, preparation):
        species, move, method = preparation
        signature = hashlib.sha256(json.dumps(list(preparation), ensure_ascii=False).encode()).hexdigest()[:24]
        row = dict(key="prepare:" + signature, label=f"{species}：{move} · {method}",
                   preparation=True, virtual=True, conditions={}, location="配种前技能准备")
        self.materials[row["key"]] = row
        return row

    def _refresh_from_loader(self):
        if self.market_loader is not None:
            snapshot = self.market_loader(self.snapshot)
            if snapshot is not None or self.require_market_availability:
                self.snapshot = snapshot
                self.auto_everstone = PriceBook(self.to_dict(), self.snapshot).auto_everstone
                self._material_lookup.clear()
                self._availability_cache.clear()
                self._pricing_revision += 1

    def stone_quote(self):
        if self.everstone is not None:
            return self.everstone, "手动报价"
        quote = self.auto_everstone
        if not (quote and isinstance(quote.get("at"), (int, float)) and (self.frozen or 0 <= time.time() - quote["at"] <= 86400)):
            if not self._stone_checked and not self._purchase_market_checked and not self.frozen and self.market_loader is not None:
                self._stone_checked = True
                self._refresh_from_loader()
                quote = self.auto_everstone
        if quote and isinstance(quote.get("at"), (int, float)) and (self.frozen or 0 <= time.time() - quote["at"] <= 86400):
            return quote["price"], "规划时行情快照" if self.frozen else "市场挂牌价（24 小时内）"
        return None, "待报价 / 行情已过期"

    def ensure_purchase_market(self):
        """The worker supplies a lazy public-market loader; never blocks Tk."""
        if self.require_market_availability and not self._purchase_market_checked:
            self._purchase_market_checked = True
            self._refresh_from_loader()

    def _fresh_quote(self, quote):
        return bool(self.snapshot is not None and not self.snapshot.stale and quote and quote.provided
                    and not quote.stale and quote.at is not None and 0 <= time.time() - quote.at <= 86400)

    def _family_quote(self, family, gender, alpha, *, allow_fallback=True):
        prefix = "alpha" if alpha else "any"
        sex = {"M": "male", "F": "female"}.get(gender)
        key = ("alpha_" + sex if alpha else sex) if sex else prefix
        quote = self.snapshot.queries.get((family, key)) if self.snapshot else None
        # An explicit unavailable/old sex-specific result must not borrow the
        # other sex's unrestricted minimum. Fallback is only for absent data.
        if allow_fallback and (quote is None or not quote.provided):
            key = prefix
            quote = self.snapshot.queries.get((family, key)) if self.snapshot else None
        return key, quote

    def purchase_available(self, row):
        """Family availability is not proof of exact IVs or prepared skills."""
        if not self.require_market_availability or row["key"] in self.prices:
            return True
        c = row["conditions"]
        signature = (c["species"], c["gender"], c["alpha"], tuple(c["groups"]))
        if signature in self._availability_cache:
            return self._availability_cache[signature]
        from species_data import get_species_database
        db = get_species_database()
        record = db.get(c["species"], fuzzy=False)
        families, index = _market_families()
        ids = [index[record.id]] if record and record.id in index else []
        if not ids and record is None:
            groups = {_group_name(g) for g in c["groups"]}
            ids = [family for family, members in families.items() if any(
                groups & {_group_name(g) for g in member["egg_groups"]}
                and c["gender"] in db.get_by_id(member["id"]).allowed_genders for member in members)]
        available = False
        for family in ids:
            _key, quote = self._family_quote(family, c["gender"], c["alpha"], allow_fallback=False)
            if self._fresh_quote(quote) and quote.quantity != 0 and quote.listings != 0 and (
                (quote.quantity or 0) > 0 or (quote.listings or 0) > 0
            ):
                available = True
                break
        self._availability_cache[signature] = available
        return available

    def _market_material(self, row):
        """User-defined baseline: Alpha 2V by family; normal 1V by egg group."""
        if self.snapshot is None:
            return None
        c = row["conditions"]
        indices = [i for i, v in enumerate(c["ivs"]) if v == 31]
        from market_data import EGG_GROUPS
        from species_data import get_species_database
        species_db = get_species_database()
        record = species_db.get(c["species"], fuzzy=False)
        group_names = {_group_name(name) for name in (record.egg_groups if record else c["groups"])}
        groups = [k for k, name in EGG_GROUPS.items() if _group_name(name) in group_names]
        if c["species"].casefold() in {"百变怪", "ditto"}:
            groups = [13]
        elif c["gender"] == "N":
            groups = [0]
        sex = {"M": "male", "F": "female"}.get(c["gender"])
        quotes = []

        def usable(quote):
            return bool(self._fresh_quote(quote) and quote.price is not None
                        and quote.quantity != 0 and quote.listings != 0)

        if c["alpha"]:
            if len(indices) != 2:
                return None
            families, family_index = _market_families()
            family_ids = [family_index[record.id]] if record and record.id in family_index else []
            if not family_ids and row["virtual"] and record is None:
                # Generic purchased donors can be any compatible Alpha family.
                family_ids = [family for family, members in families.items() if any(
                    group_names & {_group_name(group) for group in member["egg_groups"]}
                    and (not c["gender"] or c["gender"] in species_db.get_by_id(member["id"]).allowed_genders)
                    for member in members
                )]
            for family in family_ids:
                key, quote = self._family_quote(family, c["gender"], True)
                if usable(quote):
                    quotes.append(dict(price=quote.price, at=quote.at, source="头目2V行情",
                                       family_id=family, query=key, quantity=quote.quantity))
        elif len(indices) == 1:
            for group in groups:
                if group not in {0, 13} and not sex:
                    continue
                key = f"egg:{group}:iv_{STAT_KEYS[indices[0]]}" + (f":{sex}" if group not in {0, 13} else "")
                quote = self.snapshot.queries.get((0, key))
                if usable(quote):
                    quotes.append(dict(price=quote.price, at=quote.at, source="蛋组1V行情"))
        return min(quotes, key=lambda quote: quote["price"]) if quotes else None

    def market_material(self, row):
        if row.get("preparation"):
            return None
        key = row["key"]
        if self.snapshot is not None and key not in self._material_lookup:
            quote = self._market_material(row)
            self._material_lookup[key] = quote
            if quote is None:
                self.auto_materials.pop(key, None)
            else:
                self.auto_materials[key] = quote
        quote = self._material_lookup.get(key) if self.snapshot is not None else self.auto_materials.get(key)
        if quote and (self.frozen or 0 <= time.time() - quote["at"] <= 86400):
            return quote
        return None

    def reference(self, row):
        quote = self.market_material(row)
        return quote["price"] if quote else None

    def material_quote(self, row):
        if row["key"] in self.prices:
            return self.prices[row["key"]], "手动估值"
        quote = self.market_material(row)
        return (quote["price"], quote["source"]) if quote else (None, "待报价")

    def consumption_quote(self, row):
        if not row["virtual"] and not self.include_inventory_value:
            return 0, "已有库存，不计新增支出"
        return self.material_quote(row)

    def gender_price(self, state):
        identifier, genders, female_percent = _gender_metadata(state.output_species)
        if genders and genders != ("F", "M") and not state.gender_species:
            return 0, "固定性别，无指定费用"
        key = f"{identifier}:{state.gender}"
        # Skewed-ratio fees must be filled in explicitly, rather than guessed.
        if key in self.gender_overrides:
            return self.gender_overrides[key], "特殊费用设置"
        if female_percent is not None and female_percent not in {0, 50, 100}:
            return None, "特殊性别比例：待填写"
        return self.gender, "默认指定性别费"

    def report(self, root, target_gender="", gender_strategy="smart", *, estimated=False, target_egg_group=""):
        from chain_planner import child_gender_policy
        report = CostReport(includes_inventory_value=self.include_inventory_value)
        if not estimated and root.action is None and not root.is_virtual:
            return report
        quantities = {}

        def add(line):
            key = (line.kind, line.key, line.label, line.unit_price, line.source)
            if key in quantities:
                quantities[key].quantity += line.quantity
            else:
                quantities[key] = line
                report.lines.append(line)

        def walk(state, sibling=None):
            start_known = report.total_known
            start_missing = report.missing
            if state.action is None:
                row = self.remember(state)
                if row:
                    price, source = self.consumption_quote(row)
                    add(CostLine(row["label"], "采购" if state.is_virtual else "库存", 1, price,
                                 source, row["key"]))
                for preparation in state.move_preparations:
                    row = self.remember_preparation(preparation)
                    price, source = self.material_quote(row)
                    add(CostLine(row["label"], "技能准备", 1, price, source, row["key"]))
                return
            a, b = state.action.parent_a, state.action.parent_b
            children = [(a, b), (b, a)]
            children.sort(key=lambda pair: (pair[0].purchases > 0, pair[0].purchases, -pair[0].inventory_breeds, pair[0].breeds))
            for child, mate in children:
                walk(child, mate)
            before_fees = report.total_known
            before_fee_missing = report.missing
            braces = sum(bool(item) and item != "不变之石" for item in (state.action.item_a, state.action.item_b))
            stones = sum(item == "不变之石" for item in (state.action.item_a, state.action.item_b))
            if braces:
                add(CostLine("护腕", "道具", braces, self.brace, "固定费用设置"))
            if stones:
                price, source = self.stone_quote()
                add(CostLine("不变之石", "道具", stones, price, source))
            # During beam pruning, assume a usable sex for the unfinished root;
            # final comparison always uses the candidate's actual execution policy.
            policy = child_gender_policy(
                state,
                root,
                target_gender or (state.gender if estimated else ""),
                gender_strategy,
                sibling,
                target_egg_group=target_egg_group,
            )
            if policy == "locked":
                price, source = self.gender_price(state)
                from species_data import get_species_database
                record = get_species_database().get(state.output_species, fuzzy=True)
                key = f"gender:{record.id if record else state.output_species}:{state.gender}"
                add(CostLine(f"{state.output_species} 指定{'雌性' if state.gender == 'F' else '雄性'}", "性别", 1, price, source, key))
            for preparation in state.move_preparations:
                row = self.remember_preparation(preparation)
                price, source = self.material_quote(row)
                add(CostLine(row["label"], "技能准备", 1, price, source, row["key"]))
            report.steps.append(dict(number=len(report.steps) + 1, label=state.output_species,
                                     fees=report.total_known - before_fees,
                                     fee_missing=report.missing - before_fee_missing,
                                     total=report.total_known - start_known,
                                     missing=report.missing - start_missing))

        walk(root)
        return report


def cost_state_rank(state, target_gender=None, gender_strategy="smart", target_egg_group=""):
    book = ACTIVE_BOOK.get()
    if book is None:
        return (1, 1, state.item_cost)
    if target_gender is not None:
        return book.report(state, target_gender, gender_strategy, target_egg_group=target_egg_group).rank()
    cached = getattr(state, "_cost_rank_cache", None)
    if cached is None or cached[0] is not book or cached[1] != book._pricing_revision:
        if state.action is None:
            row = book.remember(state)
            price = book.consumption_quote(row)[0] if row else None
            missing, known = int(price is None), price or 0
        else:
            left = cost_state_rank(state.action.parent_a)
            right = cost_state_rank(state.action.parent_b)
            missing, known = left[1] + right[1], left[2] + right[2]
            for item in (state.action.item_a, state.action.item_b):
                if item == "不变之石":
                    price, _source = book.stone_quote()
                    missing += int(price is None)
                    known += price or 0
                elif item:
                    known += book.brace
            if state.gender in {"F", "M"}:
                price, _source = book.gender_price(state)
                missing += int(price is None)
                known += price or 0
        for preparation in state.move_preparations:
            row = book.remember_preparation(preparation)
            price, _source = book.material_quote(row)
            missing += int(price is None)
            known += price or 0
        cached = (book, book._pricing_revision, (bool(missing), missing, known))
        state._cost_rank_cache = cached
    return cached[2]


def cost_search(function):
    @wraps(function)
    def wrapped(*args, cost_pricing=None, **kwargs):
        book = cost_pricing if isinstance(cost_pricing, PriceBook) else PriceBook(cost_pricing)
        token = ACTIVE_BOOK.set(book)
        try:
            candidates, missing = function(*args, **kwargs)
            for candidate in candidates:
                report = book.report(
                    candidate.root,
                    candidate.working_gender or candidate.target_gender,
                    candidate.gender_strategy,
                    target_egg_group=candidate.target_egg_group,
                )
                used_keys = {line.key for line in report.lines if line.key}
                snapshot = book.to_dict(include_materials=False)
                # Resolve freshness now; an activated historical estimate must
                # retain this quote after the live quote expires.
                snapshot["auto_everstone"] = book.auto_everstone if book.stone_quote()[0] is not None else None
                snapshot["frozen"] = True
                snapshot["prices"] = {k: v for k, v in book.prices.items() if k in used_keys}
                auto_keys = {line.key for line in report.lines if line.key and line.unit_price is not None and line.key not in book.prices}
                snapshot["auto_materials"] = {k: v for k, v in book.auto_materials.items() if k in auto_keys}
                candidate.cost_pricing = snapshot
                candidate.cost_materials = list(book.materials.values())
            return candidates, missing
        finally:
            ACTIVE_BOOK.reset(token)
    return wrapped


def load_price_book(path):
    try:
        if path.stat().st_size > 8 * 1024 * 1024:
            raise ValueError("报价文件过大")
        value = json.loads(path.read_text(encoding="utf-8"))
        value.setdefault("include_inventory_value", False)
        value["require_market_availability"] = False
        return PriceBook(value)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return PriceBook({"include_inventory_value": False})


def save_price_book(path, book):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(book.to_dict(), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)
