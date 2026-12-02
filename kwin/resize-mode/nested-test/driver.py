#!/usr/bin/env python3
"""Runs INSIDE the isolated nested kwin_wayland (see nested-test.py). argv: <kwin log> <results>"""
import os, subprocess as sp, sys, time, json
HERE = os.path.dirname(os.path.abspath(__file__))
FLOAT_TOOLS = os.path.join(HERE, "../../float-tools/contents/code/main.js")
LOG, RESULTS = sys.argv[1], sys.argv[2]
EVID = os.environ["KM_EVID"]
results = []
META, SHIFT, ALT, CTRL, ESC, ENTER, F7, F11, F12 = 125, 42, 56, 29, 1, 28, 65, 87, 88
LEFT, RIGHT, UP, DOWN, H, J, K, L, R, A = 105, 106, 103, 108, 35, 36, 37, 38, 19, 30
QT_RIGHT, QT_A = 0x01000014, 0x41

def qd(*a):
    r = sp.run(["qdbus6", "org.kde.KWin", *a], capture_output=True, text=True, timeout=10)
    return r.stdout.strip() or r.stderr.strip()
def km(method, *a):
    return qd("/io/github/kal_thor/Ashlar/KeyMode", "io.github.kal_thor.Ashlar.KeyMode." + method, *a)

fake = sp.Popen([os.environ["KM_FAKEIN"]], stdin=sp.PIPE, stdout=sp.PIPE, text=True)
def send(*lines):
    for l in lines:
        fake.stdin.write(l + "\n"); fake.stdin.flush(); fake.stdout.readline()
def chord(*codes):
    send(*[f"k {c} 1" for c in codes]); send(*[f"k {c} 0" for c in reversed(codes)])
def state():
    last = None
    with open(LOG, errors="replace") as f:
        for line in f:
            i = line.find("KMSTATE ")
            if i >= 0: last = line[i + 8:].split()
    return (int(last[0]), int(last[1]), int(last[2]), int(last[3]), last[4]) if last else None
MODIFIERS = {0x01000020, 0x01000021, 0x01000022, 0x01000023}   # Meta/Shift/... presses reach clients normally
def keylog(title):
    with open(os.path.join(EVID, f"{title}.log"), errors="replace") as f:
        keys = [int(l.split()[-1]) for l in f if f"KEYLOG {title} " in l]
    return [k for k in keys if k not in MODIFIERS]
def check(name, cond, detail):
    results.append({"name": name, "ok": bool(cond), "detail": detail})
    print(("PASS " if cond else "FAIL ") + name + " :: " + json.dumps(detail), flush=True)
def settle(ms=350):
    time.sleep(ms / 1000); return state()

env = dict(os.environ, QT_QPA_PLATFORM="wayland")
apps = []
for n in ("kmA", "kmB"):
    apps.append(sp.Popen(["/usr/lib/qt6/bin/qml", os.path.join(HERE, "win.qml"), "--", n], env=env,
                         stdout=sp.DEVNULL, stderr=open(os.path.join(EVID, f"{n}.log"), "w")))
time.sleep(2.5)
qd("/Scripting", "org.kde.kwin.Scripting.loadScript", os.path.join(HERE, "state.js"), "kmtest")
qd("/Scripting", "org.kde.kwin.Scripting.loadScript", os.path.abspath(FLOAT_TOOLS), "ashlar-float-tools")
qd("/Scripting", "org.kde.kwin.Scripting.start")
time.sleep(1.0)
KEYS = sp.run([sys.executable, os.path.join(HERE, "../../../tools/resize-mode-keys")], capture_output=True, text=True, timeout=30)
chord(META, F7); time.sleep(0.5)

def run():
    check("resize-mode-keys gives Meta+R to kwin/ResizeMode", KEYS.returncode == 0, KEYS.stdout.splitlines()[:2])
    check("effect loaded in the nested KWin", qd("/Effects", "org.kde.kwin.Effects.isEffectLoaded", "ashlar_keymode") == "true", "")
    s0 = settle()
    check("setup: A focused at 100,100 600x400", s0 == (100, 100, 600, 400, "kmA"), s0)
    n0 = len(keylog("kmA"))
    chord(RIGHT); s = settle()
    check("before the mode: Right reaches the client, no resize", len(keylog("kmA")) == n0 + 1 and s == s0, [keylog("kmA")[-1:], s])

    chord(META, R); time.sleep(0.3)
    check("Meta+R enters the mode (global shortcut -> effect)", km("Active") == "true", km("Active"))
    n1 = len(keylog("kmA"))
    chord(RIGHT); s = settle()
    check("Right: wider by 40", s == (100, 100, 640, 400, "kmA"), s)
    chord(L); s = settle()
    check("L: wider by 40", s == (100, 100, 680, 400, "kmA"), s)
    send(f"k {SHIFT} 1"); chord(LEFT); send(f"k {SHIFT} 0"); s = settle()
    check("Shift+Left: narrower by 160", s == (100, 100, 520, 400, "kmA"), s)
    chord(J); chord(DOWN); s = settle()
    check("J, Down: taller by 80", s == (100, 100, 520, 480, "kmA"), s)
    chord(K); s = settle()
    check("K: shorter by 40", s == (100, 100, 520, 440, "kmA"), s)
    send(f"k {ALT} 1"); chord(RIGHT); chord(DOWN); send(f"k {ALT} 0"); s = settle()
    check("Alt+Right, Alt+Down: move 40 each, size kept", s == (140, 140, 520, 440, "kmA"), s)
    before = state()[2]
    send(f"k {RIGHT} 1", "s 1500", f"k {RIGHT} 0"); s = settle(500)
    check("holding Right auto-repeats (several steps)", s and s[2] >= before + 4 * 40, {"before": before, "after": s})
    check("no mode key reached the client", len(keylog("kmA")) == n1, keylog("kmA")[n1:])
    chord(ESC); time.sleep(0.3)
    check("Esc exits", km("Active") == "false" and km("LastExit") == "key", [km("Active"), km("LastExit")])
    s1 = state(); chord(RIGHT); s = settle()
    check("after exit: Right reaches the client again, no resize", keylog("kmA")[-1:] == [QT_RIGHT] and s == s1, [keylog("kmA")[-1:], s])

    chord(META, R); time.sleep(0.2); chord(META, R); time.sleep(0.3)
    check("Meta+R again toggles off", km("Active") == "false" and km("LastExit") in ("toggle", "key"), km("LastExit"))
    chord(META, R); time.sleep(0.2); chord(ENTER); time.sleep(0.3)
    check("Enter exits", km("Active") == "false" and km("LastExit") == "key", km("LastExit"))

    chord(META, R); time.sleep(0.3); t0 = time.time()
    while km("Active") == "true" and time.time() - t0 < 6: time.sleep(0.1)
    took = time.time() - t0
    check("idle timeout (2 s configured) exits", km("Active") == "false" and km("LastExit") == "timeout" and 1.5 < took < 3.5,
          [km("LastExit"), round(took, 2)])
    chord(META, R); time.sleep(0.3); chord(RIGHT); time.sleep(1.2); chord(RIGHT); time.sleep(1.2)
    check("each key restarts the idle timer", km("Active") == "true", km("Active"))
    chord(ESC); time.sleep(0.2)

    chord(META, R); time.sleep(0.2); chord(META, F12); time.sleep(0.4)
    check("focus change (Meta+F12 still works in the mode) exits", km("Active") == "false" and km("LastExit") == "focus"
          and state()[4] == "kmB", [km("LastExit"), state()])
    chord(META, F11); time.sleep(0.3)
    chord(META, R); time.sleep(0.2); qd("/KWin", "org.kde.KWin.setCurrentDesktop", "2"); time.sleep(0.4)
    # Leaving the desktop also deactivates A, so either trigger may come first.
    check("desktop switch exits", km("Active") == "false" and km("LastExit") in ("desktop", "focus"), km("LastExit"))
    qd("/KWin", "org.kde.KWin.setCurrentDesktop", "1"); time.sleep(0.3); chord(META, F11); time.sleep(0.3)

    n2 = len(keylog("kmA"))
    chord(META, R); time.sleep(0.2); chord(A); time.sleep(0.3)
    check("unmapped key exits and is swallowed", km("Active") == "false" and len(keylog("kmA")) == n2, [km("LastExit"), keylog("kmA")[n2:]])
    chord(A); time.sleep(0.3)
    check("after that exit typing works", keylog("kmA")[-1:] == [QT_A], keylog("kmA")[-1:])

    chord(META, R); time.sleep(0.2)
    unloaded = qd("/Effects", "org.kde.kwin.Effects.unloadEffect", "ashlar_keymode"); time.sleep(0.3)
    s1 = state(); chord(RIGHT); s = settle()
    check("unloading mid-mode releases the grab (crash/unload safety)", keylog("kmA")[-1:] == [QT_RIGHT] and s == s1,
          [unloaded, keylog("kmA")[-1:], s])
    check("loadEffect again works live", qd("/Effects", "org.kde.kwin.Effects.loadEffect", "ashlar_keymode") == "true", "")
    time.sleep(0.3); chord(META, R); time.sleep(0.3)
    check("mode works after reload", km("Active") == "true", km("Active")); chord(ESC); time.sleep(0.2)

    chord(META, F7); time.sleep(0.4)
    chord(META, CTRL, ALT, RIGHT); s = settle()
    check("Meta+Ctrl+Alt+Right nudges 40 without the mode", s == (140, 100, 600, 400, "kmA"), s)
    chord(META, CTRL, ALT, SHIFT, DOWN); s = settle()
    check("Meta+Ctrl+Alt+Shift+Down nudges 160", s == (140, 260, 600, 400, "kmA"), s)
    chord(META, CTRL, ALT, H); s = settle(500)
    check("Meta+Ctrl+Alt+H snaps to the left half", s == (0, 0, 640, 800, "kmA"), s)
    chord(META, CTRL, ALT, I); s = settle(500)
    check("Meta+Ctrl+Alt+I snaps to the top-right quarter", s == (640, 0, 640, 400, "kmA"), s)

I = 23
try:
    run()
except Exception as e:
    check("driver exception", False, repr(e))
finally:
    json.dump(results, open(RESULTS, "w"), indent=1)
    for a in apps: a.terminate()
    fake.stdin.close()
