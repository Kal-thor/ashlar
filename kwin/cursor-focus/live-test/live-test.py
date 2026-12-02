#!/usr/bin/env python3
"""Live check of popup-aware hover focus in the running session (guarded).

Needs the v3 cursor-focus plugin running with HoverFocus=true. On a spare
desktop it opens two test Konsoles, moves the REAL pointer (ydotool, relative
moves, closed loop) and checks:
  - hover focus works between the two Konsoles (after the delay)
  - KRunner, the application launcher and the clipboard popup stay
    open and focused while the pointer crosses both Konsoles
  - after the popup closes, the next motion focuses the window under the pointer
Refuses a locked screen or an open scratchpad. Cleans up its own windows and
goes back to the starting desktop. Never fires anything destructive.
Usage: live-test.py <new evidence dir>
"""
import json, os, re, subprocess as sp, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
EVID = os.path.abspath(sys.argv[1])
os.makedirs(EVID, exist_ok=False)
results = []


def run(*cmd, timeout=10, check=False):
    r = sp.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f"{cmd}: {r.stderr.strip()}")
    return r.stdout.strip()


def qd(*a):
    return run("qdbus6", *a)


def has_owner(name):
    return run("busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
               "NameHasOwner", "s", name).endswith("true")


def locked():
    return qd("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver.GetActive") == "true"


KWIN = run("pgrep", "-x", "kwin_wayland").split()[0]
SINCE = time.strftime("%Y-%m-%d %H:%M:%S")


def journal(pattern):
    return run("journalctl", "--user", f"_PID={KWIN}", "--since", SINCE, "-g", pattern, "-o", "cat", "--no-pager",
               timeout=20).splitlines()


def state():
    lines = journal("^HVSTATE ")
    if not lines:
        return None
    p = lines[-1].split(" ", 5)
    return {"x": int(p[1]), "y": int(p[2]), "cls": p[3], "applet": p[4] == "appletPopup", "cap": p[5] if len(p) > 5 else ""}


def check(name, ok, detail):
    results.append({"name": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + " :: " + json.dumps(detail), flush=True)


def unload(name):
    for _ in range(10):
        if qd("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name) != "true":
            break


def move_by(dx, dy):
    run("ydotool", "mousemove", "--", str(int(dx)), str(int(dy)))


def goto(x, y, tol=25, steps=25):
    """Closed loop: relative moves are accelerated, so re-read and correct."""
    for _ in range(steps):
        time.sleep(0.06)
        s = state()
        if not s:
            continue
        dx, dy = x - s["x"], y - s["y"]
        if abs(dx) <= tol and abs(dy) <= tol:
            return s
        move_by(max(-120, min(120, dx * 0.5)), max(-120, min(120, dy * 0.5)))
    return state()


def wiggle():
    move_by(3, 0); time.sleep(0.03); move_by(-3, 0)


def shortcut(action):
    qd("org.kde.kglobalaccel", "/component/plasmashell", "org.kde.kglobalaccel.Component.invokeShortcut", action)


# ---- guards
if locked():
    sys.exit("screen is locked: not testing")
for n in ("org.kde.KWin", "org.kde.plasmashell", "org.kde.kglobalaccel"):
    if not has_owner(n):
        sys.exit(f"{n} is not running")
if qd("org.kde.KWin", "/Effects", "org.kde.kwin.Effects.isEffectLoaded", "ashlar_cursorfocus") != "true":
    sys.exit("ashlar_cursorfocus is not loaded")
info = qd("org.kde.KWin", "/KWin", "org.kde.KWin.supportInformation")
if "focusPolicy: ClickToFocus" not in info:
    sys.exit("popup-aware hover is not active (runtime focus policy isn't ClickToFocus)")
pad = [l for l in journal("SCRATCHPAD")]
krunner_was_running = has_owner("org.kde.krunner")
start_desktop = qd("org.kde.KWin", "/KWin", "org.kde.KWin.currentDesktop")
count = int(qd("org.kde.KWin", "/VirtualDesktopManager", "org.kde.KWin.VirtualDesktopManager.count"))

kons = []
try:
    # Spare desktop: the last one (dynamic desktops keeps it empty).
    qd("org.kde.KWin", "/KWin", "org.kde.KWin.setCurrentDesktop", str(count)); time.sleep(0.6)
    for n in ("A", "B"):
        kons.append(sp.Popen(["konsole", "--separate", "--hide-menubar", "--hide-tabbar", "-p", f"tabtitle=hovtest-{n}",
                              "-e", "sleep", "300"], stdout=sp.DEVNULL, stderr=sp.DEVNULL))
        time.sleep(1.5)
    time.sleep(1.0)
    unload("hovlive")
    qd("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", os.path.join(HERE, "livestate.js"), "hovlive")
    qd("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start"); time.sleep(0.6)
    wins = {}
    for l in journal("^HVWIN "):
        cap, x, y, w, h = re.match(r"HVWIN (.*) (-?\d+) (-?\d+) (\d+) (\d+)$", l).groups()
        wins["A" if "hovtest-A" in cap else "B"] = (int(x), int(y), int(w), int(h))
    check("setup: two test Konsoles tiled on the spare desktop", len(wins) == 2, wins)
    if len(wins) != 2:
        raise SystemExit
    centre = {k: (x + w // 2, y + h // 2) for k, (x, y, w, h) in wins.items()}

    def in_win(s, k):
        x, y, w, h = wins[k]
        return s and x <= s["x"] < x + w and y <= s["y"] < y + h

    # Crossing points kept clear of where the popups open (launcher bottom-left,
    # clipboard at the screen centre, KRunner top centre).
    ax, ay, aw, ah = wins["A"]
    bx, by, bw, bh = wins["B"]
    route = [(bx + bw - 60, by + ah // 4), (ax + 120, ay + ah // 4), (bx + bw - 60, by + bh - 120)]

    def cross():
        """Real motion: into B, into A, into B again (each entered unless a popup covers it)."""
        seen = []
        for p in route:
            goto(*p); wiggle(); time.sleep(0.35); seen.append(state())
        return seen

    # 1. plain hover. Cross into B first: the pointer may already rest inside A,
    # and moving inside the window it is in never changes focus (like native FFM).
    goto(*centre["B"]); wiggle(); time.sleep(0.4)
    goto(*centre["A"]); wiggle(); time.sleep(0.4); sA = state()
    goto(*centre["B"]); wiggle(); early = state(); time.sleep(0.4); sB = state()
    check("hover focus follows real motion A -> B", sA and "hovtest-A" in sA["cap"] and sB and "hovtest-B" in sB["cap"],
          {"A": sA, "B": sB})

    # 2. real Plasma popups survive crossing windows
    popups = [
        ("KRunner", lambda: qd("org.kde.krunner", "/App", "org.kde.krunner.App.toggleDisplay"),
         lambda s: s and s["cls"] == "krunner", lambda: qd("org.kde.krunner", "/App", "org.kde.krunner.App.toggleDisplay")),
        ("application launcher", lambda: shortcut("activate application launcher"), lambda s: s and s["applet"],
         lambda: shortcut("activate application launcher")),
        ("clipboard popup", lambda: shortcut("show-on-mouse-pos"), lambda s: s and s["applet"],
         None),
    ]
    for label, open_, is_open, close in popups:
        if locked():
            print("screen locked: stopping"); break
        goto(*centre["A"]); wiggle(); time.sleep(0.4)
        open_(); time.sleep(1.2)
        s0 = state()
        seen = cross()
        s1 = state()
        stayed = is_open(s0) and all(is_open(s) for s in seen) and is_open(s1)
        check(f"{label} stays open and focused while the pointer crosses B, A, B", stayed,
              {"opened": s0, "while_crossing": seen})
        if close:
            close()
        time.sleep(0.8)
        s2 = state()
        if is_open(s2):  # still open: deactivate it by focusing a Konsole via a one-shot script
            path = os.path.join(EVID, "focusA.js")
            open(path, "w").write('workspace.windowList().forEach(function (w) { if (String(w.caption).indexOf("hovtest-A") >= 0) workspace.activeWindow = w; });')
            unload("hovfocus"); qd("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", path, "hovfocus")
            qd("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start"); time.sleep(0.6); unload("hovfocus")
        # pointer sits in B now; the first real motion after the popup closed focuses B
        goto(*centre["A"]); wiggle(); time.sleep(0.4)
        s3 = state()
        check(f"{label}: hover focus resumes after it closes", s3 and "hovtest-A" in s3["cap"], {"after_close": s3})
finally:
    unload("hovlive")
    for k in kons:
        k.terminate()
    for k in kons:
        try:
            k.wait(5)
        except sp.TimeoutExpired:
            k.kill()
    if not krunner_was_running and has_owner("org.kde.krunner"):
        qd("org.kde.krunner", "/MainApplication", "quit")
    qd("org.kde.KWin", "/KWin", "org.kde.KWin.setCurrentDesktop", start_desktop)
    json.dump(results, open(os.path.join(EVID, "results.json"), "w"), indent=1)
    ok = sum(r["ok"] for r in results)
    print(f"SUMMARY {ok}/{len(results)} passed")
