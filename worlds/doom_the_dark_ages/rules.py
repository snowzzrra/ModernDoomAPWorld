from collections import Counter
from typing import TYPE_CHECKING

from BaseClasses import CollectionState

from . import catalog

if TYPE_CHECKING:
    from . import DoomTheDarkAgesWorld


def cleared(chapter: catalog.Chapter) -> str:
    return f"{chapter['name']} Complete"


def entry_items(world: "DoomTheDarkAgesWorld", index: int) -> list[str]:
    chapter = world.route[index]
    if chapter in world.starts:
        return []
    if chapter in world.locked:
        return [chapter["access"]["name"]]
    if world.individual_access:
        return [cleared(other) for other in world.route[:-1]]
    return [cleared(world.route[index - 1])]


def check_rule(player: int, check: catalog.Check, sources: list[catalog.Check]):
    required = catalog.requirements[check["name"]]
    collect = check.get("collect", {})

    def can_check(state: CollectionState) -> bool:
        if not state.has_all(required, player):
            return False
        if not collect:
            return True
        # Count each reachable physical source once, independently of its AP reward.
        totals: Counter[str] = Counter()
        for source in sources:
            if state.has_all(catalog.requirements[source["name"]], player):
                totals.update(source["physical"])
        return all(totals[key] >= count for key, count in collect.items())

    return can_check


def shop_rule(player: int, base: str, units: frozenset[str]):
    def can_buy(state: CollectionState) -> bool:
        if not state.has(base, player):
            return False
        # Reserve every competing purchase, including earlier tiers, in each required currency.
        for unit in units:
            balance = sum(pack["amount"] * state.count(pack["name"], player) for pack in catalog.currencies[unit])
            if balance < catalog.budget[unit]:
                return False
        return True

    return can_buy


def set_rules(world: "DoomTheDarkAgesWorld") -> None:
    player = world.player
    for i, chapter in enumerate(world.route):
        entrance = world.get_entrance(chapter["access"]["name"])
        needed = entry_items(world, i)
        world.set_rule(entrance, lambda state, needed=needed: state.has_all(needed, player))
        sources = [source for source in chapter["locations"] if "physical" in source]
        for check in chapter["locations"]:
            world.set_rule(world.get_location(check["name"]), check_rule(player, check, sources))

    for tree in catalog.campaign["shop"]:
        units: set[str] = set()
        for level in tree["levels"]:
            units.add(level["currency"])
            world.set_rule(world.get_location(level["name"]), shop_rule(player, tree["base"], frozenset(units)))
    for mastery in catalog.masteries:
        world.set_rule(world.get_location(mastery["name"]), check_rule(player, mastery, []))

    goal = cleared(world.route[-1])
    world.set_completion_rule(lambda state: state.has(goal, player))
