import json
import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from app import App
from parallel_guide import ParallelGuideWorkspace, guide_profile, guide_site, verify_guide_assets
from scripts import build_parallel_guide as guide_build


class ParallelGuideSourceTests(unittest.TestCase):
    def test_reader_data_and_manifest_are_built_from_the_sources(self):
        guide_build.build(check=True)

    def test_sources_round_trip_without_changing_the_reader(self):
        with tempfile.TemporaryDirectory() as directory:
            guide_build.extract(source=Path(directory))
            data, _header = guide_build.assemble(Path(directory))
        self.assertEqual(guide_build.reader_data(data).encode("utf-8"), (guide_site() / "reader-data.js").read_bytes())

    def test_progress_ids_images_and_pixel_theme(self):
        data, _header = guide_build.assemble()
        ids = [step["id"] for steps in data["detailGuides"].values() for step in steps]
        self.assertEqual((len(data["phases"]), len(ids), len(set(ids))), (26, 132, 132))
        self.assertIn("u1-original-0", ids)
        images = guide_build._asset_paths(data, set())
        self.assertTrue(images)
        self.assertEqual({Path(path).suffix for path in images}, {".webp"})
        self.assertFalse([path for path in (guide_site() / "assets").rglob("*") if path.suffix.lower() in {".png", ".jpg"}])
        listed = {record["path"] for record in json.loads((guide_site() / "manifest.json").read_text(encoding="utf-8"))["files"]}
        self.assertTrue({"pixel.css", "assets/fonts/fusion-pixel.ttf", "assets/fonts/FUSION_PIXEL_LICENSE.txt"} <= listed)
        self.assertIn('href="pixel.css"', (guide_site() / "index.html").read_text(encoding="utf-8"))

    def test_trail_steps_keep_existing_progress_and_floor_order(self):
        data, _ = guide_build.assemble()
        steps = data["detailGuides"]
        shortcuts = {s["id"] for items in steps.values() for s in items if s.get("featured")}
        self.assertTrue({"j4-original-1", "j4-original-3", "k3-original-2"} <= shortcuts)
        self.assertEqual([stop["map"] for stop in steps["k3"][2]["trail"]],
                         [f"silph-co-{floor}f-frlg" for floor in (5, 3, 7, 11)] + ["saffron-gym-frlg"])
        self.assertEqual([stop["map"] for stop in steps["j4"][3]["trail"]],
                         [f"ice-path-{floor}-hgss" for floor in ("1f", "b1f", "b2f", "b3f", "b2f", "1f")])
        self.assertNotIn("u2-original-1", shortcuts)
        self.assertNotIn("trail", steps["u2"][1])
        self.assertEqual(data["stepVisuals"]["u2"][1]["maps"], [])

    def test_ice_path_uses_the_single_boulder_shortcut(self):
        data, _ = guide_build.assemble()
        floor = data["detailGuides"]["j4"][3]["trail"][1]
        self.assertIn("只推②", floor["lines"][0])
        self.assertIn("④上方", floor["lines"][1])
        points = data["stepMapNotes"]["j4"]["3"][floor["map"]]["points"]
        marks = {point["id"]: point for point in points}
        self.assertLess(marks["推"]["y"], marks["2"]["y"])
        self.assertLess(marks["跳"]["y"], marks["4"]["y"])
        self.assertFalse({"1", "3", "5"} & marks.keys())
        johto = next(p for p in data["phases"] if p["id"] == "j4")
        for part in [johto, data["detailGuides"]["j4"], data["stepMapNotes"]["j4"]]:
            self.assertNotIn("四块", str(part))

    def test_trails_reject_missing_directions_and_unreachable_images(self):
        data, _ = guide_build.assemble()
        trail = data["detailGuides"]["k3"][2]["trail"]
        trail[0]["map"] = "ice-path-1f-hgss"
        trail[1]["lines"] = []
        trail[0]["frame"] = [90, 0, 20, 100]
        visual = data["stepVisuals"]["j4"][3]
        visual["visualOrder"][0] = visual["visualOrder"][1]
        with self.assertRaises(guide_build.GuideError) as caught:
            guide_build.validate(data)
        for message in ("本步地图不匹配", "路段 2", "visualOrder", "地图预览范围无效"):
            self.assertIn(message, str(caught.exception))

    def test_invalid_sources_are_rejected(self):
        data, _header = guide_build.assemble()
        data["detailGuides"]["u1"][1] = {**data["detailGuides"]["u1"][1], "id": data["detailGuides"]["u1"][0]["id"]}
        data["stepVisuals"]["u1"][0] = {**data["stepVisuals"]["u1"][0], "shots": [{"src": "assets/docx/missing.webp"}]}
        with self.assertRaises(guide_build.GuideError) as caught:
            guide_build.validate(data)
        self.assertIn("步骤 id 重复", str(caught.exception))
        self.assertIn("缺少图片：assets/docx/missing.webp", str(caught.exception))


class ParallelGuideTests(unittest.TestCase):
    def test_completed_draft_and_all_bundled_resources_match_manifest(self):
        assets = verify_guide_assets()
        self.assertEqual((assets["phases"], assets["steps"]), (26, 132))
        self.assertEqual(assets["draft_sha256"], "5e795a9334ff4bddb6803f7b6eca9665dd129d1900077ea0ae0ec34020a07b6c")

    def test_ninth_workspace_fits_and_preserves_existing_state(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"LOCALAPPDATA": directory}), \
                patch("app.ParallelGuideWorkspace", side_effect=lambda parent: ParallelGuideWorkspace(parent, autostart=False)):
            root = tk.Tk()
            try:
                app = App(root)
                self.assertIsNone(app.parallel_workspace)
                app.target_species_var.set("耿鬼")
                app.inventory_filter_var.set("固执")
                before = list(app.inventory)
                expected = ["扫描素材", "素材库存", "孵蛋规划", "群怪分布", "精灵图鉴", "努力值",
                            "平行五通攻略", "实时情报", "作者的话"]
                self.assertEqual([button.cget("text") for button in app.workspace_nav_items[1:]], expected)
                for geometry in ("700x600", "1200x800"):
                    root.geometry(geometry)
                    root.update()
                    for mode in ("parallel", "effort", "parallel", "inventory", "planner", "author", "scan"):
                        app._select_workspace_mode(mode)
                        root.update()
                        self.assertEqual(bool(app.parallel_workspace.winfo_ismapped()), mode == "parallel")
                        self.assertEqual(app.parallel_mode_button.cget("style"), "Primary.TButton" if mode == "parallel" else "TButton")
                        for button in app.workspace_nav_items:
                            self.assertLessEqual(button.winfo_rootx() + button.winfo_width(), root.winfo_rootx() + root.winfo_width())
                self.assertIsNone(app.parallel_workspace.process)
                self.assertEqual(app.inventory, before)
                self.assertEqual(app.target_species_var.get(), "耿鬼")
                self.assertEqual(app.inventory_filter_var.get(), "固执")
                self.assertFalse((Path(directory) / "PokeMMO-Breeder-Helper" / "active_plan.json").exists())
                self.assertEqual(guide_profile(), Path(directory) / "PokeMMO-Breeder-Helper" / "parallel-guide" / "profile")
            finally:
                for callback in root.tk.call("after", "info"):
                    root.after_cancel(callback)
                root.destroy()

    def test_missing_host_reports_error_without_breaking_navigation(self):
        root = tk.Tk()
        try:
            page = ParallelGuideWorkspace(root, autostart=False)
            with tempfile.TemporaryDirectory() as directory, patch("parallel_guide.guide_runtime", return_value=Path(directory)):
                page.start()
                self.assertIsNone(page.process)
                self.assertIn("缺少攻略阅读组件", page.message.cget("text"))
                self.assertEqual(page.retry_button.winfo_manager(), "pack")
        finally:
            root.destroy()
