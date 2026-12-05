"""ashlar-keybinds: export format, import planning (your list wins), undo backups, the login queue.

kglobalaccel is faked; tools/tests/keybinds-nested-test.sh runs the real thing in a nested KWin.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ashlar_keybinds as kb  # noqa: E402

M, S, C, A = kb.META, kb.SHIFT, kb.CTRL, kb.ALT
COMMA, LT = 0x2C, 0x3C


def k(*parts):
    v = 0
    for p in parts:
        v |= p
    return v


class FakeAccel:
    """kglobalaccel as it behaves: foreign sets may double-book a key, it keeps its own key order,
    doRegister creates kwin/existing-component actions and .desktop ones only if the file exists."""

    def __init__(self, snap, desktop_files=()):
        self.snap = {key: dict(v, keys=list(v["keys"])) for key, v in snap.items()}
        self.desktop_files = set(desktop_files)
        self.calls = []

    def available(self):
        return True

    def snapshot(self):
        return {key: dict(v, keys=sorted(v["keys"], reverse=True)) for key, v in self.snap.items()}

    def register(self, aid):
        self.calls.append(("register", tuple(aid[:2])))
        key = (aid[0], aid[1])
        if key in self.snap:
            return
        if aid[0].endswith(".desktop") and aid[0] not in self.desktop_files:
            return
        self.snap[key] = {"componentName": aid[2], "name": aid[3], "keys": [], "defaults": []}

    def set_keys(self, aid, keys):
        self.calls.append(("set", tuple(aid[:2]), tuple(keys)))
        key = (aid[0], aid[1])
        if key in self.snap:
            self.snap[key]["keys"] = list(keys)

    def close(self):
        pass


def row(comp, action, keys, name=None, defaults=None):
    return {"component": comp, "componentName": comp, "action": action, "name": name or action,
            "keys": keys, "keysText": [kb.key_text(x) for x in keys], "defaults": defaults or []}


def info(keys, name="", defaults=None, comp_name="KWin"):
    return {"componentName": comp_name, "name": name, "keys": keys, "defaults": defaults or []}


def export(*rows, desktop=None):
    return {"format": kb.FORMAT, "version": 1, "shortcuts": list(rows), "desktopFiles": desktop or {}}


class Env(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = {v: os.environ.get(v) for v in ("XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_DATA_DIRS")}
        os.environ["XDG_DATA_HOME"] = str(Path(self.tmp.name, "data"))
        os.environ["XDG_STATE_HOME"] = str(Path(self.tmp.name, "state"))
        os.environ["XDG_DATA_DIRS"] = str(Path(self.tmp.name, "sys"))
        self.addCleanup(self.restore)
        self._old_which = kb.shutil.which
        kb.shutil.which = lambda name: None   # no kbuildsycoca6 / notify-send in unit tests
        self.addCleanup(lambda: setattr(kb.shutil, "which", self._old_which))

    def restore(self):
        for v, val in self.old.items():
            if val is None:
                os.environ.pop(v, None)
            else:
                os.environ[v] = val


class KeyText(unittest.TestCase):
    def test_names(self):
        self.assertEqual(kb.key_text(M | COMMA), "Meta+,")
        self.assertEqual(kb.key_text(M | S | COMMA), "Meta+Shift+,")
        self.assertEqual(kb.key_text(M | C | 0x01000012), "Meta+Ctrl+Left")
        self.assertEqual(kb.key_text(A | 0x01000033), "Alt+F4")
        self.assertEqual(kb.keys_text([]), "(none)")


class Export(Env):
    def test_keeps_bound_and_changed_only_and_carries_user_commands(self):
        apps = Path(os.environ["XDG_DATA_HOME"], "applications")
        apps.mkdir(parents=True)
        (apps / "my-cmd.desktop").write_text("[Desktop Entry]\nExec=foo\n")
        snap = {
            ("kwin", "Bound"): info([M | 0x46], "Bound"),
            ("kwin", "Unbound"): info([], "Unbound"),
            ("kwin", "Cleared"): info([], "Cleared", defaults=[M | 0x47]),
            ("my-cmd.desktop", "_launch"): info([M | 0x4B], "My cmd", comp_name="My cmd"),
            ("org.kde.konsole.desktop", "_launch"): info([M | 0x54], "Konsole"),
        }
        d = kb.build_export(snap, host="h")
        self.assertEqual(sorted(r["action"] for r in d["shortcuts"] if r["component"] == "kwin"), ["Bound", "Cleared"])
        self.assertEqual(list(d["desktopFiles"]), ["my-cmd.desktop"])   # konsole's file isn't the user's
        self.assertEqual(kb.validate(json.loads(json.dumps(d))), d)

    def test_validate_rejects(self):
        for bad in ({}, {"format": "x"}, {"format": kb.FORMAT, "version": 99, "shortcuts": []},
                    {"format": kb.FORMAT, "version": 1, "shortcuts": [{"component": "kwin", "action": "a",
                                                                       "keys": ["Meta+A"]}]},
                    {"format": kb.FORMAT, "version": 1, "shortcuts": [{"component": "", "action": "a", "keys": []}]}):
            with self.assertRaises(kb.KeybindError):
                kb.validate(bad)


class Plan(Env):
    def test_your_list_wins_and_others_give_up_the_key(self):
        snap = {("kwin", "KrohnkiteFocusPrev"): info([M | COMMA], "Focus Previous"),
                ("kwin", "KrohnkiteFocusNext"): info([], "Focus Next"),
                ("plasmashell", "emoji"): info([M | S | COMMA, M | 0x2E], "Emoji", comp_name="Plasma")}
        data = export(row("kwin", "KrohnkiteFocusNext", [M | COMMA]),
                      row("kwin", "KrohnkiteFocusPrev", [M | S | COMMA, M | LT]))
        p = kb.plan_import(data, snap)
        ch = {c["key"][1]: c["new"] for c in p["changes"]}
        self.assertEqual(ch, {"KrohnkiteFocusNext": [M | COMMA], "KrohnkiteFocusPrev": [M | S | COMMA, M | LT]})
        self.assertEqual(len(p["freed"]), 1)
        f = p["freed"][0]
        self.assertEqual((f["key"], f["new"], f["lost"]), (("plasmashell", "emoji"), [M | 0x2E], [M | S | COMMA]))

    def test_unchanged_and_reordered_keys_are_no_change(self):
        snap = {("kwin", "Close"): info([A | 0x01000033, M | 0x51], "Close")}
        p = kb.plan_import(export(row("kwin", "Close", [M | 0x51, A | 0x01000033])), snap)
        self.assertEqual(p["changes"], [])
        self.assertEqual(p["freed"], [])

    def test_only_ashlar_takes_kwin_rows(self):
        snap = {("kwin", "A"): info([]), ("plasmashell", "B"): info([])}
        data = export(row("kwin", "A", [M | 0x41]), row("plasmashell", "B", [M | 0x42]))
        p = kb.plan_import(data, snap, only_ashlar=True)
        self.assertEqual([c["key"] for c in p["changes"]], [("kwin", "A")])
        self.assertEqual(p["inFile"], 1)
        self.assertEqual(len(kb.plan_import(data, snap)["changes"]), 2)

    def test_only_ashlar_still_frees_keys_held_outside_kwin(self):
        snap = {("kwin", "DynamicDesktop1"): info([]), ("plasmashell", "task1"): info([M | 0x31], "Task 1")}
        p = kb.plan_import(export(row("kwin", "DynamicDesktop1", [M | 0x31])), snap, only_ashlar=True)
        self.assertEqual([f["key"] for f in p["freed"]], [("plasmashell", "task1")])

    def test_missing_actions(self):
        snap = {("kwin", "X"): info([]), ("plasmashell", "Y"): info([])}
        data = export(row("kwin", "ScratchpadToggle", [M | 0x53]),          # script not loaded yet
                      row("plasmashell", "NewAction", [M | 0x4E]),          # component exists
                      row("kmix", "increase_volume", [0x01000072]),        # app not here
                      row("org.kde.dolphin.desktop", "_launch", [M | 0x45]),   # installed app
                      row("gone.desktop", "_launch", [M | 0x47]),          # not installed, not carried
                      row("mine.desktop", "_launch", [M | 0x4B]),          # carried custom command
                      desktop={"mine.desktop": "[Desktop Entry]\n"})
        p = kb.plan_import(data, snap, desktop_exists=lambda n: n == "org.kde.dolphin.desktop")
        self.assertEqual(sorted(p["register"]), sorted([("kwin", "ScratchpadToggle"), ("plasmashell", "NewAction"),
                                                       ("org.kde.dolphin.desktop", "_launch"),
                                                       ("mine.desktop", "_launch")]))
        self.assertEqual(sorted(s["component"] for s in p["skipped"]), ["gone.desktop", "kmix"])
        self.assertEqual(list(p["writeDesktop"]), ["mine.desktop"])

    def test_cleared_in_file_clears_here(self):
        snap = {("kwin", "Zoom"): info([M | 0x3D], "Zoom")}
        p = kb.plan_import(export(row("kwin", "Zoom", [], defaults=[M | 0x3D])), snap)
        self.assertEqual([(c["old"], c["new"]) for c in p["changes"]], [([M | 0x3D], [])])

    def test_double_booked_key_in_file_stays_on_both(self):
        snap = {("kwin", "A"): info([]), ("kwin", "B"): info([])}
        p = kb.plan_import(export(row("kwin", "A", [M | 0x2A]), row("kwin", "B", [M | 0x2A])), snap)
        self.assertEqual(sorted(c["key"][1] for c in p["changes"]), ["A", "B"])
        self.assertEqual(p["duplicates"][0]["key"], "Meta+*")


class Apply(Env):
    def snap(self):
        return {("kwin", "KrohnkiteFocusPrev"): info([M | COMMA], "Focus Previous"),
                ("kwin", "KrohnkiteFocusNext"): info([], "Focus Next"),
                ("kwin", "SwapA"): info([M | 0x41], "Swap A"),
                ("kwin", "SwapB"): info([M | 0x42], "Swap B"),
                ("plasmashell", "emoji"): info([M | S | COMMA], "Emoji", comp_name="Plasma")}

    def data(self):
        return export(row("kwin", "KrohnkiteFocusNext", [M | COMMA]),
                      row("kwin", "KrohnkiteFocusPrev", [M | S | COMMA]),
                      row("kwin", "SwapA", [M | 0x42]), row("kwin", "SwapB", [M | 0x41]),
                      row("kwin", "NotLoadedYet", [M | 0x4C]),
                      row("mine.desktop", "_launch", [M | 0x4B]),
                      desktop={"mine.desktop": "[Desktop Entry]\nName=Mine\n"})

    def test_import_then_idempotent_then_undo(self):
        fake = FakeAccel(self.snap(), desktop_files={"mine.desktop"})
        before = fake.snapshot()
        r = kb.do_import(None, accel=fake, data=self.data())
        self.assertTrue(r["ok"], r)
        now = fake.snapshot()
        self.assertEqual(now[("kwin", "KrohnkiteFocusNext")]["keys"], [M | COMMA])
        self.assertEqual(now[("kwin", "KrohnkiteFocusPrev")]["keys"], [M | S | COMMA])
        self.assertEqual(now[("plasmashell", "emoji")]["keys"], [])
        self.assertEqual((now[("kwin", "SwapA")]["keys"], now[("kwin", "SwapB")]["keys"]), ([M | 0x42], [M | 0x41]))
        self.assertEqual(now[("kwin", "NotLoadedYet")]["keys"], [M | 0x4C])
        self.assertEqual(now[("mine.desktop", "_launch")]["keys"], [M | 0x4B])
        self.assertTrue(Path(os.environ["XDG_DATA_HOME"], "applications", "mine.desktop").is_file())
        # keys are freed before they're handed out, and swaps are cleared first: no moment where
        # the fake (like kglobalaccel) would hold one key on two actions after a set
        sets = [c for c in fake.calls if c[0] == "set"]
        self.assertLess(sets.index(("set", ("plasmashell", "emoji"), ())),
                        sets.index(("set", ("kwin", "KrohnkiteFocusPrev"), (M | S | COMMA,))))
        # again: nothing to do, no new backup
        r2 = kb.do_import(None, accel=fake, data=self.data())
        self.assertEqual((r2["plan"]["changes"], r2["backup"]), ([], None))
        # the backup undoes it, including the action that didn't exist before
        r3 = kb.do_import(r["backup"], accel=fake)
        self.assertTrue(r3["ok"], r3)
        after = fake.snapshot()
        for key, v in before.items():
            self.assertEqual(sorted(after[key]["keys"]), sorted(v["keys"]), key)
        self.assertEqual(after[("kwin", "NotLoadedYet")]["keys"], [])

    def test_dry_run_changes_nothing(self):
        fake = FakeAccel(self.snap())
        r = kb.do_import(None, dry_run=True, accel=fake, data=self.data())
        self.assertTrue(r["plan"]["changes"])
        self.assertFalse([c for c in fake.calls if c[0] == "set"])
        self.assertFalse(backups := list(kb.backups_dir().glob("*.json")), backups)

    def test_a_key_that_doesnt_take_is_reported(self):
        fake = FakeAccel(self.snap())
        orig = fake.set_keys
        fake.set_keys = lambda aid, keys: None if aid[1] == "SwapA" and keys else orig(aid, keys)
        r = kb.do_import(None, accel=fake, data=self.data())
        self.assertFalse(r["ok"])
        self.assertIn("Swap A", r["failed"])

    def test_backups_are_pruned(self):
        kb.backups_dir().mkdir(parents=True)
        for i in range(15):
            (kb.backups_dir() / f"before-import-20260101-0000{i:02d}.json").write_text("{}")
        kb.prune_backups()
        self.assertEqual(len(list(kb.backups_dir().glob("*.json"))), kb.KEEP_BACKUPS)


class Pending(Env):
    def test_queue_then_apply_once(self):
        src = Path(self.tmp.name, "mine.json")
        src.write_text(json.dumps(export(row("kwin", "A", [M | 0x41]), row("plasmashell", "B", [M | 0x42]))))
        kb.queue(src, only_ashlar=True)
        self.assertTrue(kb.pending_file().is_file())
        fake = FakeAccel({("kwin", "A"): info([]), ("plasmashell", "B"): info([])})
        r = kb.apply_pending(accel_factory=lambda: fake, sleep=lambda s: None)
        self.assertTrue(r["ok"], r)
        self.assertEqual(fake.snap[("kwin", "A")]["keys"], [M | 0x41])
        self.assertEqual(fake.snap[("plasmashell", "B")]["keys"], [])          # --only-ashlar
        self.assertFalse(kb.pending_file().exists())
        self.assertEqual(len(list(kb.state_dir().glob("keybinds-applied-*.json"))), 1)
        self.assertTrue(kb.apply_pending(accel_factory=lambda: fake, sleep=lambda s: None).get("nothing"))

    def test_waits_for_kwin_then_gives_up_and_keeps_the_file(self):
        src = Path(self.tmp.name, "mine.json")
        src.write_text(json.dumps(export(row("kwin", "A", [M | 0x41]))))
        kb.queue(src)
        r = kb.apply_pending(wait=0, accel_factory=lambda: FakeAccel({}), sleep=lambda s: None)
        self.assertFalse(r["ok"])
        self.assertTrue(kb.pending_file().exists())

    def test_queue_rejects_a_bad_file(self):
        bad = Path(self.tmp.name, "bad.json")
        bad.write_text("{\"format\": \"other\"}")
        with self.assertRaises(kb.KeybindError):
            kb.queue(bad)
        self.assertFalse(kb.pending_file().exists())


if __name__ == "__main__":
    unittest.main()
