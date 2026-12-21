from test.bases import WorldTestBase

from .. import DoomTheDarkAgesWorld, catalog


class DarkAgesTestBase(WorldTestBase):
    game = catalog.GAME
    world: DoomTheDarkAgesWorld

    def setUp(self) -> None:
        self.world_setup(seed=2)

    def test_empty_state_can_reach_something(self) -> None:
        reachable = self.multiworld.get_reachable_locations(self.multiworld.state, self.player)
        self.assertTrue(any(location.address is not None for location in reachable))

    def test_slot_data(self) -> None:
        slot = self.world.fill_slot_data()
        self.assertEqual(set(slot), {
            "world_version", "mission_complete_checks", "gold_pile_checks", "campaign", "chapter_order", "chapters",
            "starting_chapters", "goal_chapter_as_item", "loadout", "death_link", "death_link_mode",
            "deaths_before_sending", "split_shield_saw_capabilities", "add_secret_keys_to_pool", "max_life_sigils",
            "trap_safety", "mastery_requirements",
        })
        self.assertEqual(slot["world_version"], self.world.world_version.as_simple_string())
        self.assertEqual(slot["campaign"], catalog.campaign["key"])
        self.assertEqual(slot["chapter_order"], self.options["chapter_order"])
        self.assertEqual(slot["gold_pile_checks"], self.options.get("gold_pile_checks", "grouped"))
        self.assertIs(slot["goal_chapter_as_item"], self.options.get("goal_chapter_as_item", False))
        self.assertIs(slot["death_link"], self.options.get("death_link", False))
        self.assertEqual(slot["max_life_sigils"], self.options.get("max_life_sigils", 99))
        self.assertIs(slot["trap_safety"], self.options.get("trap_safety", True))
        self.assertEqual(slot["mastery_requirements"], self.options.get("mastery_requirements", "original"))
        self.assertEqual(slot["death_link_mode"], self.options.get("death_link_mode", "soft"))
        self.assertEqual(slot["deaths_before_sending"], self.options.get("deaths_before_sending", 1))

        split = self.options.get("split_shield_saw_capabilities", False)
        self.assertIs(slot["split_shield_saw_capabilities"], split)
        self.assertIs(slot["add_secret_keys_to_pool"], self.options.get("add_secret_keys_to_pool", False))

        route = slot["chapters"]
        regions = {ch["number"]: self.world.get_region(ch["name"]) for ch in self.world.route}
        self.assertEqual(len(route), self.options.get("chapter_count", len(catalog.chapters)))
        self.assertCountEqual(route, regions)
        self.assertEqual(route[-1], catalog.chapters[-1]["number"])
        state = self.multiworld.state
        starts = [n for n, region in regions.items() if region.can_reach(state)]
        self.assertCountEqual(slot["starting_chapters"], starts)
        if slot["chapter_order"] == "linear":
            self.assertEqual(route, sorted(route))
        if slot["chapter_order"] != "chapter_access":
            self.assertEqual(slot["starting_chapters"], route[:1])
            for index, chapter in enumerate(route):
                self.assertFalse(self.multiworld.has_beaten_game(state, self.player))
                self.assertEqual([n for n in route[index:] if regions[n].can_reach(state)], [chapter])
                if chapter in (1, 2):
                    event = self.world.get_location(regions[chapter].name + " Complete")
                    if not index:
                        mode = self.world.options.logic_difficulty
                        if split:
                            ready = mode == "nightmare" or (chapter == 1 and mode == "ultra_violence")
                        else:
                            ready = chapter == 1 or mode != "aspiring_slayer"
                        self.assertEqual(event.can_reach(state), ready)
                    for item in (*catalog.capacities, "Shield Block"):
                        if event.can_reach(state):
                            break
                        state.collect(self.world.create_item(item), prevent_sweep=True)
                    self.assertTrue(event.can_reach(state))
                    if chapter == 2:
                        self.assertTrue(self.can_reach_location("Hebeth - Demonic Essence - Commander"))
                state.sweep_for_advancements(regions[chapter].locations)
            self.assertTrue(self.multiworld.has_beaten_game(state, self.player))

        initial = self.multiworld.precollected_items[self.player]
        pool = [item.name for item in self.multiworld.itempool]
        base = ["Shield Block", "Shield Parry", "Shield Throw Damage"]
        expected = [self.world.item_id_to_name[code] for code in slot["loadout"]]
        self.assertCountEqual([item.name for item in initial], expected if split else expected + base)
        for name in base:
            self.assertEqual(pool.count(name), int(split))
        for name in ("Shield Saw", "Shield Charge", "Shield Recall Slam"):
            self.assertEqual(pool.count(name), 1)
        weapon, melee, shield = (self.world.item_id_to_name[code] for code in slot["loadout"])
        self.assertIn(weapon, catalog.starters)
        self.assertIn(melee, catalog.melees)
        self.assertEqual(shield, catalog.shield)
