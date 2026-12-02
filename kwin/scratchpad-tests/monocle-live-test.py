#!/usr/bin/env python3
"""Guarded live test for Monocle inside the scratchpad (Meta+M routing).

Usage: python3 monocle-live-test.py <new evidence dir>

Refuses a locked screen, an open pad or anything already in the pad (your own pad windows are
never touched). Works on a spare desktop with its own Konsoles, and puts
the original desktop back. It drives the actions over D-Bus, so it proves the
routing, not the physical key — check `ashlar-pad-monocle-key --check` for that.
"""
import json
import pathlib
import subprocess
import sys
import time

EVIDENCE = pathlib.Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else None
if EVIDENCE is None or EVIDENCE.exists():
    raise SystemExit("usage: monocle-live-test.py <new evidence dir>")
EVIDENCE.mkdir(parents=True)

checks = []
probe_seq = 0
KWINRC = pathlib.Path.home() / ".config/kwinrc"

PROBE = """
var out = [];
var ws = workspace.windowList();
for (var i = 0; i < ws.length; i++) {
    var w = ws[i];
    if (!w.normalWindow || !w.resourceClass) continue;
    out.push({cls: String(w.resourceClass), cap: String(w.caption), above: w.keepAbove,
              below: w.keepBelow, pager: w.skipPager, switcher: w.skipSwitcher, min: w.minimized,
              max: w.maximizeMode, x: w.frameGeometry.x, y: w.frameGeometry.y,
              w: w.frameGeometry.width, h: w.frameGeometry.height});
}
print("MONOPROBE " + JSON.stringify({cur: workspace.currentDesktop.name,
      active: workspace.activeWindow ? String(workspace.activeWindow.caption) : "", windows: out}));
"""


def run(*args, timeout=20):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout.strip()


def kwin_pid():
    return run("pgrep", "-x", "kwin_wayland").split()[0]


def action(name):
    run("qdbus6", "org.kde.kglobalaccel", "/component/kwin",
        "org.kde.kglobalaccel.Component.invokeShortcut", name)
    time.sleep(1.2)


def probe():
    global probe_seq
    probe_seq += 1
    name = "monoprobe%d" % probe_seq
    path = EVIDENCE / (name + ".js")
    path.write_text(PROBE)
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", str(path), name)
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start")
    deadline, line = time.time() + 10, None
    while time.time() < deadline and line is None:
        time.sleep(0.4)
        out = run("journalctl", "--user", "_PID=" + kwin_pid(), "-g", "MONOPROBE",
                  "--no-pager", "--since", "-30s", "-o", "cat")
        for candidate in reversed(out.splitlines()):
            if candidate.startswith("MONOPROBE "):
                line = candidate
                break
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name)
    if line is None:
        raise SystemExit("probe produced no output")
    state = json.loads(line[len("MONOPROBE "):])
    (EVIDENCE / ("probe%d.json" % probe_seq)).write_text(json.dumps(state, indent=1))
    return state


def win(state, part):
    for w in state["windows"]:
        if part in w["cap"]:
            return w
    return None


def rect(w):
    return (w["x"], w["y"], w["w"], w["h"])


def focus(part):
    path = EVIDENCE / ("focus-%s.js" % part)
    path.write_text("""
var ws = workspace.windowList();
for (var i = 0; i < ws.length; i++) {
    if (String(ws[i].caption).indexOf("%s") !== -1) { workspace.activeWindow = ws[i]; }
}
""" % part)
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", str(path), "mfocus")
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start")
    time.sleep(0.8)
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", "mfocus")


def tiling_groups():
    return [l.strip() for l in KWINRC.read_text().splitlines() if l.startswith("[Tiling]")]


def drop_tiling_groups(added):
    if not added:
        return
    lines, out, i = KWINRC.read_text().split("\n"), [], 0
    while i < len(lines):
        if lines[i].strip() in added:
            i += 1
            while i < len(lines) and not lines[i].startswith("["):
                i += 1
            continue
        out.append(lines[i])
        i += 1
    KWINRC.write_text("\n".join(out))


def check(label, ok):
    checks.append((label, bool(ok)))
    print(("PASS " if ok else "FAIL ") + label)


# --- guards -----------------------------------------------------------------
if run("qdbus6", "org.freedesktop.ScreenSaver", "/ScreenSaver",
       "org.freedesktop.ScreenSaver.GetActive") == "true":
    raise SystemExit("BLOCKED: the screen is locked")

start = probe()
pads = [w for w in start["windows"] if w["pager"] and w["switcher"]]
if pads:
    raise SystemExit("BLOCKED: something is in the scratchpad (%s); no desktop actions taken"
                     % ", ".join(w["cls"] for w in pads))
home_desktop = start["cur"]
tiling_before, kwinrc_before = tiling_groups(), KWINRC.read_text()
print("starting on %s" % home_desktop)

konsoles = []
monocle_on = False
try:
    action("DynamicDesktop5")
    state = probe()
    check("spare desktop 5 is current", state["cur"] == "Desktop 5")
    if state["cur"] != "Desktop 5":
        raise SystemExit("could not get a spare desktop")

    def konsole(title):
        p = subprocess.Popen(["konsole", "--separate", "--hide-menubar", "--hide-tabbar",
                              "-p", "tabtitle=" + title, "-e", "sleep", "300"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        konsoles.append(p)
        deadline = time.time() + 20
        while time.time() < deadline:
            time.sleep(1.0)
            if win(probe(), title):
                return
        raise SystemExit("konsole %s never appeared" % title)

    # --- pad closed: the desktop behind gets Monocle ------------------------
    konsole("monoA")
    konsole("monoB")
    before = probe()
    a, b = win(before, "monoA"), win(before, "monoB")
    check("two tiles on the desktop to start with", rect(a) != rect(b))
    action("ScratchpadMonocle")
    after = probe()
    a2, b2 = win(after, "monoA"), win(after, "monoB")
    check("pad closed: Krohnkite Monocle makes the tiles identical (%s)" % (rect(a2),),
          rect(a2) == rect(b2))
    action("KrohnkiteNextLayout")  # back off Monocle for the rest of the test
    time.sleep(0.5)

    # --- pad open: Monocle acts on the pad, not the desktop -----------------
    focus("monoA")
    action("ScratchpadSend")
    focus("monoB")
    action("ScratchpadSend")
    action("ScratchpadToggle")
    state = probe()
    a, b = win(state, "monoA"), win(state, "monoB")
    check("both test windows are in the open pad", a["above"] and b["above"] and a["pager"])
    check("pad: two tiles", rect(a) != rect(b))
    konsole("monoC")  # a window on the desktop behind, for the no-interference check
    behind_before = rect(win(probe(), "monoC"))

    action("ScratchpadMonocle")
    monocle_on = True
    state = probe()
    a, b = win(state, "monoA"), win(state, "monoB")
    check("pad Monocle: both pad windows fill the pad (%s)" % (rect(a),), rect(a) == rect(b))
    check("pad Monocle: pad area is 97%% of the work area", abs(a["w"] - 1862) <= 4 and abs(a["h"] - 1019) <= 4)
    check("pad Monocle leaves the desktop behind alone",
          rect(win(probe(), "monoC")) == behind_before)

    # focus keys cycle while every window has the same rect
    focus("monoA")
    action("ScratchpadFocusRight")
    check("pad Monocle: focus right cycles to the other window", "monoB" in probe()["active"])
    action("ScratchpadFocusRight")
    check("pad Monocle: and wraps back round", "monoA" in probe()["active"])

    # resize keys cannot break the full-pad rect
    action("ScratchpadGrowWidth")
    state = probe()
    check("pad Monocle: resize keys are ignored", rect(win(state, "monoA")) == rect(a))

    action("ScratchpadMonocle")
    monocle_on = False
    state = probe()
    check("pad Monocle off: tiles are back", rect(win(state, "monoA")) != rect(win(state, "monoB")))

    # --- closing the pad forgets it ----------------------------------------
    action("ScratchpadMonocle")
    monocle_on = True
    action("ScratchpadToggle")  # close
    action("ScratchpadToggle")  # reopen
    monocle_on = False
    state = probe()
    check("reopening the pad comes back tiled, not in Monocle",
          rect(win(state, "monoA")) != rect(win(state, "monoB")))
finally:
    state = probe()
    if monocle_on:
        action("ScratchpadMonocle")
    for part in ("monoA", "monoB"):
        w = win(state, part)
        if w and w["pager"] and w["switcher"]:
            focus(part)
            action("ScratchpadSend")
    state = probe()
    if any(x["pager"] and x["switcher"] and not x["min"] for x in state["windows"]):
        action("ScratchpadToggle")
    for p in konsoles:
        p.terminate()
    time.sleep(1.5)
    for p in konsoles:
        if p.poll() is None:
            p.kill()
    time.sleep(0.5)
    action("DynamicDesktop" + home_desktop.split()[-1])
    back = probe()
    check("back on %s" % home_desktop, back["cur"] == home_desktop)
    check("no test windows left", not any(win(back, p) for p in ("monoA", "monoB", "monoC")))
    added = set(tiling_groups()) - set(tiling_before)
    drop_tiling_groups(added)
    check("kwinrc is back as it was (%d [Tiling] group(s) removed)" % len(added),
          KWINRC.read_text() == kwinrc_before)

ok = sum(1 for _, good in checks if good)
print("%d/%d checks passed" % (ok, len(checks)))
(EVIDENCE / "results.txt").write_text("\n".join(("PASS " if g else "FAIL ") + l for l, g in checks))
sys.exit(0 if ok == len(checks) else 1)
