#!/usr/bin/env python3
"""Guarded live test of the resize mode and keyboard move/snap in the running session.

Refuses to run when the screen is locked or a scratchpad is open/holds windows.
Runs on the spare (last) desktop with its own QML test windows, drives everything
over D-Bus (invokeShortcut, effect Key() hook), reads real frame geometry from a
logger script, and restores the desktop, windows and scripts afterwards.
Every wait has a timeout. Real key presses are covered by nested-test/.
Usage: live-test.py <new evidence dir>
"""
import json, os, subprocess as sp, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
EVID = os.path.abspath(sys.argv[1]); os.makedirs(EVID, exist_ok=False)
WINQML = os.path.join(HERE, "nested-test/win.qml")
results, procs = [], []
T0 = time.strftime("%Y-%m-%d %H:%M:%S")
KWINRC = os.path.expanduser("~/.config/kwinrc")
def tiling_groups():
    return {l.strip() for l in open(KWINRC) if l.startswith("[Tiling][")}
def drop_groups(headers):
    """KWin writes a [Tiling][<output>][<desktop>] group for the spare desktop the
    test uses; remove only groups the test added (their desktops are gone again)."""
    if not headers: return
    out, skip = [], False
    for line in open(KWINRC):
        if line.startswith("["): skip = line.strip() in headers
        if not skip: out.append(line)
    open(KWINRC, "w").write("".join(out))
TILING_BEFORE = tiling_groups()

def run(*a, timeout=10):
    return sp.run(list(a), capture_output=True, text=True, timeout=timeout).stdout.strip()
def kwin(path, method, *a):
    return run("qdbus6", "org.kde.KWin", path, method, *a)
def invoke(action):
    return run("qdbus6", "org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component.invokeShortcut", action)
def km(method, *a):
    return kwin("/io/github/kal_thor/Ashlar/KeyMode", "io.github.kal_thor.Ashlar.KeyMode." + method, *a)
def check(name, cond, detail):
    results.append({"name": name, "ok": bool(cond), "detail": detail})
    print(("PASS " if cond else "FAIL ") + name + " :: " + json.dumps(detail), flush=True)
def journal(tag):
    return run("journalctl", "--user", "-b", "--since", T0, "-o", "cat", "-g", tag, timeout=20).splitlines()
def geo():
    out = {}
    for line in journal("KMLIVE kmlive-"):
        p = line[line.find("KMLIVE ") + 7:].split()
        out[p[0]] = dict(zip(["x", "y", "w", "h", "tiled", "active", "ax", "ay", "aw", "ah"], map(int, p[1:])))
    return out
def wait(cond, timeout=3.0, step=0.15):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v: return v
        time.sleep(step)
    return cond()
def settle(timeout=1.2):
    """Wait until the logged geometry stops changing (max timeout)."""
    prev, end = None, time.time() + timeout
    while time.time() < end:
        time.sleep(0.25); g = geo()
        if g == prev: return g
        prev = g
    return prev
def r(g): return [g["x"], g["y"], g["w"], g["h"]]

# ---- guards -----------------------------------------------------------------
if run("qdbus6", "org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver.GetActive") != "false":
    sys.exit("screen is locked (or the lock state is unknown): not testing")
pad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scratchpad-tests", "padstate.js")
kwin("/Scripting", "org.kde.kwin.Scripting.loadScript", pad, "kmlive-padstate"); kwin("/Scripting", "org.kde.kwin.Scripting.start")
time.sleep(0.6)
while kwin("/Scripting", "org.kde.kwin.Scripting.unloadScript", "kmlive-padstate") == "true": pass
padlines = [l for l in journal("PADSTATE PAD ")]
if padlines:
    sys.exit(f"scratchpad holds windows ({padlines}): not testing")
if km("Active") != "false":
    sys.exit("resize mode effect not answering or already active")

orig = kwin("/KWin", "org.kde.KWin.currentDesktop")
count = int(kwin("/VirtualDesktopManager", "org.freedesktop.DBus.Properties.Get", "org.kde.KWin.VirtualDesktopManager", "count") or 0)
spare = str(max(count, 2))
kwin("/Scripting", "org.kde.kwin.Scripting.loadScript", os.path.join(HERE, "live-logger.js"), "kmlive-logger")
kwin("/Scripting", "org.kde.kwin.Scripting.start")
try:
    kwin("/KWin", "org.kde.KWin.setCurrentDesktop", spare); time.sleep(0.5)
    check("on the spare desktop", kwin("/KWin", "org.kde.KWin.currentDesktop") == spare, [orig, spare])
    env = dict(os.environ, QT_QPA_PLATFORM="wayland")
    for n in "ABC":
        procs.append(sp.Popen(["/usr/lib/qt6/bin/qml", WINQML, "--", f"kmlive-{n}"], env=env,
                              stdout=sp.DEVNULL, stderr=open(os.path.join(EVID, f"{n}.log"), "w")))
        time.sleep(0.8)
    g = wait(lambda: (lambda x: x if len(x) == 3 and all(v["tiled"] for v in x.values()) else None)(settle()), 8)
    check("three test windows tiled", g and len(g) == 3, g)
    json.dump(g, open(os.path.join(EVID, "tiles-before.json"), "w"))
    # Identify the left tile, the top-right and the bottom-right tile from geometry.
    by_x = sorted(g.items(), key=lambda kv: (kv[1]["x"], kv[1]["y"]))
    left = by_x[0][0]; right = sorted(by_x[1:], key=lambda kv: kv[1]["y"])
    top, bottom = right[0][0], right[1][0]
    letter = lambda c: c[-1]

    def mode_on(caption):
        invoke("KMLiveFocus" + letter(caption))
        wait(lambda: geo()[caption]["active"] == 1, 2)
        invoke("ResizeMode")
        return wait(lambda: km("Active") == "true", 2)

    # --- tiles: verify direction from real before/after geometry (edge-bug compensation)
    for cap, key, axis, label in [(left, "Right", "w", "left tile: Right widens"),
                                  (left, "Left", "w", "left tile: Left narrows"),
                                  (top, "Right", "w", "right-edge tile: Right widens (compensated)"),
                                  (top, "Left", "w", "right-edge tile: Left narrows (compensated)"),
                                  (top, "Down", "h", "top-right tile: Down makes it taller"),
                                  (bottom, "Down", "h", "bottom-edge tile: Down makes it taller (compensated)"),
                                  (bottom, "Up", "h", "bottom-edge tile: Up makes it shorter (compensated)")]:
        on = mode_on(cap); before = settle()[cap]
        sent = km("Key", key); after = settle()[cap]
        grow = key in ("Right", "Down")
        delta = after[axis] - before[axis]
        check(label, on and (delta > 0 if grow else delta < 0), {"key": key, "sent": sent, "before": r(before), "after": r(after)})
        km("Exit")
    on = mode_on(left); before = settle()
    km("Key", "Shift+Right"); after = settle()
    check("Shift: big tile step (4 tiler steps)", after[left]["w"] - before[left]["w"] >= 3 * 30,
          [r(before[left]), r(after[left])])
    invoke("KMLiveFocus" + letter(top))
    check("focus change exits the mode", wait(lambda: km("Active") == "false", 2) and km("LastExit") == "focus", km("LastExit"))

    # --- floating window: direct resize/move
    invoke("KMLiveFocus" + letter(bottom)); time.sleep(0.3)
    invoke("KrohnkiteToggleFloat")
    fl = wait(lambda: (lambda x: x if x and not x[bottom]["tiled"] else None)(settle()), 3)
    check("bottom window floated (Meta+T)", fl and not fl[bottom]["tiled"], fl and r(fl[bottom]))
    invoke("FloatCycleSize"); time.sleep(0.6); invoke("FloatCenter"); f0 = settle(1.5)[bottom]
    A = f0["ax"], f0["ay"], f0["aw"], f0["ah"]
    on = mode_on(bottom)
    km("Key", "Right"); f1 = settle()[bottom]
    check("floating: Right = 40 px wider, top-left fixed", on and [f1["x"], f1["y"], f1["w"] - f0["w"], f1["h"]] == [f0["x"], f0["y"], 40, f0["h"]],
          [r(f0), r(f1)])
    km("Key", "Shift+Down"); f2 = settle()[bottom]
    check("floating: Shift+Down = 160 px taller", f2["h"] - f1["h"] == 160 and f2["w"] == f1["w"], [r(f1), r(f2)])
    km("Key", "H"); km("Key", "K"); f3 = settle()[bottom]
    check("floating: H/K shrink back 40 each", [f3["w"], f3["h"]] == [f2["w"] - 40, f2["h"] - 40], [r(f2), r(f3)])
    km("Key", "Alt+Left"); km("Key", "Alt+Up"); f4 = settle()[bottom]
    check("floating: Alt+arrows move 40, size kept", [f4["x"], f4["y"], f4["w"], f4["h"]] == [f3["x"] - 40, f3["y"] - 40, f3["w"], f3["h"]],
          [r(f3), r(f4)])
    out = run("spectacle", "-b", "-n", "-f", "-o", os.path.join(EVID, "indicator.png"), timeout=20)
    check("mode still active after the screenshot", km("Active") == "true", km("LastExit"))
    km("Key", "Escape")
    check("Esc exits", km("Active") == "false" and km("LastExit") == "key", km("LastExit"))
    km("Key", "Right"); f5 = settle()[bottom]
    check("after exit Key() hook is inert and geometry unchanged", f5 == f4, [r(f4), r(f5)])

    # --- direct keys (no mode)
    invoke("FloatMoveRight"); m1 = settle()[bottom]
    check("FloatMoveRight (Meta+Ctrl+Alt+Right): +40 x", [m1["x"] - f5["x"], m1["y"], m1["w"]] == [40, f5["y"], f5["w"]], [r(f5), r(m1)])
    invoke("FloatMoveBigDown"); m2 = settle()[bottom]
    check("FloatMoveBigDown: +160 y (or clamped at the work-area bottom)",
          m2["y"] == min(m1["y"] + 160, A[1] + A[3] - m2["h"]), [r(m1), r(m2), A])
    for _ in range(20): invoke("FloatMoveBigRight")
    m3 = settle()[bottom]
    check("never past the work area's right edge", m3["x"] + m3["w"] == A[0] + A[2], [r(m3), A])
    invoke("FloatSnapLeft"); s1 = settle(1.5)[bottom]
    check("FloatSnapLeft: left half of the work area", r(s1) == [A[0], A[1], round(A[2] / 2), A[3]], [r(s1), A])
    invoke("FloatSnapBottomRight"); s2 = settle(1.5)[bottom]
    hw, hh = round(A[2] / 2), round(A[3] / 2)
    check("FloatSnapBottomRight: bottom-right quarter", r(s2) == [A[0] + A[2] - hw, A[1] + A[3] - hh, hw, hh], [r(s2), A])
    tile_before = settle()[left]
    invoke("KMLiveFocus" + letter(left)); time.sleep(0.3); invoke("FloatSnapRight"); tile_after = settle()[left]
    check("snap ignores tiled windows", r(tile_after) == r(tile_before), [r(tile_before), r(tile_after)])
    invoke("FloatMoveRight"); invoke("FloatMoveBigDown"); tile_moved = settle()[left]
    check("nudge ignores tiled windows", r(tile_moved) == r(tile_before), [r(tile_before), r(tile_moved)])

    # --- timeout and desktop switch
    on = mode_on(bottom); t = time.time()
    off = wait(lambda: km("Active") == "false", 8, 0.1); took = round(time.time() - t, 2)
    check("idle timeout (default 5 s) exits", on and off and km("LastExit") == "timeout" and 4 <= took <= 6.5, [km("LastExit"), took])
    on = mode_on(bottom)
    kwin("/KWin", "org.kde.KWin.setCurrentDesktop", orig)
    check("desktop switch exits", on and wait(lambda: km("Active") == "false", 2) and km("LastExit") in ("desktop", "focus"), km("LastExit"))
finally:
    km("Exit")
    for p in procs: p.terminate()
    for p in procs:
        try: p.wait(5)
        except sp.TimeoutExpired: p.kill()
    while kwin("/Scripting", "org.kde.kwin.Scripting.unloadScript", "kmlive-logger") == "true": pass
    kwin("/KWin", "org.kde.KWin.setCurrentDesktop", orig)
    time.sleep(1.0)   # dynamic desktops removes the extra spare desktop
    added = tiling_groups() - TILING_BEFORE
    drop_groups(added)
    print("removed test-added kwinrc groups:", sorted(added))
    json.dump(results, open(os.path.join(EVID, "results.json"), "w"), indent=1)
ok = sum(x["ok"] for x in results)
print(f"SUMMARY {ok}/{len(results)} passed; back on desktop {kwin('/KWin', 'org.kde.KWin.currentDesktop')}; evidence {EVID}")
sys.exit(0 if ok == len(results) else 1)
