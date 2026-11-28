import unittest

import dex_data
from guide_data import GuideDatabase, STAT_LABELS, get_guide_database


def location(name, *, season="任意", period="rarity_day", quantity=5, method="草地", region="关都", level=20):
    return {"location": name, "region_name": region, "type": method, "season": season,
            "min_level": level, "max_level": level + 2, period: "5%",
            "is_horde_3x": quantity == 3, "is_horde_5x": quantity == 5}


def species(identifier, stat, locations, amount=1):
    return {"id": identifier, "name": f"精灵{identifier}", "locations": locations, "types": ["NORMAL"],
            "evolutions": [], "yields": {f"ev_{stat}": amount}}


def database(*records):
    return GuideDatabase({"schema_version": 1, "species": list(records)})


class MatchupTests(unittest.TestCase):
    def test_pokemmo_uses_gen5_chart_without_fairy(self):
        self.assertNotIn("FAIRY", dex_data.TYPE_KEYS)
        steel = dict(dex_data.damage_multipliers(("STEEL",)))
        self.assertEqual(steel["GHOST"], .5)
        self.assertEqual(steel["DARK"], .5)
        self.assertEqual(steel["POISON"], 0)

    def test_dual_types_stack_and_neutral_is_omitted(self):
        groups = dict(dex_data.matchup_groups(("FIRE", "FLYING")))
        self.assertEqual(groups[4], ("ROCK",))
        self.assertEqual(groups[.25], ("GRASS", "BUG"))
        self.assertEqual(groups[0], ("GROUND",))
        self.assertNotIn(1, groups)

    def test_repeated_single_type_is_shown_once(self):
        self.assertEqual(dex_data.species_types({"types": ["FIRE", "FIRE"]}), ("FIRE",))


class SpeciesFactsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.database = get_guide_database()

    def test_gender_split(self):
        self.assertEqual(dex_data.gender_split(31), (87.5, 12.5))
        self.assertEqual(dex_data.gender_split(254), (0.0, 100.0))
        self.assertEqual(dex_data.gender_split(0), (100.0, 0.0))
        self.assertIsNone(dex_data.gender_split(255))

    def test_english_names_keep_punctuation(self):
        self.assertEqual(dex_data.english_name(6), "Charizard")
        self.assertEqual(dex_data.english_name(122), "Mr. Mime")
        self.assertEqual(dex_data.english_name(250), "Ho-Oh")

    def test_evolution_tree_starts_at_root_and_branches(self):
        tree = dex_data.evolution_tree(self.database, 25)
        self.assertEqual([[node.species_id for node in stage] for stage in tree.stages()], [[172], [25], [26]])
        eevee = dex_data.evolution_tree(self.database, 197)
        self.assertEqual(eevee.species_id, 133)
        self.assertEqual(len(eevee.children), 7)
        conditions = {node.species_id: node.condition for node in eevee.children}
        self.assertEqual(conditions[134], "使用水之石")
        self.assertEqual(conditions[197], "夜晚亲密度高时升级")
        self.assertEqual(dex_data.evolution_tree(self.database, 128).children, ())

    def test_evolution_conditions_are_readable(self):
        cases = {
            (6, 0): "Lv.36", (463, 1): "学会滚动后升级", (226, 1): "队伍有铁炮鱼时升级",
            (589, 1): "与小嘴蜗交换", (617, 1): "与盖盖虫交换", (186, 1): "携带王者之证交换",
        }
        for (target, _index), text in cases.items():
            tree = dex_data.evolution_tree(self.database, target)
            node = next(node for stage in tree.stages() for node in stage if node.species_id == target)
            self.assertEqual(node.condition, text)

    def test_learnset_groups_methods_and_sorts_levels(self):
        moves = dex_data.learnset(self.database.by_id[6])
        self.assertEqual(set(moves), {"升级", "遗传", "教学", "学习器", "其他"})
        levels = [level for level, _name in moves["升级"]]
        self.assertEqual(levels, sorted(levels))
        self.assertTrue(moves["学习器"])


class HordeSpotTests(unittest.TestCase):
    def test_location_view_keeps_all_members_and_highlights_searched_species(self):
        db = database(species(1, "hp", [location("森林")]), species(4, "attack", [location("森林")]),
                      species(7, "speed", [location("别处")]))
        spots = dex_data.horde_spots(db, "精灵1")
        self.assertEqual([spot.location for spot in spots], ["森林"])
        self.assertEqual([(m.species_id, m.highlighted) for m in spots[0].members], [(1, True), (4, False)])
        self.assertEqual(len(dex_data.horde_spots(db)), 2)

    def test_location_view_respects_season_and_size_filters(self):
        db = database(species(1, "hp", [location("森林", season="春")]),
                      species(4, "attack", [location("森林", season="冬", quantity=3)]))
        spring = dex_data.horde_spots(db, season="春")
        self.assertEqual([m.species_id for m in spring[0].members], [1])
        self.assertEqual(dex_data.horde_spots(db, quantity="3只")[0].quantities, (3,))

    def test_companions_only_share_matching_conditions(self):
        db = database(species(1, "hp", [location("森林", season="春")]),
                      species(4, "attack", [location("森林", season="春")]),
                      species(7, "speed", [location("森林", season="冬")]))
        spot = dex_data.species_horde_spots(db, 1)[0]
        self.assertEqual(spot.companions, (4,))
        self.assertEqual(spot.conditions, frozenset({("春", "白天")}))

    def test_condition_summary(self):
        self.assertEqual(dex_data.condition_summary(dex_data.ALL_CONDITIONS), "全年 · 全天")
        self.assertEqual(dex_data.condition_summary({("春", "夜晚"), ("夏", "夜晚")}), "春/夏 · 夜晚")
        self.assertEqual(dex_data.condition_summary({("春", "白天"), ("夏", "夜晚")}), "春白天；夏夜晚")


class EffortSpotTests(unittest.TestCase):
    def test_spots_follow_purity_from_all_hordes(self):
        db = database(species(1, "hp", [location("纯点"), location("混点")], amount=2),
                      species(4, "attack", [location("混点", quantity=3)]))
        spots = dex_data.effort_spots(db, "hp")
        self.assertEqual([spot.location for spot in spots], ["纯点"])
        self.assertEqual(spots[0].best, 10)
        self.assertEqual(dex_data.effort_spots(db, "hp", quantity="5只", query="混点"), [])

    def test_sorted_by_total_per_horde(self):
        db = database(species(1, "speed", [location("三只", quantity=3)], amount=2),
                      species(4, "speed", [location("五只", quantity=5)], amount=2))
        self.assertEqual([spot.location for spot in dex_data.effort_spots(db, "speed")], ["五只", "三只"])

    def test_real_snapshot_matches_species_grouping(self):
        db = get_guide_database()
        for stat in STAT_LABELS:
            spots = dex_data.effort_spots(db, stat)
            self.assertEqual({m.species_id for spot in spots for m in spot.members},
                             {group.species_id for group in db.find_effort_spots(stat=stat)})
            for spot in spots[:20]:
                for season, period in spot.conditions:
                    self.assertIn((spot.key, season, period), db.pure_effort_conditions)


if __name__ == "__main__":
    unittest.main()
