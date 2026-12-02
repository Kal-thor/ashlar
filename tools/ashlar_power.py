#!/usr/bin/env python3
"""Power menu (Meta+X): entries, settings and the D-Bus calls behind them.

The menu window (tools/power/powermenu.qml) only shows entries and reports the
one picked; the ashlar helper then calls run() here. Every action goes
through the session's own APIs so apps get the chance to save:

  lock       org.freedesktop.ScreenSaver.Lock            (KWin's screen locker)
  logout     org.kde.Shutdown.logout                     (ksmserver, no KDE prompt)
  reboot     org.kde.Shutdown.logoutAndReboot
  shutdown   org.kde.Shutdown.logoutAndShutdown
  suspend    logind Manager.Suspend(interactive=true)
  hibernate  logind Manager.Hibernate(true)              (shown only if CanHibernate)
  firmware   logind SetRebootToFirmwareSetup(true), then logoutAndReboot
                                                         (only if CanRebootToFirmwareSetup)

Settings, kwinrc [Script-ashlar-power-menu]:
  Entries           comma list of the ids above (default: all); Cancel is always shown
  Confirm           countdown (default) | confirm   for logout/reboot/firmware/shutdown
  CountdownSeconds  1-60, default 5
  ShowHints         show the number/letter keys next to each entry (default true)

Dry run: if ASHLAR_POWER_DRY_RUN=1 is in the helper's environment or the file
$XDG_RUNTIME_DIR/ashlar-power-dryrun exists, run() only logs the calls it
would make ("HYPRPOWER dry-run <id>: <call>") and the window shows TEST MODE.

CLI:
  ashlar_power.py --json             menu data the window would get
  ashlar_power.py --check-calls      check every call against live D-Bus introspection
  ashlar_power.py --dry-run ACTION   print the calls ACTION would make (never sends)
"""
import os
import sys
from collections import namedtuple
from xml.etree import ElementTree

Call = namedtuple("Call", "bus dest path iface member sig args")

LOGIND = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
SHUTDOWN = ("org.kde.Shutdown", "/Shutdown", "org.kde.Shutdown")


def ksm(member):
    return Call("session", *SHUTDOWN, member, "", ())


def logind(member):
    return Call("system", *LOGIND, member, "b", (True,))


# In menu order. "needs" is the logind Can* method that must say yes/challenge.
ACTIONS = {
    "lock": dict(label="Lock", icon="system-lock-screen", key="l", destructive=False, needs=None,
                 calls=[Call("session", "org.freedesktop.ScreenSaver", "/ScreenSaver",
                             "org.freedesktop.ScreenSaver", "Lock", "", ())]),
    "suspend": dict(label="Suspend", icon="system-suspend", key="s", destructive=False, needs="CanSuspend",
                    calls=[logind("Suspend")]),
    "hibernate": dict(label="Hibernate", icon="system-suspend-hibernate", key="h", destructive=False,
                      needs="CanHibernate", calls=[logind("Hibernate")]),
    "logout": dict(label="Log out", icon="system-log-out", key="o", destructive=True, needs=None,
                   calls=[ksm("logout")]),
    "reboot": dict(label="Reboot", icon="system-reboot", key="r", destructive=True, needs="CanReboot",
                   calls=[ksm("logoutAndReboot")]),
    "firmware": dict(label="Reboot to firmware setup (UEFI)", icon="cpu", key="f",
                     destructive=True, needs="CanRebootToFirmwareSetup",
                     calls=[logind("SetRebootToFirmwareSetup"), ksm("logoutAndReboot")]),
    "shutdown": dict(label="Shut down", icon="system-shutdown", key="p", destructive=True, needs="CanPowerOff",
                     calls=[ksm("logoutAndShutdown")]),
}
CANCEL = dict(id="cancel", label="Cancel", icon="dialog-cancel", key="c", destructive=False)
CAPABILITIES = sorted({a["needs"] for a in ACTIONS.values() if a["needs"]})
GROUP = "Script-ashlar-power-menu"
DEFAULT_ENTRIES = ",".join(ACTIONS)
DRY_RUN_FLAG = "ashlar-power-dryrun"


def parse_settings(raw: dict) -> dict:
    """raw: kwinrc [Script-ashlar-power-menu] values as strings (missing keys = defaults)."""
    entries = [e.strip() for e in str(raw.get("Entries", DEFAULT_ENTRIES)).split(",")]
    confirm = raw.get("Confirm", "countdown")
    try:
        seconds = min(60, max(1, int(raw.get("CountdownSeconds", 5))))
    except (TypeError, ValueError):
        seconds = 5
    return dict(entries=[e for e in entries if e in ACTIONS],
                # never "none": destructive actions always get a confirm step or a countdown
                confirm="confirm" if confirm == "confirm" else "countdown",
                seconds=seconds,
                hints=str(raw.get("ShowHints", "true")).lower() not in ("false", "0", "no"))


def menu(caps: dict, cfg: dict) -> list:
    out = []
    for id_, a in ACTIONS.items():
        if id_ not in cfg["entries"]:
            continue
        if a["needs"] and caps.get(a["needs"]) not in ("yes", "challenge"):
            continue
        out.append(dict(id=id_, label=a["label"], icon=a["icon"], key=a["key"], destructive=a["destructive"]))
    return out + [dict(CANCEL)]


def menu_data(caps: dict, cfg: dict, dry_run: bool, key_label: str) -> dict:
    return dict(entries=menu(caps, cfg), confirm=cfg["confirm"], seconds=cfg["seconds"], hints=cfg["hints"],
                dryRun=bool(dry_run), keyLabel=key_label)


def describe(c: Call) -> str:
    """The same call as a command line (what dry-run logs)."""
    if c.bus == "system":
        args = " ".join("true" if a is True else "false" if a is False else str(a) for a in c.args)
        return " ".join(x for x in ("busctl --system call", c.dest, c.path, c.iface, c.member, c.sig, args) if x)
    return f"qdbus6 {c.dest} {c.path} {c.iface}.{c.member}" + "".join(f" {a}" for a in c.args)


def dry_run_active(env=None, runtime=None) -> bool:
    env = os.environ if env is None else env
    runtime = runtime or env.get("XDG_RUNTIME_DIR", "/tmp")
    return env.get("ASHLAR_POWER_DRY_RUN", "") == "1" or os.path.exists(os.path.join(runtime, DRY_RUN_FLAG))


def run(action: str, allowed, dry_run: bool, send=None, log=print) -> bool:
    """Do ACTION if it was offered (allowed). dry_run only logs. False if refused/failed."""
    if action not in ACTIONS or action not in allowed:
        log(f"HYPRPOWER refused {action!r}")
        return False
    calls = ACTIONS[action]["calls"]
    if dry_run:
        for c in calls:
            log(f"HYPRPOWER dry-run {action}: {describe(c)}")
        return True
    log(f"HYPRPOWER {action}")
    send = send or dbus_send
    for c in calls:
        try:
            send(c)
        except Exception as e:  # polkit refused, service missing...
            log(f"HYPRPOWER {action} failed at {c.member}: {e}")
            return False
    return True


# ---- live D-Bus (jeepney; the helper's venv has it) ----

def _call(bus: str, dest: str, path: str, iface: str, member: str, sig: str = "", args=(), timeout=10):
    from jeepney import DBusAddress, MessageType, new_method_call
    from jeepney.io.blocking import open_dbus_connection
    with open_dbus_connection(bus=bus.upper()) as conn:
        msg = new_method_call(DBusAddress(path, bus_name=dest, interface=iface), member, sig or None, tuple(args))
        reply = conn.send_and_get_reply(msg, timeout=timeout)
        if reply.header.message_type == MessageType.error:
            raise RuntimeError(f"{reply.header.fields.get(4, 'error')}: {reply.body}")
        return reply.body


def dbus_send(c: Call):
    return _call(c.bus, c.dest, c.path, c.iface, c.member, c.sig, c.args)


def capabilities() -> dict:
    caps = {}
    for m in CAPABILITIES:
        try:
            caps[m] = _call("system", *LOGIND, m, timeout=3)[0]
        except Exception:
            caps[m] = "na"
    return caps


BUS = ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus")


class NotRunning(Exception):
    """The service is D-Bus activatable but not running; introspecting it would start it."""


def introspect(bus: str, dest: str, path: str) -> str:
    # Never auto-start a service just to look at it: calling org.kde.Shutdown
    # activates plasma-shutdown, which then stays registered and makes the next
    # real logout's greeter quit ("already registered"), so logout silently fails.
    if not _call(bus, *BUS, "NameHasOwner", "s", (dest,), timeout=3)[0]:
        activatable = dest in _call(bus, *BUS, "ListActivatableNames", timeout=3)[0]
        raise NotRunning("not running (activatable, not started)" if activatable else "not running and not activatable")
    return _call(bus, dest, path, "org.freedesktop.DBus.Introspectable", "Introspect", timeout=3)[0]


def call_matches(xml: str, c: Call) -> bool:
    """True if the introspection XML has c.iface.c.member taking exactly c.sig."""
    root = ElementTree.fromstring(xml)
    for iface in root.iter("interface"):
        if iface.get("name") != c.iface:
            continue
        for m in iface.iter("method"):
            if m.get("name") == c.member:
                sig = "".join(a.get("type", "") for a in m.iter("arg") if a.get("direction", "in") == "in")
                return sig == c.sig
    return False


def read_settings() -> dict:
    import subprocess
    raw = {}
    for key in ("Entries", "Confirm", "CountdownSeconds", "ShowHints"):
        r = subprocess.run(["kreadconfig6", "--file", "kwinrc", "--group", GROUP, "--key", key],
                           capture_output=True, text=True)
        if r.stdout.strip():
            raw[key] = r.stdout.strip()
    return parse_settings(raw)


def key_label() -> str:
    import subprocess
    r = subprocess.run(["kreadconfig6", "--file", "kglobalshortcutsrc", "--group", "kwin", "--key", "PowerMenu"],
                       capture_output=True, text=True)
    key = r.stdout.strip().split(",")[0]
    return "" if key == "none" else key.replace("\\t", " ")


def current_menu_data() -> dict:
    return menu_data(capabilities(), read_settings(), dry_run_active(), key_label())


def check_calls(log=print) -> bool:
    ok = True
    seen = {}
    for id_, a in ACTIONS.items():
        for c in a["calls"]:
            k = (c.bus, c.dest, c.path)
            if k not in seen:
                try:
                    seen[k] = introspect(*k)
                except NotRunning as e:
                    seen[k] = e
                    log(f"SKIP {c.bus} {c.dest}: {e}")
                except Exception as e:
                    seen[k] = None
                    log(f"FAIL {c.bus} {c.dest} {c.path}: {e}")
            if isinstance(seen[k], NotRunning):
                good = "activatable" in str(seen[k]) and "not activatable" not in str(seen[k])
                ok &= good
                log(f"{'SKIP' if good else 'FAIL'} {id_:9} {describe(c)}")
                continue
            good = seen[k] is not None and call_matches(seen[k], c)
            ok &= good
            log(f"{'OK  ' if good else 'FAIL'} {id_:9} {describe(c)}")
    return ok


def main(argv) -> int:
    import json
    if argv[1:2] == ["--json"]:
        print(json.dumps(current_menu_data(), indent=1))
        return 0
    if argv[1:2] == ["--check-calls"]:
        return 0 if check_calls() else 1
    if argv[1:2] == ["--dry-run"] and len(argv) == 3:
        return 0 if run(argv[2], list(ACTIONS), dry_run=True) else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
