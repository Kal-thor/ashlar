"""Theme picker data and glue (tools/ashlar_themepicker.py, helper ToggleThemePicker).

Run with the helper venv: ~/.local/share/ashlar/venv/bin/python -m unittest tools/tests/test_themepicker.py
No test switches a real theme: apply() gets a fake runner, and the helper glue
is checked with ashlar_themepicker.apply replaced.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

TOOLS = Path(__file__).resolve().parents[1]
HELPER = TOOLS / "ashlar-helper"
sys.path.insert(0, str(TOOLS))
import ashlar_themepicker as tp  # noqa: E402

OURS = tp.PREFIX


def write_pkg(base, pid, name, preview="preview.png", meta=True, structure=None):
    d = base / "plasma/look-and-feel" / pid
    (d / "contents/previews").mkdir(parents=True)
    if meta:
        m = {"KPlugin": {"Id": pid, "Name": name, "Description": name + " d"}}
        if structure:
            m["KPackageStructure"] = structure
        (d / "metadata.json").write_text(json.dumps(m))
    else:
        (d / "metadata.desktop").write_text("[Desktop Entry]\nX-KDE-PluginInfo-Name=" + pid + "\n")
    if preview:
        (d / "contents/previews" / preview).write_bytes(b"png")
    return d


class Listing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.user, self.system = root / "user", root / "system"
        write_pkg(self.user, OURS + "ember", "Ember")
        write_pkg(self.user, OURS + "beast", "Beast", preview="fullscreenpreview.jpg")
        write_pkg(self.user, "fishy", "Fishy", meta=False)                   # broken: no metadata.json
        write_pkg(self.system, "org.kde.breezedark.desktop", "Breeze Dark")
        write_pkg(self.system, "com.github.rkstrdee.emerald", "Emerald", meta=False)   # metadata.desktop only
        write_pkg(self.system, OURS + "ember", "System copy of Ember")      # hidden by the user copy
        write_pkg(self.system, "not.a.theme", "Plasmoid", structure="Plasma/Applet")
        write_pkg(self.system, "Distro-Nord", "Distro Nord", preview=None)
        self.themes = tp.installed_themes([self.user, self.system])

    def tearDown(self):
        self.tmp.cleanup()

    def test_lists_valid_packages_ours_first_by_name(self):
        self.assertEqual([t["id"] for t in self.themes],
                         [OURS + "beast", OURS + "ember", "org.kde.breezedark.desktop", "Distro-Nord"])

    def test_user_copy_wins_and_previews_resolve(self):
        ember = next(t for t in self.themes if t["id"] == OURS + "ember")
        self.assertEqual(ember["name"], "Ember")
        self.assertTrue(ember["ours"])
        self.assertTrue(ember["preview"].endswith("/previews/preview.png") and str(self.user) in ember["preview"])
        beast = next(t for t in self.themes if t["id"] == OURS + "beast")
        self.assertTrue(beast["preview"].endswith("fullscreenpreview.jpg"))
        nord = next(t for t in self.themes if t["id"] == "Distro-Nord")
        self.assertEqual(nord["preview"], "")

    def _state(self, on, hidden=(), folders=None):
        """A theme-library view with the given ids switched on for the picker."""
        lib = {"version": 1, "folders": folders or [], "order": [t["id"] for t in self.themes],
               "themes": {t["id"]: {"picker": t["id"] in on, "hidden": t["id"] in hidden, "folders": []}
                          for t in self.themes}}
        for t in self.themes:
            t.setdefault("user", True)
            t.setdefault("path", "")
        return tp.themelib.view(lib, self.themes, {}, current="")

    def test_offers_only_switched_on_themes_in_library_order(self):
        st = self._state({OURS + "ember", "Distro-Nord", "org.kde.breezedark.desktop"},
                         hidden={"org.kde.breezedark.desktop"})
        self.assertEqual([t["id"] for t in tp.offered(st)], [OURS + "ember", "Distro-Nord"])

    def test_nothing_on_means_an_empty_picker(self):
        self.assertEqual(tp.offered(self._state(set())), [])

    def test_picker_data_and_test_pick(self):
        st = self._state({OURS + "ember", "Distro-Nord"})
        d = tp.picker_data(st, current=OURS + "ember", label="Meta+Ctrl+Shift+Space",
                           test_pick={"id": "Distro-Nord", "ms": 100})
        self.assertEqual(d["current"], OURS + "ember")
        self.assertEqual(d["testPick"], {"id": "Distro-Nord", "ms": 100})
        d = tp.picker_data(st, current="", label="", test_pick={"id": OURS + "beast", "ms": 1})
        self.assertNotIn("testPick", d)        # not offered: the hook can't pick it

    def test_consume_test_pick_is_one_shot(self):
        old = os.environ.get("XDG_RUNTIME_DIR")
        os.environ["XDG_RUNTIME_DIR"] = self.tmp.name
        try:
            self.assertIsNone(tp.consume_test_pick())
            Path(self.tmp.name, tp.TEST_PICK_FLAG).write_text(OURS + "beast 800\n")
            self.assertEqual(tp.consume_test_pick(), {"id": OURS + "beast", "ms": 800})
            self.assertFalse(Path(self.tmp.name, tp.TEST_PICK_FLAG).exists())
            Path(self.tmp.name, tp.TEST_PICK_FLAG).write_text("x.y\n")
            self.assertEqual(tp.consume_test_pick(), {"id": "x.y", "ms": 1500})
            Path(self.tmp.name, tp.TEST_PICK_FLAG).write_text("tab f:mine 4000\n")
            self.assertEqual(tp.consume_test_pick(), {"tab": "f:mine", "ms": 4000})
            Path(self.tmp.name, tp.TEST_PICK_FLAG).write_text("tab\n")
            self.assertIsNone(tp.consume_test_pick())
            self.assertFalse(Path(self.tmp.name, tp.TEST_PICK_FLAG).exists())
        finally:
            if old is None:
                os.environ.pop("XDG_RUNTIME_DIR")
            else:
                os.environ["XDG_RUNTIME_DIR"] = old


class Tabs(unittest.TestCase):
    """Theme Manager Phase 2: picker tabs (the QML builds them with nav.js; Python validates ids)."""
    FOLDERS = [{"id": "mine", "name": "My themes", "picker": True},
               {"id": "empty", "name": "Empty", "picker": True},
               {"id": "aether", "name": "Aether", "picker": True},
               {"id": "off", "name": "Off", "picker": False},
               {"id": "kde", "name": "KDE", "picker": True}]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_state = os.environ.get("XDG_STATE_HOME")
        os.environ["XDG_STATE_HOME"] = self.tmp.name

    def tearDown(self):
        if self.old_state is None:
            os.environ.pop("XDG_STATE_HOME", None)
        else:
            os.environ["XDG_STATE_HOME"] = self.old_state
        self.tmp.cleanup()

    def themes(self, *spec):
        return [{"id": i, "folders": list(f)} for i, f in spec]

    def test_tab_ids_follow_the_rules(self):
        th = self.themes(("a", ["mine"]), ("b", ["aether", "off"]), ("c", []), ("d", ["off"]))
        self.assertEqual(tp.tab_ids(th, self.FOLDERS), ["all", "f:mine", "f:aether", "unsorted"])
        self.assertEqual(tp.tab_ids(self.themes(("a", []), ("b", [])), self.FOLDERS), ["all"])  # Unsorted == All
        self.assertEqual(tp.tab_ids([], self.FOLDERS), ["all"])

    def _view(self, folders_on=True):
        lib = {"version": 1, "folders": [dict(f) for f in self.FOLDERS], "order": ["p1", "p2", "p3"],
               "themes": {"p1": {"picker": True, "folders": ["mine"]},
                          "p2": {"picker": True, "folders": ["aether"], "favourite": True},
                          "p3": {"picker": True, "folders": ["off"]}}}
        if not folders_on:
            lib["folders"][2]["picker"] = False
        themes = [{"id": p, "name": p.upper(), "description": "", "preview": "", "ours": True, "user": True,
                   "path": ""} for p in ("p1", "p2", "p3")]
        return tp.themelib.view(lib, themes, {}, current="p1")

    def test_picker_data_carries_tabs_and_falls_back_to_all(self):
        d = tp.picker_data(self._view(), current="p1", label="", last_tab="f:aether")
        self.assertEqual([t["id"] for t in d["themes"]], ["p2", "p1"])       # favourite first, p3's folder is off
        self.assertEqual(d["tabs"], ["all", "f:mine", "f:aether"])
        self.assertEqual(d["lastTab"], "f:aether")
        self.assertEqual([f["id"] for f in d["folders"]], ["mine", "empty", "aether", "kde"])
        d = tp.picker_data(self._view(folders_on=False), current="p1", label="", last_tab="f:aether")
        self.assertEqual(d["lastTab"], "all")                                 # that tab is gone now
        self.assertNotIn("f:aether", d["tabs"])

    def test_tab_test_pick_only_for_existing_tabs(self):
        st = self._view()
        d = tp.picker_data(st, current="", label="", last_tab="", test_pick={"tab": "f:mine", "ms": 5})
        self.assertEqual(d["testPick"], {"tab": "f:mine", "ms": 5})
        d = tp.picker_data(st, current="", label="", last_tab="", test_pick={"tab": "f:off", "ms": 5})
        self.assertNotIn("testPick", d)

    def test_last_tab_round_trip_only_offered_tabs(self):
        self.assertEqual(tp.load_last_tab(), "")
        self.assertFalse(tp.save_last_tab("f:evil", ["all", "f:mine"]))
        self.assertFalse(tp.last_tab_path().exists())
        self.assertTrue(tp.save_last_tab("f:mine\n", ["all", "f:mine"]))
        self.assertEqual(tp.load_last_tab(), "f:mine")
        self.assertEqual(tp.last_tab_path(), Path(self.tmp.name, "ashlar", tp.LAST_TAB_NAME))
        d = tp.picker_data(self._view(), current="p1", label="")              # reads the saved tab
        self.assertEqual(d["lastTab"], "f:mine")

    def test_reading_the_library_stays_read_only(self):
        lib = Path(self.tmp.name, "cfg")
        old = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(lib)
        try:
            tp.picker_data(current="x", label="")
            self.assertFalse((lib / "ashlar-themes.json").exists())
        finally:
            if old is None:
                os.environ.pop("XDG_CONFIG_HOME")
            else:
                os.environ["XDG_CONFIG_HOME"] = old


class Apply(unittest.TestCase):
    def setUp(self):
        self.ran, self.logs = [], []

    def runner(self, code=0):
        def run(cmd):
            self.ran.append(cmd)
            return SimpleNamespace(returncode=code, stderr="boom" if code else "")
        return run

    def test_applies_only_offered_ids_via_theme_extras_switch(self):
        ok = tp.apply(OURS + "beast", [OURS + "beast"], current=OURS + "ember", log=self.logs.append,
                      runner=self.runner())
        self.assertTrue(ok)
        self.assertEqual(self.ran, [[str(tp.EXTRAS_TOOL), "switch", OURS + "beast"]])

    def test_refuses_ids_not_offered(self):
        self.assertFalse(tp.apply("evil; rm -rf ~", [OURS + "beast"], current="", log=self.logs.append,
                                  runner=self.runner()))
        self.assertEqual(self.ran, [])
        self.assertIn("refused", self.logs[0])

    def test_current_theme_is_a_no_op(self):
        self.assertTrue(tp.apply(OURS + "ember", [OURS + "ember"], current=OURS + "ember", log=self.logs.append,
                                 runner=self.runner()))
        self.assertEqual(self.ran, [])

    def test_failure_is_reported(self):
        self.assertFalse(tp.apply(OURS + "beast", [OURS + "beast"], current="", log=self.logs.append,
                                  runner=self.runner(3)))
        self.assertIn("exit 3", self.logs[-1])


def load_helper():
    loader = importlib.machinery.SourceFileLoader("helper_theme_t", str(HELPER))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class HelperGlue(unittest.TestCase):
    def setUp(self):
        self.helper = load_helper()
        self.calls = []
        self.orig = tp.apply
        tp.apply = lambda *a, **k: self.calls.append((a, k)) or True

    def tearDown(self):
        tp.apply = self.orig

    def test_only_apply_lines_act(self):
        self.assertFalse(self.helper.act_on_theme("qml: something else", ["a"], "b"))
        self.assertFalse(self.helper.act_on_theme("HYPRTHEME apply ", ["a"], "b"))
        self.assertEqual(self.calls, [])
        self.assertTrue(self.helper.act_on_theme("qml: HYPRTHEME apply a\n", ["a"], "b"))
        self.assertEqual(self.calls[0][0], ("a", ["a"]))
        self.assertEqual(self.calls[0][1]["current"], "b")

    def test_registered_as_a_dbus_method(self):
        self.assertIn("ToggleThemePicker", self.helper.METHODS)
        self.assertEqual(self.helper.METHODS["ToggleThemePicker"][0], "b")
        self.assertTrue(self.helper.THEME_QML.endswith("themepicker/themepicker.qml"))
        self.assertTrue(os.path.isfile(self.helper.THEME_QML))

    def test_window_tab_lines_are_saved_only_if_offered(self):
        """The helper reads 'HYPRTHEME tab <id>' from the window and saves the last valid one."""
        import subprocess
        import threading
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        saved, applied = [], []
        lines = ["qml: HYPRTHEME tab f:mine\n", "qml: HYPRTHEME tab f:aether\n", "qml: HYPRTHEME apply p1\n"]

        class FakeProc:
            pid = 999999
            stderr = iter(lines)

            def wait(self):
                return 0
        h = self.helper
        saved_attrs = (h.THEME_PID, h.THEME_DATA, h.running, subprocess.Popen, tp.picker_data, tp.save_last_tab,
                       tp.consume_test_pick)
        h.THEME_PID, h.THEME_DATA = str(Path(tmp.name, "pid")), str(Path(tmp.name, "data.json"))
        h.running = lambda *a: 0
        subprocess.Popen = lambda *a, **k: FakeProc()
        tp.picker_data = lambda **k: {"themes": [{"id": "p1"}], "current": "p0", "tabs": ["all", "f:mine", "f:aether"]}
        tp.consume_test_pick = lambda: None
        tp.save_last_tab = lambda tab, valid: saved.append((tab, list(valid)))
        tp.apply = lambda *a, **k: applied.append(a) or True
        try:
            before = set(threading.enumerate())
            self.assertTrue(h.toggle_theme_picker())
            import time
            for t in set(threading.enumerate()) - before:
                # Python 3.14 lists a thread a moment before start() finishes; joining it then raises
                end = time.monotonic() + 5
                while t.ident is None and time.monotonic() < end:
                    time.sleep(0.005)
                try:
                    t.join(5)
                except RuntimeError:
                    time.sleep(0.05); t.join(5)
        finally:
            (h.THEME_PID, h.THEME_DATA, h.running, subprocess.Popen, tp.picker_data, tp.save_last_tab,
             tp.consume_test_pick) = saved_attrs
        self.assertEqual(saved, [("f:aether", ["all", "f:mine", "f:aether"])])
        self.assertEqual(applied[0][:2], ("p1", ["p1"]))


class KeysTest(unittest.TestCase):
    def test_cheat_sheet_lists_it_under_system(self):
        from ashlar_keys import describe
        self.assertEqual(describe("kwin", "ThemePicker", "Theme Picker (Global Themes with previews)"),
                         ("System", "Theme picker (Global Themes with previews)"))

    def test_cheat_sheet_lists_the_wallpaper_keys(self):
        from ashlar_keys import describe
        self.assertEqual(describe("kwin", "WallpaperNext", "Next Wallpaper of the Theme"),
                         ("System", "Next wallpaper of the theme"))
        self.assertEqual(describe("kwin", "WallpaperPrevious", "Previous Wallpaper of the Theme"),
                         ("System", "Previous wallpaper of the theme"))

    def test_doctor_names_the_same_flag_file(self):
        import ashlar_doctor as doc
        self.assertEqual(doc.THEME_TEST_PICK_FLAG, tp.TEST_PICK_FLAG)
        self.assertIn(doc.check_theme_picker, doc.CHECKS)


if __name__ == "__main__":
    unittest.main()
