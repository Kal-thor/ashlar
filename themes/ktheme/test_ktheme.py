#!/usr/bin/env python3
"""Offline checks for derive/lint/ktheme (no desktop, sandboxed project dir).

  python3 test_ktheme.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from colorlib import contrast, delta_e, oklch  # noqa: E402
from derive import DEPENDS, build_entry, merge_edit  # noqa: E402
from lint import fix_for, lint_json  # noqa: E402

AN = {"colorfulness": 0.03, "dark": {"L": 0.15, "C": 0.03, "H": 250}, "light": {"L": 0.9, "C": 0.02, "H": 80},
      "candidates": [{"hex": "#3fa7c4", "L": 0.66, "C": 0.10, "H": 220}, {"hex": "#c4573f", "L": 0.6, "C": 0.14, "H": 35},
                     {"hex": "#d0c8b0", "L": 0.82, "C": 0.03, "H": 85, "neutral": True}]}
FAKE_BUILD = '''
import json, os, sys
from pathlib import Path
def render_preview(t, png, w=1600, h=1000):
    Path(png).parent.mkdir(parents=True, exist_ok=True)
    Path(png).write_bytes(b"png " + t["id"].encode())
if __name__ == "__main__":
    pass
'''


def entry(**kw):
    return build_entry(AN, tid="t", name="T", description="", wallpaper="~/w.jpg", **kw)


class Derive(unittest.TestCase):
    def test_auto_path_unchanged_by_new_arguments(self):
        self.assertEqual(entry(), entry(bg=None, fg=None))

    def test_bg_moves_the_ladder_and_sets_hue(self):
        e = entry(bg="#2a1f3a")
        L, C, H = oklch(e["window"])
        self.assertAlmostEqual(L, oklch("#2a1f3a")[0], delta=0.01)
        self.assertLess(abs(H - oklch("#2a1f3a")[2]), 6)
        Ls = {k: oklch(e[k])[0] for k in ("header", "view", "window", "button")}
        self.assertTrue(Ls["header"] < Ls["view"] < Ls["window"] < Ls["button"])
        self.assertTrue(lint_json(e)["ok"])

    def test_bg_is_clamped_to_the_mode(self):
        self.assertLessEqual(oklch(entry(bg="#f0f0f0")["window"])[0], 0.31)
        self.assertGreaterEqual(oklch(entry(bg="#101010", mode="light")["window"])[0], 0.89)

    def test_tint_scales_an_explicit_bg(self):
        strong, none = entry(bg="#203050"), entry(bg="#203050", tint="none")
        self.assertLess(oklch(none["window"])[1], 0.003)
        self.assertGreater(oklch(strong["window"])[1], 0.02)

    def test_fg_keeps_hue_and_contrast(self):
        e = entry(fg="#e0c090")
        self.assertLess(abs(oklch(e["fg"])[2] - oklch("#e0c090")[2]), 6)
        self.assertGreaterEqual(contrast(e["fg"], e["window"]), 11)
        self.assertEqual(e["term_fg"], e["fg"])
        light = entry(fg="#302010", mode="light")
        self.assertGreaterEqual(contrast(light["fg"], light["window"]), 11)

    def test_round_trip_from_derived_values_is_close(self):
        e = entry()
        again = entry(bg=e["window"], fg=e["fg"], accent=e["accent"], secondary=e["visited"])
        for k in ("window", "view", "button", "fg", "accent", "visited"):
            self.assertLess(delta_e(e[k], again[k]), 2.5, k)


class Merge(unittest.TestCase):
    def setUp(self):
        self.base = dict(entry(), accent_variants={"blood": {"accent": "#880000"}}, video="~/v.mp4",
                         border=dict(entry()["border"], alpha=200))
        self.new = entry(accent="#44aa55", vivid="bold", fg="#ffeecc")

    def test_accent_only_touches_the_accent_family(self):
        m = merge_edit(self.base, self.new, {"accent"})
        for k in ("accent", "accent_fg", "hover", "link"):
            self.assertEqual(m[k], self.new[k])
        self.assertEqual(m["border"]["a1"], self.new["border"]["a1"])
        self.assertEqual(m["border"]["alpha"], 200)                 # tuned extra kept
        self.assertEqual(m["term"], self.base["term"])
        self.assertEqual(m["accent_variants"], self.base["accent_variants"])
        self.assertEqual(m["video"], "~/v.mp4")

    def test_vivid_and_fg_touch_their_slots_only(self):
        m = merge_edit(self.base, self.new, {"vivid", "fg"})
        self.assertEqual(m["term"][1], self.new["term"][1])
        self.assertEqual(m["term"][7], self.new["term"][7])
        self.assertEqual(m["term"][0], self.base["term"][0])
        self.assertEqual(m["window"], self.base["window"])

    def test_bg_takes_the_whole_palette_and_base_is_not_mutated(self):
        before = json.dumps(self.base, sort_keys=True)
        m = merge_edit(self.base, self.new, {"bg"})
        self.assertEqual(m["term"], self.new["term"])
        self.assertEqual(json.dumps(self.base, sort_keys=True), before)
        self.assertEqual(set(DEPENDS), {"bg", "tint", "mode", "fg", "accent", "secondary", "vivid"})


class Lint(unittest.TestCase):
    def test_json_and_fix_hints(self):
        j = lint_json(entry())
        self.assertIn(j["level"], ("PASS", "WARN"))
        self.assertTrue(all("level" in i and "fix" in i for i in j["items"]))
        self.assertIn("accent", fix_for("accent visible on window 1.2 >= 2.5")[1].lower())
        self.assertEqual(fix_for("ANSI colours 1-6 distinct")[0], "--vivid bold")
        bad = dict(entry(), accent=entry()["window"])
        j = lint_json(bad)
        self.assertFalse(j["ok"])
        self.assertTrue(any(i["level"] == "FAIL" and i["fix"] for i in j["items"]))


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = Path(self.tmp.name)
        self.proj = r / "proj"
        self.proj.mkdir()
        (self.proj / "build.py").write_text(FAKE_BUILD)
        self.wp = r / "wp.png"
        subprocess.run(["magick", "-size", "64x40", "gradient:#102030-#c08040", str(self.wp)], check=True)
        hand = dict(entry(), id="handy", name="Handy")
        hand.pop("_generated_by")
        (self.proj / "themes.json").write_text(json.dumps({"themes": [hand]}, indent=2))
        self.env = dict(os.environ, KTHEME_PROJECT=str(self.proj), TMPDIR=str(r), XDG_CACHE_HOME=str(r / "cache"))

    def tearDown(self):
        self.tmp.cleanup()

    def kt(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(HERE / "ktheme.py"), *args], env=self.env, capture_output=True,
                           text=True, timeout=120)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def data(self):
        return {t["id"]: t for t in json.loads((self.proj / "themes.json").read_text())["themes"]}

    def test_derive_writes_nothing(self):
        before = (self.proj / "themes.json").read_bytes()
        out = json.loads(self.kt("derive", "--wallpaper", str(self.wp), "--bg", "#203040", "--json").stdout)
        self.assertEqual(set(out), {"entry", "lint", "effective", "wallpaper"})
        self.assertEqual(out["effective"]["bg"], out["entry"]["window"])
        self.assertEqual((self.proj / "themes.json").read_bytes(), before)
        self.assertTrue(list((Path(self.env["XDG_CACHE_HOME"]) / "ktheme/analysis").glob("*.json")))

    def test_new_records_keys_and_replace_keeps_package_scheme_description(self):
        self.kt("new", "--wallpaper", str(self.wp), "--name", "Cli Test", "--id", "clitest", "--mode", "dark",
                "--tint", "normal", "--vivid", "normal", "--description", "first")
        t = self.data()["clitest"]
        self.assertEqual(t["colour_keys"]["bg"], None)
        d = json.loads((self.proj / "themes.json").read_text())
        for x in d["themes"]:
            if x["id"] == "clitest":
                x["package"], x["scheme"] = "com.example.clitest", "OldScheme"
        (self.proj / "themes.json").write_text(json.dumps(d, indent=2))
        self.kt("new", "--wallpaper", str(self.wp), "--name", "Renamed", "--id", "clitest", "--replace",
                "--mode", "dark", "--tint", "soft", "--vivid", "bold", "--bg", "#2A1F3A", "--fg", "#eeddcc")
        t = self.data()["clitest"]
        self.assertEqual((t["package"], t["scheme"], t["description"]), ("com.example.clitest", "OldScheme", "first"))
        self.assertEqual(t["colour_keys"], {"bg": "#2a1f3a", "fg": "#eeddcc", "accent": None, "secondary": None,
                                            "tint": "soft", "vivid": "bold", "mode": "dark"})

    def test_new_still_refuses_hand_tuned_and_bad_hex(self):
        r = self.kt("new", "--wallpaper", str(self.wp), "--name", "Handy", "--id", "handy", "--replace", ok=False)
        self.assertIn("hand-tuned", r.stdout)
        r = self.kt("new", "--wallpaper", str(self.wp), "--name", "X", "--id", "x", "--bg", "blue", ok=False)
        self.assertIn("--bg must be", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=1)
