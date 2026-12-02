#!/usr/bin/env python3
"""Offline tests for theme-extras.py: isolated HOME/XDG dirs, stubbed Plasma/KWin
commands (logged), real kreadconfig6/kwriteconfig6/ksyntaxhighlighter6.

  python3 themes/test_theme_extras.py -v
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
OURS = "io.github.kal_thor.ashlar.wallpapertheme."

STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> "$STUB_LOG"
case "$(basename "$0")" in
  plasma-apply-lookandfeel)
    [ "$1" = "-a" ] && kwriteconfig6 --file kdeglobals --group KDE --key LookAndFeelPackage "$2" ;;
  qdbus6)
    case "$*" in *evaluateScript*) echo "file:///old/wallpaper.png" ;; esac ;;
esac
exit 0
"""


class ThemeExtras(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="theme-extras-test.", dir=os.environ.get("TMPDIR")))
        self.saved_env = dict(os.environ)
        home = self.tmp / "home"
        (home / ".config").mkdir(parents=True)
        (self.tmp / "bin").mkdir()
        for name in ("plasma-apply-lookandfeel", "plasma-apply-wallpaperimage", "qdbus6"):
            p = self.tmp / "bin" / name
            p.write_text(STUB)
            p.chmod(0o755)
        os.environ.update({
            "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local/share"), "XDG_STATE_HOME": str(home / ".local/state"),
            "XDG_CONFIG_DIRS": str(self.tmp / "nonexistent"), "XDG_DATA_DIRS": "/usr/share",
            "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}", "STUB_LOG": str(self.tmp / "calls.log"),
        })
        self.cfg = home / ".config"
        # A typical starting point: some border keys, sizes the extras must not touch
        (self.cfg / "kwinrc").write_text(
            "[Round-Corners]\nActiveOutlineUsePalette=true\nActiveOutlinePalette=12\nActiveOutlinePalette2=10\n"
            "OutlineIsGradient=true\nOutlineGradientSpeed=30\nOutlineThickness=2\nSize=10\n\n"
            "[Script-krohnkite]\nscreenGapBetween=5\n")
        (self.cfg / "ashlarrc").write_text("[General]\nBorderPreset=theme\nThemeBorderGradient=true\n")
        (self.cfg / "katerc").write_text("[KTextEditor Renderer]\nAuto Color Theme Selection=true\nColor Theme=Mistwood\n")
        (self.cfg / "konsolerc").write_text("[General]\nConfigVersion=1\n")
        self.set_lnf("org.kde.breeze.desktop")
        os.environ["ASHLAR_THEME_DATA"] = str(HERE / "testdata")   # sanitized copy of a real themes.json
        spec = importlib.util.spec_from_file_location("theme_extras_t", HERE / "theme-extras.py")
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.m.write_last("org.kde.breeze.desktop")
        # never signal a real btop the user has open (btop_running_instances_reload
        # sets its own list of test processes)
        self.m.btop_pids = lambda: []
        for t in self.m.themes().values():   # wallpapers resolve under the sandbox HOME
            for key in ("wallpaper", "video"):
                if key not in t:
                    continue
                img = Path(t[key]).expanduser()
                img.parent.mkdir(parents=True, exist_ok=True)
                img.write_bytes(b"jpg")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved_env)
        shutil.rmtree(self.tmp)

    # helpers
    def set_lnf(self, pkg):
        os.system(f"kwriteconfig6 --file kdeglobals --group KDE --key LookAndFeelPackage {pkg}")

    def raw(self, file, groups, key):
        return self.m.raw_read(file, groups, key)

    def calls(self):
        p = self.tmp / "calls.log"
        return p.read_text().splitlines() if p.exists() else []

    def switch(self, pkg):
        self.set_lnf(pkg)
        return self.m.sync(delay=0)

    # tests
    def test_no_change_no_action(self):
        self.assertIsNone(self.m.sync(delay=0))
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.m.ORIGINAL.exists())

    def test_legacy_state_is_previous(self):
        self.m.LAST.unlink()
        self.m.LEGACY_LAST.write_text("org.kde.breeze.desktop\n")
        self.assertIsNone(self.m.sync(delay=0))

    def test_our_theme_tuned(self):
        theme = self.m.themes()[OURS + "ember"]
        plan = self.switch(OURS + "ember")
        self.assertTrue(plan["ours"])
        rc = ["Round-Corners"]
        self.assertEqual(self.raw("kwinrc", rc, "OutlineColor"), "238,184,112")
        self.assertEqual(self.raw("kwinrc", rc, "OutlineColor2"), "217,83,47,238")
        self.assertEqual(self.raw("kwinrc", rc, "ActiveOutlineUsePalette"), "false")
        self.assertEqual(self.raw("kwinrc", rc, "InactiveOutlineColor"), "74,45,36")
        # not ours to touch
        self.assertEqual(self.raw("kwinrc", rc, "OutlineThickness"), "2")
        self.assertEqual(self.raw("kwinrc", rc, "Size"), "10")
        self.assertEqual(self.raw("kwinrc", rc, "OutlineGradientSpeed"), "30")
        self.assertEqual(self.raw("kwinrc", rc, "ActiveOutlinePalette2"), "10")
        self.assertEqual(self.raw("kwinrc", ["Script-krohnkite"], "screenGapBetween"), "5")
        self.assertEqual(self.raw("ashlarrc", ["General"], "BorderPreset"), "custom")
        self.assertEqual(self.raw("konsolerc", ["Desktop Entry"], "DefaultProfile"), "Global Theme.profile")
        prof = str(self.m.profile_path())
        self.assertEqual(self.raw(prof, ["Appearance"], "ColorScheme"), "AshlarEmber")
        for rc_ in ("katerc", "kwriterc"):
            self.assertEqual(self.raw(rc_, ["KTextEditor Renderer"], "Color Theme"), "Ember")
            self.assertEqual(self.raw(rc_, ["KTextEditor Renderer"], "Auto Color Theme Selection"), "false")
        img = str(Path(theme["wallpaper"]).expanduser())
        self.assertIn(f"plasma-apply-wallpaperimage {img}", self.calls())
        self.assertEqual(self.raw("kscreenlockerrc", self.m.LOCK_GROUP, "Image"), "file://" + img)
        self.assertTrue(any("reconfigureEffect kwin4_effect_shapecorners" in c for c in self.calls()))
        o = json.loads(self.m.ORIGINAL.read_text())
        self.assertEqual(o["lookandfeel"], "org.kde.breeze.desktop")
        self.assertEqual(o["wallpaper"], "file:///old/wallpaper.png")
        self.assertIsNone(o["keys"][self.m.key_id("konsolerc", ("Desktop Entry",), "DefaultProfile")])
        self.assertEqual(o["keys"][self.m.key_id("katerc", ("KTextEditor Renderer",), "Color Theme")], "Mistwood")

    def test_stock_theme_derived(self):
        plan = self.switch("org.kde.breezedark.desktop")
        self.assertFalse(plan["ours"])
        rc = ["Round-Corners"]
        self.assertEqual(self.raw("kwinrc", rc, "ActiveOutlineUsePalette"), "true")
        self.assertEqual(self.raw("kwinrc", rc, "ActiveOutlinePalette"), "12")
        self.assertEqual(self.raw("kwinrc", rc, "OutlineIsGradient"), "true")  # ThemeBorderGradient=true
        self.assertEqual(self.raw("ashlarrc", ["General"], "BorderPreset"), "theme")
        self.assertEqual(self.raw(str(self.m.profile_path()), ["Appearance"], "ColorScheme"), "Breeze")
        self.assertEqual(self.raw("katerc", ["KTextEditor Renderer"], "Color Theme"), "Breeze Dark")
        self.assertFalse(any(c.startswith("plasma-apply-wallpaperimage") for c in self.calls()))

    def test_generated_schemes_for_unmatched_theme(self):
        if not Path("/usr/share/color-schemes/EmeraldDark.colors").exists():
            self.skipTest("EmeraldDark colour scheme not installed")
        # a package of our own making that sets an unmatched colour scheme
        pkg = self.m.DATA / "plasma/look-and-feel/test.emerald"
        (pkg / "contents").mkdir(parents=True)
        (pkg / "metadata.json").write_text('{"KPlugin": {"Id": "test.emerald", "Name": "T"}}')
        (pkg / "contents/defaults").write_text("[kdeglobals][General]\nColorScheme=EmeraldDark\n")
        plan = self.switch("test.emerald")
        self.assertEqual(plan["konsole"], "Ashlar-EmeraldDark")
        scheme = self.m.DATA / "konsole/Ashlar-EmeraldDark.colorscheme"
        self.assertTrue(scheme.exists())
        pal = self.m.scheme_palette("EmeraldDark")
        self.assertEqual(self.raw(str(scheme), ["Background"], "Color"), self.m.kcolor(pal["view"]))
        self.assertEqual(self.raw(str(scheme), ["Color1"], "Color"), self.m.kcolor(pal["negative"]))
        theme = json.loads((self.m.DATA / "org.kde.syntax-highlighting/themes/ashlar-auto-emeralddark.theme").read_text())
        self.assertEqual(theme["metadata"]["name"], plan["editor"])
        self.assertEqual(theme["editor-colors"]["BackgroundColor"], pal["view"])
        self.assertEqual(self.raw("katerc", ["KTextEditor Renderer"], "Color Theme"), plan["editor"])

    def test_light_palette(self):
        p = self.m.scheme_palette("BreezeLight")
        self.assertFalse(p["dark"])
        self.assertLess(self.m.luminance(p["term"][0]), 0.3)   # "black" stays dark on a light terminal
        self.assertEqual(len(p["term"]), 16)

    def test_manual_choice_survives_same_id_writes(self):
        self.switch(OURS + "beast")
        self.m.kwrite("katerc", ["KTextEditor Renderer"], "Color Theme", "Nord")
        os.system("kwriteconfig6 --file kdeglobals --group KDE --key AnimationDurationFactor 1")
        self.assertIsNone(self.m.sync(delay=0))
        self.assertEqual(self.raw("katerc", ["KTextEditor Renderer"], "Color Theme"), "Nord")

    def test_originals_first_write_wins(self):
        self.switch(OURS + "beast")
        self.switch("org.kde.breezedark.desktop")
        o = json.loads(self.m.ORIGINAL.read_text())
        self.assertEqual(o["lookandfeel"], "org.kde.breeze.desktop")
        self.assertEqual(o["keys"][self.m.key_id("katerc", ("KTextEditor Renderer",), "Color Theme")], "Mistwood")
        self.assertEqual(o["keys"][self.m.key_id("kwinrc", ("Round-Corners",), "ActiveOutlineUsePalette")], "true")

    def test_border_modes(self):
        rc = ["Round-Corners"]
        self.m.kwrite("ashlarrc", ["Theme"], "BorderMode", "keep")
        self.switch(OURS + "eclipse")
        self.assertIsNone(self.raw("kwinrc", rc, "OutlineColor"))
        self.assertEqual(self.raw("ashlarrc", ["General"], "BorderPreset"), "theme")
        self.m.kwrite("ashlarrc", ["Theme"], "BorderMode", "accent")
        self.switch(OURS + "beast")
        self.assertEqual(self.raw("kwinrc", rc, "OutlineIsGradient"), "false")
        self.assertEqual(self.raw("kwinrc", rc, "ActiveOutlineUsePalette"), "true")
        self.m.kwrite("ashlarrc", ["Theme"], "BorderMode", "custom")
        self.switch(OURS + "mistwood")       # no custom colours stored: tuned
        self.assertEqual(self.raw("kwinrc", rc, "OutlineColor"), "102,187,207")
        self.m.kwrite("ashlarrc", [f"ThemeBorder-{OURS}ember"], "Active", "255,0,0")
        self.m.kwrite("ashlarrc", [f"ThemeBorder-{OURS}ember"], "Active2", "0,0,255,200")
        self.m.kwrite("ashlarrc", [f"ThemeBorder-{OURS}ember"], "Inactive", "10,20,30,100")
        self.switch(OURS + "ember")
        self.assertEqual(self.raw("kwinrc", rc, "OutlineColor"), "255,0,0")
        self.assertEqual(self.raw("kwinrc", rc, "OutlineColor2"), "0,0,255,200")
        self.assertEqual(self.raw("kwinrc", rc, "InactiveOutlineAlpha"), "100")
        self.m.kwrite("ashlarrc", ["Theme"], "BorderMode", "palette")
        self.switch(OURS + "beast")
        self.assertEqual(self.raw("kwinrc", rc, "ActiveOutlineUsePalette"), "true")
        self.assertEqual(self.raw("kwinrc", rc, "OutlineIsGradient"), "true")

    def test_toggles(self):
        self.m.kwrite("ashlarrc", ["Theme"], "Konsole", "false")
        self.m.kwrite("ashlarrc", ["Theme"], "Editor", "false")
        self.m.kwrite("ashlarrc", ["Theme"], "Wallpaper", "false")
        self.switch(OURS + "beast")
        self.assertIsNone(self.raw("konsolerc", ["Desktop Entry"], "DefaultProfile"))
        self.assertEqual(self.raw("katerc", ["KTextEditor Renderer"], "Color Theme"), "Mistwood")
        self.assertFalse(any(c.startswith("plasma-apply-wallpaperimage") for c in self.calls()))

    def test_reset_restores_exactly(self):
        before = {f: (self.cfg / f).read_text() for f in ("kwinrc", "katerc", "konsolerc", "ashlarrc")}
        self.switch(OURS + "ember")
        self.switch("org.kde.breezedark.desktop")
        self.assertTrue(self.m.reset())
        self.assertIn("plasma-apply-lookandfeel -a org.kde.breeze.desktop", self.calls())
        self.assertEqual(self.m.read_last(), "org.kde.breeze.desktop")
        self.assertFalse(self.m.ORIGINAL.exists())
        self.assertFalse(self.m.profile_path().exists())
        self.assertIn("plasma-apply-wallpaperimage /old/wallpaper.png", self.calls())
        for f, text in before.items():
            def keys(t):
                out, g = set(), None
                for line in t.splitlines():
                    if line.startswith("["):
                        g = line
                    elif "=" in line:
                        out.add((g, line))
                return out
            self.assertEqual(keys((self.cfg / f).read_text()), keys(text), f)
        self.assertIsNone(self.raw("kscreenlockerrc", self.m.LOCK_GROUP, "Image"))
        # and the watcher stays quiet after the reset's own Global Theme apply
        self.assertIsNone(self.m.sync(delay=0))

    def test_apply_now_forces(self):
        self.m.kwrite("katerc", ["KTextEditor Renderer"], "Color Theme", "Nord")
        self.m.apply_now()
        self.assertEqual(self.raw("katerc", ["KTextEditor Renderer"], "Color Theme"), "Breeze Light")

    def fake_video_plugin(self):
        p = self.m.DATA / "plasma/wallpapers" / self.m.VIDEO_PLUGIN
        p.mkdir(parents=True)
        (p / "metadata.json").write_text("{}")

    def test_video_theme_plays_video(self):
        self.fake_video_plugin()
        theme = self.m.themes()[OURS + "hunt"]
        plan = self.switch(OURS + "hunt")
        video = Path(theme["video"]).expanduser()
        self.assertEqual(plan["video"], str(video))
        script = [c for c in self.calls() if "evaluateScript" in c and self.m.VIDEO_PLUGIN in c]
        self.assertEqual(len(script), 1)
        self.assertIn(json.dumps(video.as_uri())[1:-1], script[0])   # URL inside the VideoUrls JSON
        self.assertFalse(any(c.startswith("plasma-apply-wallpaperimage") for c in self.calls()))
        still = str(Path(theme["wallpaper"]).expanduser())        # lock screen gets the still
        self.assertEqual(self.raw("kscreenlockerrc", self.m.LOCK_GROUP, "Image"), "file://" + still)
        self.assertEqual(self.raw(str(self.m.profile_path()), ["Appearance"], "ColorScheme"), "VeilOfThorns")
        self.assertEqual(self.raw("katerc", ["KTextEditor Renderer"], "Color Theme"), "Veil of Thorns")

    def test_video_theme_without_plugin_uses_still(self):
        os.environ["XDG_DATA_DIRS"] = str(self.tmp / "nonexistent")   # hide a system-wide plugin
        theme = self.m.themes()[OURS + "hunt"]
        self.switch(OURS + "hunt")
        self.assertIn(f"plasma-apply-wallpaperimage {Path(theme['wallpaper']).expanduser()}", self.calls())
        self.assertFalse(any(self.m.VIDEO_PLUGIN in c for c in self.calls()))

    def test_image_theme_after_video_theme(self):
        self.fake_video_plugin()
        self.switch(OURS + "hunt")
        self.switch(OURS + "ember")
        img = Path(self.m.themes()[OURS + "ember"]["wallpaper"]).expanduser()
        self.assertIn(f"plasma-apply-wallpaperimage {img}", self.calls())

    # ---- btop -----------------------------------------------------------
    def btop_conf(self):
        return self.cfg / "btop/btop.conf"

    def btop_theme(self, name):
        p = self.cfg / "btop/themes" / f"{name}.theme"
        self.assertTrue(p.exists(), p)
        return dict(re.findall(r'^theme\[(\w+)\]="([^"]*)"$', p.read_text(), re.M))

    def test_btop_follows_tuned_theme(self):
        theme = self.m.themes()[OURS + "ember"]
        plan = self.switch(OURS + "ember")
        self.assertEqual(plan["btop"], "ashlar-ember")
        self.assertEqual(self.m.btop_read("color_theme"), '"ashlar-ember"')
        colours = self.btop_theme("ashlar-ember")
        build = self.m.build_module()
        self.assertEqual(set(colours), set(build.BTOP_KEYS))      # every key btop knows, nothing else
        self.assertEqual(colours["main_bg"], theme["term_bg"])     # same background as the Konsole scheme
        self.assertEqual(colours["main_fg"], theme["term_fg"])
        self.assertEqual(colours["hi_fg"], theme["accent"])
        self.assertEqual(colours["cpu_mid"], theme["term"][3])
        self.assertTrue(all(re.fullmatch(r"#[0-9a-f]{6}", v) for v in colours.values()))
        o = json.loads(self.m.ORIGINAL.read_text())
        self.assertIsNone(o["keys"][self.m.key_id("btop.conf", ("btop",), "color_theme")])
        self.assertFalse(o["btop_conf_existed"])

    def test_btop_follows_derived_theme(self):
        plan = self.switch("org.kde.breezedark.desktop")
        self.assertEqual(plan["btop"], "ashlar-auto-breezedark")
        pal = self.m.scheme_palette("BreezeDark", "org.kde.breezedark.desktop")
        colours = self.btop_theme("ashlar-auto-breezedark")
        self.assertEqual(colours["main_bg"], pal["term_bg"])
        self.assertEqual(colours["selected_bg"], pal["accent"])
        self.assertEqual(self.m.btop_read("color_theme"), '"ashlar-auto-breezedark"')

    def test_btop_toggle_off(self):
        self.m.kwrite("ashlarrc", ["Theme"], "Btop", "false")
        plan = self.switch(OURS + "beast")
        self.assertNotIn("btop", plan)
        self.assertFalse(self.btop_conf().exists())
        self.assertFalse((self.cfg / "btop/themes").exists())

    def test_btop_keeps_other_settings_and_reset_restores_exactly(self):
        self.btop_conf().parent.mkdir(parents=True)
        before = ('#? Config file for btop v. 1.4.7\n\n#* Name of a theme\ncolor_theme = "dracula"\n\n'
                  'theme_background = False\nupdate_ms = 1500\n')
        self.btop_conf().write_text(before)
        self.switch(OURS + "ember")
        text = self.btop_conf().read_text()
        self.assertIn('color_theme = "ashlar-ember"\n', text)
        self.assertNotIn("dracula", text)
        self.assertIn("update_ms = 1500\n", text)
        self.switch(OURS + "beast")
        self.assertIn('color_theme = "ashlar-beast"\n', self.btop_conf().read_text())
        self.assertTrue(self.m.reset())
        self.assertEqual(self.btop_conf().read_text(), before)

    def test_btop_reset_removes_a_conf_we_created(self):
        self.switch(OURS + "ember")
        self.assertTrue(self.btop_conf().exists())
        self.assertTrue(self.m.reset())
        self.assertFalse(self.btop_conf().exists())

    def test_btop_reset_keeps_a_conf_btop_filled_in_meanwhile(self):
        self.switch(OURS + "ember")
        # btop rewrote the whole file on exit (its own defaults), our theme included
        self.btop_conf().write_text('#? Config file for btop v. 1.4.7\ncolor_theme = "ashlar-ember"\nupdate_ms = 2000\n')
        self.assertTrue(self.m.reset())
        self.assertEqual(self.btop_conf().read_text(), "#? Config file for btop v. 1.4.7\nupdate_ms = 2000\n")

    def test_btop_running_instances_reload(self):
        """Only btops that catch SIGUSR2 get it (an uncaught SIGUSR2 would kill them)."""
        bindir = self.tmp / "fakebtop"
        (bindir / "a").mkdir(parents=True); (bindir / "b").mkdir()
        got = self.tmp / "got-usr2"
        catcher = bindir / "a/btop"      # comm "btop", has a USR2 handler like real btop
        catcher.write_text(f"#!/bin/bash\ntrap 'echo usr2 >> {got}' USR2\nfor i in $(seq 200); do sleep 0.05; done\n")
        catcher.chmod(0o755)
        shutil.copy("/usr/bin/sleep", bindir / "b/btop")   # comm "btop", no handler: must be left alone
        a = subprocess.Popen([str(catcher)])
        b = subprocess.Popen([str(bindir / "b/btop"), "10"])
        try:
            deadline = time.monotonic() + 5
            while a.pid not in self.real_btop_pids() and time.monotonic() < deadline:
                time.sleep(0.05)
            pids = self.real_btop_pids()
            self.assertIn(a.pid, pids)
            self.assertNotIn(b.pid, pids)
            self.m.btop_pids = lambda: [p for p in self.real_btop_pids() if p in (a.pid, b.pid)]
            self.switch(OURS + "ember")      # apply_plan signals running btops
            deadline = time.monotonic() + 5
            while not got.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertEqual(got.read_text(), "usr2\n")
            self.assertIsNone(b.poll())      # the handler-less one is still alive
        finally:
            for p in (a, b):
                p.kill(); p.wait(timeout=5)

    # ---- switch (theme picker / ashlar-wallpaper-theme) -------------------------
    def test_switch_applies_theme_and_extras_once(self):
        plan = self.m.switch("org.kde.breezedark.desktop")
        self.assertIn("plasma-apply-lookandfeel -a org.kde.breezedark.desktop", self.calls())
        self.assertEqual(self.m.current_package(), "org.kde.breezedark.desktop")
        self.assertEqual(self.m.read_last(), "org.kde.breezedark.desktop")
        self.assertEqual(self.raw(str(self.m.profile_path()), ["Appearance"], "ColorScheme"), "Breeze")
        self.assertEqual(self.m.btop_read("color_theme"), f'"{plan["btop"]}"')
        o = json.loads(self.m.ORIGINAL.read_text())
        self.assertEqual(o["lookandfeel"], "org.kde.breeze.desktop")
        self.assertIsNone(self.m.sync(delay=0))      # the watcher afterwards: nothing to do

    def test_switch_to_current_theme_only_refreshes_extras(self):
        self.m.switch(OURS + "ember")
        open(self.tmp / "calls.log", "w").close()
        self.m.kwrite("katerc", ["KTextEditor Renderer"], "Color Theme", "Nord")
        self.m.switch(OURS + "ember")
        self.assertFalse(any(c.startswith("plasma-apply-lookandfeel") for c in self.calls()))
        self.assertEqual(self.raw("katerc", ["KTextEditor Renderer"], "Color Theme"), "Ember")
        self.m.switch(OURS + "ember", reapply=True)    # ashlar-wallpaper-theme apply: re-applies KDE's part too
        self.assertIn(f"plasma-apply-lookandfeel -a {OURS}ember", self.calls())

    def test_switch_cli(self):
        self.assertEqual(self.m.main(["switch", OURS + "beast"]), 0)
        self.assertEqual(self.m.current_package(), OURS + "beast")
        self.assertEqual(self.m.main(["switch"]), 2)   # no theme given: usage

    @staticmethod
    def real_btop_pids():
        spec = importlib.util.spec_from_file_location("theme_extras_pids", HERE / "theme-extras.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.btop_pids()


COLOR_STUB = """#!/bin/bash
echo "$(basename "$0") $*" >> "$STUB_LOG"
if [ "$1" = "-a" ]; then
  h="${2#\\#}"
  kwriteconfig6 --file kdeglobals --group Colors:View --key DecorationFocus "$((16#${h:0:2})),$((16#${h:2:2})),$((16#${h:4:2}))"
  kwriteconfig6 --file kdeglobals --group Colors:Selection --key BackgroundNormal "$((16#${h:0:2})),$((16#${h:2:2})),$((16#${h:4:2}))"
fi
exit 0
"""


class Wallpapers(unittest.TestCase):
    """Phase 3: the theme library's wallpaper list, cycling, lock screen, recolour, timer.
    Same sandbox as ThemeExtras (its setUp and helpers, without re-running its tests)."""
    PKG = OURS + "ember"
    tearDown, set_lnf, raw, calls, switch = (ThemeExtras.tearDown, ThemeExtras.set_lnf, ThemeExtras.raw,
                                             ThemeExtras.calls, ThemeExtras.switch)

    def setUp(self):
        ThemeExtras.setUp(self)
        for name, text in (("plasma-apply-colorscheme", COLOR_STUB), ("gdbus", STUB)):
            p = self.tmp / "bin" / name
            p.write_text(text)
            p.chmod(0o755)
        data = Path(os.environ["XDG_DATA_HOME"])
        for pkg in (self.PKG, OURS + "mistwood"):        # installed, so the library keeps them
            d = data / "plasma/look-and-feel" / pkg
            (d / "contents").mkdir(parents=True)
            (d / "metadata.json").write_text(json.dumps({"KPlugin": {"Id": pkg, "Name": pkg}}))
        self.walls = self.tmp / "walls"
        self.walls.mkdir()
        self.a = self.walls / "a.jpg"
        self.v = self.walls / "v.mp4"
        self.vstill = self.walls / "v-still.jpg"
        self.lockpic = self.walls / "lock.png"
        for f in (self.a, self.v, self.vstill, self.lockpic):
            f.write_bytes(b"x")
        self.own = str(Path(self.m.themes()[self.PKG]["wallpaper"]).expanduser())
        (self.cfg / "kdeglobals").write_text(
            "[Colors:Selection]\nBackgroundNormal=1,2,3\nForegroundNormal=9,9,9\n\n"
            "[Colors:View]\nDecorationFocus=4,5,6\n\n[KDE]\nLookAndFeelPackage=org.kde.breeze.desktop\n")

    def library(self, pkg=None, **e):
        pkg = pkg or self.PKG
        e.setdefault("wallpapers", [{"own": True, "main": True}, {"path": str(self.a), "accent": "#3fa7c4"},
                                    {"path": str(self.v), "still": str(self.vstill)}])
        lib = {"version": 1, "folders": [], "order": [], "themes": {pkg: dict(picker=True, folders=[], **e)}}
        (self.cfg / "ashlar-themes.json").write_text(json.dumps(lib))

    def lock(self):
        return self.raw("kscreenlockerrc", self.m.LOCK_GROUP, "Image")

    def walls_set(self):
        return [c.split(" ", 1)[1] for c in self.calls() if c.startswith("plasma-apply-wallpaperimage")]

    def videos_set(self):
        return [c for c in self.calls() if "evaluateScript" in c and self.m.VIDEO_PLUGIN in c]

    def colours(self):
        return (self.cfg / "kdeglobals").read_text()

    def test_theme_apply_starts_at_main(self):
        self.library()
        plan = self.switch(self.PKG)
        self.assertEqual(plan["wallpaperIndex"], 0)
        self.assertEqual(self.walls_set(), [self.own])
        self.assertEqual(self.lock(), "file://" + self.own)

    def test_cycle_in_list_order_wraps_both_ways(self):
        self.library()
        self.switch(self.PKG)
        seen = [self.m.cycle(1)["index"] for _ in range(4)]
        self.assertEqual(seen, [1, 2, 0, 1])
        self.assertEqual([self.m.cycle(-1)["index"] for _ in range(3)], [0, 2, 1])
        st = self.m.wallpaper_status()
        self.assertEqual((st["index"], st["count"]), (1, 3))
        self.assertEqual(st["names"], [Path(self.own).name, "a.jpg", "v.mp4"])

    def test_image_to_video_and_back_lock_follows(self):
        self.library()
        self.switch(self.PKG)
        self.m.cycle(1)                                    # image a
        self.assertEqual(self.walls_set()[-1], str(self.a))
        self.assertEqual(self.lock(), "file://" + str(self.a))
        n = len(self.walls_set())
        r = self.m.cycle(1)                                # video: plays, lock screen gets its still
        self.assertEqual(r["name"], "v.mp4")
        self.assertEqual(len(self.videos_set()), 1)
        self.assertIn(json.dumps(self.v.as_uri())[1:-1], self.videos_set()[0])
        self.assertEqual(len(self.walls_set()), n)
        self.assertEqual(self.lock(), "file://" + str(self.vstill))
        self.m.cycle(1)                                    # back to an image: image plugin again
        self.assertEqual(self.walls_set()[-1], self.own)
        self.assertEqual(self.lock(), "file://" + self.own)

    def test_specific_lock_image_wins(self):
        self.library(lockImage=str(self.lockpic))
        self.switch(self.PKG)
        self.assertEqual(self.lock(), "file://" + str(self.lockpic))
        self.m.cycle(1)
        self.m.cycle(1)
        self.assertEqual(self.lock(), "file://" + str(self.lockpic))

    def test_one_wallpaper_is_a_noop(self):
        self.library(wallpapers=[{"own": True, "main": True}])
        self.switch(self.PKG)
        before = self.calls()
        r = self.m.cycle(1)
        self.assertFalse(r["changed"])
        self.assertEqual(r["count"], 1)
        self.assertEqual(self.calls(), before)

    def test_missing_file_is_skipped(self):
        self.library()
        self.switch(self.PKG)
        self.a.unlink()
        self.assertEqual(self.m.cycle(1)["index"], 2)

    def test_wallpaper_setting_off_means_no_cycle(self):
        self.library()
        self.switch(self.PKG)
        self.m.kwrite("ashlarrc", ["Theme"], "Wallpaper", "false")
        self.assertTrue(self.m.cycle(1).get("disabled"))

    def test_refresh_keeps_current_and_reapply_goes_to_main(self):
        self.library()
        self.switch(self.PKG)
        self.m.cycle(1)
        self.m.apply_now()                                  # extras refresh keeps the picture
        self.assertEqual(self.walls_set()[-1], str(self.a))
        self.m.refresh()
        self.assertEqual(self.m.wallpaper_status()["index"], 1)
        self.m.switch(self.PKG, reapply=True)               # a real (re-)apply starts at main
        self.assertEqual(self.walls_set()[-1], self.own)
        self.assertEqual(self.m.wallpaper_status()["index"], 0)

    def test_keep_wallpaper_reapplies_colours_but_stays_on_the_picture(self):
        """Phase 4: the colour editor saved the theme in use."""
        self.library(recolour=True)
        self.switch(self.PKG)
        self.m.cycle(1)                                     # a.jpg, accent #3fa7c4 swapped in
        open(self.tmp / "calls.log", "w").close()
        self.assertEqual(self.m.main(["switch", self.PKG, "--keep-wallpaper"]), 0)
        calls = self.calls()
        lnf = calls.index(f"plasma-apply-lookandfeel -a {self.PKG}")
        acc = calls.index("plasma-apply-colorscheme -a #3fa7c4")
        self.assertLess(lnf, acc)                           # the wallpaper's accent goes back on top
        self.assertEqual(self.m.wallpaper_status()["index"], 1)
        self.assertEqual(self.lock(), "file://" + str(self.a))
        self.assertEqual(self.m.wallpaper_status()["accent"], "#3fa7c4")

    def test_refresh_after_removing_the_current_one_goes_to_main(self):
        self.library()
        self.switch(self.PKG)
        self.m.cycle(1)
        self.library(wallpapers=[{"own": True}, {"path": str(self.v), "main": True}])
        r = self.m.refresh()
        self.assertEqual(r["index"], 1)
        self.assertEqual(len(self.videos_set()), 1)

    def test_recolour_off_changes_only_the_picture(self):
        self.library()
        self.switch(self.PKG)
        before = self.colours()
        self.m.cycle(1)
        self.assertFalse(any(c.startswith("plasma-apply-colorscheme") for c in self.calls()))
        self.assertEqual(self.colours(), before)

    def test_recolour_swaps_accent_and_border_then_restores_exactly(self):
        self.library(recolour=True)
        self.switch(self.PKG)
        rc = ["Round-Corners"]
        theme_border = self.raw("kwinrc", rc, "OutlineColor")
        before = self.colours()
        self.m.cycle(1)                                     # a.jpg has its own accent
        self.assertIn("plasma-apply-colorscheme -a #3fa7c4", self.calls())
        self.assertEqual(self.raw("kdeglobals", ["Colors:View"], "DecorationFocus"), "63,167,196")
        self.assertEqual(self.raw("kwinrc", rc, "OutlineColor"), "63,167,196")
        self.assertIsNone(self.raw("kdeglobals", ["General"], "AccentColor"))   # nothing persisted
        self.m.cycle(1)                                     # the video has none: the theme's own colours
        self.assertEqual(self.colours(), before)
        self.assertEqual(self.raw("kwinrc", rc, "OutlineColor"), theme_border)
        self.assertIsNone(self.m.themelib().load_cycle()["accent"])

    def test_recolour_turned_off_in_the_manager_restores(self):
        self.library(recolour=True)
        self.switch(self.PKG)
        before = self.colours()
        self.m.cycle(1)
        self.assertNotEqual(self.colours(), before)
        self.library(recolour=False)
        self.m.refresh()
        self.assertEqual(self.colours(), before)
        self.assertEqual(self.m.wallpaper_status()["index"], 1)   # the picture stays

    def test_extras_refresh_keeps_the_accent_border(self):
        self.library(recolour=True)
        self.switch(self.PKG)
        self.m.cycle(1)
        self.m.apply_now()          # rewrites the theme border first, then the accent one goes back on
        self.assertEqual(self.raw("kwinrc", ["Round-Corners"], "OutlineColor"), "63,167,196")

    def test_reset_puts_theme_colours_back(self):
        self.library(recolour=True)
        before = self.colours()
        self.switch(self.PKG)
        self.m.cycle(1)
        self.m.reset()
        def colour_lines(t):
            return sorted(l for l in t.splitlines() if l and not l.startswith("LookAndFeel"))
        self.assertEqual(colour_lines(self.colours()), colour_lines(before))
        self.assertIsNone(self.m.themelib().load_cycle()["accent"])

    def test_timer_mirrored_for_the_kwin_script(self):
        self.library(wallpaperTimer=15)
        self.switch(self.PKG)
        grp = self.m.TIMER_GROUP
        self.assertEqual(self.raw("kwinrc", grp, "WallpaperTimerMinutes"), "15")
        self.assertTrue(any("invokeShortcut WallpaperTimerSync" in c for c in self.calls()))
        n = len(self.calls())
        self.m.refresh()                                     # unchanged: no write, no nudge
        self.assertFalse(any("WallpaperTimerSync" in c for c in self.calls()[n:]))
        self.library(pkg=OURS + "mistwood")                  # a theme without a timer turns it off
        self.switch(OURS + "mistwood")
        self.assertIsNone(self.raw("kwinrc", grp, "WallpaperTimerMinutes"))

    def test_theme_unknown_to_the_library_gets_its_own_wallpaper(self):
        plan = self.switch(self.PKG)
        self.assertEqual(plan["wallpaper"], self.own)
        self.assertEqual(plan["wallpaperCount"], 1)

    def test_third_party_theme_leaves_the_wallpaper_alone(self):
        plan = self.switch("org.kde.breezedark.desktop")
        self.assertIsNone(plan["wallpaper"])
        self.assertEqual(self.walls_set(), [])

    def test_cli_wallpaper_status(self):
        self.library()
        self.switch(self.PKG)
        r = subprocess.run(["python3", str(HERE / "theme-extras.py"), "wallpaper", "status"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["count"], 3)


if __name__ == "__main__":
    unittest.main()
