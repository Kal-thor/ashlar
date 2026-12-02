"""Theme library (tools/ashlar_themelib.py): runs the real CLI against a throwaway
HOME-like tree (XDG dirs, a fake themes.json project with a fake build.py). Nothing here
touches the real desktop: kreadconfig6 reads the temporary XDG_CONFIG_HOME.

  python3 -m unittest tools/tests/test_themelib.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
LIB = TOOLS / "ashlar_themelib.py"
OURS, AETHER = "io.github.kal_thor.ashlar.wallpapertheme.", "io.github.kal_thor.ashlar.aether."

FAKE_BUILD = r'''
import json, sys
from pathlib import Path
here = Path(__file__).resolve().parent
ids = sys.argv[sys.argv.index("--only") + 1:]
import os
data_home = Path(os.environ["XDG_DATA_HOME"])
for t in json.loads((here / "themes.json").read_text())["themes"]:
    if t["id"] in ids:
        pid = t.get("package") or "io.github.kal_thor.ashlar.wallpapertheme." + t["id"]
        d = data_home / "plasma/look-and-feel" / pid
        (d / "contents/previews").mkdir(parents=True, exist_ok=True)
        (d / "contents/previews/preview.png").write_bytes(b"png")
        (d / "metadata.json").write_text(json.dumps({"KPlugin": {"Id": pid, "Name": t["name"]}}))
        print(t["id"], "built")
'''


def pkg(base, pid, name):
    d = base / "plasma/look-and-feel" / pid
    (d / "contents/previews").mkdir(parents=True)
    (d / "contents/previews/preview.png").write_bytes(b"png")
    (d / "metadata.json").write_text(json.dumps({"KPlugin": {"Id": pid, "Name": name}}))
    return d


class ThemeLib(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = Path(self.tmp.name)
        self.cfg, self.data, self.sys, self.proj = r / "config", r / "data", r / "sys", r / "proj"
        for p in (self.cfg, self.data, self.sys, self.proj):
            p.mkdir()
        self.env = dict(os.environ, XDG_CONFIG_HOME=str(self.cfg), XDG_DATA_HOME=str(self.data),
                        XDG_DATA_DIRS=str(self.sys), ASHLAR_THEMES_DIR=str(self.proj), ASHLAR_THEME_DATA=str(self.proj))
        # Ashlar themes (in themes.json) + one Aether theme + a user third-party + a system theme
        entries = [
            {"id": "mistwood", "name": "Mistwood", "accent": "#5f9ea0"},                    # hand-tuned
            {"id": "lantern", "name": "Lantern Woods", "scheme": "LanternWoods",
             "_generated_by": "ktheme", "wallpaper": "~/x/lantern.jpg"},
            {"id": "aether-hunt", "name": "Aether Hunt", "scheme": "AetherHunt", "_generated_by": "ktheme",
             "source": "aether", "package": AETHER + "aether-hunt", "wallpaper": "~/w/hunt-wp.jpg"},
        ]
        (self.proj / "themes.json").write_text(json.dumps({"themes": entries}, indent=2))
        (self.proj / "build.py").write_text(FAKE_BUILD)
        pkg(self.data, OURS + "mistwood", "Mistwood")
        pkg(self.data, OURS + "lantern", "Lantern Woods")
        pkg(self.data, AETHER + "aether-hunt", "Aether Hunt")
        pkg(self.data, "user.thirdparty", "Third Party")
        pkg(self.sys, "org.kde.breeze.desktop", "Breeze")
        # files that belong to the lantern theme (moved to the trash on delete)
        (self.data / "wallpapers/LanternWoods").mkdir(parents=True)
        (self.data / "wallpapers/LanternWoods/metadata.json").write_text(
            json.dumps({"KPlugin": {"Id": "LanternWoods", "Name": "Lantern Woods"}}))
        (self.data / "color-schemes").mkdir()
        (self.data / "color-schemes/LanternWoods.colors").write_text("[General]\n")
        self.current("org.kde.breeze.desktop")

    def tearDown(self):
        self.tmp.cleanup()

    def current(self, pid):
        (self.cfg / "kdeglobals").write_text(f"[KDE]\nLookAndFeelPackage={pid}\n")

    def run_lib(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(LIB), *args], env=self.env, capture_output=True, text=True,
                           timeout=60)
        out = json.loads(r.stdout)
        self.assertEqual(out["ok"], ok, out.get("error"))
        self.assertEqual(r.returncode, 0 if ok else 1)
        return out

    def themes(self, out):
        return {t["id"]: t for t in out["state"]["themes"]}

    # ---------------------------------------------------------------- first run / sync
    def test_first_run_migrates_old_picker_and_files_smart_folders(self):
        t = self.themes(self.run_lib("state"))
        self.assertEqual({k for k, v in t.items() if v["inPicker"]}, {OURS + "mistwood", OURS + "lantern"})
        self.assertEqual(t[AETHER + "aether-hunt"]["folders"], ["aether"])
        self.assertEqual(t[OURS + "lantern"]["folders"], ["mine"])
        self.assertEqual(t["user.thirdparty"]["folders"], ["kde"])
        self.assertTrue(t["org.kde.breeze.desktop"]["system"])
        self.assertTrue(t[OURS + "mistwood"]["handTuned"])
        self.assertFalse(t[OURS + "lantern"]["handTuned"])
        self.assertTrue((self.cfg / "ashlar-themes.json").exists())

    def test_migration_honours_an_old_custom_list(self):
        (self.cfg / "kwinrc").write_text("[Script-ashlar-theme-picker]\nPreset=custom\nThemes=user.thirdparty\n")
        t = self.themes(self.run_lib("state"))
        self.assertEqual({k for k, v in t.items() if v["inPicker"]}, {"user.thirdparty"})

    def test_new_themes_start_off_and_land_in_their_smart_folder(self):
        self.run_lib("state")
        pkg(self.data, AETHER + "aether-new", "Aether New")
        t = self.themes(self.run_lib("state"))[AETHER + "aether-new"]
        self.assertFalse(t["picker"])
        self.assertEqual(t["folders"], ["aether"])

    def test_uninstalled_themes_leave_the_library(self):
        self.run_lib("state")
        import shutil
        shutil.rmtree(self.data / "plasma/look-and-feel/user.thirdparty")
        out = self.run_lib("state")
        self.assertNotIn("user.thirdparty", self.themes(out))
        lib = json.loads((self.cfg / "ashlar-themes.json").read_text())
        self.assertNotIn("user.thirdparty", lib["order"])

    # ---------------------------------------------------------------- picker rule
    def test_picker_rule_theme_and_folder(self):
        self.run_lib("state")
        L = OURS + "lantern"
        self.assertFalse(self.themes(self.run_lib("folder-picker", "mine", "0"))[L]["inPicker"])
        self.run_lib("folder-add", "Hunt")
        self.assertTrue(self.themes(self.run_lib("tag", L, "hunt", "1"))[L]["inPicker"])   # one folder on is enough
        self.assertFalse(self.themes(self.run_lib("set", L, "picker", "0"))[L]["inPicker"])
        self.run_lib("set", L, "picker", "1")
        self.assertFalse(self.themes(self.run_lib("set", L, "hidden", "1"))[L]["inPicker"])   # hidden never
        self.run_lib("set", L, "hidden", "0")
        self.run_lib("tag", L, "hunt", "0")
        out = self.run_lib("tag", L, "mine", "0")                     # no folder at all = Unsorted = on
        self.assertEqual(self.themes(out)[L]["folders"], [])
        self.assertTrue(self.themes(out)[L]["inPicker"])
        self.assertEqual(out["state"]["pickerCount"], 1)      # mistwood: its only folder (mine) is off

    # ---------------------------------------------------------------- names
    def test_rename_ashlar_theme_everywhere(self):
        out = self.run_lib("rename", OURS + "lantern", "  Lantern   Woods ")
        self.assertEqual(self.themes(out)[OURS + "lantern"]["name"], "Lantern Woods")
        entries = json.loads((self.proj / "themes.json").read_text())["themes"]
        self.assertEqual(next(e for e in entries if e["id"] == "lantern")["name"], "Lantern Woods")
        meta = json.loads((self.data / "plasma/look-and-feel" / (OURS + "lantern") / "metadata.json").read_text())
        self.assertEqual(meta["KPlugin"]["Name"], "Lantern Woods")
        wmeta = json.loads((self.data / "wallpapers/LanternWoods/metadata.json").read_text())
        self.assertEqual(wmeta["KPlugin"]["Name"], "Lantern Woods")
        self.assertTrue((self.proj / "themes.json.bak").exists())
        self.run_lib("rename", OURS + "lantern", "", ok=False)

    def test_rename_third_party_is_an_alias_only(self):
        out = self.run_lib("rename", "org.kde.breeze.desktop", "Plain Breeze")
        t = self.themes(out)["org.kde.breeze.desktop"]
        self.assertEqual((t["name"], t["kdeName"]), ("Plain Breeze", "Breeze"))
        meta = json.loads((self.sys / "plasma/look-and-feel/org.kde.breeze.desktop/metadata.json").read_text())
        self.assertEqual(meta["KPlugin"]["Name"], "Breeze")
        t = self.themes(self.run_lib("rename", "org.kde.breeze.desktop", ""))["org.kde.breeze.desktop"]
        self.assertEqual(t["name"], "Breeze")
        self.run_lib("rename", "org.kde.breeze.desktop", "x" * 61, ok=False)

    # ---------------------------------------------------------------- order, favourites, folders
    def test_order_and_favourites_first(self):
        self.run_lib("state")
        out = self.run_lib("move", "org.kde.breeze.desktop", OURS + "mistwood")
        ids = [t["id"] for t in out["state"]["themes"]]
        self.assertLess(ids.index("org.kde.breeze.desktop"), ids.index(OURS + "mistwood"))
        out = self.run_lib("set", "user.thirdparty", "favourite", "1")
        self.assertEqual(out["state"]["themes"][0]["id"], "user.thirdparty")
        out = self.run_lib("move", OURS + "mistwood", "")
        ids = [t["id"] for t in out["state"]["themes"]]
        self.assertEqual(ids[-1], OURS + "mistwood")

    def test_folder_lifecycle(self):
        self.run_lib("state")
        out = self.run_lib("folder-add", "Hunt")
        self.assertEqual(out["folder"], "hunt")
        self.assertEqual(self.run_lib("folder-add", "Hunt")["folder"], "hunt-2")
        self.run_lib("tag", OURS + "lantern", "hunt", "1")
        self.run_lib("folder-rename", "hunt", "Night Hunts")
        out = self.run_lib("folder-move", "hunt", "mine")
        self.assertEqual([f["id"] for f in out["state"]["folders"]][:2], ["hunt", "mine"])
        f = next(f for f in out["state"]["folders"] if f["id"] == "hunt")
        self.assertEqual((f["name"], f["count"]), ("Night Hunts", 1))
        out = self.run_lib("folder-delete", "hunt")
        self.assertEqual(self.themes(out)[OURS + "lantern"]["folders"], ["mine"])
        self.run_lib("folder-delete", "mine")                   # smart folders can go too
        self.run_lib("folder-rename", "nope", "x", ok=False)
        self.run_lib("tag", OURS + "lantern", "nope", "1", ok=False)

    # ---------------------------------------------------------------- duplicate
    def test_duplicate_ashlar_theme_builds_a_new_entry(self):
        self.run_lib("state")
        self.run_lib("set", OURS + "lantern", "picker", "1")
        out = self.run_lib("duplicate", OURS + "lantern")
        self.assertEqual(out["theme"], OURS + "lantern-copy")
        t = self.themes(out)[OURS + "lantern-copy"]
        self.assertEqual((t["name"], t["picker"], t["folders"]), ("Lantern Woods (copy)", False, ["mine"]))
        ids = [x["id"] for x in out["state"]["themes"]]
        self.assertEqual(ids.index(OURS + "lantern-copy"), ids.index(OURS + "lantern") + 1)
        e = next(e for e in json.loads((self.proj / "themes.json").read_text())["themes"] if e["id"] == "lantern-copy")
        self.assertEqual(e["scheme"], "LanternWoodsCopy")
        self.assertIn("duplicate of lantern", e["_generated_by"])
        self.assertEqual(self.run_lib("duplicate", OURS + "lantern")["theme"], OURS + "lantern-copy-2")

    def test_duplicate_keeps_the_aether_family(self):
        self.run_lib("state")
        out = self.run_lib("duplicate", AETHER + "aether-hunt")
        self.assertEqual(out["theme"], AETHER + "aether-hunt-copy")
        self.assertEqual(self.themes(out)[AETHER + "aether-hunt-copy"]["folders"], ["aether"])

    def test_duplicate_third_party_copies_the_package(self):
        out = self.run_lib("duplicate", "org.kde.breeze.desktop")
        self.assertEqual(out["theme"], "org.kde.breeze.desktop.copy")
        meta = json.loads((self.data / "plasma/look-and-feel/org.kde.breeze.desktop.copy/metadata.json").read_text())
        self.assertEqual(meta["KPlugin"], {"Id": "org.kde.breeze.desktop.copy", "Name": "Breeze (copy)"})
        self.assertFalse(self.themes(out)["org.kde.breeze.desktop.copy"]["system"])

    # ---------------------------------------------------------------- delete / trash
    def test_delete_guards(self):
        self.current(OURS + "lantern")
        self.assertIn("in use", self.run_lib("delete", OURS + "lantern", ok=False)["error"])
        self.assertIn("hidden", self.run_lib("delete", "org.kde.breeze.desktop", ok=False)["error"])

    def test_delete_to_trash_and_restore(self):
        self.run_lib("state")
        self.run_lib("set", OURS + "lantern", "favourite", "1")
        out = self.run_lib("delete", OURS + "lantern")
        self.assertNotIn(OURS + "lantern", self.themes(out))
        self.assertFalse((self.data / "wallpapers/LanternWoods").exists())
        self.assertFalse((self.data / "color-schemes/LanternWoods.colors").exists())
        self.assertNotIn("lantern", [e["id"] for e in json.loads((self.proj / "themes.json").read_text())["themes"]])
        trash = out["state"]["trash"]
        self.assertEqual([x["id"] for x in trash], [OURS + "lantern"])
        out = self.run_lib("restore", trash[0]["trashId"])
        t = self.themes(out)[OURS + "lantern"]
        self.assertTrue(t["favourite"])
        self.assertTrue((self.data / "color-schemes/LanternWoods.colors").exists())
        self.assertIn("lantern", [e["id"] for e in json.loads((self.proj / "themes.json").read_text())["themes"]])
        self.assertEqual(out["state"]["trash"], [])

    def test_purge(self):
        out = self.run_lib("delete", "user.thirdparty")
        tid = out["state"]["trash"][0]["trashId"]
        self.assertEqual(self.run_lib("purge", tid)["state"]["trash"], [])
        self.run_lib("restore", tid, ok=False)

    def test_delete_aether_theme_with_its_aether_copies(self):
        bp = self.cfg / "aether/blueprints"
        bp.mkdir(parents=True)
        (bp / "hunt.json").write_text(json.dumps({"name": "Hunt", "palette": {"wallpaper": "/a/b/hunt-wp.jpg"}}))
        (bp / "other.json").write_text(json.dumps({"name": "Other", "palette": {"wallpaper": "/a/other.jpg"}}))
        gen = self.cfg / "aether/themes/hunt-wp/backgrounds"
        gen.mkdir(parents=True)
        (gen / "hunt-wp.jpg").write_bytes(b"jpg")
        links = self.run_lib("aether-links", AETHER + "aether-hunt")["links"]
        self.assertEqual([b["name"] for b in links["blueprints"]], ["Hunt"])
        self.assertEqual([f["name"] for f in links["folders"]], ["hunt-wp"])
        out = self.run_lib("delete", AETHER + "aether-hunt", "--aether")
        self.assertFalse((bp / "hunt.json").exists())
        self.assertTrue((bp / "other.json").exists())
        self.assertFalse((self.cfg / "aether/themes/hunt-wp").exists())
        self.run_lib("restore", out["state"]["trash"][0]["trashId"])
        self.assertTrue((bp / "hunt.json").exists())

    def test_delete_aether_theme_keeps_aether_copies_by_default(self):
        bp = self.cfg / "aether/blueprints"
        bp.mkdir(parents=True)
        (bp / "hunt.json").write_text(json.dumps({"name": "Hunt", "palette": {"wallpaper": "/x/hunt-wp.jpg"}}))
        self.run_lib("delete", AETHER + "aether-hunt")
        self.assertTrue((bp / "hunt.json").exists())

    def test_bad_commands(self):
        self.assertIn("unknown", self.run_lib("frobnicate", ok=False)["error"])
        self.run_lib("set", "no.such.theme", "picker", "1", ok=False)
        self.run_lib("set", OURS + "lantern", "colour", "1", ok=False)
        self.run_lib("rename", OURS + "lantern", ok=False)


class Wallpapers(unittest.TestCase):
    """Phase 3: wallpaper lists in the library (same sandbox as ThemeLib, without its tests)."""
    tearDown, current, run_lib, themes = ThemeLib.tearDown, ThemeLib.current, ThemeLib.run_lib, ThemeLib.themes
    L = OURS + "lantern"

    def setUp(self):
        ThemeLib.setUp(self)
        r = Path(self.tmp.name)
        self.walls = r / "walls"
        self.walls.mkdir()
        self.img = self.walls / "red.png"
        self.img2 = self.walls / "blue.jpg"
        subprocess.run(["magick", "-size", "64x48", "gradient:#c02020-#601010", str(self.img)], check=True, timeout=30)
        subprocess.run(["magick", "-size", "64x48", "gradient:#2050d0-#102060", str(self.img2)], check=True, timeout=30)
        self.log = r / "extras.log"
        fake = r / "fake-extras"
        fake.write_text(f"#!/bin/sh\necho \"$*\" >> '{self.log}'\n")
        fake.chmod(0o755)
        self.env.update(ASHLAR_EXTRAS_TOOL=str(fake), XDG_STATE_HOME=str(r / "state"))

    def lib_file(self):
        return json.loads((self.cfg / "ashlar-themes.json").read_text())

    def set_walls(self, pid, ok=True, **spec):
        return self.run_lib("wallpapers-set", pid, json.dumps(spec), ok=ok)

    def video(self):
        v = self.walls / "clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=4:size=160x120:rate=5",
                        "-pix_fmt", "yuv420p", str(v)], check=True, timeout=60)
        return v

    def test_migration_gives_each_theme_only_its_own_wallpaper_once(self):
        t = self.themes(self.run_lib("state"))
        lw = t[self.L]["wallpapers"]
        self.assertEqual(len(lw), 1)
        self.assertTrue(lw[0]["own"] and lw[0]["main"])
        self.assertTrue(lw[0]["path"].endswith("x/lantern.jpg"))
        self.assertEqual(t["user.thirdparty"]["wallpapers"], [])          # none: its apply leaves the desktop
        self.assertEqual(t[OURS + "mistwood"]["wallpapers"], [])           # no wallpaper key in its entry
        self.assertEqual(self.lib_file()["themes"][self.L]["wallpapers"], [{"own": True, "main": True}])
        before = (self.cfg / "ashlar-themes.json").read_bytes()
        self.run_lib("state")                                              # idempotent
        self.assertEqual((self.cfg / "ashlar-themes.json").read_bytes(), before)

    def test_migration_keeps_an_existing_list(self):
        self.run_lib("state")
        self.set_walls(self.L, wallpapers=[{"own": True}, {"path": str(self.img), "main": True}])
        lib = self.lib_file()["themes"][self.L]["wallpapers"]
        self.run_lib("state")
        self.assertEqual(self.lib_file()["themes"][self.L]["wallpapers"], lib)

    def test_set_list_main_accents_and_options(self):
        self.run_lib("state")
        out = self.set_walls(self.L, wallpapers=[{"own": True}, {"path": str(self.img), "main": True, "accent": "#3FA7C4"},
                                                  {"path": str(self.img2), "accent": "auto", "autoAccent": "#2050d0"}],
                             recolour=True, timer=15, lockImage=str(self.img2))
        t = self.themes(out)[self.L]
        self.assertEqual([w["name"] for w in t["wallpapers"]], ["lantern.jpg", "red.png", "blue.jpg"])
        self.assertEqual([w["main"] for w in t["wallpapers"]], [False, True, False])
        self.assertEqual(t["wallpapers"][1]["effectiveAccent"], "#3fa7c4")   # stored lower-case
        self.assertEqual(t["wallpapers"][2]["effectiveAccent"], "#2050d0")
        self.assertEqual(t["wallpapers"][0]["effectiveAccent"], "")           # none: the theme accent
        self.assertTrue(t["recolour"])
        self.assertEqual(t["wallpaperTimer"], 15)
        self.assertEqual(t["lockImage"], str(self.img2))
        self.assertTrue(t["wallpapers"][1]["thumbUrl"].startswith("file://"))
        # off again: the keys leave the library (defaults aren't stored)
        self.set_walls(self.L, wallpapers=[{"own": True}])
        e = self.lib_file()["themes"][self.L]
        self.assertEqual(e["wallpapers"], [{"own": True, "main": True}])
        for k in ("recolour", "wallpaperTimer", "lockImage"):
            self.assertNotIn(k, e)

    def test_auto_accent_comes_from_the_picture(self):
        self.run_lib("state")
        out = self.set_walls(self.L, wallpapers=[{"own": True}, {"path": str(self.img), "accent": "auto"}])
        w = self.themes(out)[self.L]["wallpapers"][1]
        self.assertRegex(w["autoAccent"], r"^#[0-9a-f]{6}$")
        r, g, b = (int(w["autoAccent"][i:i + 2], 16) for i in (1, 3, 5))
        self.assertGreater(r, max(g, b))                                     # a red picture gives a red accent
        out = self.run_lib("wallpaper-probe", str(self.img2), "--accent")
        r, g, b = (int(out["probe"]["accent"][i:i + 2], 16) for i in (1, 3, 5))
        self.assertGreater(b, max(r, g))

    def test_rejects_bad_input(self):
        self.run_lib("state")
        bad = [dict(wallpapers=[{"path": str(self.walls / "nope.jpg")}]),
               dict(wallpapers=[{"path": "relative.jpg"}]),
               dict(wallpapers=[{"path": str(self.img)}, {"path": str(self.img)}]),
               dict(wallpapers=[{"path": str(self.img), "main": True}, {"path": str(self.img2), "main": True}]),
               dict(wallpapers=[{"path": str(self.img), "accent": "red"}]),
               dict(wallpapers=[], timer=-1), dict(wallpapers=[], timer=99999), dict(wallpapers=[], timer=True),
               dict(wallpapers=[], lockImage=str(self.video()))]
        for spec in bad:
            self.set_walls(self.L, ok=False, **spec)
        self.run_lib("wallpapers-set", self.L, "{not json", ok=False)
        self.set_walls("user.thirdparty", ok=False, wallpapers=[{"own": True}])   # has no own wallpaper
        txt = self.walls / "notes.txt"
        txt.write_text("x")
        self.set_walls(self.L, ok=False, wallpapers=[{"path": str(txt)}])

    def test_video_gets_a_still_for_thumbnail_and_lock(self):
        self.run_lib("state")
        v = self.video()
        out = self.run_lib("wallpaper-probe", str(v))
        self.assertTrue(out["probe"]["video"])
        still = Path(out["probe"]["image"])
        self.assertTrue(still.is_file() and still.stat().st_size > 0)
        self.assertTrue(str(still).startswith(str(self.data)))
        t = self.themes(self.set_walls(self.L, wallpapers=[{"own": True}, {"path": str(v)}]))[self.L]
        self.assertTrue(t["wallpapers"][1]["video"])
        self.assertEqual(t["wallpapers"][1]["image"], str(still))

    def test_first_is_main_when_none_is_marked(self):
        self.run_lib("state")
        t = self.themes(self.set_walls(self.L, wallpapers=[{"path": str(self.img)}, {"own": True}]))[self.L]
        self.assertEqual([w["main"] for w in t["wallpapers"]], [True, False])

    def test_third_party_theme_can_get_wallpapers(self):
        self.run_lib("state")
        t = self.themes(self.set_walls("user.thirdparty", wallpapers=[{"path": str(self.img)}]))["user.thirdparty"]
        self.assertEqual(t["wallpapers"][0]["path"], str(self.img))

    def test_saving_the_theme_in_use_refreshes_the_desktop(self):
        self.run_lib("state")
        self.set_walls(self.L, wallpapers=[{"own": True}])
        self.assertFalse(self.log.exists())                                  # not the theme in use
        self.current(self.L)
        self.set_walls(self.L, wallpapers=[{"own": True}, {"path": str(self.img)}])
        self.assertEqual(self.log.read_text().split("\n")[0], "wallpaper refresh")

    def test_duplicate_keeps_the_wallpapers(self):
        self.run_lib("state")
        self.set_walls("user.thirdparty", wallpapers=[{"path": str(self.img)}], recolour=True)
        out = self.run_lib("duplicate", "user.thirdparty")
        new = self.themes(out)[out["theme"]]
        self.assertEqual(new["wallpapers"][0]["path"], str(self.img))
        self.assertTrue(new["recolour"])

    def test_cycle_order_and_wrap(self):
        sys.path.insert(0, str(TOOLS))
        import ashlar_themelib as tl
        items = [{"path": p, "exists": e, "main": m} for p, e, m in
                 (("a", True, False), ("b", True, True), ("c", False, False), ("d", True, False))]
        self.assertEqual(tl.step_index(items, 1, 1), 3)          # c is gone: skipped
        self.assertEqual(tl.step_index(items, 3, 1), 0)          # wraps
        self.assertEqual(tl.step_index(items, 0, -1), 3)         # wraps backwards
        self.assertEqual(tl.step_index(items, 3, -1), 1)
        st = {"themes": {"p": {"index": 0, "path": "d"}}}
        self.assertEqual(tl.current_index(st, "p", items), 3)    # remembered by file, not position
        st = {"themes": {"p": {"index": 0, "path": "gone"}}}
        self.assertEqual(tl.current_index(st, "p", items), 1)    # removed since: the main one
        self.assertEqual(tl.current_index({"themes": {}}, "p", items), 1)


SKILL_SCRIPTS = Path(__file__).resolve().parents[2] / "themes" / "ktheme"
COLOUR_BUILD = r'''
import json, os, sys, time
from pathlib import Path
here = Path(__file__).resolve().parent
def render_preview(t, png, w=1600, h=1000):
    Path(png).parent.mkdir(parents=True, exist_ok=True)
    Path(png).write_bytes(f"preview {t['id']} {t['accent']} {time.time_ns()}".encode())   # never reproducible
def main():
    ids = sys.argv[sys.argv.index("--only") + 1:]
    data = Path(os.environ["XDG_DATA_HOME"])
    for t in json.loads((here / "themes.json").read_text())["themes"]:
        if t["id"] not in ids:
            continue
        pid = t.get("package") or "io.github.kal_thor.ashlar.wallpapertheme." + t["id"]
        sch = t.get("scheme") or "Ashlar" + "".join(p.capitalize() for p in t["id"].split("-"))
        d = data / "plasma/look-and-feel" / pid
        (d / "contents/previews").mkdir(parents=True, exist_ok=True)
        (d / "contents/previews/preview.png").write_bytes(f"png {time.time_ns()}".encode())
        (d / "metadata.json").write_text(json.dumps({"KPlugin": {"Id": pid, "Name": t["name"]}}))
        for sub in ("color-schemes", "konsole"):
            (data / sub).mkdir(parents=True, exist_ok=True)
        (data / "color-schemes" / f"{sch}.colors").write_text(
            f"[Colors:Window]\nBackgroundNormal={t['window']}\n[Colors:Selection]\nBackgroundNormal={t['accent']}\n")
        (data / "konsole" / f"{sch}.colorscheme").write_text(" ".join(t["term"]))
        ed = data / "org.kde.syntax-highlighting/themes"
        ed.mkdir(parents=True, exist_ok=True)
        (ed / f"{sch.lower()}.theme").write_text(t["fg"])
        render_preview(t, here / "previews" / f"{t['id']}.png")
        print(t["id"], "built")
if __name__ == "__main__":
    main()
'''


@unittest.skipUnless((SKILL_SCRIPTS / "derive.py").exists(), "kde-global-theme-maker skill not installed")
class Colours(unittest.TestCase):
    """Phase 4: colour editor commands against a sandboxed project (real ktheme, fake build.py)."""
    HAND, GEN = OURS + "handy", OURS + "gen"

    def setUp(self):
        sys.path.insert(0, str(SKILL_SCRIPTS))
        from derive import build_entry
        self.tmp = tempfile.TemporaryDirectory()
        r = Path(self.tmp.name)
        self.cfg, self.data, self.sys, self.proj = r / "config", r / "data", r / "sys", r / "proj"
        for p in (self.cfg, self.data, self.sys, self.proj, r / "cache"):
            p.mkdir()
        self.wp = r / "wall.png"
        subprocess.run(["magick", "-size", "80x50", "gradient:#14202c-#c8803c", str(self.wp)], check=True)
        self.log = r / "extras.log"
        fake = r / "extras"
        fake.write_text(f"#!/bin/sh\necho \"$@\" >> {self.log}\n")
        fake.chmod(0o755)
        self.env = dict(os.environ, XDG_CONFIG_HOME=str(self.cfg), XDG_DATA_HOME=str(self.data),
                        XDG_DATA_DIRS=str(self.sys), ASHLAR_THEMES_DIR=str(self.proj), ASHLAR_THEME_DATA=str(self.proj), XDG_CACHE_HOME=str(r / "cache"),
                        XDG_STATE_HOME=str(r / "state"), TMPDIR=str(r), ASHLAR_EXTRAS_TOOL=str(fake),
                        KTHEME_SCRIPTS=str(SKILL_SCRIPTS))
        an = {"colorfulness": 0.03, "dark": {"L": 0.15, "C": 0.03, "H": 250}, "light": {"L": 0.9, "C": 0.02, "H": 80},
              "candidates": [{"hex": "#3fa7c4", "L": 0.66, "C": 0.10, "H": 220}]}
        hand = build_entry(an, tid="handy", name="Handy Tuned", description="by hand", wallpaper=str(self.wp))
        hand.pop("_generated_by")
        hand.pop("icons")
        hand["accent_variants"] = {"blood": {"accent": "#7a1010"}}
        hand["border"]["alpha"] = 200
        gen = build_entry(an, tid="gen", name="Gen Theme", description="made", wallpaper=str(self.wp))
        gen["_generated_by"] = "ktheme"
        gen.update(scheme="GenTheme")
        (self.proj / "themes.json").write_text(json.dumps({"themes": [hand, gen]}, indent=2, ensure_ascii=False) + "\n")
        (self.proj / "build.py").write_text(COLOUR_BUILD)
        for tid in ("handy", "gen"):
            subprocess.run([sys.executable, str(self.proj / "build.py"), "--only", tid], env=self.env, check=True,
                           capture_output=True)
        # a third-party theme with its own colour scheme and wallpaper
        tp = pkg(self.sys, "org.example.dusk", "Dusk")
        (tp / "contents/defaults").write_text("[kdeglobals][General]\nColorScheme=Dusk\n\n[Wallpaper]\nImage=DuskWall\n")
        (self.sys / "color-schemes").mkdir()
        (self.sys / "color-schemes/Dusk.colors").write_text(
            "[Colors:Window]\nBackgroundNormal=34,30,44\nForegroundNormal=230,225,240\n"
            "[Colors:Selection]\nBackgroundNormal=200,120,220\n[Colors:View]\nForegroundVisited=120,200,160\n")
        wdir = self.sys / "wallpapers/DuskWall/contents/images"
        wdir.mkdir(parents=True)
        subprocess.run(["magick", "-size", "64x40", "gradient:#201830-#d070b0", str(wdir / "1920x1080.png")], check=True)
        (self.cfg / "kdeglobals").write_text("[KDE]\nLookAndFeelPackage=org.example.dusk\n")

    def tearDown(self):
        self.tmp.cleanup()

    run_lib, themes = ThemeLib.run_lib, ThemeLib.themes

    def entry(self, tid):
        return next(t for t in json.loads((self.proj / "themes.json").read_text())["themes"] if t["id"] == tid)

    def built(self):
        """Every file build.py made, with its bytes."""
        out = {}
        for base in (self.data, self.proj / "previews"):
            for p in sorted(base.rglob("*")):
                if p.is_file() and "theme-snapshots" not in str(p) and "ashlar" not in p.parts:
                    out[str(p)] = p.read_bytes()
        return out

    def test_preview_writes_nothing_and_keeps_tuned_extras(self):
        before = (self.proj / "themes.json").read_bytes()
        p = self.run_lib("colour-preview", self.HAND)["preview"]
        self.assertEqual((p["kind"], p["changed"], p["canSave"]), ("handTuned", [], False))
        self.assertEqual(p["keys"]["bg"], self.entry("handy")["window"])
        p = self.run_lib("colour-preview", self.HAND, json.dumps({"accent": "#44aa55"}))["preview"]
        self.assertEqual(p["changed"], ["accent"])
        self.assertTrue(p["canSave"])
        old = self.entry("handy")
        self.assertNotEqual(p["palette"]["accent"], old["accent"])
        self.assertEqual(p["palette"]["term"], old["term"])                   # only the accent family moved
        self.assertEqual(p["entry"]["accent_variants"], old["accent_variants"])
        self.assertEqual(p["entry"]["border"]["alpha"], 200)
        self.assertIn(p["lint"]["level"], ("PASS", "WARN"))
        self.assertTrue(all("fix" in i for i in p["lint"]["items"]))
        self.assertEqual((self.proj / "themes.json").read_bytes(), before)
        self.assertNotIn("state", self.run_lib("colour-preview", self.HAND))   # the grid isn't reloaded

    def test_hand_tuned_needs_in_place_then_snapshot_and_revert_are_exact(self):
        json_before, files_before = (self.proj / "themes.json").read_bytes(), self.built()
        keys = json.dumps({"accent": "#44aa55", "vivid": "bold"})
        out = self.run_lib("colour-save", self.HAND, keys, ok=False)
        self.assertIn("Edit a copy", out["error"])
        self.assertEqual((self.proj / "themes.json").read_bytes(), json_before)
        self.assertFalse((self.data / "ashlar/theme-snapshots/handy").exists())
        out = self.run_lib("colour-save", self.HAND, keys, "--in-place")
        self.assertFalse(out["reapplied"])                                    # not the theme in use
        self.assertTrue(out["preview"]["snapshot"])
        self.assertTrue(self.themes(out)[self.HAND]["snapshot"])
        new = self.entry("handy")
        self.assertEqual(new["accent_variants"], {"blood": {"accent": "#7a1010"}})
        self.assertEqual(new["colour_keys"]["vivid"], "bold")
        self.assertIn(new["accent"], (self.data / "color-schemes/AshlarHandy.colors").read_text())
        # a second edit keeps the ORIGINAL in the snapshot
        self.run_lib("colour-save", self.HAND, json.dumps({"accent": "#aa4455"}), "--in-place")
        m = json.loads((self.data / "ashlar/theme-snapshots/handy/manifest.json").read_text())
        self.assertEqual(m["entry"], json.loads(json_before)["themes"][0])
        out = self.run_lib("colour-revert", self.HAND)
        self.assertEqual((self.proj / "themes.json").read_bytes(), json_before)
        self.assertEqual(self.built(), files_before)                          # byte-for-byte, previews too
        self.assertFalse((self.data / "ashlar/theme-snapshots/handy").exists())
        self.assertFalse(out["preview"]["snapshot"])
        self.run_lib("colour-revert", self.HAND, ok=False)                    # nothing left to revert

    def test_generated_saves_through_ktheme_replace(self):
        out = self.run_lib("colour-save", self.GEN, json.dumps({"bg": "#2a1f3a", "tint": "soft"}))
        e = self.entry("gen")
        self.assertEqual(e["colour_keys"]["bg"], "#2a1f3a")
        self.assertEqual((e["scheme"], e["description"]), ("GenTheme", "made"))
        self.assertTrue(e["_generated_by"].startswith("ktheme"))
        self.assertEqual(out["preview"]["keys"]["tint"], "soft")
        self.assertEqual(out["preview"]["changed"], [])
        self.assertIn(e["window"], (self.data / "color-schemes/GenTheme.colors").read_text())
        self.assertTrue((self.proj / "themes.json.bak").exists())
        # ktheme itself still refuses the hand-tuned theme
        r = subprocess.run([sys.executable, str(SKILL_SCRIPTS / "ktheme.py"), "new", "--wallpaper", str(self.wp),
                            "--name", "Handy Tuned", "--id", "handy", "--replace"],
                           env=dict(self.env, KTHEME_PROJECT=str(self.proj)), capture_output=True, text=True, timeout=120)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("hand-tuned", r.stdout)

    def test_saving_the_theme_in_use_reapplies_keeping_the_wallpaper(self):
        (self.cfg / "kdeglobals").write_text(f"[KDE]\nLookAndFeelPackage={self.GEN}\n")
        out = self.run_lib("colour-save", self.GEN, json.dumps({"accent": "#44aa55"}))
        self.assertTrue(out["reapplied"])
        self.assertEqual(self.log.read_text().split("\n")[0], f"switch {self.GEN} --keep-wallpaper")

    def test_nothing_changed_and_bad_input(self):
        self.assertIn("Nothing changed", self.run_lib("colour-save", self.GEN, "{}", ok=False)["error"])
        self.assertIn("#1a1b26", self.run_lib("colour-preview", self.GEN, json.dumps({"bg": "blue"}), ok=False)["error"])
        self.assertIn("tint", self.run_lib("colour-preview", self.GEN, json.dumps({"tint": "loud"}), ok=False)["error"])
        self.assertIn("JSON", self.run_lib("colour-preview", self.GEN, "{x", ok=False)["error"])

    def test_light_background_makes_a_light_theme(self):
        p = self.run_lib("colour-preview", self.GEN, json.dumps({"bg": "#eeeae0"}))["preview"]
        self.assertEqual(p["keys"]["mode"], "light")
        self.assertIn("mode", p["changed"])
        self.assertEqual(p["palette"]["mode"], "light")

    def test_lint_fail_blocks_save(self):
        sys.path.insert(0, str(TOOLS))
        import ashlar_themelib as tl
        from unittest import mock
        bad = {"changed": ["accent"], "kind": "generated", "keys": {},
               "lint": {"ok": False, "items": [{"level": "FAIL", "message": "accent visible on window 1.1 >= 2.5",
                                                "fix": "Pick a lighter or more colourful accent."}]}}
        with mock.patch.object(tl, "colour_preview", return_value=bad), mock.patch.object(tl, "run_build") as b:
            with self.assertRaises(tl.LibError) as cm:
                tl.colour_save(self.GEN, {}, {})
            b.assert_not_called()
        self.assertIn("Pick a lighter", str(cm.exception))

    def test_third_party_only_as_a_copy_seeded_from_its_palette(self):
        out = self.run_lib("colour-preview", "org.example.dusk", ok=False)
        self.assertIn("Edit a copy", out["error"])
        t = self.themes(self.run_lib("state"))["org.example.dusk"]
        self.assertEqual((t["colourKind"], t["snapshot"]), ("third", False))
        out = self.run_lib("colour-copy", "org.example.dusk")
        new = self.themes(out)[out["theme"]]
        self.assertEqual(out["theme"], OURS + "dusk-ashlar")
        self.assertEqual((new["name"], new["colourKind"], new["picker"]), ("Dusk (Ashlar)", "generated", False))
        self.assertEqual(new["folders"], ["mine"])
        e = self.entry("dusk-ashlar")
        self.assertTrue(e["wallpaper"].endswith("DuskWall/contents/images/1920x1080.png"))
        self.assertEqual(e["colour_keys"]["bg"], "#221e2c")                   # seeded from Dusk.colors
        self.assertEqual(e["colour_keys"]["accent"], "#c878dc")
        p = self.run_lib("colour-preview", out["theme"])["preview"]           # and it's editable now
        self.assertEqual(p["kind"], "generated")

    def test_copy_of_an_ashlar_theme_is_a_duplicate_that_merges(self):
        out = self.run_lib("colour-copy", self.HAND)
        self.assertEqual(out["theme"], OURS + "handy-copy")
        p = self.run_lib("colour-preview", out["theme"], json.dumps({"accent": "#44aa55"}))["preview"]
        self.assertEqual(p["kind"], "tuned")
        self.run_lib("colour-save", out["theme"], json.dumps({"accent": "#44aa55"}))   # no --in-place needed
        self.assertEqual(self.entry("handy-copy")["accent_variants"], {"blood": {"accent": "#7a1010"}})
        self.assertFalse((self.data / "ashlar/theme-snapshots/handy-copy").exists())


if __name__ == "__main__":
    unittest.main()
