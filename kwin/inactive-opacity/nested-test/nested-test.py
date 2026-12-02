#!/usr/bin/env python3
"""Real-KWin pixel test for the inactive transparency effect, in an ISOLATED nested
kwin_wayland --virtual (own XDG dirs, private D-Bus): never touches the live session.
usage: nested-test.py <new evidence dir>"""
import json, os, shlex, shutil, subprocess as sp, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.environ.get("IO_PKG") or os.path.dirname(HERE)
EVID = os.path.abspath(sys.argv[1])
os.makedirs(EVID, exist_ok=False)
client = os.path.join(EVID, "io-client")
sp.run(["g++", "-O1", "-fPIC", os.path.join(HERE, "client.cpp"), "-o", client,
        *sp.run(["pkg-config", "--cflags", "--libs", "Qt6Gui"], capture_output=True, text=True).stdout.split()],
       check=True)
dirs = {k: os.path.join(EVID, k) for k in ("config", "data", "state", "cache")}
for d in dirs.values():
    os.makedirs(d)
effect_dir = os.path.join(dirs["data"], "kwin/effects/ashlar_inactive_opacity")
shutil.copytree(PKG, effect_dir, ignore=shutil.ignore_patterns("nested-test", "test.cjs"))
open(os.path.join(dirs["config"], "kwinrc"), "w").write(
    "[ModifierOnlyShortcuts]\nMeta=\n[Plugins]\noverviewEnabled=false\nwindowviewEnabled=false\n"
    "ashlar_inactive_opacityEnabled=false\ndiminactiveEnabled=false\nslideEnabled=false\n"
    "[Effect-ashlar_inactive_opacity]\nOpacity=90\nFadeDuration=150\n")
env = {k: v for k, v in os.environ.items() if k not in (
    "WAYLAND_DISPLAY", "DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "KDE_FULL_SESSION", "XDG_SESSION_ID",
    "SESSION_MANAGER", "QT_PLUGIN_PATH", "XDG_ACTIVATION_TOKEN")}
env.update(XDG_CONFIG_HOME=dirs["config"], XDG_DATA_HOME=dirs["data"], XDG_STATE_HOME=dirs["state"],
           XDG_CACHE_HOME=dirs["cache"], XDG_CONFIG_DIRS="/etc/xdg", QT_FORCE_STDERR_LOGGING="1",
           KWIN_SKIP_CLOSE_ANIMATION="1")
log, res = os.path.join(EVID, "kwin.log"), os.path.join(EVID, "results.json")
cmd = ["dbus-run-session", "--", "kwin_wayland", "--virtual", "--width", "1280", "--height", "800",
       "--socket", f"iotest-{os.getpid()}", "--no-lockscreen", "--no-kactivities", "--no-global-shortcuts",
       "--exit-with-session", shlex.join([sys.executable, os.path.join(HERE, "driver.py"), client, EVID, res])]
with open(log, "w") as f:
    p = sp.run(cmd, env=env, stdout=f, stderr=sp.STDOUT, timeout=240)
out = json.load(open(res)) if os.path.exists(res) else [{"name": "no results", "ok": False, "detail": p.returncode}]
for r in out:
    print(("PASS " if r["ok"] else "FAIL ") + r["name"] + " :: " + json.dumps(r["detail"]))
with open(log, errors="replace") as f:
    print("effect log:", [l.strip() for l in f if "INACTIVEOPACITY" in l or "inactive_opacity" in l][:5])
ok = sum(r["ok"] for r in out)
print(f"SUMMARY {ok}/{len(out)} passed")
sys.exit(0 if ok == len(out) else 1)
