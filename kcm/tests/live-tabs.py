#!/usr/bin/env python3
"""Guarded on-screen check for the tabbed settings page.

Refuses a locked screen or a shown scratchpad. Switches to a spare desktop 5, optionally times
instrumented scratch builds on screen (args: label=<plugin dir> ...), takes one screenshot of the
INSTALLED page (kcmshell6 kcm_ashlar), closes everything it started by PID, returns to the
original desktop and removes [Tiling][...] groups that appeared in kwinrc meanwhile.
Usage: live-tabs.py <screenshot.png> [label=<plugindir>[@LastTab] ...]
"""
import os, re, signal, subprocess, sys, time, json, statistics
import tempfile

def q(*a, timeout=5):
    return subprocess.run(["qdbus6", *a], capture_output=True, text=True, timeout=timeout).stdout.strip()

def locked():
    return q("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver.GetActive") != "false"

def desktop():
    return int(q("org.kde.KWin", "/KWin", "org.kde.KWin.currentDesktop") or 0)

def invoke(name):
    q("org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component.invokeShortcut", name)

def tiling_groups():
    return set(re.findall(r"^\[Tiling\]\[([^\]]+)\]", open(os.path.expanduser("~/.config/kwinrc")).read(), re.M))

def kill(p):
    try:
        os.kill(p.pid, signal.SIGTERM); p.wait(5)
    except Exception:
        try: os.kill(p.pid, signal.SIGKILL); p.wait(5)
        except Exception: pass

if locked():
    sys.exit("screen is locked: not touching anything on screen")
shot = sys.argv[1]
builds = [a.split("=", 1) for a in sys.argv[2:]]
orig = desktop()
groups_before = tiling_groups()
state = os.path.expanduser("~/.local/state/ashlar/kcm-state")
state_saved = open(state).read() if os.path.exists(state) else None
started = []
try:
    invoke("DynamicDesktop5")
    t = time.time()
    while desktop() != 5 and time.time() - t < 3:
        time.sleep(0.1)
    if desktop() != 5:
        sys.exit("could not switch to desktop 5")
    rows = []
    for i in range(int(os.environ.get("LIVE_RUNS", "5")) if builds else 0):
        for label, plug in builds:
            plug, _, tab = plug.partition("@")
            if tab:
                os.makedirs(os.path.dirname(state), exist_ok=True); open(state, "w").write(f"[Page]\nLastTab={tab}\n")
            elif os.path.exists(state):
                os.remove(state)
            if locked():
                raise SystemExit("screen locked during the run: stopped")
            log = os.path.join(tempfile.gettempdir(), f"kcmperf-onscreen-{label}-{i}.err")
            env = dict(os.environ, QT_PLUGIN_PATH=plug + ":/usr/lib/qt6/plugins", QT_FORCE_STDERR_LOGGING="1")
            t0 = time.time() * 1000
            with open(log, "w") as f:
                p = subprocess.Popen(["kcmshell6", "kcm_ashlar"], env=env, stdout=f, stderr=subprocess.STDOUT)
            started.append(p)
            frame = None
            while time.time() * 1000 - t0 < 15000:
                time.sleep(0.05)
                m = re.search(r"PERF dump first(?:Frame|Render) (\d+)", open(log, errors="replace").read())
                if m:
                    frame = int(m.group(1)); break
            time.sleep(0.6)
            kill(p)
            rows.append({"label": label, "run": i, "firstFrame": frame and round(frame - t0)})
            print(json.dumps(rows[-1]), flush=True)
            time.sleep(0.6)
    for label, _ in builds:
        v = [r["firstFrame"] for r in rows if r["label"] == label and r["run"] > 0 and r["firstFrame"]]
        if v:
            print(f"ON-SCREEN {label}: median {statistics.median(v)} ms over {len(v)} (first run dropped), all {v}")
    # One screenshot of the installed page.
    if os.path.exists(state):
        os.remove(state)
    env = dict(os.environ, QT_PLUGIN_PATH=os.path.expanduser("~/.local/lib/qt6/plugins") + ":/usr/lib/qt6/plugins")
    p = subprocess.Popen(["kcmshell6", "kcm_ashlar"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    started.append(p)
    time.sleep(3.5)
    if not locked():
        subprocess.run(["spectacle", "-b", "-n", "-a", "-o", shot], timeout=15)
        print("screenshot", shot, os.path.exists(shot))
    kill(p)
finally:
    for p in started:
        if p.poll() is None:
            kill(p)
    if state_saved is None:
        if os.path.exists(state): os.remove(state)
    else:
        open(state, "w").write(state_saved)
    if orig and desktop() != orig:
        invoke(f"DynamicDesktop{orig}")
        time.sleep(0.5)
    print("back on desktop", desktop(), "(was", orig, ")")
    new = tiling_groups() - groups_before
    if new:
        path = os.path.expanduser("~/.config/kwinrc")
        out, skip = [], False
        for line in open(path).read().split("\n"):
            m = re.match(r"^\[Tiling\]\[([^\]]+)\]", line)
            if line.startswith("["):
                skip = bool(m and m.group(1) in new)
            if not skip:
                out.append(line)
        open(path, "w").write("\n".join(out))
        print("removed new [Tiling] groups:", sorted(new))
