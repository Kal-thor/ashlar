#!/usr/bin/env python3
"""Live test of float memory on the running session, with its own Konsole/KWrite windows only.

Usage: live-test.py <new evidence dir>
Needs: float-memory loaded, and a loaded copy of the fmprobe.js probe
loaded BEFORE Krohnkite's last config reload (load it, then run ashlar-login-order), so the
probe sees what happens inside Krohnkite's windowAdded. Refuses a locked screen, an open
scratchpad or a protected app in the pad (ASHLAR_TEST_PROTECT), and any Konsole/KWrite window that isn't ours.
Restores: the desktop you were on, the memory (test apps forgotten), any rule it added.
"""
import json, os, subprocess as sp, sys, time, uuid
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVID = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if EVID is None or EVID.exists():
    raise SystemExit("usage: live-test.py <NEW evidence dir>")
EVID.mkdir(parents=True)
TMP = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
STATE = Path.home() / ".local/state/ashlar/float-memory.conf"
TAG = "fmtest-" + uuid.uuid4().hex[:6]
PY = str(Path.home() / ".local/share/ashlar/venv/bin/python")
# Testing a copy loaded under another name (QML is cached by path, so a new version is
# load-tested from a fresh path): KWin.readConfig then reads [Script-<that name>].
SCRIPT = os.environ.get("FLOATMEM_SCRIPT", "ashlar-float-memory")
GROUP = "Script-" + SCRIPT
seq = 0
procs = []
results = []
log = open(EVID / "log.txt", "w")


def out(s):
    print(s, flush=True)
    log.write(s + "\n")
    log.flush()


def cmd(*a, timeout=20):
    return sp.check_output(list(map(str, a)), text=True, timeout=timeout).strip()


def kwin(path, method, *a):
    return cmd("qdbus6", "org.kde.KWin", path, method, *a)


def js(code, wait=0.25):
    global seq
    seq += 1
    name = f"{TAG}{seq}"
    p = TMP / f"{name}.js"
    p.write_text(code)
    kwin("/Scripting", "org.kde.kwin.Scripting.loadScript", p, name)
    kwin("/Scripting", "org.kde.kwin.Scripting.start")
    time.sleep(wait)
    for _ in range(5):
        if kwin("/Scripting", "org.kde.kwin.Scripting.unloadScript", name) != "true":
            break
    p.unlink()


def journal(since):
    return cmd("journalctl", "--user", "--since", since, "-o", "cat", "--no-pager").splitlines()


def state():
    marker = f"{TAG}STATE{seq + 1}"
    js("print(" + json.dumps(marker) + """ + JSON.stringify({desktop: workspace.currentDesktop.id,
        windows: workspace.windowList().filter(function (w) { return w.normalWindow; }).map(function (w) {
        var g = w.frameGeometry, a = workspace.clientArea(0, w); return {caption: w.caption, cls: w.resourceClass,
        pid: w.pid, above: w.keepAbove, below: w.keepBelow, pager: w.skipPager, switcher: w.skipSwitcher, min: w.minimized,
        all: w.onAllDesktops, geometry: [g.x, g.y, g.width, g.height], area: [a.x, a.y, a.width, a.height]}; })}));""")
    for line in reversed(journal("1 minute ago")):
        if marker in line:
            return json.loads(line.split(marker, 1)[1])
    raise RuntimeError("no state")


def win(cls):
    ws = [w for w in state()["windows"] if w["cls"] == cls]
    return ws[0] if ws else None


def wait_for(cls, present=True, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        w = win(cls)
        if (w is not None) == present:
            return w
        time.sleep(0.3)
    raise TimeoutError(f"{cls} present={present} timed out")


def action(name, wait=0.8):
    cmd("qdbus6", "org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component.invokeShortcut", name)
    time.sleep(wait)


def focus(cls):
    js("workspace.activeWindow = workspace.windowList().filter(function (w) { return w.resourceClass === "
       + json.dumps(cls) + "; })[0];", 0.3)


def set_geom(cls, x, y, w, h):
    js("workspace.windowList().filter(function (w) { return w.resourceClass === " + json.dumps(cls)
       + "; }).forEach(function (w) { w.frameGeometry = {x: %d, y: %d, width: %d, height: %d}; });" % (x, y, w, h), 0.5)


def memory():
    if not STATE.exists():
        return {}
    for line in STATE.read_text().splitlines():
        if line.startswith("apps="):
            v = line[5:]
            v = json.loads(v) if v.startswith('"') else v   # QSettings quotes strings with commas
            return json.loads(v)
    return {}


def launch(kind):
    if kind == "konsole":
        args = ["konsole", "--separate", "--hide-menubar", "--hide-tabbar", "-p", f"tabtitle={TAG}", "-e", "sleep", "300"]
        cls = "org.kde.konsole"
    else:
        args = ["kwrite"]
        cls = "org.kde.kwrite"
    p = sp.Popen(args, stdout=sp.DEVNULL, stderr=sp.DEVNULL, start_new_session=True)
    procs.append(p)
    since = time.strftime("%Y-%m-%d %H:%M:%S")
    w = wait_for(cls, True, 12)
    time.sleep(1.6)   # past float-memory's settle period and the 250 ms re-assert
    return p, since, cls


def close(p, cls):
    p.terminate()
    try:
        p.wait(8)
    except sp.TimeoutExpired:
        p.kill()
    wait_for(cls, False, 8)
    time.sleep(0.5)


def check(label, ok, detail=""):
    results.append((label, bool(ok)))
    out(("PASS " if ok else "FAIL ") + label + ("" if ok and not detail else " :: " + str(detail)))


def probe_events(since, cls):
    ev = [l for l in journal(since) if l.startswith("FMPROBE") and f" {cls} " in l]
    (EVID / f"probe-{len(list(EVID.glob('probe-*')))}.txt").write_text("\n".join(ev) + "\n")
    return ev


def apply_rules():
    cmd(PY, ROOT / "tools/ashlar_rules.py", "apply", timeout=30)
    if GROUP != "Script-ashlar-float-memory":
        for key in ("RuledClasses", "FloatRules"):
            v = cmd("kreadconfig6", "--file", "kwinrc", "--group", "Script-ashlar-float-memory", "--key", key)
            cmd("kwriteconfig6", "--file", "kwinrc", "--group", GROUP, "--key", key, v)
        kwin("/KWin", "org.kde.KWin.reconfigure")
    time.sleep(1.5)


def forget(*apps):
    now = int(time.time() * 1000) + 1
    cmd("kwriteconfig6", "--file", "kwinrc", "--group", GROUP, "--key", "Forget",
        json.dumps({a: now for a in apps}))
    kwin("/KWin", "org.kde.KWin.reconfigure")
    time.sleep(1.5)


# ---- guards -----------------------------------------------------------------------------
if cmd("qdbus6", "org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver.GetActive") == "true":
    raise SystemExit("BLOCKED: screen locked; nothing done")
if kwin("/Scripting", "org.kde.kwin.Scripting.isScriptLoaded", SCRIPT) != "true":
    raise SystemExit("BLOCKED: float-memory not loaded")
initial = state()
pads = [w for w in initial["windows"] if w["pager"] and w["switcher"] and w["pid"] > 0
        and w["cls"] not in ("plasmashell", "org.kde.plasmashell", "org.kde.krunner")]
if any(any(p and p in w["cls"].lower() for p in os.environ.get("ASHLAR_TEST_PROTECT", "").lower().split(",")) or not w["min"] for w in pads):
    raise SystemExit("BLOCKED: a protected app (ASHLAR_TEST_PROTECT) in a pad, or a pad open; nothing done")
if any(w["cls"] in ("org.kde.konsole", "org.kde.kwrite") for w in initial["windows"]):
    raise SystemExit("BLOCKED: a Konsole/KWrite window is open that isn't ours; nothing done")
lines = journal("today")
kwin_pid = cmd("pgrep", "-xo", "kwin_wayland")
probe_at = max((i for i, l in enumerate(lines) if "FMPROBE loaded" in l), default=-1)
kk_at = max((i for i, l in enumerate(lines) if "KROHNKITE: configuration reloaded" in l or "KROHNKITE: starting" in l), default=-1)
if probe_at < 0 or probe_at > kk_at:
    raise SystemExit("BLOCKED: load fmprobe.js, then run ashlar-login-order (probe must precede Krohnkite)")
mem_before = memory()
original = initial["desktop"]
rules_before = cmd("kreadconfig6", "--file", "kwinrc", "--group", "Script-ashlar-app-rules", "--key", "RuleList", "--default", "[]")
added_rule = False

try:
    js('workspace.createDesktop(workspace.desktops.length, "Float memory test");'
       ' workspace.currentDesktop = workspace.desktops[workspace.desktops.length - 1];', 0.6)

    # A: float by hand, move, close -> remembered with the final geometry.
    p, since, cls = launch("konsole")
    w = win(cls)
    check("A unknown app opens tiled", w["below"], w)
    focus(cls)
    action("KrohnkiteToggleFloat")
    w = win(cls)
    check("A Meta+T floats it", not w["below"], w)
    check("A Meta+T float is remembered at once", "org.kde.konsole" in memory(), memory())
    set_geom(cls, 333, 222, 820, 520)
    close(p, cls)
    e = memory().get("org.kde.konsole")
    check("A closing it floating remembers the final geometry", e and [e["x"], e["y"], e["w"], e["h"]] == [333, 222, 820, 520], e)

    # B: reopen -> floats before Krohnkite tiles it, at the remembered geometry.
    t0 = time.time()
    p, since, cls = launch("konsole")
    w = win(cls)
    ev = probe_events(since, cls)
    out("\n".join("   " + l for l in ev))
    check("B reopens floating", not w["below"] and not w["pager"], w)
    check("B at the remembered geometry", w["geometry"] == [333, 222, 820, 520], w["geometry"])
    kind = lambda l: l.split(" | ")[0].split(" ")[3]
    # Krohnkite's float commit: keepBelow cleared while our skipPager marker is still on.
    commit = next((i for i, l in enumerate(ev) if kind(l) == "keepBelow" and "below=false" in l and "sp=true" in l), None)
    check("B armed in windowAdded: Krohnkite floated it because of the skip-pager marker", commit is not None, ev[:5])
    commit = commit if commit is not None else 0
    check("B the marker is cleared right after Krohnkite's float commit",
          any(kind(l) == "skipPager" and "sp=false" in l for l in ev[commit + 1:commit + 2]), ev[commit:commit + 2])
    after = ev[commit:]
    tiled_frames = [l for l in ev if kind(l) == "geom" and "below=true" in l]
    check("B no tiled frame: no geometry change while on the tiled layer", not tiled_frames, tiled_frames)
    check("B keepBelow never set again after the float commit", not any("below=true" in l for l in after), after)
    jumps = [l for l in after if kind(l) == "geom"]
    ts = lambda l: int(l.split()[1])
    out("   timing: " + ", ".join(f"+{ts(l) - ts(after[0])} ms {l.split(' | ')[1].split(' below')[0]}" for l in jumps))
    check("B the last geometry change lands on the remembered rect", jumps and "333,222 820x520" in jumps[-1], jumps)
    focus(cls)
    action("KrohnkiteToggleFloat")
    w = win(cls)
    check("B Meta+T still tiles it (Krohnkite's own state was Floating)", w["below"], w)
    check("B tiling it by hand forgets the app", "org.kde.konsole" not in memory(), memory())
    action("KrohnkiteToggleFloat")
    check("B floating it again remembers it again", "org.kde.konsole" in memory(), memory())
    close(p, cls)

    # C: Forget -> reopens tiled.
    forget("org.kde.konsole")
    check("C Forget (settings page key) removes it from the state file", "org.kde.konsole" not in memory(), memory())
    p, since, cls = launch("konsole")
    w = win(cls)
    ev = probe_events(since, cls)
    check("C after Forget it opens tiled, never armed", w["below"] and not any("sp=true" in l for l in ev), ev[:3])

    # D: pin + unpin is not recorded.
    focus(cls)
    action("PinWindow")
    w = win(cls)
    check("D pinned (float via skipPager + above)", w["pager"] and w["above"] and not w["below"], w)
    check("D pin is not recorded", "org.kde.konsole" not in memory(), memory())
    action("PinWindow")
    w = win(cls)
    check("D unpinned back to tiled, not recorded", w["below"] and "org.kde.konsole" not in memory(), [w, memory()])

    # E: scratchpad in and out is not recorded.
    focus(cls)
    action("ScratchpadSend", 1.0)
    w = win(cls)
    check("E sent to the scratchpad", w["switcher"] and w["pager"], w)
    check("E scratchpad is not recorded", "org.kde.konsole" not in memory(), memory())
    focus(cls)
    action("ScratchpadSend", 1.0)
    w = win(cls)
    if w["switcher"]:
        action("ScratchpadSend", 1.0)
        w = win(cls)
    check("E taken back out, tiled, not recorded", w["below"] and not w["switcher"] and "org.kde.konsole" not in memory(), [w, memory()])
    close(p, cls)
    check("C/D/E closing it tiled leaves nothing remembered", "org.kde.konsole" not in memory(), memory())

    # F: an explicit per-app rule wins. Applying rules reloads Krohnkite (every window on
    # other desktops is re-decided on the next visit), so FLOATMEM_SKIP_RULE=1 skips it.
    if os.environ.get("FLOATMEM_SKIP_RULE") == "1":
        raise StopIteration
    p, since, cls = launch("kwrite")
    focus(cls)
    action("KrohnkiteToggleFloat")
    close(p, cls)
    check("F KWrite remembered floating", "org.kde.kwrite" in memory(), memory())
    rules = json.loads(rules_before) + [{"name": TAG, "app": "org.kde.kwrite", "cls": "org.kde.kwrite", "enabled": True, "tiling": "tile"}]
    cmd("kwriteconfig6", "--file", "kwinrc", "--group", "Script-ashlar-app-rules", "--key", "RuleList", json.dumps(rules))
    added_rule = True
    apply_rules()
    p, since, cls = launch("kwrite")
    w = win(cls)
    ev = probe_events(since, cls)
    check("F with a tile rule for KWrite it opens tiled, never armed", w["below"] and not any("sp=true" in l for l in ev), [w, ev[:3]])
    close(p, cls)
except StopIteration:
    out("F skipped (FLOATMEM_SKIP_RULE=1)")
finally:
    for p in procs:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except sp.TimeoutExpired:
                p.kill()
    if added_rule:
        cmd("kwriteconfig6", "--file", "kwinrc", "--group", "Script-ashlar-app-rules", "--key", "RuleList", rules_before)
        apply_rules()
    forget("org.kde.konsole", "org.kde.kwrite")
    cmd("kwriteconfig6", "--file", "kwinrc", "--group", GROUP, "--key", "Forget", "--delete")
    js("var d = workspace.desktops.filter(function (x) { return x.id === " + json.dumps(original) + "; })[0];"
       " if (d) workspace.currentDesktop = d;", 0.5)
    leftover = {k: v for k, v in memory().items() if k not in mem_before}
    out("cleanup: memory now " + json.dumps(memory()) + (" LEFTOVER " + str(leftover) if leftover else ""))

failed = [l for l, ok in results if not ok]
out(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
sys.exit(1 if failed else 0)
