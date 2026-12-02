#!/usr/bin/env python3
"""Live popup classification probe (read-only for your windows).

Loads probe/popupprobe.js into the running KWin, opens each popup kind that can
be opened without real input, records the flags KWin reports, closes it again
(toggle or by re-activating the window that was active before) and unloads the
probe. Needs no new plugin build. Refuses to run on a locked screen.
Usage: live-probe.py <new evidence dir>
"""
import json, os, re, subprocess as sp, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
EVID = os.path.abspath(sys.argv[1])
os.makedirs(EVID, exist_ok=False)
PROBE = os.path.join(HERE, "popupprobe.js")


def run(*cmd, timeout=10):
    r = sp.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r.stdout.strip()


def qd(service, path, method, *args):
    return run("qdbus6", service, path, method, *args)


def has_owner(name):
    out = run("busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
              "org.freedesktop.DBus", "NameHasOwner", "s", name)
    return out.endswith("true")


def locked():
    return qd("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver.GetActive") == "true"


KWIN_PID = run("pgrep", "-x", "kwin_wayland").split()[0]
START = time.strftime("%Y-%m-%d %H:%M:%S")


def journal(pattern):
    return run("journalctl", "--user", f"_PID={KWIN_PID}", "--since", START, "-g", pattern,
               "--no-pager", "-o", "cat", timeout=20).splitlines()


def unload(name):
    for _ in range(10):
        if qd("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name) != "true":
            break


def one_shot(name, body):
    path = os.path.join(EVID, name + ".js")
    open(path, "w").write(body)
    unload(name)
    qd("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", path, name)
    qd("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start")
    time.sleep(0.4)
    unload(name)


def shortcut(component, action):
    qd("org.kde.kglobalaccel", f"/component/{component}", "org.kde.kglobalaccel.Component.invokeShortcut", action)


if locked():
    sys.exit("screen is locked: not probing")
for n in ("org.kde.KWin", "org.kde.plasmashell", "org.kde.kglobalaccel"):
    if not has_owner(n):
        sys.exit(f"{n} not running")
krunner_was_running = has_owner("org.kde.krunner")

unload("popupprobe")
qd("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", PROBE, "popupprobe")
qd("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start")
time.sleep(0.6)
first = [l for l in journal("POPUPPROBE loaded")]
m = re.search(r"active (\{.*\})", first[-1]) if first else None
orig = json.loads(m.group(1)) if m else None
print("active before:", orig and (orig["cls"], orig["cap"]))

# Re-activate the previously active window by pid + caption prefix (closes
# Plasma dialogs, which hide on deactivation).
REFOCUS = """
var ws = workspace.windowList();
for (var i = 0; i < ws.length; i++) {
  var w = ws[i];
  if (w.pid === %d && String(w.caption).slice(0, 40) === %s) { workspace.activeWindow = w; break; }
}
""" % ((orig or {}).get("pid", -1), json.dumps((orig or {}).get("cap", "")))

steps = [
    ("krunner", lambda: qd("org.kde.krunner", "/App", "org.kde.krunner.App.toggleDisplay"), "toggle"),
    ("application launcher shortcut", lambda: shortcut("plasmashell", "activate application launcher"), "refocus"),
    ("clipboard (show-on-mouse-pos)", lambda: shortcut("plasmashell", "show-on-mouse-pos"), "refocus"),
    ("osd text", lambda: qd("org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService.showText",
                             "dialog-information", "popup probe"), "wait"),
    ("notification", lambda: run("notify-send", "-a", "popupprobe", "-t", "2500", "Popup probe", "classification test"), "wait"),
    ("cheat sheet", lambda: qd("io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper.ToggleCheatSheet"), "toggle"),
]
results = []
for label, action, close in steps:
    if locked():
        print("screen locked: stopping"); break
    mark = len(journal("POPUPPROBE"))
    action()
    time.sleep(1.5)
    lines = journal("POPUPPROBE")[mark:]
    if close == "toggle":
        action()
    elif close == "refocus":
        one_shot("popupprobe_refocus", REFOCUS)
    time.sleep(1.2 if close != "wait" else 3.5)
    after = journal("POPUPPROBE")[mark:]
    results.append({"step": label, "events": after})
    print(f"== {label}")
    for l in after:
        print("  ", l[:400])

# Real Qt popups from our own test client (xdg_popup menu, combo, panel-like window).
cmd = os.path.join(EVID, "client-cmd")
open(cmd, "w").write("")
env = dict(os.environ, QML_XHR_ALLOW_FILE_READ="1")
client = sp.Popen(["/usr/lib/qt6/bin/qml", os.path.join(HERE, "..", "nested-test", "popupclient.qml"),
                   "--", "popupprobe-client", cmd], env=env, stdout=sp.DEVNULL,
                  stderr=open(os.path.join(EVID, "client.log"), "w"))
try:
    time.sleep(2.0)
    for kind in ("menu", "combo", "panel"):
        if locked():
            break
        mark = len(journal("POPUPPROBE"))
        open(cmd, "w").write(kind); time.sleep(1.2)
        open(cmd, "w").write("close"); time.sleep(0.8)
        after = journal("POPUPPROBE")[mark:]
        results.append({"step": "client " + kind, "events": after})
        print(f"== client {kind}")
        for l in after:
            print("  ", l[:400])
finally:
    client.terminate()
    try:
        client.wait(5)
    except sp.TimeoutExpired:
        client.kill()
    unload("popupprobe")
    one_shot("popupprobe_refocus", REFOCUS)
    if not krunner_was_running and has_owner("org.kde.krunner"):
        qd("org.kde.krunner", "/MainApplication", "quit")
json.dump(results, open(os.path.join(EVID, "results.json"), "w"), indent=1)
print("probe unloaded:", qd("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.isScriptLoaded", "popupprobe"))
