from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from BaseClasses import CollectionState, LocationProgressType
from rule_builder.rules import Has, HasAll, Rule
from worlds.generic.Rules import add_item_rule

from . import catalog

if TYPE_CHECKING:
    from . import DoomTheDarkAgesWorld


def cleared(chapter: catalog.Chapter) -> str:
    return f"{chapter['name']} Complete"


@dataclass
class ShrineBudget(Rule["DoomTheDarkAgesWorld"], game=catalog.GAME):
    unit: str

    def _instantiate(self, world: DoomTheDarkAgesWorld) -> Rule.Resolved:
        return self.Resolved(self.unit, player=world.player)

    class Resolved(Rule.Resolved):
        unit: str

        def _evaluate(self, state: CollectionState) -> bool:
            # reserve the full budget so buying in a different order can't block progression
            return sum(
                pack["amount"] * state.count(pack["name"], self.player) for pack in catalog.currencies[self.unit]
            ) >= catalog.budget[self.unit]

        def item_dependencies(self) -> dict[str, set[int]]:
            return {pack["name"]: {id(self)} for pack in catalog.currencies[self.unit]}


@dataclass
class PhysicalCollection(Rule["DoomTheDarkAgesWorld"], game=catalog.GAME):
    challenge: str
    sources: tuple[str, ...]

    def _instantiate(self, world: DoomTheDarkAgesWorld) -> Rule.Resolved:
        sources = tuple((name, tuple(sorted(requirements(world, name)))) for name in self.sources)
        return self.Resolved(self.challenge, sources, player=world.player)

    class Resolved(Rule.Resolved):
        challenge: str
        sources: tuple[tuple[str, tuple[str, ...]], ...]

        def _evaluate(self, state: CollectionState) -> bool:
            # challenges count the original pickups, regardless of their AP rewards
            totals: Counter[str] = Counter()
            for name, items in self.sources:
                if state.has_all(items, self.player):
                    totals.update(catalog.locations[name]["physical"])
            return all(totals[key] >= count for key, count in catalog.locations[self.challenge]["collect"].items())

        def item_dependencies(self) -> dict[str, set[int]]:
            return {item: {id(self)} for _, items in self.sources for item in items}


def combat_rating(state: CollectionState, player: int) -> int:
    owned = {name for name in catalog.combat_items if state.has(name, player)}
    classes = {catalog.items[name]["weapon_class"] for name in owned if "weapon_class" in catalog.items[name]}
    melee = len(owned.intersection(catalog.melees))
    score = 10 + 4 * (len(classes) - 1) if classes else 0
    if melee:
        score += 3 + 2 * (melee - 1)
    if catalog.shield in owned:
        score += 2
        for name in owned:
            item = catalog.items[name]
            if item["action"] == "shield_ability" and catalog.required_items([name]) <= owned:
                score += 4 if name == "Shield Block" else 2
    return score + 4 * sum(min(tiers, state.count(name, player)) for name, tiers in catalog.capacities.items())


@dataclass
class CombatRating(Rule["DoomTheDarkAgesWorld"], game=catalog.GAME):
    minimum: int

    def _instantiate(self, world: DoomTheDarkAgesWorld) -> Rule.Resolved:
        return self.Resolved(self.minimum, player=world.player)

    class Resolved(Rule.Resolved):
        minimum: int

        def _evaluate(self, state: CollectionState) -> bool:
            return combat_rating(state, self.player) >= self.minimum

        def item_dependencies(self) -> dict[str, set[int]]:
            return {name: {id(self)} for name in catalog.combat_items}


def rating_target(world: DoomTheDarkAgesWorld, chapter: catalog.Chapter) -> int:
    mode = world.options.logic_difficulty.current_key
    if mode == "nightmare" or not chapter.get("slayer"):
        return 0
    base = chapter["rating"]
    extra = {"aspiring_slayer": 8, "hurt_me_plenty": 4, "ultra_violence": 0}[mode]
    return base + (0 if chapter in world.starts else 4) + extra


def requirements(world: DoomTheDarkAgesWorld, name: str) -> set[str]:
    required = catalog.requirements[name]
    if not world.options.add_secret_keys_to_pool:
        required = required - catalog.secret_keys
    if not world.options.split_shield_saw_capabilities:
        required = required.difference(catalog.shield_capabilities)
    return required


def set_rules(world: DoomTheDarkAgesWorld) -> None:
    for index, chapter in enumerate(world.route):
        if chapter not in world.starts:
            access = chapter["access"]["name"]
            entry: Rule
            if chapter in world.locked:
                entry = Has(access)
            elif world.options.chapter_order == "chapter_access":
                entry = HasAll(*(cleared(other) for other in world.route[:-1]))
            else:
                entry = Has(cleared(world.route[index - 1]))
            world.set_rule(world.get_entrance(access), entry)

        target = rating_target(world, chapter)
        readiness: Rule = CombatRating(target) if target else HasAll()

        checks = world.chapter_checks(chapter)
        for check in checks:
            name = check["name"]
            rule: Rule = HasAll(*sorted(requirements(world, name)))
            if check["category"] in {"Essence", "Mission Complete"}:
                rule &= readiness
            if check.get("collect"):
                sources = tuple(source["name"] for source in checks if "physical" in source)
                rule &= PhysicalCollection(name, sources)
            world.set_rule(world.get_location(name), rule)
            if check["category"] == "Mission Complete":
                world.set_rule(world.get_location(cleared(chapter)), rule)

    for tree in catalog.campaign["shop"]:
        rule = HasAll(*sorted(catalog.required_items([tree["base"]])))
        reserved: set[str] = set()
        for level in tree["levels"]:
            currency = level["currency"]
            if currency not in reserved:
                rule &= ShrineBudget(currency)
                reserved.add(currency)
            world.set_rule(world.get_location(level["name"]), rule)

    for mastery in catalog.masteries:
        name = mastery["name"]
        world.set_rule(world.get_location(name), HasAll(*catalog.requirements[name]))

    world.set_completion_rule(Has(cleared(world.route[-1])))


def reward_rules(world: DoomTheDarkAgesWorld) -> None:
    options = world.options
    for category, progression, percentage in (
        ("Shrine", True, options.useful_shrine_rewards.value),
        ("Mastery Challenge", bool(options.mastery_progression), options.useful_mastery_rewards.value),
        ("Mission Challenge", bool(options.mission_challenge_progression), 0),
    ):
        if progression and not percentage:
            continue
        names = catalog.location_groups.get(category, set())
        locations = [loc for loc in world.multiworld.get_locations(world.player) if loc.name in names]
        eligible = [loc for loc in locations if loc.progress_type != LocationProgressType.EXCLUDED]
        if not progression:
            for location in eligible:
                location.progress_type = LocationProgressType.DEFAULT
                add_item_rule(location, lambda item: not item.advancement)
        count = min(len(eligible), (len(locations) * percentage + 99) // 100)
        for location in world.random.sample(eligible, count):
            location.reserved_reward = True
            add_item_rule(location, lambda item: item.advancement or item.useful)
