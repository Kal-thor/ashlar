#!/usr/bin/env -S ${HOME}/.local/share/ashlar/venv/bin/python
"""Back up your global keyboard shortcuts and put them on another machine.

    ashlar-keybinds export FILE                 save every global shortcut (KDE, apps, Ashlar)
    ashlar-keybinds import FILE [--only-ashlar] [--dry-run] [--json]
    ashlar-keybinds queue FILE [--only-ashlar]  apply FILE at the next login (install.sh --keys)
    ashlar-keybinds apply-pending               what the login unit runs; no-op without a queued file

Import makes your list win: each shortcut in the file gets exactly the keys it has there,
and any other action holding one of those keys loses that key (it's listed). Shortcuts the
file doesn't mention are left alone. --only-ashlar takes only the window-manager keys from
the file (component "kwin": Ashlar's scripts, Krohnkite and KWin's own window/desktop keys).

Before an import changes anything, the current shortcuts are exported to
$XDG_STATE_HOME/ashlar/keybinds-backups/ (the last 10 are kept); importing that file undoes it.

Actions that don't exist yet (a KWin script that hasn't been loaded) are registered so they
keep the imported key when the script starts. App shortcuts for apps that aren't installed are
skipped. Custom commands (System Settings > Shortcuts > Add Command) live in a .desktop file
in ~/.local/share/applications; the export carries those files and an import recreates them
when they're missing.
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

FORMAT = "ashlar-keybinds"
VERSION = 1
ASHLAR_COMPONENT = "kwin"
KEEP_BACKUPS = 10

META, SHIFT, CTRL, ALT, KEYPAD = 0x10000000, 0x02000000, 0x04000000, 0x08000000, 0x20000000


class KeybindError(Exception):
    pass


# ---------------------------------------------------------------------------- paths

def data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")


def state_dir() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "ashlar"


def pending_file() -> Path:
    return state_dir() / "keybinds-pending.json"


def backups_dir() -> Path:
    return state_dir() / "keybinds-backups"


def find_desktop_file(name: str) -> Path | None:
    dirs = [str(data_home())] + (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    for d in dirs:
        if d and (Path(d) / "applications" / name).is_file():
            return Path(d) / "applications" / name
    return None


def user_desktop_file(name: str) -> Path | None:
    p = data_home() / "applications" / name
    return p if p.is_file() else None


# ---------------------------------------------------------------------------- key text

SPECIAL = {
    0x01000000: "Esc", 0x01000001: "Tab", 0x01000002: "Backtab", 0x01000003: "Backspace",
    0x01000004: "Return", 0x01000005: "Enter", 0x01000006: "Ins", 0x01000007: "Del",
    0x01000008: "Pause", 0x01000009: "Print", 0x01000010: "Home", 0x01000011: "End",
    0x01000012: "Left", 0x01000013: "Up", 0x01000014: "Right", 0x01000015: "Down",
    0x01000016: "PgUp", 0x01000017: "PgDown", 0x20: "Space",
}


def key_text(code: int) -> str:
    """Qt key code -> "Meta+Shift+Return" (for people reading the file; import uses the codes)."""
    key = code & ~(META | SHIFT | CTRL | ALT | KEYPAD)
    if key in SPECIAL:
        name = SPECIAL[key]
    elif 0x01000030 <= key <= 0x01000052:
        name = f"F{key - 0x01000030 + 1}"
    elif 0x20 < key < 0x7F:
        name = chr(key).upper()
    elif 0xA0 <= key <= 0xFF:
        name = chr(key)
    else:
        name = f"0x{key:x}"
    mods = [m for bit, m in ((META, "Meta"), (CTRL, "Ctrl"), (ALT, "Alt"), (SHIFT, "Shift")) if code & bit]
    return "+".join(mods + [name])


def keys_text(codes) -> str:
    return ", ".join(key_text(c) for c in codes) or "(none)"


# ---------------------------------------------------------------------------- kglobalaccel

class Accel:
    """KDE's global shortcut service over D-Bus (jeepney)."""

    def __init__(self):
        from jeepney import DBusAddress, new_method_call  # noqa: F401 (imported for the methods)
        from jeepney.io.blocking import open_dbus_connection
        self._new = new_method_call
        self._addr = DBusAddress
        try:
            self.conn = open_dbus_connection(bus="SESSION")
        except Exception as e:  # noqa: BLE001
            raise KeybindError(f"no session D-Bus: {e}")
        self.accel = DBusAddress("/kglobalaccel", bus_name="org.kde.kglobalaccel", interface="org.kde.KGlobalAccel")

    def _call(self, addr, method, sig=None, *args):
        from jeepney.wrappers import DBusErrorResponse
        msg = self._new(addr, method, sig, args) if sig else self._new(addr, method)
        try:
            reply = self.conn.send_and_get_reply(msg, timeout=10)
        except DBusErrorResponse as e:
            raise KeybindError(f"kglobalaccel {method}: {e}")
        if reply.header.message_type.name == "error":
            raise KeybindError(f"kglobalaccel {method}: {reply.body[0] if reply.body else 'error'}")
        return reply.body

    def available(self) -> bool:
        dbus = self._addr("/org/freedesktop/DBus", bus_name="org.freedesktop.DBus", interface="org.freedesktop.DBus")
        try:
            return bool(self._call(dbus, "NameHasOwner", "s", "org.kde.kglobalaccel")[0])
        except KeybindError:
            return False

    def snapshot(self) -> dict:
        """{(component, action): {"componentName", "name", "keys": [...], "defaults": [...]}}"""
        out = {}
        for path in self._call(self.accel, "allComponents")[0]:
            comp = self._addr(path, bus_name="org.kde.kglobalaccel", interface="org.kde.kglobalaccel.Component")
            for info in self._call(comp, "allShortcutInfos")[0]:
                action, friendly, component, comp_friendly = info[0], info[1], info[2], info[3]
                out[(component, action)] = {"componentName": comp_friendly, "name": friendly,
                                            "keys": [int(k) for k in info[6] if k],
                                            "defaults": [int(k) for k in info[7] if k]}
        return out

    def register(self, aid: list):
        self._call(self.accel, "doRegister", "as", aid)

    def set_keys(self, aid: list, keys: list):
        self._call(self.accel, "setForeignShortcut", "asai", aid, list(keys))

    def close(self):
        try:
            self.conn.close()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------- export

def build_export(snap: dict, host: str | None = None) -> dict:
    """Every action that has keys or differs from its default, plus the user's own command .desktop files."""
    rows, commands = [], {}
    for (comp, action), v in sorted(snap.items()):
        if not v["keys"] and v["keys"] == v["defaults"]:
            continue
        rows.append({"component": comp, "componentName": v["componentName"], "action": action,
                     "name": v["name"], "keys": v["keys"], "keysText": [key_text(k) for k in v["keys"]],
                     "defaults": v["defaults"]})
        if comp.endswith(".desktop") and comp not in commands:
            f = user_desktop_file(comp)
            if f:
                try:
                    commands[comp] = f.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    pass
    return {"format": FORMAT, "version": VERSION, "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "host": host if host is not None else socket.gethostname(),
            "shortcuts": rows, "desktopFiles": commands}


def write_json(path: Path, data: dict):
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".new")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def load_export(path) -> dict:
    try:
        data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise KeybindError(f"{path}: no such file")
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise KeybindError(f"{path}: not a keybinds file ({e})")
    return validate(data, str(path))


def validate(data, where="file") -> dict:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise KeybindError(f"{where}: not an Ashlar keybinds export (made with ashlar-keybinds export)")
    if not isinstance(data.get("version"), int) or data["version"] > VERSION:
        raise KeybindError(f"{where}: made by a newer Ashlar (format version {data.get('version')}); update Ashlar first")
    rows = data.get("shortcuts")
    if not isinstance(rows, list):
        raise KeybindError(f"{where}: has no shortcut list")
    for i, r in enumerate(rows):
        if (not isinstance(r, dict) or not isinstance(r.get("component"), str) or not r["component"]
                or not isinstance(r.get("action"), str) or not r["action"]
                or not isinstance(r.get("keys"), list) or not all(isinstance(k, int) and k > 0 for k in r["keys"])):
            raise KeybindError(f"{where}: shortcut #{i + 1} is malformed")
    if not isinstance(data.get("desktopFiles", {}), dict):
        raise KeybindError(f"{where}: desktopFiles is malformed")
    return data


# ---------------------------------------------------------------------------- import plan

def same_keys(a, b) -> bool:
    """kglobalaccel keeps its own order for an action's keys, so compare them as sets."""
    return sorted(a or []) == sorted(b or [])


def aid_of(key, info) -> list:
    comp, action = key
    return [comp, action, info.get("componentName") or comp, info.get("name") or action]


def plan_import(data: dict, snap: dict, only_ashlar: bool = False, desktop_exists=None) -> dict:
    """Pure planning: what changes, what gets registered, what is skipped. No D-Bus.

    desktop_exists(name) -> bool says whether an app's .desktop file is on this machine.
    """
    desktop_exists = desktop_exists or (lambda name: find_desktop_file(name) is not None)
    components = {c for c, _ in snap}
    carried = data.get("desktopFiles") or {}
    wanted, skipped, register, write_desktop = {}, [], [], {}
    claimed = {}
    for r in data["shortcuts"]:
        key = (r["component"], r["action"])
        if only_ashlar and key[0] != ASHLAR_COMPONENT:
            continue
        info = {"componentName": r.get("componentName") or key[0], "name": r.get("name") or key[1]}
        if key in wanted:
            continue
        if key not in snap:
            comp = key[0]
            if comp.endswith(".desktop"):
                if desktop_exists(comp):
                    register.append(key)
                elif comp in carried:
                    write_desktop[comp] = carried[comp]
                    register.append(key)
                else:
                    skipped.append({"component": comp, "action": key[1], "name": info["name"],
                                    "why": "app not installed here"})
                    continue
            elif comp == ASHLAR_COMPONENT or comp in components:
                register.append(key)
            else:
                skipped.append({"component": comp, "action": key[1], "name": info["name"],
                                "why": "not on this machine"})
                continue
        # A key on two actions in the file was on both on the old machine too (kglobalaccel
        # allows that); both keep it, as they had it, and it's reported.
        keys = []
        for k in r["keys"]:
            if k in keys:
                continue
            keys.append(k)
            claimed.setdefault(k, []).append(key)
        wanted[key] = {"info": info, "keys": keys}

    changes, freed = [], []
    for key, w in wanted.items():
        old = snap.get(key, {}).get("keys", [])
        if not same_keys(old, w["keys"]):
            changes.append({"key": key, "aid": aid_of(key, {**w["info"], **snap.get(key, {})}),
                            "old": old, "new": w["keys"]})
    for key, v in snap.items():
        if key in wanted:
            continue
        lost = [k for k in v["keys"] if k in claimed]
        if lost:
            freed.append({"key": key, "aid": aid_of(key, v), "old": v["keys"],
                          "new": [k for k in v["keys"] if k not in claimed], "lost": lost,
                          "takenBy": [wanted[claimed[k][0]]["info"]["name"] for k in lost]})
    duplicate = [{"key": key_text(k), "actions": [wanted[o]["info"]["name"] for o in owners]}
                 for k, owners in claimed.items() if len(owners) > 1]
    return {"changes": changes, "freed": freed, "register": register, "skipped": skipped,
            "writeDesktop": write_desktop, "duplicates": duplicate,
            "inFile": sum(1 for r in data["shortcuts"] if not only_ashlar or r["component"] == ASHLAR_COMPONENT)}


def plan_summary(plan: dict) -> dict:
    """JSON-friendly view of a plan (for --json and the settings page)."""
    def row(c):
        return {"component": c["key"][0], "action": c["key"][1], "name": c["aid"][3],
                "old": keys_text(c["old"]), "new": keys_text(c["new"])}
    return {"inFile": plan["inFile"], "changes": [row(c) for c in plan["changes"]],
            "freed": [{**row(f), "lost": keys_text(f["lost"]), "takenBy": f["takenBy"]} for f in plan["freed"]],
            "registered": len(plan["register"]), "skipped": plan["skipped"],
            "desktopFiles": sorted(plan["writeDesktop"]), "duplicates": plan["duplicates"]}


# ---------------------------------------------------------------------------- import apply

def prune_backups(keep=KEEP_BACKUPS):
    files = sorted(backups_dir().glob("before-import-*.json"))
    for f in files[:-keep] if keep else files:
        try:
            f.unlink()
        except OSError:
            pass


def apply_plan(accel, plan: dict, snap: dict) -> dict:
    """Back up, then: write missing command files, register missing actions, free keys, set yours."""
    backup = None
    if plan["changes"] or plan["freed"]:
        backups_dir().mkdir(parents=True, exist_ok=True)
        backup = backups_dir() / time.strftime("before-import-%Y%m%d-%H%M%S.json")
        n = 1
        while backup.exists():
            backup = backups_dir() / time.strftime(f"before-import-%Y%m%d-%H%M%S-{n}.json")
            n += 1
        undo = build_export(snap)
        # Actions this import gives keys to but that had none (or didn't exist yet) aren't in a
        # plain export; list them with no keys so importing the backup really undoes the import.
        listed = {(r["component"], r["action"]) for r in undo["shortcuts"]}
        for c in plan["changes"]:
            if c["key"] not in listed:
                undo["shortcuts"].append({"component": c["key"][0], "componentName": c["aid"][2],
                                          "action": c["key"][1], "name": c["aid"][3], "keys": [],
                                          "keysText": [], "defaults": snap.get(c["key"], {}).get("defaults", [])})
        write_json(backup, undo)
        prune_backups()
    if plan["writeDesktop"]:
        apps = data_home() / "applications"
        apps.mkdir(parents=True, exist_ok=True)
        for name, text in plan["writeDesktop"].items():
            dst = apps / name
            if not dst.exists() and "/" not in name and name.endswith(".desktop"):
                dst.write_text(text, encoding="utf-8")
        if shutil.which("kbuildsycoca6"):
            subprocess.run(["kbuildsycoca6"], capture_output=True, timeout=60)
    by_key = {c["key"]: c for c in plan["changes"]}
    for key in plan["register"]:
        accel.register(by_key[key]["aid"] if key in by_key else [key[0], key[1], key[0], key[1]])
    # kglobalaccel lets two actions hold one key when set from outside, so free the keys first,
    # then clear every action that changes (a swap between two of yours can't collide), then set.
    for f in plan["freed"]:
        accel.set_keys(f["aid"], f["new"])
    for c in plan["changes"]:
        if c["old"]:
            accel.set_keys(c["aid"], [])
    for c in plan["changes"]:
        if c["new"]:
            accel.set_keys(c["aid"], c["new"])
    after = accel.snapshot()
    failed = [c["aid"][3] for c in plan["changes"] if not same_keys(after.get(c["key"], {}).get("keys"), c["new"])]
    failed += [f["aid"][3] for f in plan["freed"] if not same_keys(after.get(f["key"], {}).get("keys"), f["new"])]
    return {"backup": str(backup) if backup else None, "failed": failed}


def do_import(path, only_ashlar=False, dry_run=False, accel=None, data=None) -> dict:
    data = data if data is not None else load_export(path)
    own = accel is None
    accel = accel or Accel()
    try:
        snap = accel.snapshot()
        plan = plan_import(data, snap, only_ashlar)
        result = {"ok": True, "dryRun": dry_run, "scope": "ashlar" if only_ashlar else "all",
                  "plan": plan_summary(plan), "backup": None, "failed": []}
        if not dry_run:
            res = apply_plan(accel, plan, snap)
            result.update(res)
            result["ok"] = not res["failed"]
            if res["failed"]:
                result["error"] = "these didn't take: " + ", ".join(res["failed"])
        return result
    finally:
        if own:
            accel.close()


# ---------------------------------------------------------------------------- queue / pending

def queue(path, only_ashlar=False) -> Path:
    data = load_export(path)
    state_dir().mkdir(parents=True, exist_ok=True)
    write_json(pending_file(), {"scope": "ashlar" if only_ashlar else "all", "source": str(Path(path).resolve()),
                                "queued": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "data": data})
    return pending_file()


def notify(summary, body):
    if shutil.which("notify-send"):
        try:   # no notification server (a bare session) must not fail the import
            subprocess.run(["notify-send", "-a", "Ashlar", "-i", "preferences-desktop-keyboard-shortcut",
                            summary, body], capture_output=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            pass


def apply_pending(wait=60.0, settle=4.0, accel_factory=None, sleep=time.sleep) -> dict:
    pf = pending_file()
    if not pf.is_file():
        return {"ok": True, "nothing": True}
    try:
        queued = json.loads(pf.read_text(encoding="utf-8"))
        data = validate(queued.get("data"), str(pf))
    except (OSError, ValueError, KeybindError) as e:
        bad = pf.with_name("keybinds-pending.invalid.json")
        os.replace(pf, bad)
        notify("Ashlar: keybinds not imported", f"The queued file was unreadable ({e}); moved to {bad}.")
        return {"ok": False, "error": str(e)}
    accel = None
    deadline = time.monotonic() + wait
    while True:
        try:
            accel = (accel_factory or Accel)()
            if accel.available() and any(c == ASHLAR_COMPONENT for c, _ in accel.snapshot()):
                break
        except KeybindError:
            pass
        if accel:
            accel.close()
            accel = None
        if time.monotonic() >= deadline:
            return {"ok": False, "error": "KDE's shortcut service didn't come up; will try again at the next login"}
        sleep(1.0)
    sleep(settle)   # let the KWin scripts that start at login register their own actions first
    try:
        result = do_import(None, queued.get("scope") == "ashlar", accel=accel, data=data)
    finally:
        accel.close()
    if result["ok"]:
        done = pf.with_name(time.strftime("keybinds-applied-%Y%m%d-%H%M%S.json"))
        os.replace(pf, done)
        p = result["plan"]
        notify("Ashlar: your keybinds are in",
               f"{len(p['changes'])} shortcut(s) set, {len(p['freed'])} other action(s) gave up a key"
               + (f", {len(p['skipped'])} skipped (apps not installed)" if p["skipped"] else "")
               + (f". Undo: ashlar-keybinds import {result['backup']}" if result.get("backup") else "."))
    else:
        notify("Ashlar: some keybinds didn't take", result.get("error", ""))
    return result


# ---------------------------------------------------------------------------- CLI

def print_plan(result):
    p = result["plan"]
    scope = "only Ashlar's keys" if result["scope"] == "ashlar" else "every shortcut in the file"
    print(f"{p['inFile']} shortcut(s) in the file ({scope}); "
          f"{len(p['changes'])} change(s){' would be made' if result['dryRun'] else ''}.")
    for c in p["changes"]:
        print(f"  {c['name']}: {c['old']} -> {c['new']}")
    for f in p["freed"]:
        print(f"  {f['name']} gives up {f['lost']} (now: {f['new']}) to {', '.join(f['takenBy'])}")
    for s in p["skipped"]:
        print(f"  skipped {s['name']} ({s['component']}): {s['why']}")
    for d in p["duplicates"]:
        print(f"  note: {d['key']} is on {len(d['actions'])} actions in the file "
              f"({', '.join(d['actions'])}); each keeps it, as before")
    for name in p["desktopFiles"]:
        print(f"  recreated custom command {name}")
    if result.get("backup"):
        print(f"Your previous shortcuts: {result['backup']} (import it to undo)")
    if result.get("failed"):
        print("Didn't take: " + ", ".join(result["failed"]), file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ashlar-keybinds", description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--json", action="store_true", help="print one JSON object (for the settings page)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export", help="save every global shortcut to FILE")
    e.add_argument("file")
    i = sub.add_parser("import", help="make the shortcuts in FILE win")
    i.add_argument("file")
    i.add_argument("--only-ashlar", action="store_true", help="only the window-manager keys (component kwin)")
    i.add_argument("--dry-run", "-n", action="store_true", help="show what would change")
    q = sub.add_parser("queue", help="apply FILE at the next login")
    q.add_argument("file")
    q.add_argument("--only-ashlar", action="store_true")
    sub.add_parser("apply-pending", help="apply a queued file (run by ashlar-keybinds-pending.service)")
    for p in (e, i, q):
        p.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    a = ap.parse_args(argv)

    def emit(obj, text_fn):
        if a.json:
            print(json.dumps(obj, ensure_ascii=False))
        else:
            text_fn()

    try:
        if a.cmd == "export":
            accel = Accel()
            try:
                data = build_export(accel.snapshot())
            finally:
                accel.close()
            write_json(Path(a.file), data)
            n, d = len(data["shortcuts"]), len(data["desktopFiles"])
            emit({"ok": True, "file": str(Path(a.file).expanduser().resolve()), "shortcuts": n, "desktopFiles": d},
                 lambda: print(f"Saved {n} shortcut(s){f' and {d} custom command(s)' if d else ''} to {a.file}"))
            return 0
        if a.cmd == "import":
            r = do_import(a.file, a.only_ashlar, a.dry_run)
            emit(r, lambda: print_plan(r))
            return 0 if r["ok"] else 1
        if a.cmd == "queue":
            pf = queue(a.file, a.only_ashlar)
            emit({"ok": True, "pending": str(pf)},
                 lambda: print(f"Queued: applied at the next login ({pf})"))
            return 0
        if a.cmd == "apply-pending":
            r = apply_pending()
            emit(r, lambda: print("nothing queued" if r.get("nothing") else
                                  ("applied" if r["ok"] else f"failed: {r.get('error')}")))
            return 0 if r["ok"] else 1
    except KeybindError as err:
        emit({"ok": False, "error": str(err)}, lambda: print(f"ashlar-keybinds: {err}", file=sys.stderr))
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
