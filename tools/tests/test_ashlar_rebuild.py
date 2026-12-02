"""ashlar-rebuild: one stamp-based rebuild path for every compiled part."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ashlar_rebuild as rb  # noqa: E402

PKGS = {"kwin": "6.8.2-2.1", "kwin-effect-rounded-corners-git": "0.11.0.r0.g66d7ce9-1"}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name, "home")
        self.project = Path(self.tmp.name, "project")
        for rel in ["kwin/cursor-focus/main.cpp", "kwin/cursor-focus/policy.h", "kwin/cursor-focus/CMakeLists.txt",
                    "kwin/cursor-focus/metadata.json", "kwin/cursor-focus/hover.h", "tools/profile-watch/ashlar-profile-watch.c",
                    "kwin/resize-mode/main.cpp", "kwin/resize-mode/policy.h", "kwin/resize-mode/CMakeLists.txt",
                    "kwin/resize-mode/metadata.json",
                    "rounded-corners/animated-gradient.patch"]:
            f = self.project / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(rel)
        self.libkwin = Path(self.tmp.name, "libkwin.so.6")
        self.libkwin.write_text("kwin")
        os.utime(self.libkwin, (time.time() - 1000, time.time() - 1000))
        self.built = []
        self.targets = rb.targets(self.home, self.project, libkwin=self.libkwin)
        for t in self.targets:
            t.build = (lambda t: lambda pk: self.fake_build(t, pk))(t)

    def tearDown(self):
        self.tmp.cleanup()

    def fake_build(self, target, pkgs):
        self.built.append(target.name)
        target.installed.parent.mkdir(parents=True, exist_ok=True)
        target.installed.write_text("binary")

    def target(self, name):
        return next(t for t in self.targets if t.name == name)


class WantTest(Fixture):
    def test_border_stamp_keeps_the_existing_format(self):
        patch_hash = rb.file_hash(self.project / "rounded-corners/animated-gradient.patch")
        self.assertEqual(self.target("border").want(PKGS), f"66d7ce9 kwin=6.8.2-2.1 patch={patch_hash}")

    def test_cursorfocus_stamp_is_source_hash_plus_kwin_version(self):
        want = self.target("cursorfocus").want(PKGS)
        self.assertRegex(want, r"^src=[0-9a-f]{12} kwin=6\.8\.2-2\.1$")

    def test_source_edit_changes_the_stamp(self):
        before = self.target("cursorfocus").want(PKGS)
        (self.project / "kwin/cursor-focus/policy.h").write_text("changed")
        self.assertNotEqual(self.target("cursorfocus").want(PKGS), before)

    def test_hover_logic_edit_changes_the_cursorfocus_stamp(self):
        before = self.target("cursorfocus").want(PKGS)
        (self.project / "kwin/cursor-focus/hover.h").write_text("changed")
        self.assertNotEqual(self.target("cursorfocus").want(PKGS), before)

    def test_keymode_is_a_kwin_plugin_target(self):
        t = self.target("keymode")
        self.assertTrue(t.kwin)
        self.assertEqual(t.installed.name, "ashlar_keymode.so")
        before = t.want(PKGS)
        self.assertRegex(before, r"^src=[0-9a-f]{12} kwin=6\.8\.2-2\.1$")
        (self.project / "kwin/resize-mode/policy.h").write_text("changed")
        self.assertNotEqual(t.want(PKGS), before)

    def test_profile_watch_does_not_depend_on_kwin(self):
        a = self.target("profile-watch").want(PKGS)
        b = self.target("profile-watch").want(dict(PKGS, kwin="6.9.0-1"))
        self.assertEqual(a, b)


class StatusTest(Fixture):
    def test_missing_binary_needs_build(self):
        self.assertEqual(rb.status(self.target("cursorfocus"), PKGS)["state"], "missing")

    def test_matching_stamp_is_ok(self):
        t = self.target("cursorfocus")
        self.fake_build(t, PKGS)
        t.stamp.parent.mkdir(parents=True, exist_ok=True)
        t.stamp.write_text(t.want(PKGS) + "\n")
        self.assertEqual(rb.status(t, PKGS)["state"], "ok")

    def test_kwin_update_makes_plugin_stale(self):
        t = self.target("cursorfocus")
        self.fake_build(t, PKGS)
        t.stamp.parent.mkdir(parents=True, exist_ok=True)
        t.stamp.write_text(t.want(PKGS))
        self.assertEqual(rb.status(t, dict(PKGS, kwin="6.8.3-1"))["state"], "stale")

    def test_unstamped_binary_newer_than_sources_and_kwin_is_adoptable(self):
        t = self.target("cursorfocus")
        self.fake_build(t, PKGS)
        self.assertEqual(rb.status(t, PKGS)["state"], "adopt")

    def test_unstamped_binary_older_than_kwin_is_stale(self):
        t = self.target("cursorfocus")
        self.fake_build(t, PKGS)
        os.utime(t.installed, (time.time() - 5000, time.time() - 5000))
        self.assertEqual(rb.status(t, PKGS)["state"], "stale")


class RunTest(Fixture):
    def test_update_builds_only_what_is_stale_and_adopts_the_rest(self):
        border = self.target("border")
        self.fake_build(border, PKGS)
        border.stamp.parent.mkdir(parents=True, exist_ok=True)
        border.stamp.write_text(border.want(PKGS))
        keymode = self.target("keymode")
        self.fake_build(keymode, PKGS)
        keymode.stamp.write_text(keymode.want(PKGS))
        self.fake_build(self.target("profile-watch"), PKGS)  # unstamped, newer than sources: adopt
        self.built.clear()
        done = rb.update(self.targets, PKGS)
        self.assertEqual(self.built, ["cursorfocus"])
        self.assertEqual([d["name"] for d in done], ["cursorfocus"])
        for t in self.targets:
            self.assertEqual(rb.status(t, PKGS)["state"], "ok", t.name)
        self.assertEqual(rb.update(self.targets, PKGS), [], "second run is a no-op")
        self.assertEqual(self.built, ["cursorfocus"])

    def test_failed_build_is_reported_and_stamp_untouched(self):
        t = self.target("cursorfocus")
        def broken(pkgs):
            raise rb.BuildError("compiler said no")
        t.build = broken
        done = rb.update([t], PKGS)
        self.assertEqual(done, [{"name": "cursorfocus", "label": t.label, "ok": False, "error": "compiler said no",
                                 "relogin": True}])
        self.assertFalse(t.stamp.exists())


class AutoTest(Fixture):
    def setUp(self):
        super().setUp()
        self.notes = []
        self.state = self.home / ".local/state/ashlar"

    def auto(self, doctor=(0, [])):
        return rb.auto(self.targets, PKGS, notify=lambda *a: self.notes.append(a),
                       doctor=lambda: doctor, state_dir=self.state)

    def stamp_all(self):
        for t in self.targets:
            self.fake_build(t, PKGS)
            t.stamp.parent.mkdir(parents=True, exist_ok=True)
            t.stamp.write_text(t.want(PKGS))
        self.built.clear()

    def test_rebuilt_kwin_plugin_asks_for_relogin(self):
        self.auto()
        self.assertEqual(len(self.notes), 1)
        title, body, critical = self.notes[0]
        self.assertIn("log out", body.lower())
        self.assertFalse(critical)

    def test_nothing_to_do_and_healthy_is_silent(self):
        self.stamp_all()
        self.assertEqual(self.auto(), 0)
        self.assertEqual(self.notes, [])

    def test_doctor_failures_notify_once_until_they_change(self):
        self.stamp_all()
        fails = (1, ["effect ashlar_scratchpad_dim: enabled but not loaded"])
        self.auto(fails)
        self.auto(fails)
        self.assertEqual(len(self.notes), 1)
        self.assertTrue(self.notes[0][2], "failures are critical")
        self.auto((1, ["something else"]))
        self.assertEqual(len(self.notes), 2)
        self.auto((0, []))
        self.auto(fails)
        self.assertEqual(len(self.notes), 3, "a failure coming back after a healthy run notifies again")

    def test_build_failure_is_critical(self):
        self.stamp_all()
        t = self.target("cursorfocus")
        t.stamp.write_text("old")
        t.build = lambda pkgs: (_ for _ in ()).throw(rb.BuildError("boom"))
        self.assertEqual(self.auto(), 1)
        self.assertTrue(self.notes[0][2])
        self.assertIn("boom", self.notes[0][1])


class PackagesTest(unittest.TestCase):
    def test_without_pacman_kwin_version_comes_from_kwin_wayland(self):
        with tempfile.TemporaryDirectory() as t:
            fake = Path(t, "kwin_wayland")
            fake.write_text("#!/bin/sh\necho 'kwin 6.9.1'\n")
            fake.chmod(0o755)
            old = os.environ["PATH"]
            os.environ["PATH"] = t
            try:
                self.assertEqual(rb.packages(), {"kwin": "6.9.1"})
            finally:
                os.environ["PATH"] = old


if __name__ == "__main__":
    unittest.main()
