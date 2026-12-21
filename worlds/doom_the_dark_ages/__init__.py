from collections import Counter
from collections.abc import Sequence
from functools import cached_property
from typing import Any, ClassVar

from BaseClasses import Item, ItemClassification, Location, MultiWorld, Region, Tutorial
from Options import OptionError
from worlds.AutoWorld import WebWorld, World
from worlds.generic.Rules import add_item_rule
from worlds.LauncherComponents import Component, Type, components, launch

from . import catalog, generation, rules
from .catalog import GAME
from .options import DarkAgesOptions, option_groups, option_presets

CLIENT_NAME = "DOOM The Dark Ages Client"


def launch_client(*args: str) -> None:
    from .client import main

    launch(main, name=CLIENT_NAME, args=args)


components.append(
    Component(
        CLIENT_NAME,
        func=launch_client,
        game_name=GAME,
        supports_uri=True,
        component_type=Type.CLIENT,
        description="Connect DOOM: The Dark Ages to Archipelago.",
    )
)


class DarkAgesItem(Item):
    game = GAME
    linked_reward: Item | None = None


class DarkAgesLocation(Location):
    game = GAME
    reserved_reward = False


class DoomTheDarkAgesWeb(WebWorld):
    game = GAME
    theme = "stone"
    rich_text_options_doc = True
    tutorials: ClassVar[list[Tutorial]] = [
        Tutorial(
            "Multiworld Setup Guide",
            "Set up The Dark Archipelago, generate a campaign and join a room.",
            "English",
            "setup_en.md",
            "setup/en",
            ["The Dark Archipelago"],
        )
    ]
    option_groups = option_groups
    options_presets = option_presets


class DoomTheDarkAgesWorld(World):
    """Explore the Sentinel homeworld, trade at the Shrine and defend the Barrier Core."""

    game = GAME
    web = DoomTheDarkAgesWeb()
    options_dataclass = DarkAgesOptions
    options: DarkAgesOptions
    topology_present = True
    required_client_version = (0, 6, 7)
    item_name_to_id: ClassVar[dict[str, int]] = {name: item["id"] for name, item in catalog.items.items()}
    location_name_to_id: ClassVar[dict[str, int]] = {name: loc["id"] for name, loc in catalog.locations.items()}
    item_name_groups = catalog.item_groups
    location_name_groups = catalog.location_groups

    route: list[catalog.Chapter]
    starts: list[catalog.Chapter]
    locked: list[catalog.Chapter]
    goal_as_item: bool
    loadout: list[str]

    def generate_early(self) -> None:
        order = self.options.chapter_order
        self.goal_as_item = order == "chapter_access" and bool(self.options.goal_chapter_as_item)
        self.route = generation.chapter_route(self)
        selected, goal = self.route[:-1], self.route[-1]
        self.starts = selected[:1]
        self.locked = []
        if order == "chapter_access":
            self.starts = self.random.sample(selected, min(self.options.starting_chapters.value, len(selected)))
            self.locked = [ch for ch in selected if ch not in self.starts]
            if self.goal_as_item:
                self.locked.append(goal)

        initial = self.options.start_inventory.value
        for name, count in initial.items():
            action = catalog.items[name]["action"]
            if action == "secret_key" and count and not self.options.add_secret_keys_to_pool:
                raise OptionError(f"{self.player_name} must enable Add Secret Keys to Pool to start with {name}.")
            if action == "chapter_access":
                raise OptionError(f"{self.player_name} must use Starting Chapters to unlock {name}.")
            if action == "essence":
                if count > catalog.capacities[name]:
                    raise OptionError(
                        f"{self.player_name} can only start with {catalog.capacities[name]} copies of {name}."
                    )
            elif count > 1 and action not in {"currency", "life_sigil"} and name not in catalog.fillers:
                raise OptionError(f"{self.player_name} can only start with one copy of {name}.")

        weapon = self.options.starting_weapon_class
        melee = self.options.starting_melee
        self.loadout = [
            catalog.starter_classes[weapon.current_key] if weapon else self.random.choice(catalog.starters),
            melee.current_option_name if melee else self.random.choice(catalog.melees),
            catalog.shield,
        ]
        capabilities = [] if self.options.split_shield_saw_capabilities else catalog.shield_capabilities
        for name in [*self.loadout, *capabilities]:
            if not initial.get(name):
                self.push_precollected(self.create_item(name))

    def chapter_checks(self, chapter: catalog.Chapter) -> list[catalog.Check]:
        grouped = self.options.gold_pile_checks == "grouped"
        checks = [check for check in chapter["locations"]
                  if (self.options.add_secret_keys_to_pool or check["category"] != "Secret Key")
                  and not (grouped and check["id"] in catalog.individual_piles)]
        if grouped:
            checks.extend(chapter.get("gold_groups", []))
        return checks

    def create_regions(self) -> None:
        def region(name: str, checks: Sequence[catalog.Check] = ()) -> Region:
            result = Region(name, self.player, self.multiworld)
            result.add_locations({check["name"]: check["id"] for check in checks}, DarkAgesLocation)
            self.multiworld.regions.append(result)
            return result

        menu = region(self.origin_region_name)
        shrine = region("Sentinel Shrine", catalog.shop_checks)
        challenges = region("Mastery Challenges", catalog.masteries)
        for chapter in self.route:
            area = region(chapter["name"], self.chapter_checks(chapter))
            menu.connect(area, chapter["access"]["name"])
            if chapter.get("shrines"):
                area.connect(shrine)
            if chapter.get("slayer"):
                area.connect(challenges)
            event = rules.cleared(chapter)
            finish = DarkAgesLocation(self.player, event, None, area)
            finish.place_locked_item(DarkAgesItem(event, ItemClassification.progression, None, self.player))
            area.locations.append(finish)

    def create_item(self, name: str) -> DarkAgesItem:
        if name in catalog.progression:
            classification = ItemClassification.progression
        elif name in catalog.traps:
            classification = ItemClassification.trap
        elif name in catalog.item_groups["Filler"]:
            classification = ItemClassification.filler
        else:
            classification = ItemClassification.useful
        return DarkAgesItem(name, classification, self.item_name_to_id[name], self.player)

    @cached_property
    def _filler_weights(self) -> dict[str, int]:
        weights = generation.filler_weights(self.options)
        if group := self.multiworld.groups.get(self.player):
            for player in group["players"]:
                member = self.multiworld.worlds[player]
                if isinstance(member, DoomTheDarkAgesWorld):
                    allowed = generation.filler_weights(member.options)
                    weights = {name: weight for name, weight in weights.items() if allowed.get(name)}
            if not any(weights.values()):
                raise OptionError(f"Item Link {self.player_name} needs a filler enabled for every member.")
        elif not any(weights.values()):
            raise OptionError(f"{self.player_name} needs at least one positive Filler Weight.")
        return weights

    def get_filler_item_name(self) -> str:
        weights = self._filler_weights
        return self.random.choices(list(weights), weights=list(weights.values()))[0]

    def create_filler(self) -> DarkAgesItem:
        item = self.create_item(self.get_filler_item_name())
        if not item.useful and (self.player in self.multiworld.groups or self.options.item_links):
            item.linked_reward = self.create_item("Life Sigil")
        return item

    def create_items(self) -> None:
        initial = Counter(item.name for item in self.multiworld.precollected_items[self.player])
        pool = Counter(
            item["name"] for item in catalog.campaign["items"]
            if item["action"] in {"weapon", "melee", "shield", "shield_ability", "rune"}
        )
        pool.update(catalog.capacities)
        pool.update(level["upgrade"]["name"] for level in catalog.shop_checks)
        pool.update(ch["access"]["name"] for ch in self.locked)
        for chapter in self.route:
            for check in self.chapter_checks(chapter):
                reward = check.get("reward")
                if reward and catalog.items[reward]["action"] in {"life_sigil", "secret_key"}:
                    pool[reward] += 1
        pool -= initial

        slots = len(self.multiworld.get_unfilled_locations(self.player))
        weights = {name: self.options.trap_weights.value.get(name, 1)
                   for name in sorted(self.options.enabled_traps.value)}
        trap_percent = self.options.trap_percentage.value if any(weights.values()) else 0
        funds, count = generation.shrine_funds(self, initial, slots - pool.total(), trap_percent)
        pool.update(funds)
        generation.early_equipment(self, pool)
        needed = pool.total()
        if needed > slots:
            raise OptionError(
                f"{self.player_name} has {needed} items for {slots} checks. "
                "Increase Chapter Count or add equipment to start_inventory."
            )
        self.multiworld.itempool.extend(self.create_item(name) for name in pool.elements())
        for _ in range(slots - needed - count):
            self.multiworld.itempool.append(self.create_item(self.get_filler_item_name()))
        if count:
            traps = self.random.choices(list(weights), weights=list(weights.values()), k=count)
            self.multiworld.itempool.extend(self.create_item(name) for name in traps)

    def set_rules(self) -> None:
        rules.set_rules(self)

    def generate_basic(self) -> None:
        rules.reward_rules(self)

    @classmethod
    def stage_fill_hook(cls, multiworld: MultiWorld, progitempool: list[Item], usefulitempool: list[Item],
                        filleritempool: list[Item], fill_locations: list[Location]) -> None:
        if not multiworld.get_game_groups(cls.game):
            return

        def reserved(loc: Location) -> bool:
            return isinstance(loc, DarkAgesLocation) and loc.reserved_reward

        fill_locations.sort(key=reserved, reverse=True)
        # only automatic replacements can cover a shortage after progression placement
        for loc in fill_locations:
            if not reserved(loc):
                break
            add_item_rule(loc, lambda item, accepts=loc.item_rule: (
                isinstance(item, DarkAgesItem) and item.linked_reward is not None and accepts(item.linked_reward)
            ), combine="or")

    @classmethod
    def stage_post_fill(cls, multiworld: MultiWorld) -> None:
        if not multiworld.get_game_groups(cls.game):
            return
        for index, item in enumerate(multiworld.itempool):
            if not isinstance(item, DarkAgesItem) or item.linked_reward is None:
                continue
            reward, item.linked_reward = item.linked_reward, None
            loc = item.location
            if isinstance(loc, DarkAgesLocation) and loc.reserved_reward:
                if not loc.can_fill(multiworld.state, reward, check_access=False):
                    raise OptionError(f"Cannot place {reward} at {loc}. Check the Item Link and reward settings.")
                item.location = None
                multiworld.itempool[index] = reward
                multiworld.push_item(loc, reward, False)

    def fill_slot_data(self) -> dict[str, Any]:
        return {
            "world_version": self.world_version.as_simple_string(),
            "mission_complete_checks": True,
            "gold_pile_checks": self.options.gold_pile_checks.current_key,
            "campaign": catalog.campaign["key"],
            "chapter_order": self.options.chapter_order.current_key,
            "chapters": [chapter["number"] for chapter in self.route],
            "starting_chapters": [chapter["number"] for chapter in self.starts],
            "goal_chapter_as_item": self.goal_as_item,
            "split_shield_saw_capabilities": bool(self.options.split_shield_saw_capabilities),
            "add_secret_keys_to_pool": bool(self.options.add_secret_keys_to_pool),
            "max_life_sigils": self.options.max_life_sigils.value,
            "trap_safety": bool(self.options.trap_safety),
            "mastery_requirements": self.options.mastery_requirements.current_key,
            "loadout": [self.item_name_to_id[name] for name in self.loadout],
            "death_link": bool(self.options.death_link),
            "death_link_mode": self.options.death_link_mode.current_key,
            "deaths_before_sending": self.options.deaths_before_sending.value,
        }
