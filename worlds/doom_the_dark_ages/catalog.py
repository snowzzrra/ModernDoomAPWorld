import json
from collections import Counter, defaultdict
from importlib.resources import files
from typing import NotRequired, TypedDict

GAME = "DOOM: The Dark Ages"


class Entry(TypedDict):
    id: int
    name: str


class ItemData(Entry):
    action: str
    weapon_class: NotRequired[str]
    starter: NotRequired[bool]
    base_capabilities: NotRequired[list[str]]
    tiers: NotRequired[int]
    weight: NotRequired[int]
    useful: NotRequired[bool]
    requires: NotRequired[list[str]]


class Pack(ItemData):
    amount: int
    grouped: NotRequired[bool]


class Currency(TypedDict):
    name: str
    packs: list[Pack]


class Check(Entry):
    category: str
    members: NotRequired[list[int]]
    reward: NotRequired[str]
    requires: NotRequired[list[str]]
    physical: NotRequired[dict[str, int]]
    collect: NotRequired[dict[str, int]]
    needs_secret_key: NotRequired[bool]


class Level(Check):
    currency: str
    cost: int
    upgrade: ItemData


class Tree(TypedDict):
    base: str
    levels: list[Level]
    mastery: NotRequired[Check]


class Chapter(TypedDict):
    number: int
    name: str
    access: ItemData
    locations: list[Check]
    gold_groups: NotRequired[list[Check]]
    slayer: NotRequired[bool]
    shrines: NotRequired[list[str]]


class Campaign(TypedDict):
    key: str
    published_through: int
    items: list[ItemData]
    currencies: list[Currency]
    chapters: list[Chapter]
    shop: list[Tree]


campaigns: list[Campaign] = json.loads(files(__package__).joinpath("catalog.json").read_bytes())["campaigns"]
campaign = next(c for c in campaigns if c["key"] == "campaign/main")
chapters = [c for c in campaign["chapters"] if c["number"] <= campaign["published_through"]]
currencies = {currency["name"]: currency["packs"] for currency in campaign["currencies"]}
budget: Counter[str] = Counter()
items: dict[str, ItemData] = {it["name"]: it for it in campaign["items"]}
locations: dict[str, Check] = {}
individual_piles: set[int] = set()
location_groups: dict[str, set[str]] = defaultdict(set)
shop_checks: list[Level] = []
masteries: list[Check] = []
requirements: dict[str, set[str]] = {}


def required_items(names: list[str]) -> set[str]:
    result = set(names)
    for name in names:
        if deps := items[name].get("requires"):
            result.update(required_items(deps))
    return result


for packs in currencies.values():
    items.update((pack["name"], pack) for pack in packs)

for chapter in chapters:
    access = chapter["access"]
    items[access["name"]] = access
    groups = chapter.get("gold_groups", [])
    piles = {loc["id"]: loc for loc in chapter["locations"]}
    for group in groups:
        members = group["members"]
        individual_piles.update(members)
        group["physical"] = {"Gold": sum(piles.pop(i)["physical"]["Gold"] for i in members)}
    for check in [*chapter["locations"], *groups]:
        name = check["name"]
        locations[name] = check
        location_groups[chapter["name"]].add(name)
        deps = list(check.get("requires", []))
        if check.get("needs_secret_key"):
            deps.extend(source["reward"] for source in chapter["locations"] if source["category"] == "Secret Key")
        requirements[name] = required_items(deps)

for tree in campaign["shop"]:
    for level in tree["levels"]:
        upgrade = level["upgrade"]
        items[upgrade["name"]] = upgrade
        locations[level["name"]] = level
        shop_checks.append(level)
        budget[level["currency"]] += level["cost"]
    if mastery := tree.get("mastery"):
        masteries.append(mastery)
        locations[mastery["name"]] = mastery
        requirements[mastery["name"]] = required_items(
            [tree["base"], tree["levels"][-1]["upgrade"]["name"], *mastery.get("requires", [])]
        )

for check in locations.values():
    location_groups[check["category"]].add(check["name"])

item_groups: dict[str, set[str]] = defaultdict(set)
for name, data in items.items():
    item_groups[f"{data['action'].replace('_', ' ').title()} Items"].add(name)

capacities = {name: item["tiers"] for name, item in items.items() if item["action"] == "essence"}
progression = required_items([tree["base"] for tree in campaign["shop"]])
combat_items = {name for name, item in items.items()
                if item["action"] in {"weapon", "melee", "shield", "shield_ability", "essence"}}
progression.update(combat_items)
for required in requirements.values():
    progression.update(required)
progression.update(name for name, it in items.items() if it["action"] in {"currency", "chapter_access"})

starters = [it["name"] for it in campaign["items"] if it.get("starter")]
starter_classes = {items[name]["weapon_class"]: name for name in starters}
melees = [it["name"] for it in campaign["items"] if it["action"] == "melee"]
shield, = (it["name"] for it in campaign["items"] if it["action"] == "shield")
shield_capabilities = items[shield]["base_capabilities"]
secret_keys = {name for name, item in items.items() if item["action"] == "secret_key"}
fillers = {name: item["weight"] for name, item in items.items() if "weight" in item}
traps = frozenset(name for name, item in items.items()
                  if item["action"] in {"enemy", "drain", "debuff", "surge", "tempo"})
item_groups["Filler"] = {name for name in fillers if not items[name].get("useful")}
item_groups["Traps"] = set(traps)
