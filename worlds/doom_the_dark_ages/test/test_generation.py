from typing import ClassVar

from .. import catalog
from . import bases


class TestLinear(bases.DarkAgesTestBase):
    options: ClassVar = {"chapter_order": "linear", "logic_difficulty": "aspiring_slayer", "extra_resources": 0}

    def test_local_key(self) -> None:
        self.assertNotIn("Secret Key Village of Khalim", [item.name for item in self.multiworld.itempool])
        locations = {location.name for location in self.multiworld.get_locations(self.player)}
        self.assertNotIn("Village of Khalim - Secret Key - Outer Ruins", locations)
        self.assertTrue(self.can_reach_location("Village of Khalim - Life Sigil - Secret Door"))

    def test_shrine_budget(self) -> None:
        self.collect(self.multiworld.itempool)
        for unit, packs in catalog.currencies.items():
            with self.subTest(currency=unit):
                levels = [level for level in catalog.shop_checks if level["currency"] == unit]
                amounts = {pack["name"]: pack["amount"] for pack in packs}
                coins = self.get_items_by_name(amounts)
                self.assertEqual(sum(amounts[item.name] for item in coins), sum(level["cost"] for level in levels))
                self.assertTrue(all(self.can_reach_location(level["name"]) for level in levels))
                self.remove(coins[0])
                self.assertFalse(any(self.can_reach_location(level["name"]) for level in levels))
                self.collect(coins[0])


class TestChapterAccess(bases.DarkAgesTestBase):
    options: ClassVar = {
        "chapter_order": "chapter_access", "goal_chapter_as_item": True,
        "death_link": True, "death_link_mode": "hardcore",
        "split_shield_saw_capabilities": True, "add_secret_keys_to_pool": True,
    }

    def test_secret_door(self) -> None:
        if not self.can_reach_region("Village of Khalim"):
            self.collect_by_name("Village of Khalim Access")
        self.assertTrue(self.can_reach_location("Village of Khalim - Secret Key - Outer Ruins"))
        behind_door = "Village of Khalim - Life Sigil - Secret Door"
        self.assertFalse(self.can_reach_location(behind_door))
        self.collect_by_name("Secret Key Village of Khalim")
        self.assertTrue(self.can_reach_location(behind_door))

    def test_public_ids(self) -> None:
        for item_id, location_id, item, location in (
            (51000052, 51101002, "Life Sigil", "Hebeth - Gold - Shrine Approach"),
            (51000061, 51100001, "500 Gold", "Village of Khalim - Toy - Village"),
            (51000101, 51102001, "Combat Shotgun Upgrade: Incendiary", "Sentinel Shrine - Combat Shotgun - Incendiary Shells"),
            (51000035, 51101069, "Shield Throw Damage", "Hebeth - Shield Saw Pod - Landing Site"),
            (51000083, 51102101, "Barrier Core Access", "Mastery Challenge - Combat Shotgun"),
        ):
            self.assertEqual(self.world.create_item(item).code, item_id)
            self.assertEqual(self.world.get_location(location).address, location_id)
        self.assertFalse(self.can_reach_region("Barrier Core"))
        self.collect_by_name("Barrier Core Access")
        self.assertTrue(self.can_reach_region("Barrier Core"))


class TestRandomOrder(bases.DarkAgesTestBase):
    options: ClassVar = {"chapter_order": "random_order", "logic_difficulty": "nightmare", "add_secret_keys_to_pool": True}


class TestExtraRewards(bases.DarkAgesTestBase):
    options: ClassVar = {
        "chapter_order": "linear", "trap_percentage": 50,
        "extra_resources": 0,
        "enabled_traps": {"Imp Trap", "Soldier Trap"}, "trap_weights": {"Soldier Trap": 0},
        "filler_weights": {name: int(name == "Small Health") for name in catalog.fillers},
    }

    def test_extra_rewards_preserve_shrine_budget(self) -> None:
        self.multiworld.itempool.clear()
        for name in ("Holy Swarm", "Ground Fissure", "Auto Cannon"):
            self.multiworld.push_precollected(self.world.create_item(name))
        self.world.create_items()
        items = self.multiworld.itempool
        extras = [item for item in items if item.name in catalog.traps or item.name in catalog.fillers]
        self.assertEqual({item.name for item in extras}, {"Imp Trap", "Small Health"})
        self.assertEqual(sum(item.trap for item in extras), len(extras) // 2)
        self.assertFalse(any(item.advancement for item in extras))
        self.collect([item for item in items if item not in extras])
        self.assertTrue(all(self.can_reach_location(level["name"]) for level in catalog.shop_checks))


class TestHebethStart(bases.DarkAgesTestBase):
    options: ClassVar = {
        "chapter_order": "linear", "chapter_count": 6, "chapter_pool": ["2", "3", "4", "5", "6", "7"],
        "split_shield_saw_capabilities": True, "extra_resources": 0,
    }

    def test_shield_damage_and_saw(self) -> None:
        leader = "Hebeth - Demonic Essence - Commander"
        self.assertTrue(self.can_reach_location("Hebeth - Shield Saw Pod - Landing Site"))
        self.collect_by_name("Shield Saw")
        self.assertFalse(self.can_reach_location(leader))
        self.collect_by_name("Shield Throw Damage")
        self.assertTrue(self.can_reach_location(leader))

    def test_defensive_loadout(self) -> None:
        self.collect_by_name("Shield Block")
        self.assertTrue(self.can_reach_location("Hebeth - Demonic Essence - Commander"))
