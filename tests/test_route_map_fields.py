"""MindMapNode card fields: location / nature / held_item populated by the map builders."""
import unittest

from execution_view import execution_map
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


if __name__ == "__main__":
    unittest.main()
