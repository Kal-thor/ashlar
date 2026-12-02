"""Resize mode (Meta+R) and floating move/snap keys: cheat sheet labels and doctor expectations."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ashlar_doctor as doc  # noqa: E402
from ashlar_keys import build, describe  # noqa: E402


class CheatSheetTest(unittest.TestCase):
    def test_resize_mode_is_in_windows_group(self):
        self.assertEqual(describe("kwin", "ResizeMode", "Tiling: Resize Mode"),
                         ("Windows", "Resize mode (arrows/HJKL, Shift bigger, Alt move, Esc done)"))

    def test_nudges_merge_into_one_arrow_row_each(self):
        rows = [("kwin", f"FloatMove{d}", "", [f"Meta+Ctrl+Alt+{d}"]) for d in ("Left", "Right", "Up", "Down")]
        rows += [("kwin", f"FloatMoveBig{d}", "", [f"Meta+Ctrl+Alt+Shift+{d}"]) for d in ("Left", "Right", "Up", "Down")]
        [win] = [g for g in build(rows)["groups"] if g["title"] == "Windows"]
        self.assertIn({"label": "Nudge floating window", "keys": ["Meta+Ctrl+Alt+arrows"]}, win["rows"])
        self.assertIn({"label": "Nudge floating window far", "keys": ["Meta+Ctrl+Alt+Shift+arrows"]}, win["rows"])

    def test_half_snaps_merge_into_one_hjkl_row(self):
        rows = [("kwin", f"FloatSnap{w}", "", [f"Meta+Ctrl+Alt+{k}"])
                for w, k in (("Left", "H"), ("Bottom", "J"), ("Top", "K"), ("Right", "L"))]
        [win] = [g for g in build(rows)["groups"] if g["title"] == "Windows"]
        self.assertEqual(win["rows"], [{"label": "Snap floating window to a half", "keys": ["Meta+Ctrl+Alt+H/J/K/L"]}])

    def test_corner_snaps_have_their_own_names(self):
        self.assertEqual(describe("kwin", "FloatSnapTopLeft", ""), ("Windows", "Snap floating window: top-left quarter"))
        self.assertEqual(describe("kwin", "FloatSnapBottomRight", ""),
                         ("Windows", "Snap floating window: bottom-right quarter"))

    def test_keyless_step_actions_are_not_listed(self):
        rows = [("kwin", "ResizeModeWider", "Tiling: Resize Mode Step: Wider", []),
                ("kwin", "ResizeWidthGrow", "Tiling: Grow Window Width (edge-aware)", [])]
        self.assertEqual(build(rows)["groups"], [])


class DoctorTest(unittest.TestCase):
    def test_expects_the_new_shortcuts(self):
        self.assertIn(("kwin", "ResizeMode", "Meta+R", "ashlar-float-tools"), doc.EXPECTED_SHORTCUTS)
        for d in ("Left", "Right", "Up", "Down"):
            self.assertIn(("kwin", f"FloatMove{d}", f"Meta+Ctrl+Alt+{d}", "ashlar-float-tools"), doc.EXPECTED_SHORTCUTS)
        self.assertIn(("kwin", "FloatSnapLeft", "Meta+Ctrl+Alt+H", "ashlar-float-tools"), doc.EXPECTED_SHORTCUTS)
        self.assertIn(("kwin", "FloatSnapBottomRight", "Meta+Ctrl+Alt+M", "ashlar-float-tools"), doc.EXPECTED_SHORTCUTS)

    def test_knows_the_keymode_effect_and_its_build_marker(self):
        self.assertEqual(doc.EFFECTS["ashlar_keymode"], ("cpp", True))
        eid, pattern = doc.MARKERS["keymode"]
        self.assertEqual(eid, "ashlar_keymode")
        import re
        self.assertEqual(re.search(pattern, "ASHLAR_KEYMODE: v1 loaded").group(1), "v1")

    def test_missing_keymode_points_at_rebuild(self):
        [r] = doc.check_effects({"effects": {"ashlar_keymode": {
            "installed": False, "enabled": True, "loaded": False, "paused": False}}})
        self.assertEqual(r["status"], "fail")
        self.assertIn("ashlar-rebuild", r["fix"])

    def test_config_ranges(self):
        good = {"kwinrc": {"Script-krohnkite": {"floatSkipPagerWindows": "true"},
                           "Script-ashlar-float-tools": {"MoveStep": "40", "ResizeStep": "60", "ResizeModeTimeout": "5"}}}
        self.assertEqual([r for r in doc.check_config(good) if r["status"] != "ok"], [])
        bad = {"kwinrc": {"Script-krohnkite": {"floatSkipPagerWindows": "true"},
                          "Script-ashlar-float-tools": {"MoveStep": "0", "ResizeStep": "abc", "ResizeModeTimeout": "600"}}}
        names = {r["name"] for r in doc.check_config(bad) if r["status"] == "warn"}
        self.assertTrue({"float MoveStep", "float ResizeStep", "resize mode timeout"} <= names, names)


if __name__ == "__main__":
    unittest.main()
