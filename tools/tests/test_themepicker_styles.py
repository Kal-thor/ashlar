"""Picker styles: the Style key, per-theme accent/fullscreen/wallpaper data, image_size()
and the Blades wallpaper cache in tools/ashlar_themepicker.py.

Run with the helper venv: cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest test_themepicker_styles
Every test runs with XDG_CONFIG_HOME / XDG_CACHE_HOME / XDG_DATA_HOME in a temp dir; nothing real is read or written.
"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import ashlar_themepicker as tp  # noqa: E402


def png(path, w, h):
    """A real (tiny-content) PNG of w x h."""
    raw = b"".join(b"\x00" + b"\x80\x40\x20" * w for _ in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(data)
    return str(path)


def jpeg_header(path, w, h, progressive=False):
    """SOI + APP0 + a DQT-ish segment + SOF0/SOF2: enough for image_size()."""
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    other = b"\xff\xdb" + struct.pack(">H", 5) + b"\x00\x01\x02"
    sof = (b"\xff\xc2" if progressive else b"\xff\xc0") + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    Path(path).write_bytes(b"\xff\xd8" + app0 + other + sof + b"\xff\xd9")
    return str(path)


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        env = {"XDG_CONFIG_HOME": str(self.root / "config"), "XDG_CACHE_HOME": str(self.root / "cache"),
               "XDG_DATA_HOME": str(self.root / "data"), "XDG_DATA_DIRS": str(self.root / "sysdata")}
        (self.root / "config").mkdir()
        self.env = mock.patch.dict(os.environ, env)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def kwinrc(self, text):
        (self.root / "config/kwinrc").write_text(text)


class Style(Sandbox):
    def test_absent_file_or_key_is_grid(self):
        self.assertEqual(tp.picker_style(), "grid")
        self.kwinrc("[Script-ashlar-theme-picker]\nWallpaperTimerMinutes=5\n")
        self.assertEqual(tp.picker_style(), "grid")

    def test_each_style_and_normalising(self):
        for value, want in [("grid", "grid"), ("list", "list"), ("carousel", "carousel"), ("blades", "blades"),
                            (" Blades ", "blades"), ("LIST", "list"), ("fancy", "grid"), ("", "grid")]:
            self.kwinrc(f"[Plugins]\nStyle=blades\n\n[Script-ashlar-theme-picker]\nStyle={value}\n")
            self.assertEqual(tp.picker_style(), want, value)

    def test_only_the_theme_picker_group_counts(self):
        self.kwinrc("[Script-other]\nStyle=blades\n[Script-ashlar-theme-picker][Sub]\nStyle=list\n")
        self.assertEqual(tp.picker_style(), "grid")

    def test_styles_tuple_matches_the_qml_map(self):
        nav = (TOOLS / "themepicker/nav.js").read_text()
        for s in tp.STYLES:
            self.assertIn(f"{s}:", nav)
        for f in ("ThemePicker.qml", "StyleList.qml", "StyleCarousel.qml", "StyleBlades.qml"):
            self.assertTrue((TOOLS / "themepicker" / f).is_file(), f)

    def test_picker_data_carries_the_style(self):
        state = {"themes": [], "current": "", "folders": []}
        self.kwinrc("[Script-ashlar-theme-picker]\nStyle=carousel\n")
        self.assertEqual(tp.picker_data(state=state, label="")["style"], "carousel")
        self.assertEqual(tp.picker_data(state=state, label="", style="nope")["style"], "grid")
        self.assertEqual(tp.picker_data(state=state, label="", style="blades")["style"], "blades")


class ImageSize(Sandbox):
    def test_png_and_jpeg(self):
        self.assertEqual(tp.image_size(png(self.root / "a.png", 7, 3)), (7, 3))
        self.assertEqual(tp.image_size(jpeg_header(self.root / "b.jpg", 1600, 900)), (1600, 900))
        self.assertEqual(tp.image_size(jpeg_header(self.root / "c.jpg", 640, 480, progressive=True)), (640, 480))

    def test_unknown_or_broken_is_none(self):
        (self.root / "x.png").write_bytes(b"not an image at all")
        (self.root / "t.jpg").write_bytes(b"\xff\xd8\xff\xe0\x00")
        self.assertIsNone(tp.image_size(self.root / "x.png"))
        self.assertIsNone(tp.image_size(self.root / "t.jpg"))
        self.assertIsNone(tp.image_size(self.root / "missing.png"))

    @unittest.skipUnless(shutil.which("magick"), "needs ImageMagick")
    def test_matches_imagemagick_on_a_real_jpeg(self):
        out = self.root / "real.jpg"
        subprocess.run(["magick", "-size", "321x123", "xc:#336699", str(out)], check=True, timeout=30)
        self.assertEqual(tp.image_size(out), (321, 123))


class Thumbnails(Sandbox):
    def fake_magick(self, w=1000, h=700, ok=True):
        calls = []
        def run(cmd):
            calls.append(cmd)
            if ok:
                png(cmd[-1], w, h)
            return subprocess.CompletedProcess(cmd, 0 if ok else 1, "", "")
        return run, calls

    def test_cache_lives_under_xdg_cache(self):
        self.assertEqual(tp.thumb_dir(), self.root / "cache/ashlar/picker-blades")

    def test_key_follows_path_and_mtime(self):
        src = png(self.root / "w.png", 4, 4)
        k1 = tp.thumb_key(src)
        os.utime(src, ns=(1, 2_000_000_000))
        self.assertNotEqual(tp.thumb_key(src), k1)
        self.assertIsNone(tp.thumb_key(self.root / "gone.png"))

    def test_make_names_by_size_niced_and_replaces_old_copies(self):
        src = png(self.root / "w.png", 4, 4)
        run, calls = self.fake_magick()
        first = tp.make_thumbnail(src, run)
        self.assertTrue(first.endswith(f"{tp.thumb_key(src)}-1000x700.jpg"), first)
        self.assertEqual(calls[0][:4], ["nice", "-n", "19", "magick"])
        self.assertIn(f"x{tp.THUMB_HEIGHT}>", calls[0])
        os.utime(src, ns=(1, 3_000_000_000))       # the wallpaper changed: a new copy, the old one goes
        second = tp.make_thumbnail(src, run)
        self.assertEqual(sorted(os.listdir(tp.thumb_dir())), [Path(second).name])
        self.assertEqual(tp.cached_thumbs()[tp.thumb_key(src)], (second, 1000, 700))

    def test_failure_leaves_nothing_behind(self):
        src = png(self.root / "w.png", 4, 4)
        run, _ = self.fake_magick(ok=False)
        self.assertIsNone(tp.make_thumbnail(src, run))
        self.assertEqual(os.listdir(tp.thumb_dir()), [])
        self.assertIsNone(tp.make_thumbnail(self.root / "gone.png", run))

    def test_make_thumbnails_skips_cached_and_duplicates(self):
        a, b = png(self.root / "a.png", 4, 4), png(self.root / "b.png", 4, 4)
        run, calls = self.fake_magick()
        self.assertEqual(len(tp.make_thumbnails([a, a, b], run)), 2)
        self.assertEqual(tp.make_thumbnails([a, b], run), [])
        self.assertEqual(len(calls), 2)

    def test_cached_thumbs_ignores_junk(self):
        d = tp.thumb_dir()
        d.mkdir(parents=True)
        for n in ("abc-1-10x20.jpg", ".abc-1.99.tmp.jpg", "noise.txt", "bad-size-AxB.jpg"):
            (d / n).write_bytes(b"")
        self.assertEqual(list(tp.cached_thumbs()), ["abc-1"])

    @unittest.skipUnless(shutil.which("magick"), "needs ImageMagick")
    def test_real_magick_scales_to_700_high(self):
        src = self.root / "big.png"
        subprocess.run(["magick", "-size", "2000x1400", "xc:#884422", str(src)], check=True, timeout=60)
        out = tp.make_thumbnail(str(src))
        self.assertTrue(out and out.endswith("-1000x700.jpg"), out)
        self.assertEqual(tp.image_size(out), (1000, 700))


class ThemeImages(Sandbox):
    def pkg(self, pid, full=True, colors=None, defaults=None):
        d = self.root / "data/plasma/look-and-feel" / pid
        prev = png(d / "contents/previews/preview.png", 16, 10)
        if full:
            jpeg_header(d / "contents/previews/fullscreenpreview.jpg", 1920, 1080)
        if colors:
            (d / "contents/colors").write_text(colors)
        if defaults:
            (d / "contents/defaults").write_text(defaults)
        return prev

    def test_fullscreen_preview_and_sizes(self):
        prev = self.pkg("ours.one")
        out = tp.theme_images({"id": "ours.one", "preview": prev, "accent": "#e0a050"}, "", {}, [])
        self.assertEqual(out["accent"], "#e0a050")
        self.assertTrue(out["fullscreen"].endswith("fullscreenpreview.jpg"))
        self.assertEqual((out["fullW"], out["fullH"]), (1920, 1080))

    def test_no_fullscreen_falls_back_to_the_preview(self):
        prev = self.pkg("ours.two", full=False)
        out = tp.theme_images({"id": "ours.two", "preview": prev}, "", {}, [])
        self.assertEqual(out["fullscreen"], prev)
        self.assertEqual((out["fullW"], out["fullH"]), (16, 10))
        self.assertEqual((out["wallpaper"], out["wallW"], out["wallH"]), (prev, 16, 10))   # no library wallpaper

    def test_no_preview_at_all(self):
        out = tp.theme_images({"id": "bare", "preview": ""}, "", {}, [])
        self.assertEqual((out["fullscreen"], out["fullW"], out["wallpaper"], out["wallW"]), ("", 0, "", 0))

    def test_wallpaper_cache_miss_then_hit(self):
        prev = self.pkg("ours.three")
        wall = png(self.root / "walls/w.png", 30, 20)
        t = {"id": "ours.three", "preview": prev,
             "wallpapers": [{"image": str(self.root / "other.png")}, {"image": wall, "main": True}]}
        missing = []
        out = tp.theme_images(t, "", tp.cached_thumbs(), missing)
        self.assertEqual((out["wallpaper"], out["wallW"], out["wallH"]), (wall, 30, 20))   # original meanwhile
        self.assertEqual(missing, [wall])
        run = lambda cmd: (png(cmd[-1], 12, 8), subprocess.CompletedProcess(cmd, 0))[1]
        tp.make_thumbnails(missing, run)
        missing = []
        out = tp.theme_images(t, "", tp.cached_thumbs(), missing)
        self.assertEqual(missing, [])
        self.assertTrue(out["wallpaper"].startswith(str(tp.thumb_dir())))
        self.assertEqual((out["wallW"], out["wallH"]), (12, 8))

    def test_accent_from_the_package_scheme(self):
        prev = self.pkg("third.party", colors="[Colors:Selection]\nBackgroundNormal=10,20,30\n")
        self.assertEqual(tp.theme_images({"id": "third.party", "preview": prev}, "", {}, [])["accent"], "#0a141e")
        schemes = self.root / "data/color-schemes"
        schemes.mkdir(parents=True)
        (schemes / "Named.colors").write_text("[Colors:Selection]\nBackgroundNormal=255,0,128\n")
        prev = self.pkg("named.scheme", defaults="[kdeglobals][General]\nColorScheme=Named\n")
        self.assertEqual(tp.theme_images({"id": "named.scheme", "preview": prev}, "", {}, [])["accent"], "#ff0080")

    def test_accent_of_the_theme_in_use_reads_kdeglobals(self):
        prev = self.pkg("in.use", colors="[Colors:Selection]\nBackgroundNormal=1,1,1\n")
        (self.root / "config/kdeglobals").write_text("[Colors:Selection]\nBackgroundNormal=207,195,173\n")
        self.assertEqual(tp.theme_images({"id": "in.use", "preview": prev}, "in.use", {}, [])["accent"], "#cfc3ad")
        self.assertEqual(tp.theme_images({"id": "in.use", "preview": prev}, "other", {}, [])["accent"], "#010101")

    def test_picker_data_fields_and_read_only(self):
        prev = self.pkg("ours.four")
        wall = png(self.root / "walls/x.png", 30, 20)
        state = {"current": "ours.four", "folders": [], "themes": [
            {"id": "ours.four", "name": "Four", "description": "", "preview": prev, "ours": True, "favourite": False,
             "folders": [], "inPicker": True, "accent": "#112233", "wallpapers": [{"image": wall, "main": True}]}]}
        missing = []
        data = tp.picker_data(state=state, label="", missing=missing)
        t = data["themes"][0]
        for k in ("accent", "fullscreen", "fullW", "fullH", "wallpaper", "wallW", "wallH"):
            self.assertIn(k, t)
        self.assertEqual(data["style"], "grid")
        self.assertEqual(missing, [wall])
        self.assertFalse(tp.thumb_dir().exists())           # opening never writes the cache


if __name__ == "__main__":
    unittest.main()
