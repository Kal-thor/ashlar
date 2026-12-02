#!/usr/bin/env python3
"""Guarded live test for the scratchpad's maximize handling.

Usage: python3 maximize-live-test.py <new evidence dir>

It refuses to run with a locked screen, an open scratchpad or anything already
in the pad (your own pad windows are never touched). It works on a spare desktop with its
own Konsole windows only, and puts the original desktop back at the end.
"""
import json
import os
import pathlib
import subprocess
import sys
import time

EVIDENCE = pathlib.Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else None
if EVIDENCE is None or EVIDENCE.exists():
    raise SystemExit("usage: maximize-live-test.py <new evidence dir>")
EVIDENCE.mkdir(parents=True)

checks = []
probe_seq = 0


def run(*args, timeout=20):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout.strip()


def kwin_pid():
    return run("pgrep", "-x", "kwin_wayland").split()[0]


def action(name):
    run("qdbus6", "org.kde.kglobalaccel", "/component/kwin",
        "org.kde.kglobalaccel.Component.invokeShortcut", name)


PROBE = """
var out = [];
var ws = workspace.windowList();
for (var i = 0; i < ws.length; i++) {
    var w = ws[i];
    if (!w.normalWindow || !w.resourceClass) continue;
    out.push({cls: String(w.resourceClass), cap: String(w.caption), max: w.maximizeMode,
              above: w.keepAbove, below: w.keepBelow, pager: w.skipPager, switcher: w.skipSwitcher,
              min: w.minimized, desk: w.desktops.map(function (d) { return d.name; }).join(","),
              x: w.frameGeometry.x, y: w.frameGeometry.y,
              w: w.frameGeometry.width, h: w.frameGeometry.height});
}
print("MAXPROBE " + JSON.stringify({cur: workspace.currentDesktop.name,
      active: workspace.activeWindow ? String(workspace.activeWindow.caption) : "",
      windows: out}));
"""


def probe():
    """Run a throwaway KWin script and read its line back from the journal."""
    global probe_seq
    probe_seq += 1
    name = "maxprobe%d" % probe_seq
    path = EVIDENCE / (name + ".js")
    path.write_text(PROBE)
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", str(path), name)
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start")
    deadline = time.time() + 10
    line = None
    while time.time() < deadline and line is None:
        time.sleep(0.4)
        out = run("journalctl", "--user", "_PID=" + kwin_pid(), "-g", "MAXPROBE",
                  "--no-pager", "--since", "-30s", "-o", "cat")
        for candidate in reversed(out.splitlines()):
            if candidate.startswith("MAXPROBE "):
                line = candidate
                break
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name)
    if line is None:
        raise SystemExit("probe produced no output")
    state = json.loads(line[len("MAXPROBE "):])
    (EVIDENCE / ("probe%d.json" % probe_seq)).write_text(json.dumps(state, indent=1))
    return state


def win(state, caption_part):
    for w in state["windows"]:
        if caption_part in w["cap"]:
            return w
    return None


def script(body, name):
    path = EVIDENCE / (name + ".js")
    path.write_text(body)
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", str(path), name)
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start")
    time.sleep(0.8)
    run("qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name)


def for_caption(caption, statement, name):
    script("""
var ws = workspace.windowList();
for (var i = 0; i < ws.length; i++) {
    var w = ws[i];
    if (String(w.caption).indexOf("%s") !== -1) { %s }
}
""" % (caption, statement), name)


KWINRC = pathlib.Path.home() / ".config/kwinrc"


def tiling_groups():
    return [l.strip() for l in KWINRC.read_text().splitlines() if l.startswith("[Tiling]")]


def drop_tiling_groups(added):
    """KWin writes a [Tiling][<desktop>][<screen>] group for every new desktop."""
    if not added:
        return 0
    lines = KWINRC.read_text().split("\n")
    out, i, removed = [], 0, 0
    while i < len(lines):
        if lines[i].strip() in added:
            removed += 1
            i += 1
            while i < len(lines) and not lines[i].startswith("["):
                i += 1
            continue
        out.append(lines[i])
        i += 1
    KWINRC.write_text("\n".join(out))
    return removed


def check(label, ok):
    checks.append((label, bool(ok)))
    print(("PASS " if ok else "FAIL ") + label)


# --- guards -----------------------------------------------------------------
if run("qdbus6", "org.freedesktop.ScreenSaver", "/ScreenSaver",
       "org.freedesktop.ScreenSaver.GetActive") == "true":
    raise SystemExit("BLOCKED: the screen is locked")

start = probe()
pads = [w for w in start["windows"] if w["pager"] and w["switcher"] and w["above"]]
hidden_pads = [w for w in start["windows"] if w["pager"] and w["switcher"] and w["min"]]
if pads or hidden_pads:
    raise SystemExit("BLOCKED: something is in the scratchpad (%s); no desktop actions taken"
                     % ", ".join(w["cls"] for w in pads + hidden_pads))
home_desktop = start["cur"]
tiling_before = tiling_groups()
kwinrc_before = KWINRC.read_text()
print("starting on %s" % home_desktop)

konsoles = []
try:
    # --- spare desktop ------------------------------------------------------
    action("DynamicDesktop5")
    time.sleep(1.2)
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

    # --- maximized window in and out ---------------------------------------
    konsole("padmax")
    for_caption("padmax", "w.setMaximize(false, false); w.setMaximize(true, true);", "domax")
    time.sleep(0.8)
    state = probe()
    check("test window is maximized before it goes in", win(state, "padmax")["max"] == 3)

    for_caption("padmax", "workspace.activeWindow = w;", "focus1")
    action("ScratchpadSend")
    time.sleep(1.0)
    action("ScratchpadToggle")
    time.sleep(1.5)
    state = probe()
    w = win(state, "padmax")
    check("in the pad: unmaximized", w["max"] == 0)
    check("in the pad: pad flags set", w["above"] and w["pager"] and w["switcher"])
    # 97% of the 1920x1050 work area, centred
    check("in the pad: takes the pad tile (%dx%d at %d,%d)" % (w["w"], w["h"], w["x"], w["y"]),
          abs(w["w"] - 1862) <= 4 and abs(w["h"] - 1019) <= 4)

    for_caption("padmax", "workspace.activeWindow = w;", "focus2")
    action("ScratchpadSend")
    time.sleep(2.0)
    state = probe()
    w = win(state, "padmax")
    check("out of the pad: maximized again", w["max"] == 3)
    check("out of the pad: pad flags cleared", not w["above"] and not w["pager"] and not w["switcher"])

    # --- an ordinary window still ends up tiled -----------------------------
    for_caption("padmax", "w.setMaximize(false, false);", "unmax")
    time.sleep(1.0)
    konsole("padplain")
    for_caption("padplain", "workspace.activeWindow = w;", "focus3")
    action("ScratchpadSend")
    time.sleep(1.0)
    action("ScratchpadToggle")
    time.sleep(1.5)
    state = probe()
    w = win(state, "padplain")
    check("ordinary window in the pad is not maximized", w["max"] == 0 and w["above"])
    for_caption("padplain", "workspace.activeWindow = w;", "focus4")
    action("ScratchpadSend")
    time.sleep(2.0)
    state = probe()
    w = win(state, "padplain")
    check("ordinary window comes back tiled (below=%s, max=%d)" % (w["below"], w["max"]),
          w["below"] and w["max"] == 0)
finally:
    # --- cleanup ------------------------------------------------------------
    state = probe()
    if any(x["pager"] and x["switcher"] and x["above"] for x in state["windows"]):
        action("ScratchpadToggle")
        time.sleep(1.0)
    for p in konsoles:
        p.terminate()
    time.sleep(1.5)
    for p in konsoles:
        if p.poll() is None:
            p.kill()
    time.sleep(0.5)
    action("DynamicDesktop" + home_desktop.split()[-1])
    time.sleep(1.0)
    back = probe()
    check("back on %s" % home_desktop, back["cur"] == home_desktop)
    check("no test windows left", not win(back, "padmax") and not win(back, "padplain"))
    added = set(tiling_groups()) - set(tiling_before)
    drop_tiling_groups(added)
    check("kwinrc is back as it was (%d [Tiling] group(s) removed)" % len(added),
          KWINRC.read_text() == kwinrc_before)

ok = sum(1 for _, good in checks if good)
print("%d/%d checks passed" % (ok, len(checks)))
(EVIDENCE / "results.txt").write_text("\n".join(("PASS " if g else "FAIL ") + l for l, g in checks))
sys.exit(0 if ok == len(checks) else 1)
