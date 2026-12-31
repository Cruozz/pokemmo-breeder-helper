"""Android 资料 bridge: same data, filters and conditions as the Windows 图鉴 / 群怪分布 / 努力值 pages."""
import importlib.util
import json
from pathlib import Path
import unittest

import dex_data
from guide_data import get_guide_database, group_hordes

PATH = Path(__file__).resolve().parents[1] / "android-app/app/src/main/python/mobile_reference.py"
spec = importlib.util.spec_from_file_location("mobile_reference_test", PATH)
reference = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reference)


def call(name, *args):
    return json.loads(getattr(reference, name)(*args))


class MobileReferenceTests(unittest.TestCase):
    def test_options_list_every_filter_of_the_windows_pages(self):
        options = call("reference_options")
        self.assertEqual(options["speciesCount"], len(get_guide_database().species))
        self.assertEqual(options["sorts"][:2], ["图鉴编号", "种族值合计"])
        self.assertEqual(options["quantities"], ["全部群怪", "3只", "5只"])
        self.assertEqual([stat["key"] for stat in options["stats"]], ["hp", "attack", "defense", "sp_attack", "sp_defense", "speed"])
        self.assertNotIn("FAIRY", [item["key"] for item in options["types"]])
        self.assertEqual(options["regions"][0], "全部地区")

    def test_dex_list_filters_and_sorts_like_the_desktop(self):
        everything = call("dex_list", "{}")
        self.assertEqual(len(everything["items"]), len(get_guide_database().species))
        self.assertEqual(call("dex_list", json.dumps({"query": "133"}))["items"][0]["name"], "伊布")
        dragons = call("dex_list", json.dumps({"types": ["DRAGON", "FLYING"]}))["items"]
        self.assertIn(149, [item["id"] for item in dragons])
        first_gen = call("dex_list", json.dumps({"generation": 1}))["items"]
        self.assertTrue(first_gen and all(item["id"] <= 151 for item in first_gen))
        fastest = call("dex_list", json.dumps({"sort": "速度"}))["items"]
        self.assertEqual([item["value"] for item in fastest[:5]], sorted((item["value"] for item in fastest[:5]), reverse=True))

    def test_dex_detail_has_every_desktop_section(self):
        detail = call("dex_detail", 133)
        self.assertTrue(detail["ok"])
        self.assertEqual((detail["name"], detail["english"]), ("伊布", "Eevee"))
        self.assertEqual(len(detail["stats"]), 6)
        self.assertEqual(detail["statTotal"], sum(item["value"] for item in detail["stats"]))
        self.assertGreater(len(detail["evolution"][1]), 3)  # Eevee branches
        self.assertEqual([group["label"] for group in detail["moves"]], ["升级", "遗传", "教学", "学习器", "其他"])
        self.assertTrue(any(group["label"].startswith("无效") for group in detail["matchups"]))  # Ghost
        self.assertFalse(call("dex_detail", 99999)["ok"])
        for item in call("dex_detail", 41)["wild"]:
            self.assertTrue(set(map(tuple, item["conditions"])) <= dex_data.ALL_CONDITIONS)

    def test_hordes_by_species_and_location_match_the_shared_rules(self):
        database = get_guide_database()
        species = call("horde_species", json.dumps({"quantity": "5只"}))
        expected = {group.species_id for group in group_hordes(database.find_encounters(quantity="5只"))}
        self.assertEqual({item["id"] for item in species["items"]}, expected)
        first = species["items"][0]
        detail = call("horde_species_detail", first["id"], json.dumps({"quantity": "5只"}))
        self.assertTrue(detail["spots"])
        self.assertTrue(all(spot["quantity"].endswith("群") for spot in detail["spots"]))
        locations = call("horde_locations", json.dumps({"query": first["name"]}))["items"]
        self.assertTrue(any(member["highlighted"] and member["id"] == first["id"] for spot in locations for member in spot["members"]))

    def test_effort_spots_are_pure_and_sorted_by_yield(self):
        result = call("effort_spots", "speed", json.dumps({"region": "合众"}))
        self.assertTrue(result["items"])
        self.assertTrue(result["count"].startswith("速度"))
        bests = [item["best"] for item in result["items"]]
        self.assertEqual(bests, sorted(bests, reverse=True))
        self.assertTrue(all(item["region"] == "合众" for item in result["items"]))
        spots = dex_data.effort_spots(get_guide_database(), "speed", region="合众")
        self.assertEqual(len(result["items"]), len(spots))


if __name__ == "__main__":
    unittest.main()
