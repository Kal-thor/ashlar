#!/usr/bin/env python3
"""Driver that runs INSIDE an isolated nested kwin_wayland (see nested-test.py).
argv: <scenario> <kwin log path> <results path>"""
import os, subprocess as sp, sys, time, json
HERE = os.path.dirname(os.path.abspath(__file__))
scenario, LOG, RESULTS = sys.argv[1], sys.argv[2], sys.argv[3]
results = []
META, ALT, TAB, F7, F8, F11, F12, KEY_A, BTN = 125, 56, 15, 65, 66, 87, 88, 30, 272

def qd(*a):
    r = sp.run(["qdbus6", "org.kde.KWin", *a], capture_output=True, text=True, timeout=10)
    return r.stdout.strip() or r.stderr.strip()

fake = sp.Popen([os.environ["CF_FAKEIN"]], stdin=sp.PIPE, stdout=sp.PIPE, text=True)
def send(*lines):
    for l in lines:
        fake.stdin.write(l + "\n"); fake.stdin.flush()
        fake.stdout.readline()

def chord(*codes):
    """Press codes in order, release in reverse (e.g. Meta+F12)."""
    send(*[f"k {c} 1" for c in codes]); send(*[f"k {c} 0" for c in reversed(codes)])

def state():
    last = None
    with open(LOG, errors="replace") as f:
        for line in f:
            i = line.find("CFSTATE ")
            if i >= 0: last = line[i + 8:].split()
    return (int(last[0]), int(last[1]), last[2]) if last else None

def check(name, cond, detail):
    results.append({"name": name, "ok": bool(cond), "detail": detail})
    print(("PASS " if cond else "FAIL ") + name + " :: " + json.dumps(detail), flush=True)

def settle(ms=300):
    time.sleep(ms / 1000)
    return state()

def stable(seconds=1.5):
    """Sample state repeatedly: a feedback loop would show changes."""
    seen = set()
    end = time.time() + seconds
    while time.time() < end:
        seen.add(state()); time.sleep(0.05)
    return seen

def inside(s, x0, x1):
    return s and x0 <= s[0] < x1

# ---- setup: two windows + helper script (popup scenarios add cfC, see below)
env = dict(os.environ, QT_QPA_PLATFORM="wayland")
POPUP = scenario in ("popup", "native")
CMD = os.path.join(os.path.dirname(LOG), "client-cmd")
CLIENT_LOG = os.path.join(os.path.dirname(LOG), "client.log")
apps = [sp.Popen(["/usr/lib/qt6/bin/qml", os.path.join(HERE, "win.qml"), "--", n], env=env,
                 stdout=sp.DEVNULL, stderr=sp.DEVNULL) for n in ("cfA", "cfB")]
if POPUP:
    open(CMD, "w").write("")
    apps.append(sp.Popen(["/usr/lib/qt6/bin/qml", os.path.join(HERE, "popupclient.qml"), "--", "cfC", CMD],
                         env=dict(env, QML_XHR_ALLOW_FILE_READ="1", QT_FORCE_STDERR_LOGGING="1"),
                         stdout=sp.DEVNULL, stderr=open(CLIENT_LOG, "w")))
time.sleep(2.5)
sid = qd("/Scripting", "org.kde.kwin.Scripting.loadScript",
         os.path.join(HERE, "popuptest.js" if POPUP else "testscript.js"), "cftest")
qd("/Scripting", "org.kde.kwin.Scripting.start")
time.sleep(1.0)
chord(META, F7)  # place: A x 0-600, B x 680-1280 (popup scenarios: A 0-400, B 440-840, C 880-1280)
time.sleep(0.5)
A_C, B_C = (300, 400), (980, 400)

def run_cursor():
    send("m 100 100", "s 50"); chord(META, F11); s = settle()
    check("pointer inside target: no warp", s == (100, 100, "cfA"), s)
    chord(META, F12); s = settle()
    check("Meta shortcut focus warps to centre of new window", s == (*B_C, "cfB"), s)
    send("m 100 100", "s 50"); s = settle()
    check("click-to-focus: plain motion keeps focus", s == (100, 100, "cfB"), s)
    send(f"b {BTN} 1", f"b {BTN} 0"); s = settle()
    check("click focus never warps", s == (100, 100, "cfA"), s)
    send("m 700 100", "s 50"); chord(META, F12); s = settle()
    check("only-outside preset: pointer already in target stays", s == (700, 100, "cfB"), s)
    # fullscreen target
    chord(META, F11); chord(META, F8); time.sleep(0.6)
    chord(META, F12); send("m 1100 700", "s 50"); s = settle()
    check("setup: B active, pointer in B, A fullscreen", s and s[2] == "cfB", s)
    chord(META, F11); s = settle()
    check("fullscreen target: no warp", s == (1100, 700, "cfA"), s)
    chord(META, F8); time.sleep(0.6); chord(META, F7); time.sleep(0.4)
    # button held during the keyboard focus change
    chord(META, F12); send("m 100 700", "s 50"); s0 = settle()
    send(f"b {BTN} 1"); time.sleep(0.2); chord(META, F12); s = settle(); send(f"b {BTN} 0")
    check("button held: no warp", s == (100, 700, "cfB"), {"before": s0, "after": s})
    # Alt+Tab with a long hold: commits on Alt release
    chord(META, F11); time.sleep(0.3); send("m 100 700", "s 50"); s0 = settle()
    send(f"k {ALT} 1", f"k {TAB} 1", f"k {TAB} 0", "s 600", f"k {ALT} 0"); s = settle(500)
    check("Alt+Tab held 600 ms then released warps", s == (*B_C, "cfB"), {"before": s0, "after": s})
    # typing without modifier, then focus change by a pointer-free path is not keyboard
    send(f"k {KEY_A} 1", f"k {KEY_A} 0")
    # always-centre preset via reconfigureEffect
    cfg = os.path.join(os.environ["XDG_CONFIG_HOME"], "kwinrc")
    sp.run(["kwriteconfig6", "--file", cfg, "--group", "Effect-ashlar_cursorfocus", "--key", "OnlyOutside", "false"])
    sp.run(["kwriteconfig6", "--file", cfg, "--group", "Effect-ashlar_cursorfocus", "--key", "YPercent", "30"])
    qd("/Effects", "org.kde.kwin.Effects.reconfigureEffect", "ashlar_cursorfocus"); time.sleep(0.3)
    chord(META, F11); send("m 900 100", "s 50"); chord(META, F12); s = settle()
    check("always preset + Y 30%: warps even when inside", s == (980, 240, "cfB"), s)
    # unload: no warp, compositor alive
    check("unloadEffect", qd("/Effects", "org.kde.kwin.Effects.unloadEffect", "ashlar_cursorfocus") == "" and
          qd("/Effects", "org.kde.kwin.Effects.isEffectLoaded", "ashlar_cursorfocus") == "false", "unloaded")
    chord(META, F11); s = settle()
    check("after unload: keyboard focus does not warp", s == (980, 240, "cfA"), s)
    check("reload with loadEffect", qd("/Effects", "org.kde.kwin.Effects.loadEffect", "ashlar_cursorfocus") == "true", "")
    chord(META, F12); s = settle()
    check("after reload: warp works again", s and s[2] == "cfB" and s[1] == 240, s)

def run_hover():
    send("m 300 300", "s 100", "m 310 310"); s = settle()
    check("FFM: hover focuses A", s and s[2] == "cfA", s)
    send("m 900 300", "s 100", "m 910 310"); s = settle()
    check("FFM: hover focuses B, no raise setting touched", s and s[2] == "cfB", s)
    chord(META, F11); s = settle()
    check("FFM only (cursor plugin off): keyboard focus does not warp", s == (910, 310, "cfA"), s)
    seen = stable()
    check("FFM only: focus not stolen back by stationary pointer", seen == {(910, 310, "cfA")}, sorted(seen))
    loaded = qd("/Effects", "org.kde.kwin.Effects.isEffectLoaded", "ashlar_cursorfocus")
    ok = qd("/Effects", "org.kde.kwin.Effects.loadEffect", "ashlar_cursorfocus")
    check("loadEffect of a plugin not loaded at startup", loaded == "false" and ok == "true" and
          qd("/Effects", "org.kde.kwin.Effects.isEffectLoaded", "ashlar_cursorfocus") == "true", [loaded, ok])
    # both on
    chord(META, F12); s = settle()
    check("both on: pointer in B, focus B, no warp", s == (910, 310, "cfB"), s)
    chord(META, F11); s = settle()
    check("both on: keyboard focus A warps to A centre", s == (*A_C, "cfA"), s)
    seen = stable()
    check("both on: no oscillation/snap after warp", seen == {(*A_C, "cfA")}, sorted(seen))
    send("m 900 500", "s 100", "m 905 505"); s = settle()
    check("both on: hover to B focuses B without snapping", s == (905, 505, "cfB"), s)
    seen = stable()
    check("both on: hover state stable", seen == {(905, 505, "cfB")}, sorted(seen))
    chord(META, F11); chord(META, F12); chord(META, F11); s = settle()
    seen = stable(1.0)
    check("both on: rapid keyboard switches end stable in A centre", seen == {(*A_C, "cfA")}, sorted(seen))
    # delay
    cfg = os.path.join(os.environ["XDG_CONFIG_HOME"], "kwinrc")
    sp.run(["kwriteconfig6", "--file", cfg, "--group", "Windows", "--key", "DelayFocusInterval", "400"])
    qd("/KWin", "org.kde.KWin.reconfigure"); time.sleep(0.5)
    send("m 900 600", "s 30", "m 905 605"); early = settle(120); late = settle(700)
    check("hover delay 400 ms honoured", early and early[2] == "cfA" and late and late[2] == "cfB", [early, late])

MIN_KEY, F6, F10, BTN_RIGHT = 67, 64, 68, 273  # MIN_KEY = F9 (Meta+F9 minimizes B)
CFG = os.path.join(os.environ["XDG_CONFIG_HOME"], "kwinrc")

def kw(group, key, value):
    sp.run(["kwriteconfig6", "--file", CFG, "--group", group, "--key", key, value], check=True, timeout=10)

def runtime_policy():
    for line in qd("/KWin", "org.kde.KWin.supportInformation").splitlines():
        if line.startswith("focusPolicy:"):
            return line.split(":", 1)[1].strip()

def top_of_ab():
    last = None
    with open(LOG, errors="replace") as f:
        for line in f:
            i = line.find("CFTOP ")
            if i >= 0: last = line[i + 6:].strip()
    return last

def kwin_popups():
    """Captions of windows that are currently open, from the CFPOPUP log lines."""
    open_ = {}
    with open(LOG, errors="replace") as f:
        for line in f:
            i = line.find("CFPOPUP ")
            if i < 0: continue
            parts = line[i + 8:].split()
            if parts[0] == "added": open_[parts[1]] = line[i + 8:].strip()
            elif parts[0] == "removed": open_.pop(parts[1], None)
    return open_

def client_state(kind):
    """Last open/closed state of the test client's menu/panel."""
    last = None
    with open(CLIENT_LOG, errors="replace") as f:
        for line in f:
            if f"POPUPCLIENT cfC {kind}-" in line:
                last = line.strip().rsplit("-", 1)[1]
    return last

def cmd(word):
    open(CMD, "w").write(word)

def wander():
    """Real motion out of C, across B and into A (each window entered)."""
    send("m 1000 330", "s 40", "m 700 330", "s 40", "m 600 340", "s 200", "m 610 345", "s 40",
         "m 300 340", "s 200", "m 200 350", "s 40", "m 210 355")

def popup_steps(aware):
    tag = "popup-aware" if aware else "native FFM"
    pol = runtime_policy()
    check(f"{tag}: KWin runtime focus policy", pol == ("Click to focus" if aware else "Focus follows mouse") or
          pol == ("ClickToFocus" if aware else "FocusFollowsMouse"), pol)
    # basic hover + delay (150 ms)
    send("m 200 400", "s 30", "m 210 400"); s = settle(400)
    check(f"{tag}: hover focuses A", s and s[2] == "cfA", s)
    send("m 600 400", "s 20", "m 605 400"); early = settle(60); late = settle(400)
    check(f"{tag}: hover delay 150 ms honoured", early and early[2] == "cfA" and late and late[2] == "cfB", [early, late])
    # keyboard focus leaves the pointer in B: jitter inside B must not refocus B
    chord(META, F11); s0 = settle(300)
    send("m 606 401", "s 30", "m 607 402"); s = settle(400)
    check(f"{tag}: keyboard focus then jitter inside the hovered window keeps focus",
          s0 and s0[2] == "cfA" and s and s[2] == "cfA", [s0, s])
    # windows swap under a still pointer, then jitter: no focus change
    chord(META, F6); time.sleep(0.4); chord(META, F6); time.sleep(0.4)
    send("m 608 403"); s = settle(400)
    check(f"{tag}: windows moving under a still pointer never take focus", s and s[2] == "cfA", s)
    # popup-type window that closes when it loses focus (like a Plasma applet popup)
    send("m 1000 200", "s 30", "m 1005 205"); s0 = settle(400)
    cmd("panel"); time.sleep(1.0)
    opened = client_state("panel"); a0 = state()
    wander(); s = settle(500)
    still = client_state("panel")
    if aware:
        check(f"{tag}: panel popup stays open while the pointer crosses B and A",
              s0 and s0[2] == "cfC" and opened == "open" and a0[2] == "cfC-panel" and still == "open" and s[2] == "cfC-panel",
              {"before": s0, "opened": opened, "active_open": a0, "after": s, "panel": still})
        cmd("close"); time.sleep(0.6)
        closed = client_state("panel"); s1 = state()
        send("m 211 356"); s = settle(400)
        check(f"{tag}: after the panel closes, the next real motion focuses the window under the pointer",
              closed == "closed" and s and s[2] == "cfA", {"closed": closed, "on_close": s1, "after_motion": s})
    else:
        check(f"{tag} (negative control): crossing windows closes the panel popup",
              opened == "open" and still == "closed" and s and s[2] == "cfA",
              {"opened": opened, "after": s, "panel": still})
    # xdg_popup menu opened by a real right click in C
    send("m 1000 200", "s 30", "m 1005 205"); s0 = settle(400)
    send(f"b {BTN_RIGHT} 1", f"b {BTN_RIGHT} 0"); time.sleep(0.8)
    opened = client_state("menu")
    popups = [v for v in kwin_popups().values() if "popupWindow=true" in v]
    wander(); s = settle(500)
    still = client_state("menu")
    if aware:
        check(f"{tag}: xdg_popup menu stays open and C keeps focus while crossing B and A",
              s0 and s0[2] == "cfC" and opened == "open" and popups and still == "open" and s and s[2] == "cfC",
              {"before": s0, "menu": [opened, still], "kwin_popups": popups, "after": s})
        cmd("close2"); time.sleep(0.6)
        closed = client_state("menu")
        send("m 212 357"); s = settle(400)
        check(f"{tag}: after the menu closes, hover focus resumes",
              closed == "closed" and s and s[2] == "cfA", {"menu": closed, "after": s})
    else:
        check(f"{tag} (negative control): crossing windows closes the menu",
              opened == "open" and still == "closed" and s and s[2] == "cfA",
              {"menu": [opened, still], "kwin_popups": popups, "after": s})

def run_native():
    popup_steps(False)

def run_popup():
    popup_steps(True)
    # minimized (hidden pad) window under the pointer: never focused/unminimized
    chord(META, F11); send("m 200 400", "s 30", "m 205 400"); settle(300)
    chord(META, MIN_KEY); time.sleep(0.5)
    minimized = any("CFMIN cfB minimized=true" in l for l in open(LOG, errors="replace"))
    send("m 600 400", "s 30", "m 605 405", "s 30", "m 610 410"); s = settle(500)
    check("hidden (minimized) window under the pointer is never focused", minimized and s and s[2] == "cfA", [minimized, s])
    chord(META, MIN_KEY); time.sleep(0.5); chord(META, F7); time.sleep(0.4)
    # raising: off by default, the separate AutoRaise option turns it on
    sp.run(["qdbus6", "org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component.invokeShortcut",
            "CFTestOverlap"], timeout=10); time.sleep(0.4)
    top0 = top_of_ab()
    send("m 1000 400", "s 30", "m 1005 400"); settle(300)           # focus C first
    send("m 200 400", "s 30", "m 205 400"); s = settle(600)         # A's visible part (B covers 440-600)
    check("hover focus does not raise by default", top0 == "cfB" and s and s[2] == "cfA" and top_of_ab() == "cfB", [top0, s, top_of_ab()])
    kw("Windows", "AutoRaise", "true"); kw("Windows", "AutoRaiseInterval", "100")
    qd("/KWin", "org.kde.KWin.reconfigure"); time.sleep(0.5)
    send("m 1000 400", "s 30", "m 1005 400"); settle(300)
    send("m 200 400", "s 30", "m 205 400"); s = settle(600)
    check("AutoRaise on: hover focus raises after AutoRaiseInterval", s and s[2] == "cfA" and top_of_ab() == "cfA", [s, top_of_ab()])
    kw("Windows", "AutoRaise", "false"); qd("/KWin", "org.kde.KWin.reconfigure"); time.sleep(0.4)
    chord(META, F7); time.sleep(0.4)
    # skip list: an active skip-listed window pauses hover (test clients are org.qt-project.qml)
    kw("Effect-ashlar_cursorfocus", "HoverSkipClasses", "org.qt-project.qml")
    qd("/Effects", "org.kde.kwin.Effects.reconfigureEffect", "ashlar_cursorfocus"); time.sleep(0.3)
    send("m 200 400", "s 30", "m 205 400"); chord(META, F11); time.sleep(0.3)
    send("m 600 400", "s 30", "m 605 405"); s = settle(500)
    check("skip list: an active skip-listed app pauses hover focus", s and s[2] == "cfA", s)
    kw("Effect-ashlar_cursorfocus", "HoverSkipClasses", "krunner")
    qd("/Effects", "org.kde.kwin.Effects.reconfigureEffect", "ashlar_cursorfocus"); time.sleep(0.3)
    send("m 200 400", "s 30", "m 205 400", "s 30", "m 600 400", "s 30", "m 605 405"); s = settle(500)
    check("skip list edited live (reconfigureEffect): hover works again", s and s[2] == "cfB", s)
    # interplay with cursor follows focus
    kw("Effect-ashlar_cursorfocus", "CursorFollowsFocus", "true")
    qd("/Effects", "org.kde.kwin.Effects.reconfigureEffect", "ashlar_cursorfocus"); time.sleep(0.3)
    chord(META, F11); s = settle(400)
    check("both on: keyboard focus A warps to A centre", s == (200, 400, "cfA"), s)
    seen = stable()
    check("both on: no oscillation after the warp", seen == {(200, 400, "cfA")}, sorted(seen))
    send("m 1000 500", "s 30", "m 1005 505"); s = settle(400)
    seen = stable(1.0)
    check("both on: hover to C focuses C, stable", s == (1005, 505, "cfC") and seen == {(1005, 505, "cfC")}, [s, sorted(seen)])
    chord(META, F11); chord(META, F12); chord(META, F11); settle(400)
    seen = stable(1.0)
    check("both on: rapid keyboard switches end stable in A centre", seen == {(200, 400, "cfA")}, sorted(seen))
    # KWin reconfigure reloads kwinrc (FocusFollowsMouse): the plugin takes over again
    qd("/KWin", "org.kde.KWin.reconfigure"); time.sleep(0.5)
    pol = runtime_policy()
    send("m 600 400", "s 30", "m 605 405"); s = settle(400)
    check("after KWin reconfigure: still popup-aware and hover works",
          pol in ("Click to focus", "ClickToFocus") and s and s[2] == "cfB", [pol, s])
    # unload restores native FFM at runtime; load takes over again
    qd("/Effects", "org.kde.kwin.Effects.unloadEffect", "ashlar_cursorfocus"); time.sleep(0.3)
    pol = runtime_policy()
    send("m 200 400", "s 30", "m 205 405"); s = settle(500)
    check("unloadEffect: native FocusFollowsMouse restored and working",
          pol in ("Focus follows mouse", "FocusFollowsMouse") and s and s[2] == "cfA", [pol, s])
    ok = qd("/Effects", "org.kde.kwin.Effects.loadEffect", "ashlar_cursorfocus"); time.sleep(0.3)
    pol = runtime_policy()
    check("loadEffect: popup-aware mode back", ok == "true" and pol in ("Click to focus", "ClickToFocus"), [ok, pol])

try:
    {"cursor": run_cursor, "hover": run_hover, "popup": run_popup, "native": run_native}[scenario]()
except Exception as e:
    check("driver exception", False, repr(e))
finally:
    json.dump(results, open(RESULTS, "w"), indent=1)
    for a in apps: a.terminate()
    fake.stdin.close()
