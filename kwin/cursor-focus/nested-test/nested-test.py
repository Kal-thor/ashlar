#!/usr/bin/env python3
"""Run driver.py scenarios in an ISOLATED nested kwin_wayland --virtual.
Separate XDG dirs, private D-Bus, test plugin path; never touches the live session.
Usage: nested-test.py <build bin dir> <new evidence dir>
(fake-input.xml is from plasma-wayland-protocols, LGPL-2.1-or-later)"""
import os, subprocess as sp, sys, json, shlex
HERE = os.path.dirname(os.path.abspath(__file__))
BIN, EVID = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
os.makedirs(EVID, exist_ok=False)
# Build the fake-input driver (test only; talks to the NESTED compositor socket).
gen = os.path.join(EVID, "gen"); os.makedirs(gen)
xml = os.path.join(HERE, "fake-input.xml")
sp.run(["wayland-scanner", "client-header", xml, os.path.join(gen, "fake-input-client.h")], check=True)
sp.run(["wayland-scanner", "private-code", xml, os.path.join(gen, "fake-input.c")], check=True)
FAKEIN = os.path.join(gen, "fakein")
sp.run(["cc", "-O1", "-I", gen, os.path.join(HERE, "fakein.c"), os.path.join(gen, "fake-input.c"),
        "-o", FAKEIN, "-lwayland-client", "-lm"], check=True)

SCENARIOS = {
    "cursor": "[Plugins]\nashlar_cursorfocusEnabled=true\n[Windows]\nFocusPolicy=ClickToFocus\n",
    "hover": "[Plugins]\nashlar_cursorfocusEnabled=false\n[Windows]\nFocusPolicy=FocusFollowsMouse\nDelayFocusInterval=0\nAutoRaise=false\nNextFocusPrefersMouse=false\n",
    # Popup-aware hover (v3): plugin on, hover only, 150 ms delay.
    "popup": "[Plugins]\nashlar_cursorfocusEnabled=true\n[Windows]\nFocusPolicy=FocusFollowsMouse\nDelayFocusInterval=150\nAutoRaise=false\n"
             "[Effect-ashlar_cursorfocus]\nHoverFocus=true\nCursorFollowsFocus=false\nHoverSkipClasses=krunner\nHoverDebug=true\n",
    # Negative control: KDE's native FocusFollowsMouse closes the same popups.
    "native": "[Plugins]\nashlar_cursorfocusEnabled=false\n[Windows]\nFocusPolicy=FocusFollowsMouse\nDelayFocusInterval=150\nAutoRaise=false\n",
}
if os.environ.get("CF_SCENARIOS"):
    SCENARIOS = {k: v for k, v in SCENARIOS.items() if k in os.environ["CF_SCENARIOS"].split(",")}
COMMON = "[ModifierOnlyShortcuts]\nMeta=\n[Plugins]\noverviewEnabled=false\nwindowviewEnabled=false\n"
allres = {}
for name, kwinrc in SCENARIOS.items():
    root = os.path.join(EVID, name)
    dirs = {k: os.path.join(root, k) for k in ("config", "data", "state", "cache")}
    for d in dirs.values(): os.makedirs(d)
    open(os.path.join(dirs["config"], "kwinrc"), "w").write(kwinrc.replace("[Plugins]\n", COMMON))
    env = {k: v for k, v in os.environ.items() if k not in (
        "WAYLAND_DISPLAY", "DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "KDE_FULL_SESSION",
        "XDG_SESSION_ID", "SESSION_MANAGER", "QT_PLUGIN_PATH", "XDG_ACTIVATION_TOKEN")}
    env.update(XDG_CONFIG_HOME=dirs["config"], XDG_DATA_HOME=dirs["data"], XDG_STATE_HOME=dirs["state"],
               XDG_CACHE_HOME=dirs["cache"], XDG_CONFIG_DIRS="/etc/xdg",
               QT_PLUGIN_PATH=BIN + ":/usr/lib/qt6/plugins", QT_FORCE_STDERR_LOGGING="1",
               KWIN_SKIP_CLOSE_ANIMATION="1", CF_FAKEIN=FAKEIN)
    log = os.path.join(root, "kwin.log"); res = os.path.join(root, "results.json")
    cmd = ["dbus-run-session", "--", "kwin_wayland", "--virtual", "--width", "1280", "--height", "800",
           "--socket", f"cftest-{os.getpid()}-{name}", "--no-lockscreen", "--no-kactivities",
           "--exit-with-session", shlex.join([sys.executable, os.path.join(HERE, "driver.py"), name, log, res])]
    with open(log, "w") as f:
        p = sp.run(cmd, env=env, stdout=f, stderr=sp.STDOUT, timeout=180)
    out = json.load(open(res)) if os.path.exists(res) else [{"name": "no results", "ok": False, "detail": p.returncode}]
    allres[name] = out
    for r in out: print(("PASS " if r["ok"] else "FAIL ") + f"[{name}] " + r["name"] + " :: " + json.dumps(r["detail"]))
    with open(log, errors="replace") as f:
        loaded = [l.strip() for l in f if "ASHLAR_CURSORFOCUS" in l]
    print(f"[{name}] plugin log lines: {loaded}")
total = sum(len(v) for v in allres.values()); ok = sum(r["ok"] for v in allres.values() for r in v)
print(f"SUMMARY {ok}/{total} passed")
sys.exit(0 if ok == total else 1)
