"""Tests for tools/ashlar_rules.py: python3 -m unittest discover -s tools/tests"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ashlar_rules as R  # noqa: E402


def rule(**kw):
    base = {"name": "Discord", "app": "discord", "cls": "discord", "enabled": True}
    base.update(kw)
    return base


class FloatMemoryClasses(unittest.TestCase):
    def test_every_enabled_rule_names_its_class_and_app(self):
        out = R.compile_rules([rule(desktop=3), rule(name="Kate", app="org.kde.kate", cls="Kate", tiling="float"),
                               rule(name="Off", app="off", cls="off", enabled=False)], {})
        self.assertEqual(out["ruledClasses"], ["discord", "kate", "org.kde.kate"])


class CompileKwin(unittest.TestCase):
    def test_plain_desktop_rule_needs_no_kde_rule(self):
        out = R.compile_rules([rule(desktop=3)], {})
        self.assertEqual(out["kwin"], {})
        self.assertEqual(out["script"], [{"app": "discord", "cls": "discord", "desktop": 3, "sizePercent": 0}])

    def test_kde_rule_matches_class_exactly_for_normal_windows(self):
        out = R.compile_rules([rule(open="maximized")], {})
        (gid, g), = out["kwin"].items()
        self.assertTrue(gid.startswith("ashlar-"))
        self.assertEqual(g["Description"], "Ashlar: Discord")
        self.assertEqual((g["wmclass"], g["wmclassmatch"], g["wmclasscomplete"], g["types"]), ("discord", 1, "false", 1))
        self.assertEqual((g["maximizehoriz"], g["maximizehorizrule"], g["maximizevert"], g["maximizevertrule"]),
                         ("true", 3, "true", 3))

    def test_all_desktops_is_an_empty_desktop_list(self):
        g = next(iter(R.compile_rules([rule(desktop=-1)], {})["kwin"].values()))
        self.assertEqual((g["desktops"], g["desktopsrule"]), ("", 3))

    def test_on_top_opacity_and_title_bar(self):
        g = next(iter(R.compile_rules([rule(above=True, opacityActive=90, opacityInactive=70, noTitleBar=True)], {})
                      ["kwin"].values()))
        # Forced: Krohnkite's float commit clears keepAbove, which an "apply" rule allows.
        self.assertEqual((g["above"], g["aboverule"]), ("true", 2))
        self.assertEqual((g["opacityactive"], g["opacityactiverule"]), (90, 2))
        self.assertEqual((g["opacityinactive"], g["opacityinactiverule"]), (70, 2))
        self.assertEqual((g["noborder"], g["noborderrule"]), ("true", 2))

    def test_full_opacity_is_no_rule(self):
        self.assertEqual(R.compile_rules([rule(opacityActive=100, opacityInactive=100)], {})["kwin"], {})

    def test_disabled_rules_do_nothing(self):
        out = R.compile_rules([rule(enabled=False, desktop=2, tiling="float", above=True)], {})
        self.assertEqual((out["kwin"], out["float"], out["script"]), ({}, [], []))

    def test_group_ids_are_unique_for_same_class(self):
        out = R.compile_rules([rule(above=True), rule(name="Discord 2", noTitleBar=True)], {})
        self.assertEqual(len(out["kwin"]), 2)


class CompileTiling(unittest.TestCase):
    def test_float_and_tile_lines(self):
        out = R.compile_rules([rule(tiling="float"), rule(app="kitty", cls="kitty", tiling="tile")], {})
        self.assertEqual(out["float"], ["discord:", "kitty:f=false"])

    def test_centered_size_floats_and_goes_to_the_script(self):
        out = R.compile_rules([rule(open="centered", sizePercent=60)], {})
        self.assertEqual(out["float"], ["discord:"])
        self.assertEqual(out["script"][0]["sizePercent"], 60)

    def test_scratchpad_windows_need_no_float_line(self):
        out = R.compile_rules([rule(pad="main", tiling="float")], {})
        self.assertEqual(out["float"], [])

    def test_always_on_top_floats_too(self):
        # Krohnkite puts tiled windows on the bottom layer, so on-top needs floating.
        self.assertEqual(R.compile_rules([rule(above=True)], {})["float"], ["discord:"])

    def test_on_top_with_tile_rule_still_floats(self):
        self.assertEqual(R.compile_rules([rule(above=True, tiling="tile")], {})["float"], ["discord:"])

    def test_no_focus_border_excludes_the_class(self):
        self.assertEqual(R.compile_rules([rule(noFocusBorder=True)], {})["exclusions"], ["discord"])


class CompilePads(unittest.TestCase):
    def test_main_pad(self):
        out = R.compile_rules([rule(pad="main")], {})
        self.assertEqual(out["pads"], [{"app": "discord", "cls": "discord", "pad": "main"}])

    def test_own_pad_reuses_existing_slot(self):
        out = R.compile_rules([rule(pad="own")], {4: "discord"})
        self.assertEqual(out["pads"][0]["pad"], 4)
        self.assertEqual(out["appPads"], {})

    def test_own_pad_takes_first_free_slot(self):
        out = R.compile_rules([rule(pad="own")], {1: "kcalc", 2: "x", 3: "", 4: "y"})
        self.assertEqual(out["pads"][0]["pad"], 3)
        self.assertEqual(out["appPads"], {3: "discord"})

    def test_own_pad_with_no_free_slot_falls_back_to_main(self):
        out = R.compile_rules([rule(pad="own")], {n: f"a{n}" for n in range(1, 7)})
        self.assertEqual(out["pads"][0]["pad"], "main")

    def test_pad_rule_skips_desktop_and_script(self):
        out = R.compile_rules([rule(pad="main", desktop=3)], {})
        self.assertEqual(out["script"], [])


class FloatBlock(unittest.TestCase):
    def test_block_goes_after_existing_rules_and_replaces_old_block(self):
        old = "a:\n" + R.BLOCK_BEGIN + "\nold:\n" + R.BLOCK_END + "\nb:"
        new = R.merge_float_block(old, ["discord:"])
        self.assertEqual(new, "a:\nb:\n" + R.BLOCK_BEGIN + "\ndiscord:\n" + R.BLOCK_END)

    def test_empty_block_removes_it(self):
        old = "a:\n" + R.BLOCK_BEGIN + "\nold:\n" + R.BLOCK_END
        self.assertEqual(R.merge_float_block(old, []), "a:")


class Exclusions(unittest.TestCase):
    def test_keeps_users_own_and_swaps_ours(self):
        self.assertEqual(R.merge_exclusions(["mine", "olddiscord"], ["olddiscord"], ["discord"]), ["mine", "discord"])


class KwinRulesFile(unittest.TestCase):
    def test_replaces_only_our_groups_and_keeps_users(self):
        text = ("[General]\ncount=2\nrules=abc,ashlar-old\n\n[abc]\nDescription=mine\nwmclass=foo\n\n"
                "[ashlar-old]\nDescription=Ashlar: old\n")
        out = R.merge_kwinrules(text, {"ashlar-discord": {"Description": "Ashlar: Discord",
                                                              "wmclass": "discord", "above": "true", "aboverule": 3}})
        self.assertIn("[abc]\nDescription=mine\nwmclass=foo\n", out)
        self.assertNotIn("ashlar-old", out)
        self.assertIn("[General]\ncount=2\nrules=abc,ashlar-discord\n", out)
        self.assertIn("[ashlar-discord]\nDescription=Ashlar: Discord\nwmclass=discord\nabove=true\naboverule=3\n", out)

    def test_empty_file(self):
        out = R.merge_kwinrules("", {"ashlar-x": {"wmclass": "x"}})
        self.assertTrue(out.startswith("[General]\ncount=1\nrules=ashlar-x\n"))

    def test_no_rules_left(self):
        out = R.merge_kwinrules("[General]\ncount=1\nrules=ashlar-a\n\n[ashlar-a]\nwmclass=a\n", {})
        self.assertEqual(out, "[General]\ncount=0\nrules=\n")


class Snapshot(unittest.TestCase):
    def test_groups_windows_by_app_and_desktop_skipping_tools(self):
        records = [
            {"cls": "chromium", "app": "chromium", "index": 2, "all": False, "closedAt": 0},
            {"cls": "org.kde.konsole", "app": "org.kde.konsole", "index": 1, "all": False, "closedAt": 0},
            {"cls": "org.kde.konsole", "app": "org.kde.konsole", "index": 1, "all": False, "closedAt": 0},
            {"cls": "org.kde.konsole", "app": "org.kde.konsole", "index": 3, "all": False, "closedAt": 0},
            {"cls": "spectacle", "app": "spectacle", "index": 0, "all": False, "closedAt": 0},
            {"cls": "gone", "app": "gone", "index": 0, "all": False, "closedAt": 123},
        ]
        apps = R.snapshot(records, resolve=lambda app, cls: app)
        self.assertEqual(apps, [
            {"app": "org.kde.konsole", "cls": "org.kde.konsole", "desktop": 2, "count": 2},
            {"app": "chromium", "cls": "chromium", "desktop": 3, "count": 1},
            {"app": "org.kde.konsole", "cls": "org.kde.konsole", "desktop": 4, "count": 1},
        ])

    def test_unlaunchable_apps_are_left_out(self):
        apps = R.snapshot([{"cls": "x", "app": "x", "index": 0, "all": False, "closedAt": 0}], resolve=lambda a, c: None)
        self.assertEqual(apps, [])

    def test_twenty_setup_limit_allows_replacement_but_not_another(self):
        setups = [{"name": f"Setup {i}", "apps": []} for i in range(20)]
        self.assertEqual(len(R.save_setup(setups, "Setup 0", [])), 20)
        with self.assertRaisesRegex(ValueError, "20"):
            R.save_setup(setups, "Another", [])

    def test_save_replaces_same_name(self):
        setups = [{"name": "Work", "apps": []}, {"name": "Play", "apps": []}]
        out = R.save_setup(setups, "work ", [{"app": "a"}])
        self.assertEqual(out, [{"name": "Work", "apps": [{"app": "a"}]}, {"name": "Play", "apps": []}])
        self.assertEqual(len(R.save_setup(setups, "New", [])), 3)


if __name__ == "__main__":
    unittest.main()
