#!/usr/bin/env python3
"""Guarded live test for kwin/overlay-fade (ashlar_overlay_fade).

    ~/.local/share/ashlar/venv/bin/python kwin/overlay-fade/live-test.py [--power]

Polls KWin's D-Bus `activeEffects` every ~3 ms while opening and closing each overlay with
invokeShortcut, and checks that `scale` never animates them while `ashlar_overlay_fade` does.
Then opens a test Konsole on a spare desktop (DynamicDesktop5) and checks that Scale still animates
a normal window. Refuses a locked screen; every wait has a timeout; kills only PIDs it started;
puts you back on your desktop and removes the kwinrc [Tiling][<uuid>] groups the test adds.

--power also tests the power menu, ONLY if a dry-run helper owns io.github.kal_thor.Ashlar.Helper
(tools/power/live-test/guard.sh with POWER_HELPER_PID_FILE set; see docs/POWER-MENU.md).

--presets repeats the overlay checks under the menu animation presets Pop and None (keys in
[Effect-ashlar_overlay_fade], restored exactly afterwards: absent stays absent). With None the
effect still claims the overlays (so Scale never runs) but plays no fade. Curves per preset:
tools/overlay/live-test.py.
"""
import os, re, subprocess, sys, time
from pathlib import Path
from jeepney import DBusAddress, new_method_call
from jeepney.io.blocking import open_dbus_connection

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
RT = os.environ["XDG_RUNTIME_DIR"]
KWINRC = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "kwinrc"
PIDS = {"ThemePicker": "ashlar-themepicker.pid", "ShowCheatSheet": "ashlar-cheatsheet.pid",
        "SetupPicker": "ashlar-setups.pid", "PowerMenu": "ashlar-power.pid"}

conn = open_dbus_connection(bus="SESSION")
PROPS = lambda path, svc="org.kde.KWin": DBusAddress(path, bus_name=svc, interface="org.freedesktop.DBus.Properties")
EFFECTS = DBusAddress("/Effects", bus_name="org.kde.KWin", interface="org.kde.kwin.Effects")
GA = DBusAddress("/component/kwin", bus_name="org.kde.kglobalaccel", interface="org.kde.kglobalaccel.Component")
SS = DBusAddress("/ScreenSaver", bus_name="org.freedesktop.ScreenSaver", interface="org.freedesktop.ScreenSaver")
results = []


def call(addr, meth, sig=None, *args):
    return conn.send_and_get_reply(new_method_call(addr, meth, sig, args), timeout=5).body


def prop(path, iface, name):
    return call(PROPS(path), "Get", "ss", iface, name)[0][1]


def locked():
    return bool(call(SS, "GetActive")[0])


def active():
    return set(prop("/Effects", "org.kde.kwin.Effects", "activeEffects"))


def watch(ms):
    """Effects seen animating within ms; time (ms) each first appeared."""
    seen, t0, end = {}, time.monotonic(), time.monotonic() + ms / 1000
    while time.monotonic() < end:
        for e in active() & {"scale", "ashlar_overlay_fade"}:
            seen.setdefault(e, int((time.monotonic() - t0) * 1000))
        time.sleep(0.003)
    return seen


def check(name, ok, detail=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""), flush=True)


def pid_of(sc):
    try:
        p = int(open(os.path.join(RT, PIDS[sc])).read())
        return p if os.path.exists(f"/proc/{p}") else 0
    except (OSError, ValueError):
        return 0


MENU_KEYS = ("MenuAnimation", "MenuSpeed")


def menu_keys():
    m = re.search(r"^\[Effect-ashlar_overlay_fade\]\n((?:[^\[\n].*\n?)*)", KWINRC.read_text(), re.M)
    return dict(re.findall(r"^([^=\n]+)=(.*)$", m.group(1), re.M)) if m else {}


def set_menu_keys(values):
    for k in MENU_KEYS:
        v = values.get(k)
        subprocess.run(["kwriteconfig6", "--file", "kwinrc", "--group", "Effect-ashlar_overlay_fade", "--key", k]
                       + (["--delete"] if v is None else [v]), timeout=10, check=True)
    call(EFFECTS, "reconfigureEffect", "s", "ashlar_overlay_fade")


def overlay(sc, open_ms, expect_fade=True):
    if pid_of(sc):
        print(f"SKIP {sc}: already open"); return
    call(GA, "invokeShortcut", "s", sc)
    seen = watch(open_ms)
    p = pid_of(sc)
    check(f"{sc} open: no Scale", "scale" not in seen, str(seen))
    check(f"{sc} open: overlay fade {'ran' if expect_fade else 'stayed out (None)'}",
          ("ashlar_overlay_fade" in seen) == expect_fade, str(seen))
    if not p:
        check(f"{sc} window process found", False); return
    call(GA, "invokeShortcut", "s", sc)                     # toggle closes it
    seen = watch(700)
    check(f"{sc} close: no Scale", "scale" not in seen, str(seen))
    check(f"{sc} close: overlay fade {'ran' if expect_fade else 'stayed out (None)'}",
          ("ashlar_overlay_fade" in seen) == expect_fade, str(seen))
    end = time.monotonic() + 3
    while time.monotonic() < end and os.path.exists(f"/proc/{p}"):
        time.sleep(0.05)
    if os.path.exists(f"/proc/{p}"):
        os.kill(p, 15)


def tiling_groups():
    return set(re.findall(r"^\[Tiling\]\[([^\]]+)\]", KWINRC.read_text(), re.M))


def drop_tiling_groups(uuids):
    text = KWINRC.read_text()
    for u in uuids:                                           # every [Tiling][u]... group, keys deleted one by one
        for m in re.finditer(r"^\[Tiling\]\[" + re.escape(u) + r"\]((?:\[[^\]]+\])*)\n((?:[^\[\n].*\n?)*)", text, re.M):
            groups = ["Tiling", u] + re.findall(r"\[([^\]]+)\]", m.group(1))
            for key in re.findall(r"^([^=\n]+)=", m.group(2), re.M):
                args = ["kwriteconfig6", "--file", "kwinrc"]
                for g in groups:
                    args += ["--group", g]
                subprocess.run(args + ["--key", key, "--delete"], timeout=10)


def konsole_scale():
    vdm = "/VirtualDesktopManager"
    home = prop(vdm, "org.kde.KWin.VirtualDesktopManager", "current")
    before = tiling_groups()
    proc = None
    try:
        call(GA, "invokeShortcut", "s", "DynamicDesktop5")
        time.sleep(0.6)
        if prop(vdm, "org.kde.KWin.VirtualDesktopManager", "current") == home:
            check("switched to spare desktop", False); return
        proc = subprocess.Popen(["konsole", "--separate", "--hide-menubar", "--hide-tabbar", "-p",
                                 "tabtitle=overlayfade-test", "-e", "sleep", "60"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        seen = watch(4000)
        check("normal window (Konsole) open: Scale still animates", "scale" in seen, str(seen))
        check("normal window open: overlay fade not involved", "ashlar_overlay_fade" not in seen, str(seen))
        proc.terminate()
        seen = watch(1200)
        check("normal window close: Scale still animates", "scale" in seen, str(seen))
        proc.wait(timeout=5)
        proc = None
    finally:
        if proc and proc.poll() is None:
            proc.kill()
        call(PROPS(vdm), "Set", "ssv", "org.kde.KWin.VirtualDesktopManager", "current", ("s", home))
        time.sleep(0.5)
        added = tiling_groups() - before
        if added:
            drop_tiling_groups(added)
        print(f"back on desktop {home}; removed {len(added)} [Tiling] group(s)")


def main():
    if locked():
        print("Screen is locked: not testing (unlock and run again)."); return 3
    if not call(EFFECTS, "isEffectLoaded", "s", "ashlar_overlay_fade")[0]:
        print("ashlar_overlay_fade is not loaded"); return 2
    for sc in ("ThemePicker", "ShowCheatSheet", "SetupPicker"):
        if locked():
            print("Screen locked mid-test: stop."); return 3
        overlay(sc, 2500)
        time.sleep(0.8)
    if "--power" in sys.argv:
        g = subprocess.run(["sh", "-c", f'. "{PROJECT}/tools/power/live-test/guard.sh"'], capture_output=True,
                           text=True, timeout=15)
        print(g.stdout.strip())
        if g.returncode == 0 and "GUARD ok" in g.stdout:
            overlay("PowerMenu", 3000)
        else:
            print("SKIP PowerMenu: no dry-run helper (see docs/POWER-MENU.md)")
    if "--presets" in sys.argv:
        orig = menu_keys()
        try:
            for preset, fade in (("pop", True), ("none", False)):
                set_menu_keys({"MenuAnimation": preset, "MenuSpeed": "normal"})
                print(f"--- menu animation {preset}")
                for sc in ("ThemePicker", "ShowCheatSheet", "SetupPicker"):
                    if locked():
                        print("Screen locked mid-test: stop."); return 3
                    overlay(sc, 2500, expect_fade=fade)
                    time.sleep(0.8)
        finally:
            set_menu_keys({k: orig.get(k) for k in MENU_KEYS})
            print("menu animation keys restored" if menu_keys() == orig else "menu animation keys DIFFER")
    if locked():
        print("Screen locked mid-test: stop."); return 3
    konsole_scale()
    print(f"{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


sys.exit(main())
