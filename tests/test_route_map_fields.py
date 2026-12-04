"""MindMapNode card fields: location / nature / held_item populated by the map builders."""
import unittest

from app import App
from execution_view import execution_map
from mind_map import counted_perfect_ivs, off_target_perfect
from species_data import get_species_database
from test_execution_consistency import fixture


class RouteMapFieldTests(unittest.TestCase):
    def test_material_node_carries_location_nature_and_held_item(self):
        plan, inventory = fixture()
        root = execution_map(plan, inventory, set(), get_species_database())
        step_one = next(node for node in root.children if node.step_number == 1)
        leaves = {node.title: node for node in step_one.children}
        a = leaves["阿利多斯"]
        self.assertEqual(a.location, "主账号 未定位")
        self.assertEqual(a.nature, "性格未知")
        self.assertEqual(a.held_item, "速度护腕")
        b = leaves["凯罗斯"]
        self.assertEqual(b.location, "主账号 未定位")
        self.assertEqual(b.held_item, "攻击护腕")

    def test_step_node_carries_held_item_and_random_nature(self):
        plan, inventory = fixture()
        root = execution_map(plan, inventory, set(), get_species_database())
        self.assertEqual(root.step_number, 2)
        self.assertEqual(root.location, "")
        self.assertEqual(root.held_item, "")
        self.assertEqual(root.nature, "随机")
        step_one = next(node for node in root.children if node.step_number == 1)
        self.assertEqual(step_one.location, "")
        self.assertEqual(step_one.held_item, "攻击护腕")
        self.assertEqual(step_one.nature, "随机")

    def test_completed_step_reports_child_location_and_nature(self):
        plan, inventory = fixture()
        step = plan.steps[0]
        step.completed = True
        step.child.nature = "固执"
        step.child.account = "小号"
        step.child.page = "3"
        step.child.slot = "7"
        root = execution_map(plan, inventory, {(plan.id, 1)}, get_species_database())
        step_one = next(node for node in root.children if node.step_number == 1)
        self.assertTrue(step_one.completed)
        self.assertEqual(step_one.nature, "固执")
        self.assertEqual(step_one.location, f"小号 {step.child.position_label}")

    def test_off_target_31_is_muted_and_not_counted(self):
        # User report 2026-12-04: a Ditto 16/21/31/31/11/29 on a 31/31/31/X/31/31 route showed
        # "2V" although its 特攻 31 does nothing for the target.
        plan, inventory = fixture()
        plan.candidate_snapshot = {"target_ivs": [None, 31, 31, None, 31, 31]}
        inventory[0].ivs = [31, None, None, None, 31, 31]
        plan.materials["a"] = inventory[0].to_dict()
        root = execution_map(plan, inventory, set(), get_species_database())
        step_one = next(node for node in root.children if node.step_number == 1)
        a = next(node for node in step_one.children if node.title == "阿利多斯")
        self.assertEqual(a.iv_text, "2V")
        self.assertEqual(a.iv_target, (False, True, True, False, True, True))
        self.assertTrue(off_target_perfect(a, 0))
        self.assertFalse(off_target_perfect(a, 4))
        self.assertEqual(counted_perfect_ivs(a), 2)

    def test_plans_without_target_ivs_keep_counting_every_31(self):
        plan, inventory = fixture()
        inventory[0].ivs = [31, None, None, None, 31, 31]
        plan.materials["a"] = inventory[0].to_dict()
        root = execution_map(plan, inventory, set(), get_species_database())
        step_one = next(node for node in root.children if node.step_number == 1)
        a = next(node for node in step_one.children if node.title == "阿利多斯")
        self.assertEqual((a.iv_text, a.iv_target, counted_perfect_ivs(a)), ("3V", (), 3))

    def test_proposal_material_label_counts_only_needed_31s(self):
        self.assertEqual(App._material_iv_view([16, 21, 31, 31, 11, 29], [31, 31, 31, None, 31, 31]),
                         ("1V", (True, True, True, False, True, True), ("特攻",)))
        self.assertEqual(App._material_iv_view([16, 21, 31, 31, 11, 29], []), ("2V", (), ()))


if __name__ == "__main__":
    unittest.main()
