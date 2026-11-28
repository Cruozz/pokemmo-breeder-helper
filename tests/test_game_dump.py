from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from game_dump import NO_MONSTERS, SOURCE, box_summary, infer_box_pages, load_game_dump, plan_import, remap_boxes, suggest_account
from models import Monster
from storage import (data_dir, load_game_dump_path, load_inventory, save_game_dump_path, save_imported_inventory, save_inventory,
                     undo_last_inventory_deletion)


def game_monster(object_id: str, slot: int, species_id: int, species_name: str, ivs: str, **extra) -> dict:
    """Shape of one record in PokeMMO's data/monsters.json (Chinese client with a name mod)."""
    record = {
        "object_id": object_id, "slot": slot, "species_id": species_id, "species_name": species_name, "name": species_name,
        "gender": 0, "nature_name": "温和(Calm)", "ivs": ivs, "evs": "0/0/0/0/0/0", "level": 1,
        "ability_id": 158, "ability_name": "恶作剧之心", "held_item_id": 0, "held_item_name": "-",
        "moves": [{"pp_bonus": 0, "move_name": "剧毒", "move_id": 92}, {"pp_bonus": 0, "move_name": "顺风", "move_id": 366}],
        "alpha": False, "hidden_ability": False, "shiny": False, "secret_shiny": False, "particles": [],
        "form_id": 0, "form_name": "", "ot": "Someone",
    }
    record.update(extra)
    return record


def write_dump(directory: str, data: dict) -> Path:
    path = Path(directory) / "dump.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("info.xml", "<resource/>")
        archive.writestr("data/monsters.json", json.dumps(data, ensure_ascii=False))
    return path


class GameDumpTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {"LOCALAPPDATA": self.directory.name})
        self.environment.start()

    def tearDown(self):
        self.environment.stop()
        self.directory.cleanup()

    def dump(self, pc: list[dict], party: list[dict] | None = None):
        # The client currently writes accountPC as a verbatim copy of the character PC.
        return load_game_dump(write_dump(self.directory.name, {"pc": pc, "accountPC": list(pc), "battleBox": {}, "party": party or []}))

    def test_reads_exact_fields_and_maps_global_slots_to_pages(self):
        dump = self.dump([
            game_monster("1", 120, 547, "风妖精'草", "29/23/29/31/31/31", gender=1, nature_name="◆爽朗◆(Jolly)",
                         alpha=True, hidden_ability=True, held_item_id=5236, held_item_name="电气球"),
            game_monster("2", 652, 94, "耿鬼'幽毒", "31/31/0/18/25/19", particles=[{"particle_string_id": 10841, "particle_name": "灵棺"}]),
            game_monster("3", 227, 53, "猫老大'普", "1/2/3/4/5/6", form_id=1, form_name="忍者(Ninja)"),
            game_monster("4", 587, 586, "萌芽鹿'普草", "6/5/4/3/2/1", form_id=3, form_name="Winter Form", gender=-1),
        ], party=[game_monster("9", 0, 130, "暴鲤龙'水飞", "1/1/1/1/1/1")])
        self.assertEqual(len(dump.stored), 4)
        self.assertEqual([item.species for item in dump.loose], ["暴鲤龙"])
        first, second, ninja, winter = dump.stored
        self.assertEqual((first.page, first.slot, first.position_label), ("3", "1", "3-1,1"))
        self.assertEqual((second.page, second.slot, second.position_label), ("11", "53", "11-6,3"))
        self.assertEqual((first.species, first.gender, first.nature, first.ivs), ("风妖精", "F", "爽朗", [29, 23, 29, 31, 31, 31]))
        self.assertEqual((first.ability, first.held_item, first.moves), ("恶作剧之心", "电气球", ["剧毒", "顺风"]))
        self.assertTrue(first.is_alpha and first.has_hidden_ability and first.verified)
        self.assertEqual((first.source, first.game_object_id), (SOURCE, "1"))
        self.assertTrue(first.egg_groups)
        self.assertEqual(second.held_item, "")
        self.assertEqual(second.particles, ["sarcophagus"])
        self.assertEqual((ninja.is_costume, ninja.costume_id), (True, "ninja"))
        self.assertEqual((winter.is_costume, winter.gender), (False, "N"))

    def test_rejects_exports_without_owned_pokemon(self):
        path = Path(self.directory.name) / "dump.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("info/monsters.json", "[]")
        with self.assertRaisesRegex(ValueError, "已拥有的宝可梦"):
            load_game_dump(path)
        self.assertIn("dump.zip", NO_MONSTERS)

    def test_plan_updates_adds_and_keeps_conflicts_and_gone_rows_unless_chosen(self):
        dump = self.dump([
            game_monster("1", 120, 547, "风妖精'草", "29/23/29/31/31/31"),
            game_monster("2", 121, 94, "耿鬼'幽毒", "31/31/0/18/25/19"),
            game_monster("3", 122, 53, "猫老大'普", "1/2/3/4/5/6"),
        ], party=[game_monster("9", 0, 130, "暴鲤龙'水飞", "1/1/1/1/1/1")])
        ocr_row = Monster(id="ocr", account="角色甲", page="3", slot="1", species="风妖精", ivs=[29, 23, None, 31, 31, 31],
                          moves=["剧毒", "顺凤"], verified=False, notes="手写备注", breeding_target_key="target", costume_lineage="line")
        occupant = Monster(id="occupant", account="角色甲", page="3", slot="3", species="皮卡丘", ivs=[0] * 6)
        gone = Monster(id="gone", account="角色甲", page="4", slot="1", species="伊布", ivs=[2] * 6)
        in_party = Monster(id="party", account="角色甲", page="4", slot="2", species="暴鲤龙", ivs=[1] * 6)
        other = Monster(id="other", account="角色乙", page="3", slot="2", species="耿鬼", ivs=[9] * 6)
        inventory = [ocr_row, occupant, gone, in_party, other]

        plan = plan_import(inventory, dump, "角色甲")
        self.assertEqual([item.existing.id for item in plan.updated], ["ocr"])
        merged = plan.updated[0].merged
        self.assertEqual((merged.id, merged.ivs, merged.moves, merged.verified), ("ocr", [29, 23, 29, 31, 31, 31], ["剧毒", "顺风"], True))
        self.assertEqual((merged.notes, merged.breeding_target_key, merged.costume_lineage, merged.game_object_id), ("手写备注", "target", "line", "1"))
        self.assertIn("技能 顺凤→顺风", plan.updated[0].changes)
        self.assertIn("个体值 29/23/29/31/31/31", plan.updated[0].changes)
        self.assertIn("核对状态", plan.updated[0].changes)
        self.assertEqual([item.species for item in plan.added], ["耿鬼"])
        self.assertEqual([(old.id, new.species) for old, new in plan.conflicts], [("occupant", "猫老大")])
        self.assertEqual([item.id for item in plan.missing], ["gone"])

        kept, deleted = plan.apply(inventory)
        self.assertEqual(deleted, [])
        self.assertEqual({item.id for item in kept} - {"ocr", "occupant", "gone", "party", "other"}, {kept[-1].id})
        self.assertEqual((kept[-1].account, kept[-1].species, kept[-1].position_label), ("角色甲", "耿鬼", "3-1,2"))
        replaced, deleted = plan.apply(inventory, replace_conflicts=True, remove_missing=True)
        self.assertEqual({item.id for item in deleted}, {"occupant", "gone"})
        self.assertEqual(sorted(item.species for item in replaced if item.account == "角色甲"), sorted(["风妖精", "暴鲤龙", "耿鬼", "猫老大"]))

    def test_follows_game_object_across_characters_and_rearranged_boxes(self):
        dump = self.dump([
            game_monster("1", 125, 547, "风妖精'草", "29/23/29/31/31/31"),
            game_monster("2", 126, 94, "耿鬼'幽毒", "31/31/0/18/25/19"),
        ])
        traded = Monster(id="traded", account="角色丙", page="9", slot="9", species="风妖精", ivs=[29, 23, 29, 31, 31, 31], game_object_id="1")
        rearranged = Monster(id="rearranged", account="角色甲", page="5", slot="5", species="耿鬼", ivs=[31, 31, 0, 18, 25, 19])
        plan = plan_import([traded, rearranged], dump, "角色甲")
        self.assertEqual((plan.added, plan.conflicts, plan.missing), ([], [], []))
        by_id = {item.existing.id: item for item in plan.matched}
        self.assertEqual((by_id["traded"].merged.account, by_id["traded"].merged.position_label), ("角色甲", "3-1,6"))
        self.assertTrue(any(change.startswith("账号") for change in by_id["traded"].changes))
        self.assertEqual(by_id["rearranged"].merged.position_label, "3-1,7")

    def test_reordered_box_tabs_keep_the_pages_seen_in_game(self):
        # Box 2 was dragged to page 8 in the game; the export still calls it box 2.
        dump = self.dump([
            game_monster("1", 61, 547, "风妖精'草", "29/23/29/31/31/31"),
            game_monster("2", 120, 94, "耿鬼'幽毒", "31/31/0/18/25/19"),
            game_monster("3", 180, 53, "猫老大'普", "1/2/3/4/5/6"),
        ])
        rows = [Monster(id="moved", account="角色乙", page="8", slot="2", species="风妖精", ivs=[29, 23, 29, 31, 31, 31]),
                Monster(id="kept", account="角色乙", page="3", slot="1", species="耿鬼", ivs=[31, 31, 0, 18, 25, 19])]
        self.assertEqual(suggest_account(rows, dump), ("角色乙", 2))
        self.assertEqual([(box, count, first.species) for box, count, first in box_summary(dump)], [(2, 1, "风妖精"), (3, 1, "耿鬼"), (4, 1, "猫老大")])
        pages = infer_box_pages(rows, dump, "角色乙")
        self.assertEqual(pages, {2: 8, 3: 3})
        unmapped = {item.existing.id: item for item in plan_import(rows, dump, "角色乙").matched}
        self.assertIn("仓位 8-1,2→2-1,2", unmapped["moved"].changes)
        plan = plan_import(rows, remap_boxes(dump, {**pages, 4: 5}), "角色乙")
        matched = {item.existing.id: item for item in plan.matched}
        self.assertEqual({key: item.merged.position_label for key, item in matched.items()}, {"moved": "8-1,2", "kept": "3-1,1"})
        self.assertFalse(any(change.startswith("仓位") for item in matched.values() for change in item.changes))
        self.assertEqual([item.position_label for item in plan.added], ["5-1,1"])
        self.assertEqual([item.page for item in dump.stored], ["2", "3", "4"])

    def test_import_save_backs_up_and_dropped_rows_can_be_restored(self):
        save_inventory([Monster(id="keep", species="皮卡丘"), Monster(id="drop", species="伊布")])
        for _ in range(7):
            backup = save_imported_inventory([Monster(id="keep", species="皮卡丘", moves=["十万伏特"])], [Monster(id="drop", species="伊布")])
        self.assertEqual(len(list((data_dir() / "import-backups").glob("*.json"))), 5)
        self.assertEqual(json.loads(backup.read_text(encoding="utf-8"))[0]["id"], "keep")
        self.assertEqual([item.moves for item in load_inventory()], [["十万伏特"]])
        self.assertEqual([item.id for item in undo_last_inventory_deletion()], ["drop"])
        self.assertEqual({item.id for item in load_inventory()}, {"keep", "drop"})

    def test_remembers_the_last_dump_path(self):
        self.assertEqual(load_game_dump_path(), "")
        save_game_dump_path(r"E:\Games\PokeMMO\dump\resources\dump.zip")
        self.assertEqual(load_game_dump_path(), r"E:\Games\PokeMMO\dump\resources\dump.zip")


if __name__ == "__main__":
    unittest.main()
