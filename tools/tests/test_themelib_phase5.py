"""Theme Manager Phase 5 (tools/ashlar_themelib.py): new-theme wizard, Open Aether, export/import.

Runs the real CLI against throwaway HOME-like trees (XDG dirs, a sandboxed themes.json with the real
ktheme and a fake build.py). Nothing here touches the real desktop.

  cd tools/tests && <venv python> -m unittest test_themelib_phase5
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from test_themelib import COLOUR_BUILD, LIB, OURS, AETHER, SKILL_SCRIPTS, pkg

EXT = ".ashlartheme"


def magick(spec, out, size="96x60"):
    subprocess.run(["magick", "-size", size, spec, str(out)], check=True, timeout=60)
    return Path(out)


def video(out, colour="testsrc"):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{colour}=duration=4:size=160x120:rate=5",
                    "-pix_fmt", "yuv420p", str(out)], check=True, timeout=60)
    return Path(out)


class Sandbox:
    """One fake home: config/data/sys/proj dirs, a fake build.py, a fake theme-extras (logs calls)."""

    def __init__(self, root, build=COLOUR_BUILD):
        self.root = Path(root)
        self.cfg, self.data, self.sys, self.proj = (self.root / x for x in ("config", "data", "sys", "proj"))
        for p in (self.cfg, self.data, self.sys, self.proj, self.root / "cache", self.root / "state"):
            p.mkdir(parents=True, exist_ok=True)
        (self.proj / "build.py").write_text(build)
        (self.proj / "themes.json").write_text('{\n  "themes": []\n}\n')
        self.log = self.root / "extras.log"
        fake = self.root / "extras"
        fake.write_text(f"#!/bin/sh\necho \"$@\" >> '{self.log}'\n")
        fake.chmod(0o755)
        self.env = dict(os.environ, XDG_CONFIG_HOME=str(self.cfg), XDG_DATA_HOME=str(self.data),
                        XDG_DATA_DIRS=str(self.sys), ASHLAR_THEMES_DIR=str(self.proj),
                        ASHLAR_THEME_DATA=str(self.proj), XDG_CACHE_HOME=str(self.root / "cache"),
                        XDG_STATE_HOME=str(self.root / "state"), TMPDIR=str(self.root), ASHLAR_EXTRAS_TOOL=str(fake),
                        KTHEME_SCRIPTS=str(SKILL_SCRIPTS), ASHLAR_AETHER="")
        (self.cfg / "kdeglobals").write_text("[KDE]\nLookAndFeelPackage=org.kde.breeze.desktop\n")
        pkg(self.sys, "org.kde.breeze.desktop", "Breeze")

    def run(self, tc, *args, ok=True, timeout=300):
        r = subprocess.run([sys.executable, str(LIB), *args], env=self.env, capture_output=True, text=True,
                           timeout=timeout)
        try:
            out = json.loads(r.stdout)
        except ValueError:
            tc.fail(f"no JSON from {args}: {r.stdout!r} {r.stderr[-800:]!r}")
        tc.assertEqual(out["ok"], ok, out.get("error"))
        tc.assertEqual(r.returncode, 0 if ok else 1)
        return out

    def entries(self):
        return json.loads((self.proj / "themes.json").read_text())["themes"]

    def entry(self, tid):
        return next(t for t in self.entries() if t["id"] == tid)

    def lib(self):
        return json.loads((self.cfg / "ashlar-themes.json").read_text())

    def tree(self):
        """Every file (and empty dir) in the sandbox that matters, with its bytes: proves 'nothing changed'."""
        out = {}
        for base in (self.cfg, self.data, self.proj):
            for p in sorted(base.rglob("*")):
                rel = str(p.relative_to(self.root))
                if "__pycache__" in rel:           # ktheme imports build.py (normal for the project's code dir)
                    continue
                if p.is_file():
                    out[rel] = p.read_bytes()
                elif p.is_dir() and not any(p.iterdir()):
                    out[rel] = "<empty dir>"
        out.pop("config/ashlar-themes.lock", None)
        return out


@unittest.skipUnless((SKILL_SCRIPTS / "derive.py").exists(), "ktheme not vendored")
class Wizard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = Sandbox(Path(self.tmp.name) / "a")
        w = Path(self.tmp.name) / "walls"
        w.mkdir()
        self.img = magick("gradient:#14202c-#c8803c", w / "rusty-harbour_wallpaper-1920x1080.png")
        self.grey = magick("gradient:#202020-#d0d0d0", w / "grey.png")

    def tearDown(self):
        self.tmp.cleanup()

    def run_lib(self, *a, **k):
        return self.s.run(self, *a, **k)

    def spec(self, **kw):
        return json.dumps(dict({"wallpaper": str(self.img), "name": "Rusty Harbour", "accent": None, "mode": "dark",
                                "tint": "normal", "vivid": "normal"}, **kw))

    def test_analyze_offers_candidates_presets_and_a_name_without_writing(self):
        before = self.s.tree()
        out = self.run_lib("wizard-analyze", str(self.img))
        self.assertNotIn("state", out)
        a = out["analysis"]
        self.assertEqual(a["name"], "Rusty Harbour")
        self.assertFalse(a["video"])
        self.assertFalse(a["grey"])
        self.assertTrue(1 <= len(a["candidates"]) <= 4)
        self.assertEqual(a["candidates"][0]["spec"], "1")
        for c in a["candidates"] + a["presets"]:
            self.assertRegex(c["hex"], r"^#[0-9a-f]{6}$")
        self.assertIn("crimson", [p["spec"] for p in a["presets"]])
        self.assertEqual(self.s.tree(), before)                    # read-only (the analysis cache is elsewhere)

    def test_grey_picture_is_flagged_for_a_named_accent(self):
        self.assertTrue(self.run_lib("wizard-analyze", str(self.grey))["analysis"]["grey"])

    def test_video_is_analysed_from_the_same_still_ktheme_uses(self):
        v = video(Path(self.tmp.name) / "walls" / "clip.mp4")
        a = self.run_lib("wizard-analyze", str(v))["analysis"]
        self.assertTrue(a["video"])
        still = Path(a["image"])
        self.assertTrue(still.is_file() and still.stat().st_size > 0)
        self.assertTrue(str(still).startswith(str(self.s.data)))
        mtime = still.stat().st_mtime_ns
        self.assertEqual(self.run_lib("wizard-analyze", str(v))["analysis"]["image"], str(still))
        self.assertEqual(still.stat().st_mtime_ns, mtime)                     # cached, not extracted again
        ref = Path(self.tmp.name) / "ref.jpg"                                 # ktheme's own extraction
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "3", "-i", str(v), "-frames:v", "1", "-q:v", "2",
                        str(ref)], check=True, timeout=60)
        self.assertEqual(ref.read_bytes(), still.read_bytes())
        p = self.run_lib("wizard-preview", self.spec(wallpaper=str(v)))["preview"]
        self.assertIn(p["lint"]["level"], ("PASS", "WARN"))

    def test_preview_is_read_only_and_follows_the_choices(self):
        before = self.s.tree()
        p1 = self.run_lib("wizard-preview", self.spec())["preview"]
        self.assertNotIn("state", self.run_lib("wizard-preview", self.spec()))
        self.assertTrue(p1["canCreate"])
        for k in ("window", "fg", "accent", "term", "border"):
            self.assertIn(k, p1["palette"])
        self.assertEqual(len(p1["palette"]["term"]), 16)
        p2 = self.run_lib("wizard-preview", self.spec(accent="crimson"))["preview"]
        self.assertNotEqual(p1["palette"]["accent"], p2["palette"]["accent"])
        light = self.run_lib("wizard-preview", self.spec(mode="light"))["preview"]
        self.assertEqual(light["palette"]["mode"], "light")
        self.assertEqual(self.s.tree(), before)

    def test_preview_rejects_bad_input(self):
        self.assertIn("accent", self.run_lib("wizard-preview", self.spec(accent="#12"), ok=False)["error"])
        self.assertIn("tint", self.run_lib("wizard-preview", self.spec(tint="loud"), ok=False)["error"])
        self.assertIn("unknown colour", self.run_lib("wizard-preview", self.spec(accent="plaid"), ok=False)["error"])
        self.run_lib("wizard-preview", self.spec(wallpaper="/nope/x.png"), ok=False)
        self.run_lib("wizard-preview", "{bad json", ok=False)

    def test_lint_fail_shows_in_the_preview_and_blocks_create(self):
        # ktheme's derive keeps every combination readable, so a FAIL is forced through its lint
        sys.path.insert(0, str(LIB.parent))
        import ashlar_themelib as tl
        from unittest import mock
        fail = {"ok": False, "score": 70, "level": "FAIL", "fails": 1, "warns": 0,
                "items": [{"level": "FAIL", "message": "accent visible on window 1.2 >= 2.5",
                           "fix": "Pick a lighter or more colourful accent."}]}
        with mock.patch.dict(os.environ, self.s.env):                       # the sandbox, also for ktheme
            tl._KT = None
            km = tl.ktheme_mod()
            real = km.derive_theme
            with mock.patch.object(km, "derive_theme", side_effect=lambda **k: dict(real(**k), lint=fail)):
                p = tl.wizard_preview(json.loads(self.spec()))               # (the analysis is cached now)
                self.assertFalse(p["canCreate"])
                self.assertEqual(p["lint"]["items"][0]["fix"], "Pick a lighter or more colourful accent.")
                with mock.patch.object(tl.subprocess, "run") as run, self.assertRaises(tl.LibError) as cm:
                    tl.wizard_create({"themes": {}, "folders": [], "order": []}, json.loads(self.spec()), [])
                run.assert_not_called()                                      # ktheme new never ran
            tl._KT = None
        self.assertIn("Pick a lighter", str(cm.exception))
        self.assertEqual(self.s.entries(), [])

    def test_create_builds_files_it_in_my_themes_off_and_never_applies(self):
        self.run_lib("state")
        out = self.run_lib("wizard-create", self.spec(accent="2", tint="soft"))
        pid = out["theme"]
        self.assertEqual(pid, OURS + "rusty-harbour")
        t = next(x for x in out["state"]["themes"] if x["id"] == pid)
        self.assertEqual((t["name"], t["picker"], t["folders"], t["colourKind"]), ("Rusty Harbour", False, ["mine"],
                                                                                   "generated"))
        self.assertTrue(t["wallpapers"][0]["own"])
        e = self.s.entry("rusty-harbour")
        self.assertEqual((e["colour_keys"]["accent"], e["colour_keys"]["tint"]), ("2", "soft"))
        self.assertTrue((self.s.data / "plasma/look-and-feel" / pid / "metadata.json").is_file())
        self.assertFalse(self.s.log.exists())                                 # never applied
        self.assertEqual(out["state"]["current"], "org.kde.breeze.desktop")
        again = self.run_lib("wizard-create", self.spec())["theme"]            # same name: a new id
        self.assertEqual(again, OURS + "rusty-harbour-2")

    def test_create_needs_a_name(self):
        self.assertIn("name", self.run_lib("wizard-create", self.spec(name="  "), ok=False)["error"])

    def test_a_failed_build_leaves_nothing(self):
        (self.s.proj / "build.py").write_text("import sys\nsys.exit('boom')\n")
        self.run_lib("state")
        before = self.s.tree()
        self.assertIn("boom", self.run_lib("wizard-create", self.spec(), ok=False)["error"])
        self.assertEqual(self.s.tree(), before)                               # themes.json and .bak byte-exact


class Aether(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = Sandbox(Path(self.tmp.name) / "a")

    def tearDown(self):
        self.tmp.cleanup()

    def test_not_installed_hides_the_button(self):
        out = self.s.run(self, "state")
        self.assertFalse(out["state"]["aetherAvailable"])
        self.assertIn("isn't installed", self.s.run(self, "aether-open", ok=False)["error"])

    def test_open_starts_it_detached_and_returns_at_once(self):
        marker = Path(self.tmp.name) / "aether-ran"
        fake = Path(self.tmp.name) / "aether"
        fake.write_text(f"#!/bin/sh\necho $$ > '{marker}'\nexec sleep 20\n")
        fake.chmod(0o755)
        self.s.env["ASHLAR_AETHER"] = str(fake)
        self.assertTrue(self.s.run(self, "state")["state"]["aetherAvailable"])
        t0 = time.monotonic()
        out = self.s.run(self, "aether-open", timeout=15)
        self.assertLess(time.monotonic() - t0, 10)                            # didn't wait for it
        self.assertNotIn("state", out)
        for _ in range(50):
            if marker.exists() and marker.read_text().strip():
                break
            time.sleep(0.1)
        pid = int(marker.read_text().strip())
        self.assertNotEqual(os.getsid(pid), os.getsid(0))                     # its own session: detached
        os.kill(pid, 15)


@unittest.skipUnless((SKILL_SCRIPTS / "derive.py").exists(), "ktheme not vendored")
class ExportImport(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(SKILL_SCRIPTS))
        from derive import build_entry
        self.tmp = tempfile.TemporaryDirectory()
        r = Path(self.tmp.name)
        self.a, self.b = Sandbox(r / "a"), Sandbox(r / "b")
        self.walls = r / "a-walls"                       # the exporter's own files, not inside its data dir
        self.walls.mkdir()
        self.wp = magick("gradient:#14202c-#c8803c", self.walls / "harbour.png")
        self.red = magick("gradient:#c02020-#601010", self.walls / "red.png")
        self.clip = video(self.walls / "clip.mp4")
        self.lock = magick("gradient:#2050d0-#102060", self.walls / "lock.jpg")
        an = {"colorfulness": 0.03, "dark": {"L": 0.15, "C": 0.03, "H": 250}, "light": {"L": 0.9, "C": 0.02, "H": 80},
              "candidates": [{"hex": "#3fa7c4", "L": 0.66, "C": 0.10, "H": 220}]}
        gen = build_entry(an, tid="harbour", name="Harbour", description="made", wallpaper=str(self.wp))
        gen.update(_generated_by="ktheme", scheme="Harbour",
                   colour_keys={"accent": "1", "tint": "soft"})
        vid = build_entry(an, tid="filmy", name="Filmy", description="video", wallpaper=str(self.walls / "filmy.jpg"),
                          video=str(self.clip), still_at=1)
        vid.update(_generated_by="ktheme", scheme="Filmy")
        aeth = build_entry(an, tid="aether-sea", name="Aether Sea", description="aether", wallpaper=str(self.red))
        aeth.update(_generated_by="ktheme", scheme="AetherSea", source="aether",
                    package=AETHER + "aether-sea")
        self.gen, self.vid, self.aeth = gen, vid, aeth
        (self.a.proj / "themes.json").write_text(json.dumps({"themes": [gen, vid, aeth]}, indent=2) + "\n")
        for tid in ("harbour", "filmy", "aether-sea"):
            subprocess.run([sys.executable, str(self.a.proj / "build.py"), "--only", tid], env=self.a.env, check=True,
                           capture_output=True, timeout=60)
        # a third-party theme with its own colour scheme in the user's color-schemes
        tp = pkg(self.a.data, "org.example.dusk", "Dusk")
        (tp / "contents/defaults").write_text("[kdeglobals][General]\nColorScheme=Dusk\n")
        (tp / "contents/splash.qml").write_text("// splash\n")
        (self.a.data / "color-schemes").mkdir(exist_ok=True)
        (self.a.data / "color-schemes/Dusk.colors").write_text("[General]\nName=Dusk\n[Colors:Window]\nBackgroundNormal=34,30,44\n")
        self.a.run(self, "state")
        self.out = r / "out"
        self.out.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def H(self, tid):
        return OURS + tid

    def walls_spec(self, pid, **kw):
        return self.a.run(self, "wallpapers-set", pid, json.dumps(kw))

    def export(self, target, name="t", sb=None, ok=True):
        return (sb or self.a).run(self, "export", target, str(self.out / name), ok=ok)

    def manifest(self, f):
        with zipfile.ZipFile(f) as z:
            return json.loads(z.read("manifest.json")), z.namelist()

    def themes(self, out):
        return {t["id"]: t for t in out["state"]["themes"]}

    # ---------------------------------------------------------------- export
    def test_export_one_theme_is_self_contained(self):
        pid = self.H("harbour")
        self.walls_spec(pid, wallpapers=[{"own": True}, {"path": str(self.red), "accent": "#3fa7c4", "main": True},
                                         {"path": str(self.clip), "accent": "auto", "autoAccent": "#aa3355"}],
                        recolour=True, timer=15, lockImage=str(self.lock))
        out = self.export(pid, "harbour")
        ex = out["export"]
        f = Path(ex["path"])
        self.assertEqual(f.name, "harbour" + EXT)                             # suffix added
        self.assertEqual((ex["themes"], ex["files"], ex["skipped"]), (1, 4, []))
        self.assertFalse(list(self.out.glob("*.part")))
        m, names = self.manifest(f)
        self.assertEqual((m["format"], m["version"], m["folder"]), ("ashlar-theme", 1, None))
        it = m["themes"][0]
        self.assertEqual((it["kind"], it["package"], it["name"]), ("ashlar", pid, "Harbour"))
        self.assertEqual(it["entry"]["wallpaper"], "")                        # no paths of the exporter's home
        self.assertNotIn(str(self.walls), json.dumps(m))
        self.assertEqual(set(m["files"]), {k for k in [it["entryFiles"]["wallpaper"], it["library"]["lockImage"]]
                                           + [w["file"] for w in it["library"]["wallpapers"] if "file" in w]})
        with zipfile.ZipFile(f) as z:
            for k, v in m["files"].items():
                self.assertEqual(z.getinfo(v["path"]).compress_type, zipfile.ZIP_STORED)   # media stored as is
            self.assertEqual(z.read(m["files"][it["entryFiles"]["wallpaper"]]["path"]), self.wp.read_bytes())
        self.assertEqual(self.a.run(self, "state")["state"]["themes"], out["state"]["themes"])   # nothing changed

    def test_export_dedupes_shared_files_and_takes_a_folder(self):
        self.a.run(self, "folder-add", "Sea")
        for tid in ("harbour", "filmy"):
            self.a.run(self, "tag", self.H(tid), "sea", "1")
            self.walls_spec(self.H(tid), wallpapers=[{"own": True}, {"path": str(self.red)}])
        out = self.export("folder:sea", "sea.ashlartheme")
        m, names = self.manifest(out["export"]["path"])
        self.assertEqual(m["folder"], {"name": "Sea"})
        lib_order = [p for p in self.a.lib()["order"] if p in (self.H("harbour"), self.H("filmy"))]
        self.assertEqual([t["package"] for t in m["themes"]], lib_order)      # library order
        reds = [k for k, v in m["files"].items() if v["name"] == "red.png"]
        self.assertEqual(len(reds), 1)                                        # stored once
        self.assertIn("video", next(t for t in m["themes"] if t["package"] == self.H("filmy"))["entryFiles"])
        self.a.run(self, "folder-add", "Empty")
        self.assertIn("empty", self.export("folder:empty", "e", ok=False)["error"])

    def test_export_refuses_a_missing_wallpaper_and_leaves_no_file(self):
        self.wp.unlink()
        out = self.export(self.H("harbour"), "gone", ok=False)
        self.assertIn("missing", out["error"])
        self.assertEqual(list(self.out.iterdir()), [])
        self.assertIn("full path", self.a.run(self, "export", self.H("filmy"), "relative.ashlartheme", ok=False)["error"])

    # ---------------------------------------------------------------- import
    def files_of(self, sb):
        return {str(p.relative_to(sb.data)): p.read_bytes() for p in sorted((sb.data / "ashlar/wallpapers").rglob("*"))
                if p.is_file()}

    def test_round_trip_into_a_clean_home_is_byte_identical(self):
        pid = self.H("harbour")
        self.walls_spec(pid, wallpapers=[{"own": True}, {"path": str(self.red), "accent": "#3fa7c4", "main": True},
                                         {"path": str(self.clip), "accent": "auto", "autoAccent": "#aa3355"}],
                        recolour=True, timer=15, lockImage=str(self.lock))
        self.a.run(self, "set", pid, "picker", "1")
        f = self.export(pid, "harbour")["export"]["path"]
        out = self.b.run(self, "import", f)
        self.assertEqual(out["imported"]["themes"], [pid])
        self.assertEqual(out["imported"]["renamed"], [])
        # themes.json entry: the same except where its files now live
        src, dst = dict(self.gen), self.b.entry("harbour")
        new_wp = Path(os.path.expanduser(dst.pop("wallpaper")))
        src.pop("wallpaper")
        self.assertEqual(dst, src)
        self.assertEqual(new_wp.parent, self.b.data / "ashlar/wallpapers/harbour")
        self.assertEqual(new_wp.read_bytes(), self.wp.read_bytes())
        # library: wallpapers, accents, main, options; picker OFF; My themes
        t = self.themes(out)[pid]
        self.assertEqual((t["picker"], t["folders"], t["recolour"], t["wallpaperTimer"]), (False, ["mine"], True, 15))
        ws = t["wallpapers"]
        self.assertEqual([(w["own"], w["main"], w["accent"], w["autoAccent"]) for w in ws],
                         [(True, False, "", ""), (False, True, "#3fa7c4", ""), (False, False, "auto", "#aa3355")])
        for w, orig in zip(ws[1:], (self.red, self.clip)):
            self.assertEqual(Path(w["path"]).parent, self.b.data / "ashlar/wallpapers/harbour")
            self.assertEqual(Path(w["path"]).read_bytes(), orig.read_bytes())
        self.assertTrue(ws[2]["thumbUrl"])                                    # the video got its still
        self.assertEqual(Path(t["lockImage"]).read_bytes(), self.lock.read_bytes())
        self.assertTrue((self.b.data / "plasma/look-and-feel" / pid / "metadata.json").is_file())   # built
        self.assertFalse(self.b.log.exists())                                 # never applied

    def test_video_theme_and_aether_theme_round_trip(self):
        f = self.export(self.H("filmy"), "filmy")["export"]["path"]
        g = self.export(AETHER + "aether-sea", "sea")["export"]["path"]
        self.b.run(self, "import", f)
        out = self.b.run(self, "import", g)
        e = self.b.entry("filmy")
        self.assertEqual(Path(os.path.expanduser(e["video"])).read_bytes(), self.clip.read_bytes())
        self.assertTrue(e["wallpaper"].endswith("ashlar/wallpapers/filmy/filmy-still.jpg"))   # build makes the still
        self.assertEqual(e["still_at"], 1)
        t = self.themes(out)[AETHER + "aether-sea"]
        self.assertEqual((t["family"], t["folders"]), ("aether", ["aether"]))
        self.assertEqual(self.b.entry("aether-sea")["package"], AETHER + "aether-sea")

    def test_third_party_theme_round_trip_with_its_colour_scheme(self):
        self.a.run(self, "rename", "org.example.dusk", "My Dusk")
        self.walls_spec("org.example.dusk", wallpapers=[{"path": str(self.red)}])
        f = self.export("org.example.dusk", "dusk")["export"]["path"]
        m, names = self.manifest(f)
        self.assertEqual(m["themes"][0]["colourScheme"]["name"], "Dusk")
        self.assertIn("packages/0/contents/splash.qml", names)
        out = self.b.run(self, "import", f)
        d = self.b.data / "plasma/look-and-feel/org.example.dusk"
        self.assertEqual((d / "contents/splash.qml").read_text(), "// splash\n")
        self.assertEqual((self.b.data / "color-schemes/Dusk.colors").read_bytes(),
                         (self.a.data / "color-schemes/Dusk.colors").read_bytes())
        t = self.themes(out)["org.example.dusk"]
        self.assertEqual((t["name"], t["folders"], t["picker"]), ("My Dusk", ["kde"], False))
        self.assertEqual(Path(t["wallpapers"][0]["path"]).read_bytes(), self.red.read_bytes())
        # a second import: new package id, name (2), and its own colour scheme only when the bytes differ
        (self.b.data / "color-schemes/Dusk.colors").write_text("[General]\nName=Dusk\n# someone else's\n")
        out = self.b.run(self, "import", f)
        self.assertEqual(out["imported"]["themes"], ["org.example.dusk-2"])
        d2 = self.b.data / "plasma/look-and-feel/org.example.dusk-2"
        meta = json.loads((d2 / "metadata.json").read_text())
        self.assertEqual(meta["KPlugin"]["Id"], "org.example.dusk-2")
        self.assertEqual(meta["KPlugin"]["Name"], "Dusk (2)")
        self.assertIn("ColorScheme=Dusk2", (d2 / "contents/defaults").read_text())
        self.assertEqual((self.b.data / "color-schemes/Dusk2.colors").read_bytes(),
                         (self.a.data / "color-schemes/Dusk.colors").read_bytes())
        self.assertIn("someone else's", (self.b.data / "color-schemes/Dusk.colors").read_text())   # not overwritten
        self.assertEqual(self.themes(out)["org.example.dusk-2"]["name"], "My Dusk (2)")

    def test_clash_gets_a_new_id_and_name_and_overwrites_nothing(self):
        f = self.export(self.H("harbour"), "h")["export"]["path"]
        before = self.a.tree()
        out = self.a.run(self, "import", f)                                   # into the home it came from
        new = self.H("harbour-2")
        self.assertEqual(out["imported"]["themes"], [new])
        self.assertEqual(out["imported"]["renamed"], [{"from": self.H("harbour"), "to": new, "name": "Harbour (2)"}])
        e = self.a.entry("harbour-2")
        self.assertEqual((e["name"], e["scheme"]), ("Harbour (2)", "Harbour2"))
        self.assertEqual(self.a.entry("harbour"), self.gen)
        after = self.a.tree()
        for k, v in before.items():                                           # every old file is untouched
            if k not in ("proj/themes.json", "proj/themes.json.bak", "config/ashlar-themes.json"):
                self.assertEqual(after.get(k), v, k)
        self.assertFalse(self.themes(out)[new]["picker"])

    def test_folder_import_recreates_the_folder_with_a_unique_name(self):
        self.a.run(self, "folder-add", "Sea")
        sea = AETHER + "aether-sea"
        for p in (self.H("harbour"), sea):
            self.a.run(self, "tag", p, "sea", "1")
            self.walls_spec(p, wallpapers=[{"own": True}, {"path": str(self.clip)}])
        f = self.export("folder:sea", "sea")["export"]["path"]
        out = self.b.run(self, "import", f)
        fid = out["imported"]["folder"]
        self.assertEqual(fid, "sea")
        self.assertEqual(next(x for x in out["state"]["folders"] if x["id"] == fid)["name"], "Sea")
        ts = self.themes(out)
        self.assertEqual(ts[self.H("harbour")]["folders"], ["mine", "sea"])     # its smart folder + the folder
        self.assertEqual(ts[sea]["folders"], ["aether", "sea"])
        a = Path(ts[self.H("harbour")]["wallpapers"][1]["path"])
        b = Path(ts[sea]["wallpapers"][1]["path"])
        self.assertNotEqual(a.parent, b.parent)                               # each theme has its own folder ...
        self.assertEqual(a.stat().st_ino, b.stat().st_ino)                    # ... but one copy of the video on disk
        out = self.b.run(self, "import", f)
        fid2 = out["imported"]["folder"]
        self.assertEqual(next(x for x in out["state"]["folders"] if x["id"] == fid2)["name"], "Sea (2)")
        self.assertEqual(sorted(out["imported"]["themes"]), sorted([self.H("harbour-2"), sea + "-2"]))
        self.assertEqual(self.themes(out)[sea + "-2"]["name"], "Aether Sea (2)")

    # ---------------------------------------------------------------- bad archives: rejected, nothing written
    def assert_rejected(self, f, words):
        self.b.run(self, "state")
        before = self.b.tree()
        out = self.b.run(self, "import", str(f), ok=False)
        self.assertIn(words, out["error"])
        self.assertEqual(self.b.tree(), before)
        return out

    def rewrite(self, src, dst, manifest=None, extra=(), drop=()):
        """Copy an archive, optionally with another manifest, extra members and members left out."""
        with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
            for i in zin.infolist():
                if i.filename in drop:
                    continue
                data = zin.read(i)
                if i.filename == "manifest.json" and manifest is not None:
                    data = json.dumps(manifest).encode()
                zout.writestr(i, data)
            for item in extra:
                if isinstance(item, zipfile.ZipInfo):
                    zout.writestr(item, b"x")
                else:
                    zout.writestr(item[0], item[1])
        return dst

    def test_malicious_and_broken_archives_are_rejected(self):
        f = Path(self.export(self.H("harbour"), "h")["export"]["path"])
        m, _ = self.manifest(f)
        bad = self.out / "bad.ashlartheme"
        self.assert_rejected(self.rewrite(f, bad, extra=[("../evil.txt", b"x")]), "unsafe")
        self.assert_rejected(self.rewrite(f, bad, extra=[("/tmp/evil.txt", b"x")]), "unsafe")
        self.assert_rejected(self.rewrite(f, bad, extra=[("files/a/../../x", b"x")]), "unsafe")
        link = zipfile.ZipInfo("files/link")
        link.external_attr = (0o120777 << 16)
        self.assert_rejected(self.rewrite(f, bad, extra=[link]), "link")
        self.assert_rejected(self.rewrite(f, bad, manifest=dict(m, version=99)), "newer Ashlar")
        self.assert_rejected(self.rewrite(f, bad, manifest=dict(m, format="other")), "isn't an Ashlar theme")
        missing = next(iter(m["files"].values()))["path"]
        self.assert_rejected(self.rewrite(f, bad, drop=[missing]), "damaged")
        evil = json.loads(json.dumps(m))
        evil["themes"][0]["entry"]["scheme"] = "../../../evil"
        self.assert_rejected(self.rewrite(f, bad, manifest=evil), "bad scheme")
        evil = json.loads(json.dumps(m))
        evil["themes"][0]["entry"]["accent"] = "#ffffff\n[General]\nEvil=1"
        self.assert_rejected(self.rewrite(f, bad, manifest=evil), "broken theme data")
        evil = json.loads(json.dumps(m))
        evil["themes"][0]["entry"].update(fg=evil["themes"][0]["entry"]["window"])
        self.assert_rejected(self.rewrite(f, bad, manifest=evil), "colour checks")
        evil = json.loads(json.dumps(m))
        evil["themes"][0]["entry"]["id"] = "../x"
        self.assert_rejected(self.rewrite(f, bad, manifest=evil), "damaged")
        notzip = self.out / "x.ashlartheme"
        notzip.write_text("hello")
        self.assert_rejected(notzip, "isn't an Ashlar theme")
        bomb = self.out / "bomb.ashlartheme"
        with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps(m))
            z.writestr("files/zeros", b"\0" * (8 << 20))
        self.assert_rejected(bomb, "unsafe")

    def test_a_failure_part_way_leaves_nothing_behind(self):
        self.walls_spec(self.H("harbour"), wallpapers=[{"own": True}, {"path": str(self.clip)}], lockImage=str(self.lock))
        f = self.export(self.H("harbour"), "h")["export"]["path"]
        (self.b.proj / "build.py").write_text("import sys\nsys.exit('build exploded')\n")
        out = self.assert_rejected(f, "build exploded")
        self.assertIsNotNone(out["state"])
        self.assertFalse((self.b.data / "ashlar/wallpapers/harbour").exists())


if __name__ == "__main__":
    unittest.main()
