#!/usr/bin/env python3
"""Runs INSIDE the isolated nested kwin_wayland (started by nested-test.py).
White test windows on a black (empty) nested screen, so a window's mean grey
equals its painted opacity. Measures with spectacle + magick like the live tests.
usage: driver.py <client binary> <evidence dir> <results.json>"""
import json, os, subprocess as sp, sys, time

CLIENT, EVID, RES = sys.argv[1:4]
results, procs, n = [], [], [0]
EFFECT = "ashlar_inactive_opacity"
WINS = {  # caption -> (app id, frame x, y)
    "ioA": ("iotest", 20, 20), "ioB": ("iotest", 440, 20), "Picture-in-Picture ioP": ("iotest", 860, 20),
    "ioPad": ("iotest", 20, 400), "ioPin": ("iotest", 440, 400), "ioMpv": ("mpv", 860, 400),
    "ioOther": ("iotest", 440, 20),   # same place as ioB, but moved to desktop 2: must never show through
}
W, H = 380, 300
COLOR = os.path.join(EVID, "colour")
open(COLOR, "w").write("white")


def client_repaint():
    """KWin shows a window-opacity change only once the client damages its surface
    (same with no effect loaded): flip the test clients black and back to white."""
    for c in ("black", "white"):
        open(COLOR, "w").write(c)
        time.sleep(0.3)


def check(name, ok, detail):
    results.append({"name": name, "ok": bool(ok), "detail": detail})
    json.dump(results, open(RES, "w"), indent=1)


def q(*args):
    return sp.run(["qdbus6", "org.kde.KWin", *args], capture_output=True, text=True).stdout.strip()


def kscript(body):
    n[0] += 1
    d = os.path.join(EVID, f"script{n[0]}")
    os.makedirs(d)
    path = os.path.join(d, "main.js")
    open(path, "w").write(body)
    q("/Scripting", "org.kde.kwin.Scripting.loadScript", path, f"iotest{n[0]}")
    q("/Scripting", "org.kde.kwin.Scripting.start")
    time.sleep(0.4)
    q("/Scripting", "org.kde.kwin.Scripting.unloadScript", f"iotest{n[0]}")


def byCaption(cap, js):
    kscript("workspace.windowList().forEach(function (w) { if (w.caption === %s) { %s } });" % (json.dumps(cap), js))


def activate(cap):
    byCaption(cap, "workspace.activeWindow = w;")
    time.sleep(0.5)   # fade is 150 ms


def config(key, value, group="Effect-" + EFFECT):
    sp.run(["kwriteconfig6", "--file", "kwinrc", "--group", group, "--key", key, value], check=True)


def shot(tag):
    path = os.path.join(EVID, f"{len(results):02d}-{tag}.png")
    sp.run(["spectacle", "-b", "-n", "-f", "-o", path], timeout=20, capture_output=True)
    for _ in range(50):
        if os.path.exists(path) and os.path.getsize(path) > 0:
            break
        time.sleep(0.1)
    return path


def mean(path, x, y, w, h):
    out = sp.run(["magick", path, "-crop", f"{w}x{h}+{x}+{y}", "+repage", "-colorspace", "Gray",
                  "-format", "%[fx:mean]", "info:"], capture_output=True, text=True).stdout
    return round(float(out), 3) if out else None


def interior(path, cap):
    _, x, y = WINS[cap]
    return mean(path, x + 40, y + 70, W - 80, H - 100)   # well inside the client, below the title bar


def all_means(path):
    return {c: interior(path, c) for c in WINS if c != "ioOther"}


def near(v, want, tol=0.02):
    return v is not None and abs(v - want) <= tol


try:
    for cap, (app, x, y) in WINS.items():
        procs.append(sp.Popen([CLIENT, cap, app], env=dict(os.environ, IO_COLOR_FILE=COLOR)))
    time.sleep(2.5)
    js = []
    for cap, (app, x, y) in WINS.items():
        js.append("if (w.caption === %s) w.frameGeometry = {x: %d, y: %d, width: %d, height: %d};"
                  % (json.dumps(cap), x, y, W, H))
    kscript("workspace.windowList().forEach(function (w) { %s });" % " ".join(js))
    kscript("workspace.createDesktop(1, 'two');")
    byCaption("ioOther", "w.desktops = [workspace.desktops[1]];")
    byCaption("ioPad", "w.keepAbove = true; w.skipSwitcher = true;")
    byCaption("ioPin", "w.keepAbove = true; w.onAllDesktops = true;")
    activate("ioA")
    base = all_means(shot("baseline-effect-off"))
    check("baseline (effect not loaded): every white window is opaque", all(near(v, 1.0) for v in base.values()), base)

    q("/Effects", "org.kde.kwin.Effects.loadEffect", EFFECT)
    time.sleep(0.6)
    check("effect loads", q("/Effects", "org.kde.kwin.Effects.isEffectLoaded", EFFECT) == "true", "")
    m = all_means(shot("loaded-A-active"))
    check("active A opaque, inactive B at 90%", near(m["ioA"], 1.0) and near(m["ioB"], 0.9), m)
    check("exclusions opaque: PiP, pad (keepAbove+skipSwitcher), pinned, mpv class",
          all(near(m[c], 1.0) for c in ("Picture-in-Picture ioP", "ioPad", "ioPin", "ioMpv")), m)

    activate("ioB")
    m = all_means(shot("B-active"))
    check("focus switch: A fades to 90%, B back to opaque", near(m["ioA"], 0.9) and near(m["ioB"], 1.0), m)

    activate("ioA")
    byCaption("ioB", "w.fullScreen = true;")
    time.sleep(0.6)
    activate("ioA")
    p = shot("B-fullscreen-inactive")
    corner = mean(p, 1100, 720, 120, 60)   # only B (fullscreen) covers this, black behind
    check("an unfocused fullscreen window stays opaque", near(corner, 1.0), {"corner": corner})
    byCaption("ioB", "w.fullScreen = false;")
    time.sleep(0.4)
    kscript("workspace.windowList().forEach(function (w) { if (w.caption === 'ioB') "
            "w.frameGeometry = {x: 440, y: 20, width: %d, height: %d}; });" % (W, H))
    activate("ioA")
    m = all_means(shot("B-left-fullscreen"))
    check("after leaving fullscreen it is translucent again", near(m["ioB"], 0.9), m)

    config("Opacity", "80")
    q("/Effects", "org.kde.kwin.Effects.reconfigureEffect", EFFECT)
    time.sleep(0.5)
    m = all_means(shot("opacity-80"))
    check("reconfigure to 80% applies live", near(m["ioB"], 0.8), m)
    config("Opacity", "90")
    config("KeepAboveOpaque", "false")
    q("/Effects", "org.kde.kwin.Effects.reconfigureEffect", EFFECT)
    time.sleep(0.5)
    m = all_means(shot("pins-included"))
    check("KeepAboveOpaque=false: pin translucent, pad and PiP still opaque",
          near(m["ioPin"], 0.9) and near(m["ioPad"], 1.0) and near(m["Picture-in-Picture ioP"], 1.0), m)
    config("KeepAboveOpaque", "true")
    q("/Effects", "org.kde.kwin.Effects.reconfigureEffect", EFFECT)

    config("Strength", "20", "Effect-diminactive")
    q("/Effects", "org.kde.kwin.Effects.loadEffect", "diminactive")
    time.sleep(0.8)
    activate("ioA")
    m = all_means(shot("alongside-dim"))
    # PiP is dimmed but not made translucent: it is the dim-only reference.
    dim_only = m["Picture-in-Picture ioP"]
    check("alongside Dim inactive 20%: inactive B = dim x 90%, focused A untouched",
          dim_only is not None and dim_only < 0.95 and near(m["ioB"], dim_only * 0.9) and near(m["ioA"], 1.0), m)
    q("/Effects", "org.kde.kwin.Effects.unloadEffect", "diminactive")
    time.sleep(0.5)

    # An explicit per-app opacity (window rule / script) set while B is held at 90%:
    # it wins, B shows exactly its own 70% (not 63%, not opaque).
    byCaption("ioB", "w.opacity = 0.7;")
    time.sleep(0.6)
    activate("ioA")
    client_repaint()
    m = all_means(shot("own-opacity-70"))
    check("own opacity 0.7 wins: inactive B at 70%, not multiplied or forced opaque", near(m["ioB"], 0.7), m)
    q("/Effects", "org.kde.kwin.Effects.unloadEffect", EFFECT)
    time.sleep(0.5)
    m = all_means(shot("own-opacity-70-unloaded"))
    check("control: effect unloaded, B at its own 70%", near(m["ioB"], 0.7), m)
    q("/Effects", "org.kde.kwin.Effects.loadEffect", EFFECT)
    time.sleep(0.5)
    byCaption("ioB", "w.opacity = 1.0;")
    time.sleep(0.4)
    client_repaint()

    q("/Effects", "org.kde.kwin.Effects.unloadEffect", EFFECT)
    time.sleep(0.6)
    m = all_means(shot("unloaded"))
    check("unloading restores every window exactly (means equal the baseline)", m == base, {"after": m, "base": base})
except Exception as e:  # noqa: BLE001
    check("driver crashed", False, repr(e))
finally:
    for p in procs:
        p.kill()
    json.dump(results, open(RES, "w"), indent=1)
