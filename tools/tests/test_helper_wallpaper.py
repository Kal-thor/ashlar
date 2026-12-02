"""ashlar-helper: wallpaper cycle (CycleWallpaper / WallpaperTimer), Theme Manager Phase 3.
Runs against a fake theme-extras and a sandboxed XDG_CONFIG_HOME; never touches the desktop."""
import importlib.machinery
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

HELPER = Path(__file__).resolve().parents[1] / "ashlar-helper"


def load():
    loader = importlib.machinery.SourceFileLoader("helper_wp", str(HELPER))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class WallpaperCycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.m = load()
        self.osds, self.logs = [], []
        self.m.osd = lambda text, icon=None: self.osds.append(text)
        self.m.theme_log = self.logs.append
        self.m.screen_locked = lambda: False
        self.args = self.dir / "args"

    def tearDown(self):
        self.tmp.cleanup()

    def fake_extras(self, result, code=0):
        f = self.dir / "extras"
        f.write_text("#!/bin/sh\n"
                     f"echo \"$*\" >> '{self.args}'\n"
                     "echo 'theme extras: wallpaper 2/3 a.jpg'\n"
                     f"cat <<'EOF'\n{json.dumps(result, indent=2)}\nEOF\n"
                     f"exit {code}\n")
        f.chmod(0o755)
        self.m.EXTRAS_TOOL = str(f)

    def test_methods_and_signatures(self):
        self.assertEqual(self.m.METHODS["CycleWallpaper"][0], "b")
        self.assertEqual(self.m.METHODS["WallpaperTimer"][0], "i")

    def test_next_and_previous_run_theme_extras_and_show_name_and_position(self):
        self.fake_extras({"changed": True, "index": 1, "count": 3, "name": "a.jpg"})
        self.m.run_cycle(1, False)
        self.m.run_cycle(-1, False)
        self.assertEqual(self.args.read_text().split("\n")[:2], ["wallpaper next", "wallpaper prev"])
        self.assertEqual(self.osds, ["a.jpg  2/3", "a.jpg  2/3"])
        self.assertTrue(any("HYPRWALL key +1: 2/3 a.jpg" in line for line in self.logs))

    def test_one_wallpaper_gives_a_hint(self):
        self.fake_extras({"changed": False, "count": 1})
        self.m.run_cycle(1, False)
        self.assertEqual(len(self.osds), 1)
        self.assertIn("one wallpaper", self.osds[0])

    def test_wallpaper_management_off(self):
        self.fake_extras({"changed": False, "count": 0, "disabled": True})
        self.m.run_cycle(1, False)
        self.assertIn("doesn't manage", self.osds[0])

    def test_timer_is_quiet(self):
        self.fake_extras({"changed": True, "index": 0, "count": 2, "name": "b.png"})
        self.m.run_cycle(1, True)
        self.assertEqual(self.osds, [])
        self.assertTrue(any("HYPRWALL timer +1" in line for line in self.logs))

    def test_failure_is_logged_without_osd(self):
        self.fake_extras({}, code=1)
        self.m.run_cycle(1, False)
        self.assertEqual(self.osds, [])
        self.assertTrue(any("HYPRWALL failed" in line for line in self.logs))

    def test_timer_skips_a_locked_screen(self):
        self.fake_extras({"changed": True, "index": 0, "count": 2, "name": "b.png"})
        self.m.screen_locked = lambda: True
        self.assertFalse(self.m.cycle_wallpaper(1, True))
        self.assertFalse(self.args.exists())

    def test_key_cycles_even_when_locked_check_would_say_so(self):
        """Keys don't reach a locked session anyway; only the timer checks."""
        self.fake_extras({"changed": True, "index": 0, "count": 2, "name": "b.png"})
        self.m.screen_locked = lambda: self.fail("keys must not query the lock")
        self.assertTrue(self.m.cycle_wallpaper(-5, False))
        for t in __import__("threading").enumerate():
            if t is not __import__("threading").current_thread():
                t.join(timeout=30)
        self.assertEqual(self.args.read_text().strip(), "wallpaper prev")   # any negative = one step back

    def test_wallpaper_timer_reads_the_mirrored_minutes(self):
        cfg = self.dir / "config"
        cfg.mkdir()
        old = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(cfg)
        try:
            self.assertEqual(self.m.wallpaper_timer(), 0)
            (cfg / "kwinrc").write_text("[Script-ashlar-theme-picker]\nWallpaperTimerMinutes=15\n")
            self.assertEqual(self.m.METHODS["WallpaperTimer"][1](), (15,))
            (cfg / "kwinrc").write_text("[Script-ashlar-theme-picker]\nWallpaperTimerMinutes=junk\n")
            self.assertEqual(self.m.wallpaper_timer(), 0)
            (cfg / "kwinrc").write_text("[Script-ashlar-theme-picker]\nWallpaperTimerMinutes=99999\n")
            self.assertEqual(self.m.wallpaper_timer(), 0)
        finally:
            if old is None:
                os.environ.pop("XDG_CONFIG_HOME")
            else:
                os.environ["XDG_CONFIG_HOME"] = old


if __name__ == "__main__":
    unittest.main()
