from __future__ import annotations

from collections import Counter, defaultdict
from math import ceil
from typing import TYPE_CHECKING

from Options import OptionError

from . import catalog

if TYPE_CHECKING:
    from . import DoomTheDarkAgesWorld
    from .options import DarkAgesOptions


def chapter_route(world: DoomTheDarkAgesWorld) -> list[catalog.Chapter]:
    options = world.options
    goal = catalog.chapters[-1]
    allowed = options.chapter_pool.value
    required = options.required_chapters.value - {goal["name"]}
    if missing := required - allowed:
        raise OptionError(f"{world.player_name} must include {', '.join(sorted(missing))} in Chapter Pool.")
    available = [ch for ch in catalog.chapters[:-1] if ch["name"] in allowed]
    if options.chapter_order == "linear":
        while available and not available[0].get("slayer"):
            if available[0]["name"] in required:
                raise OptionError(f"{world.player_name} needs an earlier chapter on foot before {available[0]['name']}.")
            available.pop(0)
    shrines = [ch for ch in available if ch.get("shrines") and ch.get("slayer")]
    if not shrines:
        raise OptionError(f"{world.player_name} needs a chapter on foot with a Sentinel Shrine before the goal. "
                          "Include one in Chapter Pool.")
    if len(available) + 1 < min(options.chapter_count.range_start, len(catalog.chapters)):
        raise OptionError(f"{world.player_name} needs at least {options.chapter_count.range_start} chapters "
                          "including the goal. Expand Chapter Pool.")

    selected = [ch for ch in available if ch["name"] in required]
    others = [ch for ch in available if ch["name"] not in required]
    count = min(len(available), options.chapter_count.value - 1)
    sampled = world.random.sample(others, max(0, count - len(selected)))
    if not any(ch in shrines for ch in selected + sampled):
        sampled[:1] = [world.random.choice(shrines)]
    selected.extend(sampled)

    if options.chapter_order != "random_order":
        selected.sort(key=lambda ch: ch["number"])
        if options.chapter_order == "linear" and not selected[0].get("slayer"):
            if selected[0]["name"] not in required:
                selected.pop(0)
            selected.insert(0, available[0])
    else:
        if required:
            world.random.shuffle(selected)
        if options.route_balance:
            selected = balance_route(selected, goal)
        first = next(i for i, ch in enumerate(selected) if ch.get("slayer"))
        selected.insert(0, selected.pop(first))
    return [*selected, goal]


def balance_route(selected: list[catalog.Chapter], goal: catalog.Chapter) -> list[catalog.Chapter]:
    groups: dict[str, list[catalog.Chapter]] = defaultdict(list)
    for chapter in selected:
        groups[chapter.get("route_type", "regular")].append(chapter)
    route = [goal]
    while groups:
        previous = route[-1].get("route_type", "regular")
        if previous != "regular" and "regular" in groups:
            next_group = "regular"
        else:
            alternatives = [key for key in groups if key != previous]
            next_group = max(alternatives or groups, key=lambda key: len(groups[key]))
        route.append(groups[next_group].pop())
        if not groups[next_group]:
            del groups[next_group]
    return route[:0:-1]


def early_equipment(world: DoomTheDarkAgesWorld, pool: Counter[str]) -> None:
    early = world.multiworld.early_items[world.player]
    if world.options.early_shield_block and pool["Shield Block"]:
        early["Shield Block"] = 1
    if world.options.first_build:
        upgrades = [tree["levels"][0]["upgrade"]["name"] for tree in catalog.campaign["shop"]
                    if tree["base"] in world.loadout[:2]]
        if available := [name for name in upgrades if pool[name]]:
            early[world.random.choice(available)] = 1


def shrine_funds(world: DoomTheDarkAgesWorld, initial: Counter[str], slots: int,
                 trap_percent: int) -> tuple[Counter[str], int]:
    funds = currency_packs(world, initial, slots, 0)
    traps = max(0, slots - funds.total()) * trap_percent // 100
    slots -= traps
    if world.options.extra_resources:
        funds = currency_packs(world, initial, slots, world.options.extra_resources.value)

    if funds.total() > slots:
        # one Wraithstone is worth a larger share of its budget than 25 Gold
        change = sorted((pack["amount"] / catalog.budget[unit], pack["name"])
                        for unit, packs in catalog.currencies.items() for pack in packs)
        for _, name in change:
            while funds[name] and funds.total() > slots:
                funds[name] -= 1
                world.push_precollected(world.create_item(name))
    return funds, traps


def currency_packs(world: DoomTheDarkAgesWorld, initial: Counter[str], slots: int, percent: int) -> Counter[str]:
    funds: Counter[str] = Counter()
    splits = []
    rewards: Counter[str] = Counter()
    for chapter in world.route:
        for check in world.chapter_checks(chapter):
            rewards.update(check.get("funds", {}))
            if check["category"] in {"Ruby", "Wraithstone"}:
                rewards.update(check["physical"])
    for unit, packs in catalog.currencies.items():
        credit = sum(initial[pack["name"]] * pack["amount"] for pack in packs)
        sizes = sorted(packs, key=lambda pack: -pack["amount"])
        budget = catalog.budget[unit]
        quantum = sizes[-1]["amount"]
        bonus = ceil(budget * percent / (100 * quantum)) * quantum
        remaining = max(0, budget + bonus - credit)
        # keep map and challenge rewards inside the Shrine budget
        singles = min(remaining, rewards[unit]) // quantum
        remaining -= singles * quantum
        for pack in sizes:
            count, remaining = divmod(remaining, pack["amount"])
            funds[pack["name"]] = count
        funds[sizes[-1]["name"]] += singles
        if remaining:
            raise OptionError(f"Cannot supply the remaining {remaining} {unit} for {world.player_name}'s Shrine.")
        for i, large in enumerate(sizes):
            for small in sizes[i + 1:]:
                ratio, remainder = divmod(large["amount"], small["amount"])
                if not remainder:
                    splits.append((large["name"], small["name"], ratio))
                    break

    # keep room outside the shop for the money that opens it
    pickups = sum(len(world.chapter_checks(ch)) for ch in world.route)
    room = max(0, min(slots, pickups - len(world.locked)) - funds.total())
    rubies = min(funds["15 Rubies"], room // 2)
    funds["15 Rubies"] -= rubies
    funds["5 Rubies"] += 3 * rubies
    room -= 2 * rubies
    if room >= 4 and funds["2500 Gold"]:
        funds["2500 Gold"] -= 1
        funds["500 Gold"] += 5
        room -= 4
    extra = min(room, (slots - funds.total()) * world.options.currency_distribution.value // 3)
    while extra > 0:
        choices = [split for split in splits if funds[split[0]] and split[2] - 1 <= extra]
        if not choices:
            break
        large_name, small_name, ratio = world.random.choice(choices)
        funds[large_name] -= 1
        funds[small_name] += ratio
        extra -= ratio - 1
    return funds


def filler_weights(options: DarkAgesOptions) -> dict[str, int]:
    weights = catalog.fillers.copy()
    profile = options.resource_profile
    if profile != "balanced":
        for name in weights:
            small = name in {"Small Health", "Small Armor", "10 Gold", "Adaptive Ammo Cache"}
            if small == (profile == "lean"):
                weights[name] *= 3
    weights.update(options.filler_weights.value)
    if options.extra_resources.value in {0, 100}:
        weights = {name: weight for name, weight in weights.items() if catalog.items[name]["action"] != "bonus_gold"}
    return weights
