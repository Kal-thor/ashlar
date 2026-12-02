#!/usr/bin/env python3
"""Guarded live test of the menu animations (docs/OVERLAY-FADE.md › Menu animations).

    ~/.local/share/ashlar/venv/bin/python tools/overlay/live-test.py <new evidence dir> [--power] [--only <label part>]

For each preset it writes the keys to kwinrc [Effect-ashlar_overlay_fade] (+ reconfigureEffect),
turns on the per-frame debug log ($XDG_RUNTIME_DIR/ashlar-menuanim-debug), then
  * opens the theme picker with a one-shot test pick of the theme already in use (the helper's apply
    is a no-op for it), so the picker closes itself through the real "print the choice, animate out,
    quit" path;
  * opens the cheat sheet and closes it by focusing a test Konsole (losing focus = animated close);
  * with --power, the power menu the same way, ONLY under a dry-run helper (hand-started here with
    ASHLAR_POWER_DRY_RUN=1 + the flag file, checked by tools/power/live-test/guard.sh); nothing
    is ever chosen in it.
and checks the logged card curves (start/end values, open/close durations), that `scale` never ran on
an overlay while `ashlar_overlay_fade` did, and that the theme choice reached the helper before
the window closed. Works on a spare desktop (DynamicDesktop5) with a test Konsole; refuses a locked
screen (and stops if it locks); every wait has a timeout; kills only PIDs it started; restores the
keys exactly as they were (absent stays absent), the picker style, the desktop, removes added
[Tiling][uuid] groups, the flag files and the probe script.
"""
import json, os, re, shutil, subprocess, sys, time
from pathlib import Path
from jeepney import DBusAddress, new_method_call
from jeepney.io.blocking import open_dbus_connection

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
RT = Path(os.environ["XDG_RUNTIME_DIR"])
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
KWINRC = CONFIG / "kwinrc"
GROUP = "Effect-ashlar_overlay_fade"
KEYS = ["MenuAnimation", "MenuSpeed", "CustomDimDuration", "CustomCardStyle", "CustomCardDuration", "CustomEasing"]
DEBUG_FLAG, DEBUG_LOG = RT / "ashlar-menuanim-debug", RT / "ashlar-menuanim.log"
TESTPICK = RT / "ashlar-themepicker-testpick"
POWER_FLAG = RT / "ashlar-power-dryrun"
PIDS = {"ThemePicker": "ashlar-themepicker.pid", "ShowCheatSheet": "ashlar-cheatsheet.pid",
        "PowerMenu": "ashlar-power.pid"}
NAMES = {"ThemePicker": "themepicker", "ShowCheatSheet": "cheatsheet", "PowerMenu": "power"}

PRESETS = [   # (label, kwinrc keys, picker style)
    ("legacy (absent)", {}, None),
    ("fade normal", {"MenuAnimation": "fade", "MenuSpeed": "normal"}, None),
    ("pop fast", {"MenuAnimation": "pop", "MenuSpeed": "fast"}, None),
    ("pop normal", {"MenuAnimation": "pop", "MenuSpeed": "normal"}, None),
    ("slide relaxed", {"MenuAnimation": "slide", "MenuSpeed": "relaxed"}, None),
    ("drop normal", {"MenuAnimation": "drop", "MenuSpeed": "normal"}, None),
    ("blades normal (blades style)", {"MenuAnimation": "blades", "MenuSpeed": "normal"}, "blades"),
    ("blades normal (grid: side)", {"MenuAnimation": "blades", "MenuSpeed": "normal"}, None),
    ("none", {"MenuAnimation": "none", "MenuSpeed": "relaxed"}, None),
    ("custom slide OutBack 300/200", {"MenuAnimation": "custom", "CustomDimDuration": "200", "CustomCardStyle": "slide",
                                      "CustomCardDuration": "300", "CustomEasing": "OutBack"}, None),
]

conn = open_dbus_connection(bus="SESSION")
PROPS = lambda path, svc="org.kde.KWin": DBusAddress(path, bus_name=svc, interface="org.freedesktop.DBus.Properties")
EFFECTS = DBusAddress("/Effects", bus_name="org.kde.KWin", interface="org.kde.kwin.Effects")
SCRIPTING = DBusAddress("/Scripting", bus_name="org.kde.KWin", interface="org.kde.kwin.Scripting")
GA = DBusAddress("/component/kwin", bus_name="org.kde.kglobalaccel", interface="org.kde.kglobalaccel.Component")
SS = DBusAddress("/ScreenSaver", bus_name="org.freedesktop.ScreenSaver", interface="org.freedesktop.ScreenSaver")
DBUS = DBusAddress("/org/freedesktop/DBus", bus_name="org.freedesktop.DBus", interface="org.freedesktop.DBus")
VDM = "/VirtualDesktopManager"
results, report = [], []
HELPER_LINES = []   # (epoch s, line) from a hand-started dry-run helper's stderr (it isn't in the journal)


class Locked(Exception):
    pass


def call(addr, meth, sig=None, *args):
    return conn.send_and_get_reply(new_method_call(addr, meth, sig, args), timeout=5).body


def prop(path, iface, name):
    return call(PROPS(path), "Get", "ss", iface, name)[0][1]


def locked():
    return bool(call(SS, "GetActive")[0])


def guard():
    if locked():
        raise Locked()


def check(name, ok, detail=""):
    results.append(bool(ok))
    line = ("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else "")
    report.append(line)
    print(line, flush=True)


def kw(group, key, value=None):
    args = ["kwriteconfig6", "--file", "kwinrc", "--group", group, "--key", key]
    subprocess.run(args + (["--delete"] if value is None else [value]), timeout=10, check=True)


def group_keys(text, group):
    m = re.search(r"^\[" + re.escape(group) + r"\]\n((?:[^\[\n].*\n?)*)", text, re.M)
    return dict(re.findall(r"^([^=\n]+)=(.*)$", m.group(1), re.M)) if m else {}


def tiling_groups():
    return set(re.findall(r"^\[Tiling\]\[([^\]]+)\]", KWINRC.read_text(), re.M))


def drop_tiling_groups(uuids):
    text = KWINRC.read_text()
    for u in uuids:
        for m in re.finditer(r"^\[Tiling\]\[" + re.escape(u) + r"\]((?:\[[^\]]+\])*)\n((?:[^\[\n].*\n?)*)", text, re.M):
            groups = ["Tiling", u] + re.findall(r"\[([^\]]+)\]", m.group(1))
            for key in re.findall(r"^([^=\n]+)=", m.group(2), re.M):
                args = ["kwriteconfig6", "--file", "kwinrc"]
                for g in groups:
                    args += ["--group", g]
                subprocess.run(args + ["--key", key, "--delete"], timeout=10)


def pid_of(sc):
    try:
        p = int((RT / PIDS[sc]).read_text())
        return p if os.path.exists(f"/proc/{p}") else 0
    except (OSError, ValueError):
        return 0


def load_script(path, name):
    sid = call(SCRIPTING, "loadScript", "ss", str(path), name)[0]
    call(SCRIPTING, "start")
    return sid


def unload_script(name):
    for _ in range(10):
        if not call(SCRIPTING, "unloadScript", "s", name)[0]:
            break


def focus_pid(pid, work):
    js = work / f"focus-{time.monotonic_ns()}.js"
    js.write_text("for (const w of workspace.windowList()) if (w.pid === %d) workspace.activeWindow = w;\n" % pid)
    name = "menuanimfocus"
    load_script(js, name)
    time.sleep(0.15)
    unload_script(name)


def watch_effects(ms, until_gone_pid=0):
    """Effects seen animating (scale / overlay fade): {name: [first_ms, last_ms]}."""
    seen, t0 = {}, time.monotonic()
    end = t0 + ms / 1000
    while time.monotonic() < end:
        now = int((time.monotonic() - t0) * 1000)
        for e in set(prop("/Effects", "org.kde.kwin.Effects", "activeEffects")) & {"scale", "ashlar_overlay_fade"}:
            seen.setdefault(e, [now, now])[1] = now
        time.sleep(0.003)
    return seen


def log_lines(name):
    if not DEBUG_LOG.exists():
        return []
    return [l for l in DEBUG_LOG.read_text().splitlines() if l.startswith(name + " ")]


def parse(lines):
    plan, frames = None, []
    for l in lines:
        if " plan " in l:
            plan = json.loads(l.split(" plan ", 1)[1])
            continue
        m = re.match(r"\S+ (\S+) t=(\d+) p=(\S+) scale=(\S+) (?:dx=(\S+) )?dy=(\S+) op=(\S+) dim=(\S+)", l)
        if m:
            frames.append({"phase": m.group(1), "t": int(m.group(2)), "p": float(m.group(3)), "scale": float(m.group(4)),
                           "dx": float(m.group(5) or 0), "dy": float(m.group(6)), "op": float(m.group(7)),
                           "dim": float(m.group(8))})
    return plan, frames


def summarise(label, sc, plan, frames, effects_open, effects_close):
    name = NAMES[sc]
    opens = [f for f in frames if f["phase"].startswith("open")]
    closes = [f for f in frames if f["phase"].startswith("close") or f["phase"] == "closed"]
    check(f"[{label}] {name}: plan logged", plan is not None)
    if plan is None:
        return
    check(f"[{label}] {name}: no Scale on open/close", "scale" not in effects_open and "scale" not in effects_close,
          f"open {effects_open} close {effects_close}")
    want_fade = plan["dimIn"] > 0
    check(f"[{label}] {name}: overlay fade {'ran' if want_fade else 'stayed out'} on open",
          ("ashlar_overlay_fade" in effects_open) == want_fade, str(effects_open))
    line = {"preset": label, "overlay": name, "card": plan["card"], "cardIn": plan["cardIn"], "cardOut": plan["cardOut"],
            "dimIn": plan["dimIn"], "dimOut": plan["dimOut"], "effect_open": effects_open, "effect_close": effects_close}
    if opens:
        s, e = opens[0], opens[-1]
        line.update(open_start=s, open_end=e, open_frames=len(opens))
        end_frame = next((f for f in opens if f["phase"] == "open-end"), None)
        if plan["animated"]:
            check(f"[{label}] {name}: open starts at the start state", s["p"] == 0 and (plan["card"] == "sweep" or s["op"] == 0),
                  f"p={s['p']} op={s['op']} scale={s['scale']} dy={s['dy']}")
            check(f"[{label}] {name}: open reaches the end state", e["p"] == 1 and e["op"] == 1 and e["scale"] == 1 and e["dy"] == 0 and e["dx"] == 0,
                  f"p={e['p']} op={e['op']} scale={e['scale']} dx={e['dx']} dy={e['dy']}")
            if plan["card"] == "side":
                check(f"[{label}] {name}: starts off to the side", s["dx"] > 300, f"dx={s['dx']}")
            took = end_frame["t"] if end_frame else e["t"]
            line["open_ms"] = took
            # the first frames of a fresh window are slow (~40-60 ms) and Qt's animation clock steps per
            # frame, so allow that much on top; the sweep repaints canvases and drops more frames
            slack = 120 if plan["card"] != "sweep" else 220
            check(f"[{label}] {name}: open took ~cardIn", plan["cardIn"] * 0.8 <= took <= plan["cardIn"] + slack,
                  f"{took} ms vs {plan['cardIn']}")
        else:
            check(f"[{label}] {name}: card already in place on the first frame", s["p"] == 1 and s["op"] == 1, f"p={s['p']}")
    if closes:
        s, e = closes[0], closes[-1]
        line.update(close_start=s, close_end=e, close_frames=len(closes), close_ms=e["t"])
        if plan["closeAnimated"]:
            check(f"[{label}] {name}: close ends at the start state with the dim gone",
                  e["p"] == 0 and e["dim"] == 0, f"p={e['p']} dim={e['dim']} op={e['op']}")
            longest = max(plan["cardOut"], plan["closeDim"])
            check(f"[{label}] {name}: close took ~0.7x (cardOut {plan['cardOut']} / dim {plan['closeDim']})",
                  longest * 0.8 <= e["t"] <= longest + 120, f"{e['t']} ms")
        else:
            check(f"[{label}] {name}: close is instant (the effect fades)", e["t"] <= 20, f"{e['t']} ms")
    else:
        check(f"[{label}] {name}: close logged", False, "no close lines (killed?)")
    report.append("DATA " + json.dumps(line))


def run_overlay(sc, label, konsole_pid, work, theme_current):
    guard()
    if pid_of(sc):
        check(f"[{label}] {sc} was not already open", False); return
    DEBUG_LOG.write_text("")
    journal_since = time.time()
    if sc == "ThemePicker":
        TESTPICK.write_text(f"{theme_current} 900\n")
    call(GA, "invokeShortcut", "s", sc)
    eff_open = watch_effects(800)
    p = pid_of(sc)
    if not p:
        check(f"[{label}] {sc} window opened", False); return
    if sc != "ThemePicker":
        time.sleep(0.3)
        focus_pid(konsole_pid, work)                       # losing focus = the animated close
    eff_close = watch_effects(1500 if sc == "ThemePicker" else 900)
    end = time.monotonic() + 4
    while time.monotonic() < end and os.path.exists(f"/proc/{p}"):
        time.sleep(0.02)
    if os.path.exists(f"/proc/{p}"):
        check(f"[{label}] {sc} closed by itself", False); os.kill(p, 15); return
    if DEBUG_LOG.exists():
        safe = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
        shutil.copy(DEBUG_LOG, work / f"{safe}.{NAMES[sc]}.log")
    plan, frames = parse(log_lines(NAMES[sc]))
    summarise(label, sc, plan, frames, eff_open, eff_close)
    if sc == "ThemePicker":
        j = subprocess.run(["journalctl", "--user", "--since", f"@{journal_since:.3f}", "-o", "short-unix", "--no-pager",
                            "-g", "HYPRTHEME|MAPROBE"], capture_output=True, text=True, timeout=10).stdout
        acted = re.search(r"^(\d+\.\d+) .*HYPRTHEME .*already the Global Theme", j, re.M)
        if not acted:
            mine = [f"{t:.6f} {l}" for t, l in HELPER_LINES if t >= journal_since and "already the Global Theme" in l]
            acted = re.search(r"^(\d+\.\d+) ", mine[0]) if mine else None
        removed = re.search(r"^(\d+\.\d+) .*MAPROBE removed \S+ Theme picker", j, re.M)
        if acted and removed and plan and plan["closeAnimated"]:
            lead = (float(removed.group(1)) - float(acted.group(1))) * 1000
            check(f"[{label}] themepicker: the helper acted before the window closed", lead > 0, f"{lead:.0f} ms earlier")
            report.append(f"DATA {{\"preset\": \"{label}\", \"action_before_close_ms\": {lead:.0f}}}")
        elif plan and plan["closeAnimated"]:
            check(f"[{label}] themepicker: helper action + window close found in the journal", False, j[-300:])
    time.sleep(0.4)


def start_dry_run_helper(work):
    """Our own helper with ASHLAR_POWER_DRY_RUN=1, once the activated one has gone idle (<= 75 s)."""
    end = time.monotonic() + 75
    while call(DBUS, "NameHasOwner", "s", "io.github.kal_thor.Ashlar.Helper")[0]:
        guard()
        if time.monotonic() > end:
            return None
        time.sleep(1)
    POWER_FLAG.touch()
    proc = subprocess.Popen([str(PROJECT / "tools" / "ashlar-helper")], env=dict(os.environ, ASHLAR_POWER_DRY_RUN="1"),
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                            start_new_session=True)

    def drain():
        for line in proc.stderr:
            HELPER_LINES.append((time.time(), line.rstrip()))
    import threading
    threading.Thread(target=drain, daemon=True).start()
    (work / "helper.pid").write_text(str(proc.pid))
    time.sleep(0.8)
    g = subprocess.run(["sh", "-c", f'POWER_HELPER_PID_FILE="{work}/helper.pid" . "{PROJECT}/tools/power/live-test/guard.sh"'],
                       capture_output=True, text=True, timeout=15)
    print(g.stdout.strip())
    if g.returncode == 0 and "GUARD ok" in g.stdout:
        return proc
    proc.terminate()
    proc.wait(timeout=5)
    POWER_FLAG.unlink(missing_ok=True)
    return None


def fresh_helper():
    """An activated helper started before the helper source changed still runs the old code: stop it
    (stateless; only when no overlay is open) so the next call activates the current one."""
    if not call(DBUS, "NameHasOwner", "s", "io.github.kal_thor.Ashlar.Helper")[0]:
        return True
    pid = call(DBUS, "GetConnectionUnixProcessID", "s", "io.github.kal_thor.Ashlar.Helper")[0]
    try:
        started = os.stat(f"/proc/{pid}").st_mtime
    except OSError:
        return True
    if started > (PROJECT / "tools" / "ashlar-helper").stat().st_mtime:
        return True
    if any(pid_of(sc) for sc in PIDS):
        return False
    os.kill(pid, 15)
    end = time.monotonic() + 5
    while time.monotonic() < end and call(DBUS, "NameHasOwner", "s", "io.github.kal_thor.Ashlar.Helper")[0]:
        time.sleep(0.1)
    return True


def main():
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
        print(__doc__); return 2
    work = Path(sys.argv[1])
    if work.exists():
        print(f"{work} exists: give a new directory"); return 2
    work.mkdir(parents=True)
    if locked():
        print("Screen is locked: not testing (unlock and run again)."); return 3
    if not call(EFFECTS, "isEffectLoaded", "s", "ashlar_overlay_fade")[0]:
        print("ashlar_overlay_fade is not loaded"); return 2
    kw_text = KWINRC.read_text()
    (work / "kwinrc.before").write_text(kw_text)
    orig_keys = group_keys(kw_text, GROUP)
    orig_style = group_keys(kw_text, "Script-ashlar-theme-picker").get("Style")
    theme_current = json.loads(subprocess.run([str(Path.home() / ".local/share/ashlar/venv/bin/python"),
                                                str(PROJECT / "tools/ashlar_themepicker.py"), "--json"],
                                               capture_output=True, text=True, timeout=30).stdout)["current"]
    home = prop(VDM, "org.kde.KWin.VirtualDesktopManager", "current")
    before_tiling = tiling_groups()
    flag_existed = DEBUG_FLAG.exists()
    probe = work / "probe.js"
    probe.write_text('workspace.windowAdded.connect(w => { if (w.resourceClass === "org.qt-project.qml") '
                     'console.info("MAPROBE added " + Date.now() + " " + w.caption); });\n'
                     'workspace.windowRemoved.connect(w => { if (w.resourceClass === "org.qt-project.qml") '
                     'console.info("MAPROBE removed " + Date.now() + " " + w.caption); });\n')
    konsole = helper = None
    try:
        if not fresh_helper():
            print("an overlay is open: not restarting the helper; stop"); return 2
        load_script(probe, "menuanimprobe")
        if "--power" in sys.argv:
            helper = start_dry_run_helper(work)
            if helper is None:
                print("SKIP PowerMenu: no dry-run helper (see docs/POWER-MENU.md)")
        call(GA, "invokeShortcut", "s", "DynamicDesktop5")
        time.sleep(0.6)
        if prop(VDM, "org.kde.KWin.VirtualDesktopManager", "current") == home:
            check("switched to the spare desktop", False); return 1
        konsole = subprocess.Popen(["konsole", "--separate", "--hide-menubar", "--hide-tabbar", "-p", "tabtitle=menuanim-test",
                                    "-e", "sleep", "600"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.5)
        DEBUG_FLAG.touch()
        only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else ""
        for label, keys, style in PRESETS:
            if only and only not in label:
                continue
            guard()
            for k in KEYS:
                kw(GROUP, k, keys.get(k))
            kw("Script-ashlar-theme-picker", "Style", style if style else orig_style)
            call(EFFECTS, "reconfigureEffect", "s", "ashlar_overlay_fade")
            time.sleep(0.2)
            print(f"--- {label}", flush=True)
            run_overlay("ThemePicker", label, konsole.pid, work, theme_current)
            if style is None:
                run_overlay("ShowCheatSheet", label, konsole.pid, work, theme_current)
                if helper is not None:
                    run_overlay("PowerMenu", label, konsole.pid, work, theme_current)
    except Locked:
        print("Screen locked mid-test: stopping and restoring.")
    finally:
        for k in KEYS:
            kw(GROUP, k, orig_keys.get(k))
        kw("Script-ashlar-theme-picker", "Style", orig_style)
        try:
            call(EFFECTS, "reconfigureEffect", "s", "ashlar_overlay_fade")
        except Exception:
            pass
        if not flag_existed:
            DEBUG_FLAG.unlink(missing_ok=True)
        TESTPICK.unlink(missing_ok=True)
        for sc in PIDS:
            p = pid_of(sc)
            if p:
                os.kill(p, 15)
        if konsole and konsole.poll() is None:
            konsole.terminate()
            try:
                konsole.wait(timeout=5)
            except subprocess.TimeoutExpired:
                konsole.kill()
        if helper is not None:
            helper.terminate()
            try:
                helper.wait(timeout=5)
            except subprocess.TimeoutExpired:
                helper.kill()
        POWER_FLAG.unlink(missing_ok=True) if "--power" in sys.argv else None
        unload_script("menuanimprobe")
        try:
            call(PROPS(VDM), "Set", "ssv", "org.kde.KWin.VirtualDesktopManager", "current", ("s", home))
        except Exception:
            pass
        time.sleep(0.6)
        added = tiling_groups() - before_tiling
        if added:
            drop_tiling_groups(added)
        if DEBUG_LOG.exists():
            shutil.copy(DEBUG_LOG, work / "last-menuanim.log")
            DEBUG_LOG.unlink()
        after = KWINRC.read_text()
        same = group_keys(after, GROUP) == orig_keys and group_keys(after, "Script-ashlar-theme-picker").get("Style") == orig_style
        print(f"restored: keys {'as before' if same else 'DIFFER'}; back on desktop {home}; removed {len(added)} [Tiling] group(s)")
        (work / "report.txt").write_text("\n".join(report) + "\n")
    print(f"{sum(results)}/{len(results)} passed  (report: {work}/report.txt)")
    return 0 if results and all(results) else 1


sys.exit(main())
