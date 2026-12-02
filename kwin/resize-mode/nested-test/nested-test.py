#!/usr/bin/env python3
"""Real-key test of the resize mode in an ISOLATED nested kwin_wayland --virtual.
Separate XDG dirs, private D-Bus, test plugin path; never touches the live session.
Reuses the fake-input driver from kwin/cursor-focus/nested-test.
Usage: nested-test.py <keymode build bin dir> <new evidence dir>"""
import os, subprocess as sp, sys, json, shlex
HERE = os.path.dirname(os.path.abspath(__file__))
CF = os.path.join(HERE, "../../cursor-focus/nested-test")
BIN, EVID = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
os.makedirs(EVID, exist_ok=False)
gen = os.path.join(EVID, "gen"); os.makedirs(gen)
xml = os.path.join(CF, "fake-input.xml")
sp.run(["wayland-scanner", "client-header", xml, os.path.join(gen, "fake-input-client.h")], check=True)
sp.run(["wayland-scanner", "private-code", xml, os.path.join(gen, "fake-input.c")], check=True)
FAKEIN = os.path.join(gen, "fakein")
sp.run(["cc", "-O1", "-I", gen, os.path.join(CF, "fakein.c"), os.path.join(gen, "fake-input.c"),
        "-o", FAKEIN, "-lwayland-client", "-lm"], check=True)

dirs = {k: os.path.join(EVID, k) for k in ("config", "data", "state", "cache")}
for d in dirs.values(): os.makedirs(d)
open(os.path.join(dirs["config"], "kwinrc"), "w").write(
    "[ModifierOnlyShortcuts]\nMeta=\n"
    "[Plugins]\noverviewEnabled=false\nwindowviewEnabled=false\nashlar_keymodeEnabled=true\n"
    "[Desktops]\nNumber=2\nRows=1\n"
    "[Script-ashlar-float-tools]\nResizeModeTimeout=2\n")
env = {k: v for k, v in os.environ.items() if k not in (
    "WAYLAND_DISPLAY", "DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "KDE_FULL_SESSION",
    "XDG_SESSION_ID", "SESSION_MANAGER", "QT_PLUGIN_PATH", "XDG_ACTIVATION_TOKEN")}
env.update(XDG_CONFIG_HOME=dirs["config"], XDG_DATA_HOME=dirs["data"], XDG_STATE_HOME=dirs["state"],
           XDG_CACHE_HOME=dirs["cache"], XDG_CONFIG_DIRS="/etc/xdg",
           QT_PLUGIN_PATH=BIN + ":/usr/lib/qt6/plugins", QT_FORCE_STDERR_LOGGING="1",
           KWIN_SKIP_CLOSE_ANIMATION="1", KM_FAKEIN=FAKEIN, KM_EVID=EVID)
log = os.path.join(EVID, "kwin.log"); res = os.path.join(EVID, "results.json")
cmd = ["dbus-run-session", "--", "kwin_wayland", "--virtual", "--width", "1280", "--height", "800",
       "--socket", f"kmtest-{os.getpid()}", "--no-lockscreen", "--no-kactivities",
       "--exit-with-session", shlex.join([sys.executable, os.path.join(HERE, "driver.py"), log, res])]
with open(log, "w") as f:
    p = sp.run(cmd, env=env, stdout=f, stderr=sp.STDOUT, timeout=240)
out = json.load(open(res)) if os.path.exists(res) else [{"name": "no results", "ok": False, "detail": p.returncode}]
for r in out: print(("PASS " if r["ok"] else "FAIL ") + r["name"] + " :: " + json.dumps(r["detail"]))
with open(log, errors="replace") as f:
    print("plugin log:", [l.strip()[-90:] for l in f if "ASHLAR_KEYMODE" in l][:12])
ok = sum(r["ok"] for r in out)
print(f"SUMMARY {ok}/{len(out)} passed")
sys.exit(0 if ok == len(out) else 1)
