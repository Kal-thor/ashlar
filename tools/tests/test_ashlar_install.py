"""install.sh / uninstall.sh: file lists, plan, manifest, upgrade, kwinrc cleanup, safety rails.

No real kpackagetool6/systemctl/cmake: kpackagetool6 is faked (copies the package the way it
does), systemctl runs in its file-only mode, and the compiled parts are switched off.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ashlar_install as ai  # noqa: E402

SRC = ai.SRC


def args(**kw):
    d = dict(dev=False, dry_run=False, no_border=False, no_build=True, purge=False, yes=True, verbose=False,
             keys=None, keys_only_ashlar=False)
    d.update(kw)
    return SimpleNamespace(**d)


class Quiet(ai.Out):
    def __init__(self):
        self.lines = []
        self.color = False

    def _p(self, s):
        self.lines.append(s)

    head = ok = info = warn = fail = _p

    def act(self, s, dry):
        self.lines.append(("would " if dry else "-> ") + s)


def fake_run(cmd, step, timeout=None, env=None, cwd=None, check=True):
    """kpackagetool6 stand-in: --install/--upgrade copy the package dir, --remove deletes it."""
    cmd = [str(c) for c in cmd]
    if cmd[0] != "kpackagetool6":
        raise AssertionError(f"unexpected command in a unit test: {cmd}")
    kind = cmd[1].split("=", 1)[1]
    base = Path(env["XDG_DATA_HOME"]) / "kwin" / ("scripts" if kind == "KWin/Script" else "effects")
    if cmd[2] == "--remove":
        d = base / cmd[3]
        ok = d.is_dir()
        if ok:
            shutil.rmtree(d)
        return subprocess.CompletedProcess(cmd, 0 if ok else 1, "", "")
    src = Path(cmd[3])
    pid = json.loads((src / "metadata.json").read_text())["KPlugin"]["Id"]
    d = base / pid
    if cmd[2] == "--install" and d.exists():
        return subprocess.CompletedProcess(cmd, 1, "", "already installed")
    if d.exists():
        shutil.rmtree(d)
    shutil.copytree(src, d)
    return subprocess.CompletedProcess(cmd, 0, "", "")


class NoVenvInstaller(ai.Installer):
    """The venv step needs uv + network: record it, don't build it."""

    def plan_venv(self):
        self.m["dirs"].append(str(self.paths.venv))


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name, "home")
        self.home.mkdir()
        self.env = {"HOME": str(self.home), "ASHLAR_INSTALL_NO_SYSTEMCTL": "1", "PATH": os.environ.get("PATH", "")}
        self.paths = ai.Paths(self.env)
        self._run = ai.run
        ai.run = fake_run

    def tearDown(self):
        ai.run = self._run
        self.tmp.cleanup()

    def install(self, **kw):
        out = Quiet()
        inst = NoVenvInstaller(args(**kw), self.paths, out, env=self.env, caps={})
        inst.plan()
        rc = inst.execute(dry=bool(kw.get("dry_run")))
        return inst, rc, out

    def uninstall(self, **kw):
        out = Quiet()
        u = ai.Uninstaller(args(**kw), self.paths, out, env=self.env)
        u.plan()
        return u, u.execute(dry=bool(kw.get("dry_run"))), out

    def tree(self):
        return sorted(str(p.relative_to(self.home)) for p in self.home.rglob("*"))


# ----------------------------------------------------------------------------- inventory

class FileListTest(unittest.TestCase):
    def test_copy_list_has_runtime_files_and_no_tests(self):
        files = set(ai.copy_file_list(SRC))
        for rel in [*ai.COMMANDS.values(), ai.DBUS_TEMPLATE, "tools/build-animated-border", "LICENSE",
                    "rounded-corners/animated-gradient.patch", "tools/krohnkite-deps.json", "uninstall.sh",
                    "kwin/cursor-focus/main.cpp", "kwin/cursor-focus/test.cpp",   # CMakeLists builds the tests too
                    "kwin/resize-mode/CMakeLists.txt", "tools/profile-watch/ashlar-profile-watch.c",
                    "kwin/scratchpad/metadata.json", "tools/themepicker/ThemePicker.qml", "themes/build.py"]:
            self.assertIn(rel, files)
        for name in ai.unit_sources(SRC):
            self.assertTrue(any(f.endswith("/" + name) for f in files), name)
        for f in files:
            parts = Path(f).parts
            self.assertIn(parts[0], ai.COPY_TOP, f)
            self.assertFalse({"tests", "testdata", "nested-test", "live-test", "probe", "scratchpad-tests",
                              "__pycache__"} & set(parts), f)
            self.assertNotRegex(Path(f).name, r"^(test_.*\.py|tst_.*\.qml|.*test.*\.cjs|.*live-test.*|.*\.md)$")
        self.assertNotIn("VERSION", files)   # written by the installer with the git commit
        self.assertFalse(any(f.startswith(("kcm/", "docs/", "private/", "upstream/")) for f in files))

    def test_walk_fallback_without_git_drops_build_dirs_not_build_files(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            for rel in ["tools/build-animated-border", "tools/build-x/junk.o", "tools/build/junk.o",
                        "tools/ashlar_zen.py", "tools/tests/test_x.py", "tools/__pycache__/x.pyc", "private/x",
                        "rounded-corners/animated-gradient.patch", "rounded-corners/check.py", "README.md",
                        "kwin/zen/test.cjs", "kwin/zen/live-test.py", "kwin/zen/contents/code/main.js"]:
                (t / rel).parent.mkdir(parents=True, exist_ok=True)
                (t / rel).write_text("x")
            self.assertEqual(ai.copy_file_list(t), ["kwin/zen/contents/code/main.js", "rounded-corners/animated-gradient.patch",
                                                    "tools/ashlar_zen.py", "tools/build-animated-border"])

    def test_kwin_packages(self):
        pk = {p["id"]: p["type"] for p in ai.kwin_packages(SRC)}
        self.assertEqual(pk["ashlar-scratchpad"], "KWin/Script")
        self.assertEqual(pk["ashlar_scratchpad_dim"], "KWin/Effect")
        self.assertNotIn(None, pk)
        self.assertEqual(len(pk), 24)        # the C++ plugins (cursor-focus, resize-mode) are built, not packaged
        self.assertTrue(all(k.startswith(("ashlar-", "ashlar_")) for k in pk))

    def test_units_and_install_targets(self):
        units = ai.unit_sources(SRC)
        self.assertEqual(set(ai.DEFAULT_ENABLED_UNITS), set(units))
        self.assertEqual(ai.wanted_by(units["ashlar-rebuild.path"].read_text()), ["default.target"])
        self.assertEqual(ai.wanted_by(units["ashlar-battery-saver.service"].read_text()), ["graphical-session.target"])

    def test_dbus_service_from_template(self):
        t = (SRC / ai.DBUS_TEMPLATE).read_text()
        s = ai.dbus_service_text(t, Path("/h/.local/bin"))
        self.assertIn("Exec=/h/.local/bin/ashlar-helper", s)
        self.assertNotIn("@", s)

    def test_distro_family(self):
        self.assertEqual(ai.distro_family('ID=cachyos\nID_LIKE=arch\n'), "arch")
        self.assertEqual(ai.distro_family('ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\n'), "suse")
        self.assertEqual(ai.distro_family('ID=ubuntu\nID_LIKE=debian\n'), "debian")
        self.assertEqual(ai.distro_family('ID=fedora\n'), "fedora")
        self.assertIsNone(ai.distro_family('ID=nixos\n'))
        self.assertIn("kwin-devel", ai.hint("kwin", "fedora"))


# ----------------------------------------------------------------------------- kwinrc

SAMPLE_KWINRC = """[Desktops]
Number=3

[Plugins]
ashlar-scratchpadEnabled=true
ashlar_scratchpad_dimEnabled=false
ashlar_cursorfocusEnabled=true
krohnkiteEnabled=true
blurEnabled=true

[Script-ashlar-scratchpad]
Width=80

[Script-ashlar-scratchpad][Pads]
Apps=a

[Script-krohnkite]
gap=8

[Effect-ashlar_inactive_opacity]
Opacity=90

[Effect-diminactive]
Strength=20

[Round-Corners]
Size=10
"""


class KwinrcTest(unittest.TestCase):
    def test_removes_only_ashlar_keys_and_groups(self):
        new, removed = ai.clean_kwinrc(SAMPLE_KWINRC)
        self.assertNotIn("ashlar", new)
        for keep in ["[Desktops]", "Number=3", "krohnkiteEnabled=true", "blurEnabled=true", "[Script-krohnkite]",
                     "gap=8", "[Effect-diminactive]", "Strength=20", "[Round-Corners]", "Size=10", "[Plugins]"]:
            self.assertIn(keep, new)
        self.assertEqual(len(removed), 6)
        self.assertIn("[Script-ashlar-scratchpad][Pads]", removed)
        self.assertEqual(ai.clean_kwinrc(new), (new, []))       # idempotent

    def test_untouched_when_nothing_to_remove(self):
        txt = "[Plugins]\nblurEnabled=true\n"
        self.assertEqual(ai.clean_kwinrc(txt), (txt, []))


# ----------------------------------------------------------------------------- safety

class SafetyTest(unittest.TestCase):
    def test_home_must_be_usable(self):
        for h in ("", "/", "relative/home"):
            with self.assertRaises(SystemExit):
                ai.Paths({"HOME": h})

    def test_inside_roots(self):
        p = ai.Paths({"HOME": "/home/u"})
        good = ["/home/u/.local/share/ashlar", "/home/u/.local/bin/ashlar-zen", "/home/u/.cache/ashlar",
                "/home/u/.config/systemd/user/ashlar-rebuild.path", "/home/u/.local/share/kwin/scripts/ashlar-zen"]
        bad = ["/home/u", "/home/u/.local", "/home/u/.local/share", "/home/u/.local/bin", "/home/u/.config",
               "/home/u/.cache", "/home/u/.config/systemd/user", "/home/u/Documents/x", "/etc/passwd", "/",
               "/home/u/.local/share/../../Documents", "/home/u/.localx/y", "/home/u/.local/share/kwin/scripts"]
        for g in good:
            self.assertTrue(ai.inside_roots(Path(g), p), g)
        for b in bad:
            self.assertFalse(ai.inside_roots(Path(b), p), b)

    def test_safe_remove_refuses_outside(self):
        with tempfile.TemporaryDirectory() as t:
            p = ai.Paths({"HOME": t})
            victim = Path(t, "Documents/keep.txt")
            victim.parent.mkdir()
            victim.write_text("x")
            with self.assertRaises(ai.StepError):
                ai.safe_remove(victim, p)
            with self.assertRaises(ai.StepError):
                ai.safe_remove(Path(t, ".local/share"), p)
            self.assertTrue(victim.exists())

    def test_systemctl_refused_for_a_foreign_home_unless_simulated(self):
        with tempfile.TemporaryDirectory() as t:
            sd = ai.Systemd(ai.Paths({"HOME": t}), env={})
            with self.assertRaises(ai.StepError):
                sd.daemon_reload()
            ai.Systemd(ai.Paths({"HOME": t}), env={"ASHLAR_INSTALL_NO_SYSTEMCTL": "1"}).daemon_reload()


# ----------------------------------------------------------------------------- install / upgrade / uninstall

class InstallTest(Sandbox):
    def test_dry_run_changes_nothing(self):
        inst, rc, out = self.install(dry_run=True)
        self.assertEqual(rc, 0)
        self.assertEqual(self.tree(), [])
        self.assertTrue(any("kpackagetool6" in line for line in out.lines))

    def test_copy_install_manifest_and_idempotent_rerun(self):
        inst, rc, out = self.install()
        self.assertEqual(rc, 0, out.lines)
        p = self.paths
        m = json.loads(p.manifest.read_text())
        self.assertEqual(m["mode"], "copy")
        self.assertTrue(m["complete"])
        self.assertEqual(len(m["packages"]), 24)
        self.assertEqual(sorted(m["units"]), sorted(ai.unit_sources(SRC)))
        self.assertEqual(sorted(m["enabled_units"]), sorted(ai.DEFAULT_ENABLED_UNITS))
        self.assertEqual(len(m["symlinks"]), len(ai.COMMANDS))
        self.assertTrue(m["version"].startswith((SRC / "VERSION").read_text().strip()))
        # commands point into the copy and the copy is complete
        for name, rel in ai.COMMANDS.items():
            self.assertEqual(os.readlink(p.bin / name), str(p.app / rel))
            self.assertTrue((p.bin / name).exists(), name)
        for f in m["app_files"]:
            self.assertTrue((p.app / f).is_file(), f)
        self.assertTrue(os.access(p.app / "tools/ashlar-helper", os.X_OK))
        self.assertEqual((p.app / "VERSION").read_text().strip(), m["version"])
        self.assertIn(f"Exec={p.bin}/ashlar-helper", (p.dbus / ai.DBUS_NAME).read_text())
        self.assertEqual(p.envfile.read_text(), ai.ENV_TEXT)
        self.assertTrue((p.units / "graphical-session.target.wants/ashlar-battery-saver.service").is_symlink())
        self.assertTrue((p.units / "default.target.wants/ashlar-rebuild.path").is_symlink())
        self.assertTrue((p.scripts / "ashlar-scratchpad/contents/code/main.js").is_file())
        self.assertTrue((p.effects / "ashlar_scratchpad_dim/metadata.json").is_file())
        self.assertFalse(list(p.scripts.rglob("__pycache__")))
        self.assertFalse((p.config / "kwinrc").exists())        # user config is not written
        # second run: nothing but bookkeeping
        inst2, rc2, out2 = self.install()
        self.assertEqual(rc2, 0)
        self.assertEqual([a.what for a in inst2.actions if not a.book], [])

    def test_upgrade_keeps_disabled_units_off_and_drops_files_no_longer_shipped(self):
        self.install()
        p = self.paths
        (p.units / "graphical-session.target.wants/ashlar-reopen.service").unlink()   # user switched it off
        m = json.loads(p.manifest.read_text())
        m["app_files"].append("tools/obsolete-tool")
        m["symlinks"].append(str(p.bin / "ashlar-obsolete"))
        p.manifest.write_text(json.dumps(m))
        (p.app / "tools/obsolete-tool").write_text("old")
        (p.app / "tools/user-note.txt").write_text("not ours")      # unknown files are left alone
        (p.bin / "ashlar-obsolete").symlink_to(p.app / "tools/obsolete-tool")
        (p.scripts / "ashlar-zen/contents/code/main.js").write_text("// older version")
        inst, rc, out = self.install()
        self.assertEqual(rc, 0, out.lines)
        whats = [a.what for a in inst.actions if not a.book]
        self.assertTrue(any("--upgrade ashlar-zen" in w for w in whats), whats)
        self.assertFalse(any("enable" in w for w in whats), whats)
        self.assertFalse((p.units / "graphical-session.target.wants/ashlar-reopen.service").exists())
        self.assertFalse((p.app / "tools/obsolete-tool").exists())
        self.assertFalse((p.bin / "ashlar-obsolete").is_symlink())
        self.assertTrue((p.app / "tools/user-note.txt").exists())
        self.assertEqual((p.scripts / "ashlar-zen/contents/code/main.js").read_bytes(),
                         (SRC / "kwin/zen/contents/code/main.js").read_bytes())

    def test_existing_regular_file_is_backed_up(self):
        p = self.paths
        p.envfile.parent.mkdir(parents=True)
        p.envfile.write_text("export MINE=1\n")
        inst, rc, out = self.install()
        self.assertEqual(p.envfile.read_text(), ai.ENV_TEXT)
        baks = list(p.envfile.parent.glob("ashlar.sh.ashlar-bak-*"))
        self.assertEqual(len(baks), 1)
        self.assertEqual(baks[0].read_text(), "export MINE=1\n")

    def test_dev_mode_links_the_clone_and_removes_a_previous_copy(self):
        self.install()
        inst, rc, out = self.install(dev=True)
        self.assertEqual(rc, 0, out.lines)
        p = self.paths
        self.assertFalse(p.app.exists())
        self.assertEqual(os.readlink(p.bin / "ashlar-doctor"), str(SRC / "tools/ashlar_doctor.py"))
        self.assertEqual(json.loads(p.manifest.read_text())["mode"], "dev")

    def test_uninstall_purge_leaves_an_empty_home(self):
        self.install()
        p = self.paths
        p.kwinrc.write_text(SAMPLE_KWINRC)
        (p.config / "ashlarrc").write_text("[General]\n")
        (p.themes).mkdir(parents=True)
        (p.themes / "themes.json").write_text("{}")
        p.state.mkdir(parents=True, exist_ok=True)
        (p.state / "zen.json").write_text("{}")
        lnf = p.data / "plasma/look-and-feel/io.github.kal_thor.ashlar.wallpapertheme.x/contents"
        lnf.mkdir(parents=True)
        (lnf / "defaults").write_text("[kdeglobals][General]\nColorScheme=AshlarX\n")
        (p.data / "color-schemes").mkdir(parents=True)
        (p.data / "color-schemes/AshlarX.colors").write_text("x")
        (p.data / "color-schemes/Other.colors").write_text("keep")
        u, rc, out = self.uninstall(purge=True)
        self.assertEqual(rc, 0, out.lines)
        new = p.kwinrc.read_text()
        self.assertNotIn("ashlar", new)
        self.assertIn("krohnkiteEnabled=true", new)
        self.assertEqual(len(list(p.config.glob("kwinrc.ashlar-bak-*"))), 1)
        left = [x for x in self.tree() if not x.startswith(".config/kwinrc")]
        self.assertEqual(left, [".config", ".local", ".local/share", ".local/share/color-schemes",
                                ".local/share/color-schemes/Other.colors", ".local/share/plasma",
                                ".local/share/plasma/look-and-feel"])

    def test_uninstall_keeps_user_data_without_purge(self):
        self.install()
        p = self.paths
        (p.config / "ashlarrc").write_text("[General]\n")
        p.themes.mkdir(parents=True)
        (p.themes / "themes.json").write_text("{}")
        (p.state / "zen.json").parent.mkdir(parents=True, exist_ok=True)
        (p.state / "zen.json").write_text("{}")
        (p.state / "kcm.stamp").write_text("src=x\n")
        u, rc, out = self.uninstall()
        self.assertEqual(rc, 0, out.lines)
        self.assertTrue((p.config / "ashlarrc").exists())
        self.assertTrue((p.themes / "themes.json").exists())
        self.assertTrue((p.state / "zen.json").exists())
        self.assertFalse((p.state / "kcm.stamp").exists())
        self.assertFalse(p.app.exists() or p.manifest.exists() or p.venv.exists())
        self.assertFalse(list(p.bin.glob("ashlar-*")) if p.bin.exists() else [])
        self.assertFalse(list(p.scripts.glob("ashlar-*")) if p.scripts.exists() else [])

    def test_uninstall_without_manifest_uses_known_names(self):
        self.install()
        self.paths.manifest.unlink()
        u, rc, out = self.uninstall(purge=True)
        self.assertEqual(rc, 0, out.lines)
        # without the manifest it can't know which directories it made: only empty ones may remain
        self.assertEqual([x for x in self.tree() if not (self.home / x).is_dir()], [])

    def test_uninstall_ktheme_only_when_ours(self):
        p = self.paths
        p.bin.mkdir(parents=True)
        (p.bin / "ktheme").write_text("#!/bin/sh\n# someone else's ktheme\n")
        u, rc, out = self.uninstall(dry_run=True)
        self.assertFalse(any("ktheme" in a.what for a in u.actions))

    def test_uninstall_needs_yes_without_a_terminal(self):
        self.install()
        out = Quiet()
        u = ai.Uninstaller(args(yes=False), self.paths, out, env=self.env)
        u.plan()
        stdin = sys.stdin
        sys.stdin = open(os.devnull)
        try:
            self.assertEqual(u.execute(dry=False), 1)
        finally:
            sys.stdin.close()
            sys.stdin = stdin
        self.assertTrue(self.paths.manifest.exists())

    def test_theme_package_items(self):
        p = self.paths
        d = p.data / "plasma/look-and-feel/io.github.kal_thor.ashlar.aether.a/contents"
        d.mkdir(parents=True)
        (d / "defaults").write_text("[kdeglobals][KDE]\nwidgetStyle=Breeze\n\n[kdeglobals][General]\nColorScheme=AetherA\n"
                                    "\n[Wallpaper]\nImage=AetherA\n")
        (p.data / "wallpapers/AetherA").mkdir(parents=True)
        items = [str(x.relative_to(p.data)) for x in ai.theme_package_items(p)]
        self.assertEqual(items, ["plasma/look-and-feel/io.github.kal_thor.ashlar.aether.a", "wallpapers/AetherA"])


class KeysTest(Sandbox):
    """install.sh --keys FILE [--keys-only-ashlar]: queue an ashlar-keybinds export for the next login."""

    def keys_file(self, data=None):
        f = Path(self.tmp.name, "mine.json")
        f.write_text(json.dumps(data or {"format": "ashlar-keybinds", "version": 1, "desktopFiles": {},
                                         "shortcuts": [{"component": "kwin", "action": "A", "keys": [268435521]},
                                                       {"component": "plasmashell", "action": "B", "keys": [268435522]}]}))
        return f

    def pending(self):
        return self.home / ".local/state/ashlar/keybinds-pending.json"

    def test_without_keys_nothing_is_queued(self):
        inst, rc, out = self.install()
        self.assertEqual(rc, 0)
        self.assertFalse(self.pending().exists())
        self.assertFalse([a for a in inst.actions if a.step == "keybinds"])
        # the login unit that applies a queue is installed and enabled either way (no-op without a file)
        self.assertTrue((self.paths.units / "ashlar-keybinds-pending.service").is_file())
        self.assertIn("ashlar-keybinds-pending.service", inst.m["enabled_units"])
        self.assertTrue((self.paths.bin / "ashlar-keybinds").exists())

    def test_keys_are_queued_with_scope(self):
        f = self.keys_file()
        _, rc, out = self.install(dry_run=True, keys=str(f))
        self.assertEqual(rc, 0)
        self.assertFalse(self.pending().exists())
        self.assertTrue(any("queue 2 shortcut(s)" in str(l) and "replacing yours" in str(l) for l in out.lines), out.lines)
        _, rc, out = self.install(keys=str(f), keys_only_ashlar=True)
        self.assertEqual(rc, 0)
        q = json.loads(self.pending().read_text())
        self.assertEqual((q["scope"], q["data"]["shortcuts"][0]["action"]), ("ashlar", "A"))
        self.assertTrue(any("queue 1 shortcut(s)" in str(l) and "only Ashlar's keys" in str(l) for l in out.lines))

    def test_xdg_state_home_is_honoured(self):
        self.env["XDG_STATE_HOME"] = str(self.home / "st")
        self.install(keys=str(self.keys_file()))
        self.assertTrue((self.home / "st/ashlar/keybinds-pending.json").is_file())
        self.assertFalse(self.pending().exists())

    def test_parse_and_bad_file(self):
        a = ai.parse(["install", "--keys", "x.json", "--keys-only-ashlar"])
        self.assertEqual((a.keys, a.keys_only_ashlar), ("x.json", True))
        self.assertEqual((ai.parse(["install"]).keys, ai.parse(["install"]).keys_only_ashlar), (None, False))
        with self.assertRaises(SystemExit):
            ai.parse(["install", "--keys-only-ashlar"])
        bad = self.keys_file({"format": "nope"})
        self.assertEqual(ai.main(["install", "--keys", str(bad), "--dry-run"]), 2)


class KcmStampTest(unittest.TestCase):
    def test_stamp_changes_with_sources(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "kcm/ui").mkdir(parents=True)
            (t / "kcm/CMakeLists.txt").write_text("a")
            (t / "kcm/ui/main.qml").write_text("b")
            a = ai.kcm_stamp_value(t)
            (t / "kcm/ui/main.qml").write_text("c")
            self.assertNotEqual(a, ai.kcm_stamp_value(t))


if __name__ == "__main__":
    unittest.main()
