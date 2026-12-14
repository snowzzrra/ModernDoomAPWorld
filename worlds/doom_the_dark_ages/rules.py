from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from BaseClasses import CollectionState
from rule_builder.rules import Has, HasAll, HasAny, Rule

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
        return self.Resolved(self.challenge, tuple(self.sources), player=world.player)

    class Resolved(Rule.Resolved):
        challenge: str
        sources: tuple[str, ...]

        def _evaluate(self, state: CollectionState) -> bool:
            # challenges count the original pickups, regardless of their AP rewards
            totals: Counter[str] = Counter()
            for name in self.sources:
                if state.has_all(catalog.requirements[name], self.player):
                    totals.update(catalog.locations[name]["physical"])
            return all(totals[key] >= count for key, count in catalog.locations[self.challenge]["collect"].items())

        def item_dependencies(self) -> dict[str, set[int]]:
            return {item: {id(self)} for name in self.sources for item in catalog.requirements[name]}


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

        readiness: Rule = HasAll()
        if any(check["category"] == "Essence" for check in chapter["locations"]):
            if world.options.logic_difficulty == "relaxed":
                readiness = HasAll(*catalog.capacities, "Shield Block")
            elif world.options.logic_difficulty == "standard":
                readiness = HasAny(*catalog.capacities)
            world.set_rule(world.get_location(cleared(chapter)), readiness)

        for check in chapter["locations"]:
            name = check["name"]
            rule: Rule = HasAll(*catalog.requirements[name])
            if check["category"] == "Essence":
                rule &= readiness
            if check.get("collect"):
                sources = tuple(source["name"] for source in chapter["locations"] if "physical" in source)
                rule &= PhysicalCollection(name, sources)
            world.set_rule(world.get_location(name), rule)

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
