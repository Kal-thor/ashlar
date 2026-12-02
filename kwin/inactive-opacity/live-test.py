#!/usr/bin/env python3
"""Live test of inactive transparency in the running session (own test windows only).

Guards: refuses when the screen is locked or the scratchpad holds/shows windows.
Runs on a spare desktop, then puts the original desktop and focused window back.
Opacity is solved independent of the background: each window is measured white and
black with the effect loaded and unloaded; a = (W_on - B_on) / (W_off - B_off).
Dim inactive (and the pad dim) multiply both and cancel out.
usage: live-test.py <new evidence dir>"""
import json, os, re, subprocess as sp, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
EVID = os.path.abspath(sys.argv[1])
os.makedirs(EVID, exist_ok=False)
EFFECT = "ashlar_inactive_opacity"
COLOR = os.path.join(EVID, "colour")
CLIENT = os.path.join(EVID, "io-client")
results, procs, n = [], {}, [0]


def run(*a, **k):
    return sp.run(list(a), capture_output=True, text=True, **k).stdout.strip()


def q(*args):
    return run("qdbus6", "org.kde.KWin", *args)


def check(name, ok, detail):
    results.append({"name": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + " :: " + json.dumps(detail), flush=True)
    json.dump(results, open(os.path.join(EVID, "results.json"), "w"), indent=1)


def kscript(body, tag="IOLIVE"):
    """Run a throwaway KWin script; return its journal lines that start with tag."""
    n[0] += 1
    d = os.path.join(EVID, f"script{n[0]}")
    os.makedirs(d)
    open(os.path.join(d, "main.js"), "w").write(body)
    since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 1))
    name = f"iolive{os.getpid()}_{n[0]}"
    q("/Scripting", "org.kde.kwin.Scripting.loadScript", os.path.join(d, "main.js"), name)
    q("/Scripting", "org.kde.kwin.Scripting.start")
    time.sleep(0.5)
    while q("/Scripting", "org.kde.kwin.Scripting.unloadScript", name) == "true":
        pass
    out = run("journalctl", "--user", "--since", since, "-o", "cat", "--no-pager")
    return [l.split(tag + " ", 1)[1] for l in out.splitlines() if (tag + " ") in l and name not in l]


def geometry(caption):
    lines = kscript("workspace.windowList().forEach(function (w) { if (w.caption === %s) "
                    "print('IOLIVE ' + [w.x, w.y, w.width, w.height, w.active, w.keepAbove, w.skipSwitcher, w.fullScreen].join(' ')); });"
                    % json.dumps(caption))
    if not lines:
        return None
    v = lines[-1].split()
    return {"x": float(v[0]), "y": float(v[1]), "w": float(v[2]), "h": float(v[3]), "active": v[4] == "true",
            "keepAbove": v[5] == "true", "skipSwitcher": v[6] == "true", "fullScreen": v[7] == "true"}


def activate(caption):
    kscript("workspace.windowList().forEach(function (w) { if (w.caption === %s) workspace.activeWindow = w; });"
            % json.dumps(caption))
    time.sleep(0.5)


def shot(tag):
    path = os.path.join(EVID, f"{len(results):02d}-{n[0]:02d}-{tag}.png")
    sp.run(["spectacle", "-b", "-n", "-f", "-o", path], timeout=30, capture_output=True)
    for _ in range(50):
        if os.path.exists(path) and os.path.getsize(path) > 0:
            break
        time.sleep(0.1)
    time.sleep(0.2)
    return path


def mean(path, box):
    x, y, w, h = box
    out = run("magick", path, "-crop", f"{w}x{h}+{x}+{y}", "+repage", "-colorspace", "Gray", "-format", "%[fx:mean]", "info:")
    return float(out)


def centre_box(g, size=80):
    return (int(g["x"] + g["w"] / 2 - size / 2), int(g["y"] + g["h"] / 2 - size / 2 + 12), size, size)


def colour(c):
    open(COLOR, "w").write(c)
    time.sleep(0.35)


def solve(boxes, tag):
    """boxes: name -> crop box. Returns name -> opacity factor a."""
    if run("qdbus6", "org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver.GetActive") == "true":
        raise RuntimeError("screen locked during the test: results would be meaningless")
    m = {}
    for state in ("on", "off"):
        if state == "off":
            q("/Effects", "org.kde.kwin.Effects.unloadEffect", EFFECT)
            time.sleep(0.4)
        for c in ("white", "black"):
            colour(c)
            p = shot(f"{tag}-{state}-{c}")
            for k, b in boxes.items():
                m[(k, state, c)] = mean(p, b)
        if state == "off":
            q("/Effects", "org.kde.kwin.Effects.loadEffect", EFFECT)
            time.sleep(0.5)
    colour("white")
    out = {}
    for k in boxes:
        den = m[(k, "off", "white")] - m[(k, "off", "black")]
        out[k] = round((m[(k, "on", "white")] - m[(k, "on", "black")]) / den, 3) if den > 0.05 else None
    return out


def launch(caption, app="iotest"):
    env = dict(os.environ, IO_COLOR_FILE=COLOR)
    procs[caption] = sp.Popen([CLIENT, caption, app], env=env, stdout=sp.DEVNULL, stderr=sp.DEVNULL)


def near(v, want, tol=0.03):
    return v is not None and abs(v - want) <= tol


# ---------------------------------------------------------------- guards
if run("qdbus6", "org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver.GetActive") == "true":
    sys.exit("screen is locked: not testing")
pad = kscript("var n = 0; workspace.windowList().forEach(function (w) { if ((w.normalWindow || w.dialog) && w.skipSwitcher "
              "&& w.keepAbove) n++; }); print('IOLIVE pad ' + n + ' ' + workspace.currentDesktop.x11DesktopNumber + ' '"
              " + (workspace.activeWindow ? workspace.activeWindow.internalId : ''));")
_, padn, desk0, active0 = (pad[-1].split() + [""])[:4]
if int(padn):
    sys.exit("scratchpad holds windows: not testing")
print(f"start: desktop {desk0}, active {active0}", flush=True)
sp.run(["g++", "-O1", "-fPIC", os.path.join(HERE, "nested-test", "client.cpp"), "-o", CLIENT,
        *run("pkg-config", "--cflags", "--libs", "Qt6Gui").split()], check=True)
open(COLOR, "w").write("white")
rc_before = open(os.path.expanduser("~/.config/kwinrc"), "rb").read()
cfg = {k: run("kreadconfig6", "--file", "kwinrc", "--group", "Effect-" + EFFECT, "--key", k)
       for k in ("Opacity", "FadeDuration", "KeepAboveOpaque", "Mode")}
check("config under test (kwinrc)", cfg.get("Opacity") in ("", "90"), cfg)

count = int(q("/VirtualDesktopManager", "org.freedesktop.DBus.Properties.Get", "org.kde.KWin.VirtualDesktopManager", "count") or 1)
test_desktop = count   # the dynamic-desktops spare (empty) desktop
try:
    q("/KWin", "org.kde.KWin.setCurrentDesktop", str(test_desktop))
    time.sleep(0.6)
    q("/Effects", "org.kde.kwin.Effects.unloadEffect", EFFECT)
    for c in ("ioLiveA", "ioLiveB", "Picture-in-Picture ioLiveP"):
        launch(c)
        time.sleep(0.8)
    time.sleep(1.5)
    activate("ioLiveA")
    base = shot("baseline-never-loaded")
    q("/Effects", "org.kde.kwin.Effects.loadEffect", EFFECT)
    time.sleep(0.6)
    check("effect loaded live", q("/Effects", "org.kde.kwin.Effects.isEffectLoaded", EFFECT) == "true", "")
    gA, gB, gP = geometry("ioLiveA"), geometry("ioLiveB"), geometry("Picture-in-Picture ioLiveP")
    check("PiP test window was pinned by the pip script (keepAbove)", gP and gP["keepAbove"], gP)
    boxes = {"A": centre_box(gA), "B": centre_box(gB), "PiP": centre_box(gP, 40)}
    a = solve(boxes, "A-active")
    check("A focused: A opaque, B 90%, PiP opaque", near(a["A"], 1) and near(a["B"], 0.9) and near(a["PiP"], 1), a)

    # Class list (mpv default), our own overlays (org.qt-project.qml = cheat sheet/picker class)
    # and an explicit per-app opacity (rule-like, set on the window): ratio on/off must stay 1.
    launch("ioLiveMpv", "mpv")
    launch("ioLiveQml", "org.qt-project.qml")
    launch("ioLiveRule")
    time.sleep(2.0)
    kscript("workspace.windowList().forEach(function (w) { if (w.caption === 'ioLiveRule') w.opacity = 0.7; });")
    activate("ioLiveA")
    colour("black")   # KWin shows a window-opacity change only after the client damages its
    colour("white")   # surface (also with no effect loaded), so make the clients repaint once
    ex = {c: geometry(c) for c in ("ioLiveMpv", "ioLiveQml", "ioLiveRule")}
    gB = geometry("ioLiveB")   # the new tiles moved it
    print("geometries", json.dumps({**ex, "B": gB}), flush=True)
    tl = lambda g: (int(g["x"] + 30), int(g["y"] + 50), 60, 60)   # top-left: never under the corner PiP
    a = solve({**{c: tl(g) for c, g in ex.items() if g}, "B": tl(gB)}, "exclusions")
    check("excluded class (mpv), cheat-sheet class and own opacity (0.7) are not made translucent",
          all(near(a.get(c), 1) for c in ex) and near(a["B"], 0.9), a)
    for c in ("ioLiveMpv", "ioLiveQml", "ioLiveRule"):
        procs.pop(c).kill()
    time.sleep(1.0)
    launch("ioLivePin")
    time.sleep(1.5)
    kscript("workspace.windowList().forEach(function (w) { if (w.caption === 'ioLivePin') "
            "{ w.skipPager = true; w.keepAbove = true; w.onAllDesktops = true; } });")   # what pin-window sets
    time.sleep(0.5)
    activate("ioLiveA")
    gPin = geometry("ioLivePin")
    a = solve({"pin": tl(gPin)}, "pinned")
    check("pinned (skipPager+keepAbove, all desktops) unfocused window stays opaque (KeepAboveOpaque default)",
          gPin and gPin["keepAbove"] and not gPin["active"] and near(a["pin"], 1), {"a": a, "pin": gPin})
    procs.pop("ioLivePin").kill()
    time.sleep(1.0)
    gA, gB = geometry("ioLiveA"), geometry("ioLiveB")
    boxes = {"A": centre_box(gA), "B": centre_box(gB), "PiP": centre_box(gP, 40)}

    activate("ioLiveB")
    a = solve(boxes, "B-active")
    check("focus switch: A 90%, B opaque", near(a["A"], 0.9) and near(a["B"], 1), a)
    activate("ioLiveA")

    kscript("workspace.windowList().forEach(function (w) { if (w.caption === 'ioLiveB') w.fullScreen = true; });")
    time.sleep(0.8)
    activate("ioLiveA")
    gBf = geometry("ioLiveB")
    a = solve({"Bfull": (1500, 300, 80, 80)}, "B-fullscreen")
    check("unfocused fullscreen window stays opaque", gBf and gBf["fullScreen"] and not gBf["active"] and near(a["Bfull"], 1),
          {"a": a, "B": gBf})
    kscript("workspace.windowList().forEach(function (w) { if (w.caption === 'ioLiveB') w.fullScreen = false; });")
    time.sleep(0.8)

    # Scratchpad: open the (empty) pad, new windows are captured into it.
    sp.run(["qdbus6", "org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component.invokeShortcut",
            "ScratchpadToggle"])
    time.sleep(0.6)
    launch("ioLivePad1")
    time.sleep(1.2)
    launch("ioLivePad2")
    time.sleep(1.5)
    g1, g2 = geometry("ioLivePad1"), geometry("ioLivePad2")
    a = solve({"pad1": centre_box(g1), "pad2": centre_box(g2)}, "pad")
    check("scratchpad windows (focused and unfocused) stay opaque",
          g1 and g1["skipSwitcher"] and g1["keepAbove"] and not g1["active"] and near(a["pad1"], 1) and near(a["pad2"], 1),
          {"a": a, "pad1": g1, "pad2": g2})
    sp.run(["qdbus6", "org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component.invokeShortcut",
            "ScratchpadToggle"])   # hide the pad (its dim goes away), then close its windows
    time.sleep(0.6)
    for c in ("ioLivePad1", "ioLivePad2"):
        procs.pop(c).kill()
    time.sleep(0.8)
    left = kscript("var n = 0; workspace.windowList().forEach(function (w) { if ((w.normalWindow || w.dialog) && "
                   "w.skipSwitcher && w.keepAbove) n++; }); print('IOLIVE ' + n);")
    activate("ioLiveA")
    q("/Effects", "org.kde.kwin.Effects.unloadEffect", EFFECT)
    time.sleep(0.5)
    after = shot("unloaded")
    # Diff mask, eroded by 1 px: 1-2 px focus-border lines (border state, not opacity) drop out;
    # any window left translucent would leave a solid area.
    mask = os.path.join(EVID, "unloaded-diff.png")
    sp.run(["magick", "compare", "-fuzz", "1%", "-highlight-color", "white", "-lowlight-color", "black",
            base, after, mask], capture_output=True)
    raw = run("magick", mask, "-colorspace", "Gray", "-format", "%[fx:round(mean*w*h)]", "info:")
    solid = run("magick", mask, "-colorspace", "Gray", "-morphology", "Erode", "Square:1",
                "-format", "%[fx:round(mean*w*h)]", "info:")
    check("toggle off restores the screen (differing pixels vs never-loaded baseline, 1% fuzz, thin lines ignored)",
          solid != "" and int(solid) < 200, {"differing_pixels": raw, "after_erode": solid, "pad_windows_left": left})
    q("/Effects", "org.kde.kwin.Effects.loadEffect", EFFECT)
    time.sleep(0.5)
    activate("ioLiveA")
    shot("visual-final")
finally:
    for p in procs.values():
        p.kill()
    time.sleep(0.5)
    if q("/Effects", "org.kde.kwin.Effects.isEffectLoaded", EFFECT) != "true":
        q("/Effects", "org.kde.kwin.Effects.loadEffect", EFFECT)
    q("/KWin", "org.kde.KWin.setCurrentDesktop", desk0)
    time.sleep(0.5)
    if active0:
        kscript("workspace.windowList().forEach(function (w) { if (String(w.internalId) === %s) workspace.activeWindow = w; });"
                % json.dumps(active0))
def without_tiling(b):
    """kwinrc minus KWin's own [Tiling][...] groups (it writes one for each new desktop)."""
    out, skip = [], False
    for line in b.decode(errors="replace").splitlines():
        if line.startswith("["):
            skip = line.startswith("[Tiling]")
        if not skip:
            out.append(line)
    return out


rc_after = open(os.path.expanduser("~/.config/kwinrc"), "rb").read()
check("kwinrc unchanged by the test (KWin's own [Tiling] groups ignored)",
      without_tiling(rc_after) == without_tiling(rc_before), len(rc_after) - len(rc_before))
ok = sum(r["ok"] for r in results)
print(f"SUMMARY {ok}/{len(results)} passed; evidence {EVID}")
sys.exit(0 if ok == len(results) else 1)
