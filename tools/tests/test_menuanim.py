"""Menu animation settings: tools/ashlar_menuanim.py and the helper glue that puts
them in every overlay's JSON and acts on a choice before the closing animation ends.

Run with the helper venv: cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest test_menuanim
Sandboxed: XDG_CONFIG_HOME / XDG_RUNTIME_DIR point at temp dirs; no window is started.
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))
import ashlar_menuanim as ma  # noqa: E402


def load_helper():
    loader = importlib.machinery.SourceFileLoader("helper_menuanim_t", str(TOOLS / "ashlar-helper"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = Path(self.tmp.name, "config"); self.cfg.mkdir()
        self.rt = Path(self.tmp.name, "rt"); self.rt.mkdir()
        old = {k: os.environ.get(k) for k in ("XDG_CONFIG_HOME", "XDG_RUNTIME_DIR")}
        os.environ["XDG_CONFIG_HOME"], os.environ["XDG_RUNTIME_DIR"] = str(self.cfg), str(self.rt)

        def restore():
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.addCleanup(restore)

    def kwinrc(self, text):
        (self.cfg / "kwinrc").write_text(text)

    def kdeglobals(self, text):
        (self.cfg / "kdeglobals").write_text(text)


class SettingsTest(Sandbox):
    def test_absent_is_just_the_factor(self):
        self.assertEqual(ma.current(), {"factor": 1.0})

    def test_reads_only_its_group_and_maps_the_names(self):
        self.kwinrc("[Effect-other]\nMenuAnimation=none\n\n[Effect-ashlar_overlay_fade]\nMenuAnimation=pop\n"
                    "MenuSpeed=relaxed\nCustomDimDuration=90\nCustomCardStyle=slide\nCustomCardDuration=300\n"
                    "CustomEasing=OutBack\nFadeInDuration=100\nUnrelated=1\n\n[Plugins]\nMenuSpeed=fast\n")
        self.assertEqual(ma.current(), {"preset": "pop", "speed": "relaxed", "dimDuration": "90", "cardStyle": "slide",
                                        "cardDuration": "300", "easing": "OutBack", "fadeIn": "100", "factor": 1.0})

    def test_plasma_animation_factor(self):
        self.kdeglobals("[KDE]\nAnimationDurationFactor=0\n")
        self.assertEqual(ma.current()["factor"], 0.0)       # battery saver: instant
        self.kdeglobals("[KDE]\nAnimationDurationFactor=0.5\n")
        self.assertEqual(ma.current()["factor"], 0.5)
        self.kdeglobals("[KDE]\nAnimationDurationFactor=fast\n")
        self.assertEqual(ma.current()["factor"], 1.0)
        self.assertEqual(ma.animation_factor({"AnimationDurationFactor": "nan"}), 1.0)
        self.assertEqual(ma.animation_factor({"AnimationDurationFactor": "99"}), 10.0)

    def test_debug_flag(self):
        self.assertNotIn("debug", ma.current())
        (self.rt / ma.DEBUG_FLAG).touch()
        self.assertTrue(ma.current()["debug"])
        ma.append_debug("qml: MENUANIM cheatsheet open t=12 p=0.5\n")
        ma.append_debug("qml: something else\n")
        self.assertEqual((self.rt / ma.DEBUG_LOG).read_text(), "cheatsheet open t=12 p=0.5\n")

    def test_problems(self):
        self.assertEqual(ma.problems({}), [])
        self.assertEqual(ma.problems({"MenuAnimation": "blades", "MenuSpeed": "normal", "CustomDimDuration": "1000",
                                      "CustomCardDuration": "0"}), [])
        bad = ma.problems({"MenuAnimation": "zoom", "MenuSpeed": "1", "CustomCardStyle": "none",
                           "CustomEasing": "InCubic", "CustomDimDuration": "1001", "FadeInDuration": "-1",
                           "CustomCardDuration": "abc"})
        self.assertEqual(len(bad), 7)

    def test_lists_match_the_shared_js(self):
        js = (TOOLS / "overlay" / "overlayanim.js").read_text()
        self.assertIn('var PRESETS = ["' + '", "'.join(ma.PRESETS) + '"];', js)
        self.assertIn('var CARD_STYLES = ["' + '", "'.join(ma.CARD_STYLES) + '"];', js)
        self.assertIn('var EASINGS = ["' + '", "'.join(ma.EASINGS) + '"];', js)
        self.assertIn("var SPEEDS = { " + ", ".join(f"{k}: {v}" for k, v in ma.SPEEDS.items()) + " };", js)

    def test_effect_declares_every_key(self):
        xml = (TOOLS.parent / "kwin" / "overlay-fade" / "contents" / "config" / "main.xml").read_text()
        for key in ma.KEYS:
            self.assertIn(f'<entry name="{key}"', xml)

    def test_cli(self):
        r = subprocess.run([sys.executable, str(TOOLS / "ashlar_menuanim.py")], capture_output=True, text=True,
                           timeout=10)
        self.assertEqual(json.loads(r.stdout), {"factor": 1.0})
        r = subprocess.run([sys.executable, str(TOOLS / "ashlar_menuanim.py"), "--bogus"], capture_output=True,
                           text=True, timeout=10)
        self.assertEqual(r.returncode, 2)


class FakeProc:
    def __init__(self, lines, between=None):
        self.pid = 999999
        self._lines, self._between = lines, between
        self.stderr = self._gen()

    def _gen(self):
        for i, line in enumerate(self._lines):
            yield line
            if self._between:
                self._between(i)

    def wait(self):
        return 0


class HelperGlueTest(Sandbox):
    def setUp(self):
        super().setUp()
        self.kwinrc("[Effect-ashlar_overlay_fade]\nMenuAnimation=slide\nMenuSpeed=fast\n")
        self.h = load_helper()
        self.popen_calls = []
        orig = subprocess.Popen
        self.addCleanup(setattr, subprocess, "Popen", orig)

    def fake_popen(self, proc):
        def popen(args, **kw):
            self.popen_calls.append((args, kw))
            return proc
        subprocess.Popen = popen

    def run_toggle(self, fn):
        before = set(threading.enumerate())
        self.assertTrue(fn())
        for t in set(threading.enumerate()) - before:
            end = time.monotonic() + 5
            while True:                       # a thread that is still starting can't be joined yet
                try:
                    t.join(5)
                    break
                except RuntimeError:
                    if time.monotonic() > end:
                        raise
                    time.sleep(0.01)

    def data_of(self, path):
        return json.loads(Path(path).read_text())

    def test_cheat_sheet_json_carries_anim(self):
        import ashlar_keys
        orig = ashlar_keys.build
        ashlar_keys.build = lambda: {"groups": [], "conflicts": []}
        self.addCleanup(setattr, ashlar_keys, "build", orig)
        h = self.h
        h.SHEET_PID, h.SHEET_DATA = str(self.rt / "s.pid"), str(self.rt / "s.json")
        self.fake_popen(FakeProc([]))
        self.run_toggle(h.toggle_cheat_sheet)
        self.assertEqual(self.data_of(h.SHEET_DATA)["anim"], {"preset": "slide", "speed": "fast", "factor": 1.0})
        self.assertEqual(self.popen_calls[0][1]["stderr"], subprocess.DEVNULL)   # no pipe unless debugging

    def test_cheat_sheet_debug_pipes_menuanim_lines_to_the_log(self):
        import ashlar_keys
        orig = ashlar_keys.build
        ashlar_keys.build = lambda: {"groups": [], "conflicts": []}
        self.addCleanup(setattr, ashlar_keys, "build", orig)
        (self.rt / ma.DEBUG_FLAG).touch()
        h = self.h
        h.SHEET_PID, h.SHEET_DATA = str(self.rt / "s.pid"), str(self.rt / "s.json")
        self.fake_popen(FakeProc(["qml: MENUANIM cheatsheet open-start t=0 p=0\n", "qml: noise\n"]))
        self.run_toggle(h.toggle_cheat_sheet)
        self.assertEqual(self.popen_calls[0][1]["env"]["QT_FORCE_STDERR_LOGGING"], "1")
        self.assertEqual((self.rt / ma.DEBUG_LOG).read_text(), "cheatsheet open-start t=0 p=0\n")

    def test_setup_picker_json_is_wrapped_with_anim(self):
        h = self.h
        h.PICKER_PID, h.PICKER_DATA = str(self.rt / "p.pid"), str(self.rt / "p.json")
        orig_run = subprocess.run
        subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout='[{"name": "Work", "apps": []}]')
        self.addCleanup(setattr, subprocess, "run", orig_run)
        self.fake_popen(FakeProc([]))
        self.run_toggle(h.pick_setup)
        d = self.data_of(h.PICKER_DATA)
        self.assertEqual(d["setups"], [{"name": "Work", "apps": []}])
        self.assertEqual(d["anim"]["preset"], "slide")

    def test_power_menu_json_carries_anim(self):
        import ashlar_power
        h = self.h
        h.POWER_PID, h.POWER_DATA = str(self.rt / "w.pid"), str(self.rt / "w.json")
        orig = ashlar_power.current_menu_data
        ashlar_power.current_menu_data = lambda: {"entries": [{"id": "lock"}], "dryRun": True}
        self.addCleanup(setattr, ashlar_power, "current_menu_data", orig)
        self.fake_popen(FakeProc([]))
        self.run_toggle(h.toggle_power_menu)
        self.assertEqual(self.data_of(h.POWER_DATA)["anim"]["speed"], "fast")

    def test_theme_is_applied_as_soon_as_it_is_printed(self):
        """The switch starts while the window still animates (before its stderr ends / it quits)."""
        import ashlar_themepicker as tp
        h = self.h
        h.THEME_PID, h.THEME_DATA = str(self.rt / "t.pid"), str(self.rt / "t.json")
        applied = []
        seen_at_close = []

        def between(i):                      # after the apply line: give the apply thread a moment, then record
            if i == 0:
                end = time.monotonic() + 2
                while not applied and time.monotonic() < end:
                    time.sleep(0.01)
                seen_at_close.append(list(applied))
        self.fake_popen(FakeProc(["qml: HYPRTHEME apply p1\n", "qml: MENUANIM themepicker close t=40\n"], between))
        saved = (tp.picker_data, tp.consume_test_pick, tp.apply, tp.save_last_tab)
        self.addCleanup(lambda: (setattr(tp, "picker_data", saved[0]), setattr(tp, "consume_test_pick", saved[1]),
                                 setattr(tp, "apply", saved[2]), setattr(tp, "save_last_tab", saved[3])))
        tp.picker_data = lambda **k: {"themes": [{"id": "p1"}], "current": "p0", "tabs": ["all"]}
        tp.consume_test_pick = lambda: None
        tp.apply = lambda *a, **k: applied.append(a[0]) or True
        tp.save_last_tab = lambda *a: None
        h.running = lambda *a: 0
        self.run_toggle(h.toggle_theme_picker)
        self.assertEqual(seen_at_close, [["p1"]])            # applied before the window's output ended
        self.assertEqual(applied, ["p1"])                     # and only once
        self.assertEqual(self.data_of(h.THEME_DATA)["anim"]["preset"], "slide")


if __name__ == "__main__":
    unittest.main()
