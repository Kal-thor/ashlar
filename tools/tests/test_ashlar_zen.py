"""Zen mode config logic against real kreadconfig6/kwriteconfig6 in a scratch XDG_CONFIG_HOME.

No KWin calls (ASHLAR_ZEN_NO_KWIN); the KWin session id is faked.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ashlar_zen as zen  # noqa: E402

KWINRC = """[Round-Corners]
OutlineThickness=2
Size=10

[Script-krohnkite]
screenGapBetween=5
screenGapLeft=10
soleWindowNoGaps=true
"""
D = json.dumps([{"id": "id-1", "name": "Desktop 1"}, {"id": "id-2", "name": "Desktop 2"},
                {"id": "id-3", "name": "Odd: name"}])


class ZenTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="zen-test-")
        self.env = dict(os.environ)
        os.environ.update(XDG_CONFIG_HOME=f"{self.dir}/config", XDG_STATE_HOME=f"{self.dir}/state",
                          ASHLAR_ZEN_NO_KWIN="1", ASHLAR_ZEN_SESSION="kwin-1")
        Path(f"{self.dir}/config").mkdir()
        self.rc = Path(f"{self.dir}/config/kwinrc")
        self.rc.write_text(KWINRC)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.dir)

    def get(self, group, key):
        return zen.read(group, key)

    def test_smart_gaps_toggle_preserves_zen_baseline(self):
        self.assertTrue(callable(getattr(zen, 'toggle_smart_gaps', None)), 'smart gaps toggle missing')
        before = self.rc.read_text()
        zen.set_all(True)
        saved = zen.load()
        self.assertFalse(zen.toggle_smart_gaps())
        self.assertEqual(zen.load(), saved)
        self.assertEqual(self.get(zen.TILER, 'gapsOverrideConfig'), 'hyprzen:l=0,r=0,t=0,b=0,e=0')
        zen.set_all(False)
        self.assertEqual(self.get(zen.TILER, 'soleWindowNoGaps'), 'false')
        self.assertTrue(zen.toggle_smart_gaps())
        self.assertEqual(self.rc.read_text(), before)

    def test_session_toggle_on_and_exact_restore(self):
        before = self.rc.read_text()
        self.assertTrue(zen.toggle("id-1", D))
        self.assertEqual(self.get("Script-krohnkite", "srfDefineCfg"), "hyprzen=")
        self.assertEqual(self.get("Script-krohnkite", "gapsOverrideConfig"), "hyprzen:l=0,r=0,t=0,b=0,e=0")
        self.assertEqual(self.get("Round-Corners", "ZenDesktops"), "*")
        self.assertEqual(self.get("Script-krohnkite", "screenGapLeft"), "10")  # never touched
        self.assertFalse(zen.toggle("id-1", D))
        self.assertEqual(self.rc.read_text(), before)
        self.assertFalse(zen.status()["active"])

    def test_user_lines_kept_and_ours_first(self):
        zen.write("Script-krohnkite", "srfDefineCfg", "mine=HDMI-A-1")
        zen.write("Script-krohnkite", "gapsOverrideConfig", "mine:l=40")
        before = self.rc.read_text()
        zen.toggle("", D)
        self.assertEqual(self.get("Script-krohnkite", "gapsOverrideConfig"),
                         "hyprzen:l=0,r=0,t=0,b=0,e=0\nmine:l=40")
        self.assertEqual(self.get("Script-krohnkite", "srfDefineCfg"), "hyprzen=\nmine=HDMI-A-1")
        zen.toggle("", D)
        self.assertEqual(self.rc.read_text(), before)

    def test_per_desktop_scope(self):
        zen.write("Script-ashlar-zen", "Scope", "desktop")
        self.assertTrue(zen.toggle("id-2", D))
        self.assertTrue(zen.toggle("id-1", D))
        self.assertEqual(self.get("Script-krohnkite", "srfDefineCfg"), "hyprzen=:Desktop 1,Desktop 2")
        self.assertEqual(self.get("Round-Corners", "ZenDesktops"), "id-1,id-2")
        self.assertFalse(zen.toggle("id-2", D))
        self.assertEqual(self.get("Round-Corners", "ZenDesktops"), "id-1")
        self.assertEqual(self.get("Script-krohnkite", "srfDefineCfg"), "hyprzen=:Desktop 1")
        zen.toggle("id-1", D)
        self.assertIsNone(self.get("Round-Corners", "ZenDesktops"))
        self.assertIsNone(self.get("Script-krohnkite", "srfDefineCfg"))

    def test_unrepresentable_name_gets_borders_only(self):
        zen.write("Script-ashlar-zen", "Scope", "desktop")
        zen.toggle("id-3", D)
        self.assertEqual(self.get("Round-Corners", "ZenDesktops"), "id-3")
        self.assertIsNone(self.get("Script-krohnkite", "srfDefineCfg"))

    def test_options_gap_size_and_borders_only(self):
        zen.write("Script-ashlar-zen", "Gap", "4")
        zen.write("Script-ashlar-zen", "Borders", "false")
        zen.toggle("", D)
        self.assertEqual(self.get("Script-krohnkite", "gapsOverrideConfig"), "hyprzen:l=4,r=4,t=4,b=4,e=4")
        self.assertIsNone(self.get("Round-Corners", "ZenDesktops"))
        zen.write("Script-ashlar-zen", "Gaps", "false")
        zen.write("Script-ashlar-zen", "Borders", "true")
        zen.sync(D)  # settings changed while on (KWin reconfigure -> script -> ZenSync)
        self.assertIsNone(self.get("Script-krohnkite", "gapsOverrideConfig"))
        self.assertEqual(self.get("Round-Corners", "ZenDesktops"), "*")
        zen.toggle("", D)
        self.assertIsNone(self.get("Round-Corners", "ZenDesktops"))

    def test_edit_while_on_survives_off(self):
        zen.toggle("", D)
        cur = self.get("Script-krohnkite", "gapsOverrideConfig")
        zen.write("Script-krohnkite", "gapsOverrideConfig", cur + "\nnew:e=3")
        zen.sync(D)
        zen.toggle("", D)
        self.assertEqual(self.get("Script-krohnkite", "gapsOverrideConfig"), "new:e=3")

    def test_removed_desktop_is_pruned(self):
        zen.write("Script-ashlar-zen", "Scope", "desktop")
        zen.toggle("id-2", D)
        zen.sync(json.dumps([{"id": "id-1", "name": "Desktop 1"}]))
        self.assertFalse(zen.status()["active"])
        self.assertIsNone(self.get("Round-Corners", "ZenDesktops"))

    def test_renamed_desktop_follows(self):
        zen.write("Script-ashlar-zen", "Scope", "desktop")
        zen.toggle("id-2", D)
        zen.sync(json.dumps([{"id": "id-2", "name": "Code"}]))
        self.assertEqual(self.get("Script-krohnkite", "srfDefineCfg"), "hyprzen=:Code")

    def test_scope_change_drops_other_scope(self):
        zen.toggle("", D)
        zen.write("Script-ashlar-zen", "Scope", "desktop")
        zen.sync(D)
        self.assertFalse(zen.status()["active"])
        self.assertEqual(self.rc.read_text().count("hyprzen"), 0)

    def test_not_persisting_across_login(self):
        before = self.rc.read_text()
        zen.toggle("", D)
        self.assertTrue(zen.startup())          # same KWin: script reload keeps Zen
        os.environ["ASHLAR_ZEN_SESSION"] = "kwin-2"
        self.assertFalse(zen.startup())         # new login: restored
        self.assertEqual(self.rc.read_text(), before)

    def test_existing_zen_desktops_value_restored(self):
        zen.write("Round-Corners", "ZenDesktops", "someone-elses")
        before = self.rc.read_text()
        zen.toggle("", D)
        zen.toggle("", D)
        self.assertEqual(self.rc.read_text(), before)

    def test_duplicate_names_do_not_change_other_desktop_gaps(self):
        zen.write("Script-ashlar-zen", "Scope", "desktop")
        zen.toggle("id-1", json.dumps([{"id":"id-1", "name":"Code"}, {"id":"id-2", "name":"Code"}]))
        self.assertIsNone(self.get("Script-krohnkite", "srfDefineCfg"))
        self.assertEqual(self.get("Round-Corners", "ZenDesktops"), "id-1")

    def test_concurrent_border_edit_survives_off(self):
        zen.toggle("", D)
        zen.write("Round-Corners", "Size", "13")
        zen.toggle("", D)
        self.assertEqual(self.get("Round-Corners", "Size"), "13")

    def test_no_effect_enable_or_color_keys_touched(self):
        zen.write("Plugins", "kwin4_effect_shapecornersEnabled", "false")
        zen.write("Round-Corners", "OutlineColor", "12,23,34")
        zen.toggle("", D)
        self.assertEqual(self.get("Plugins", "kwin4_effect_shapecornersEnabled"), "false")
        self.assertEqual(self.get("Round-Corners", "OutlineColor"), "12,23,34")
        zen.toggle("", D)
        self.assertEqual(self.get("Plugins", "kwin4_effect_shapecornersEnabled"), "false")
        self.assertEqual(self.get("Round-Corners", "OutlineColor"), "12,23,34")

    def test_cli_off(self):
        zen.toggle("", D)
        out = subprocess.run([sys.executable, zen.__file__, "--off"], capture_output=True, text=True, check=True)
        self.assertFalse(json.loads(out.stdout)["active"])
        self.assertEqual(self.rc.read_text(), KWINRC)


if __name__ == "__main__":
    unittest.main()
