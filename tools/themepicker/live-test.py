#!/usr/bin/env python3
"""Live test of the theme picker (Meta+Ctrl+Shift+Space) in the running session.

    python3 tools/themepicker/live-test.py <new evidence dir>
    python3 tools/themepicker/live-test.py --styles <new evidence dir> [pick style]  

Makes REAL theme changes and puts the original Global Theme back at the end
(`ashlar-wallpaper-theme apply <id>` for Ashlar-built themes, `theme-extras switch` for
others). Refuses to run on a locked screen. Drives the picker over D-Bus
(invokeShortcut ThemePicker) and picks through the one-shot test hook file, so
no key events are synthesised. A Konsole running btop on a spare desktop shows
that open btops change colours (SIGUSR2). Everything it starts is killed by PID.

Steps: open (screenshot) -> toggle closed (nothing changes) -> armed test pick
(screenshot with banner) -> theme switched + extras (border, Konsole, btop) ->
restore -> compare the user's config files with the before-copies.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
CFG = HOME / ".config"
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
PROJECT = Path(__file__).resolve().parents[2]
FLAG = RUNTIME / "ashlar-themepicker-testpick"
PIDFILE = RUNTIME / "ashlar-themepicker.pid"
WATCHED = ["kdeglobals", "kwinrc", "konsolerc", "katerc", "kwriterc", "kscreenlockerrc", "ashlarrc",
           "plasma-org.kde.plasma.desktop-appletsrc", "btop/btop.conf"]
PROFILE = HOME / ".local/share/konsole/Global Theme.profile"
STATE = HOME / ".local/state/ashlar"
OURS = "io.github.kal_thor.ashlar.wallpapertheme."

results = []


def sh(*args, timeout=30, check=False):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f"{args}: {r.returncode} {r.stderr}")
    return r.stdout.strip()


def ok(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""), flush=True)
    return cond


def locked():
    return sh("qdbus6", "org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver.GetActive") == "true"


def lnf():
    return sh("kreadconfig6", "--file", "kdeglobals", "--group", "KDE", "--key", "LookAndFeelPackage")


def invoke(action):
    sh("qdbus6", "org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component.invokeShortcut", action)


def picker_pid():
    try:
        pid = int(PIDFILE.read_text())
        if "themepicker.qml" in Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace"):
            return pid
    except (OSError, ValueError):
        pass
    return 0


def wait_for(fn, timeout, step=0.1):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    return fn()


def shot(path):
    sh("spectacle", "-b", "-n", "-f", "-o", str(path), timeout=20)
    return path.exists()


def btop_line():
    p = CFG / "btop/btop.conf"
    if not p.exists():
        return None
    m = re.search(r'^\s*color_theme\s*=\s*(.*)$', p.read_text(), re.M)
    return m.group(1).strip() if m else None


def tiling_groups():
    return set(re.findall(r"^\[Tiling\]\[([^\]]+)\]", (CFG / "kwinrc").read_text(), re.M))


def drop_tiling_groups(uuids):
    """Remove [Tiling][<uuid>] sections (and their subgroups) a test desktop added."""
    path = CFG / "kwinrc"
    out, skip = [], False
    for line in path.read_text().splitlines(keepends=True):
        s = line.strip()
        if s.startswith("["):
            skip = any(s.startswith(f"[Tiling][{u}]") for u in uuids)
        if not skip:
            out.append(line)
    tmp = path.with_name("kwinrc.themepicker-test")
    tmp.write_text("".join(out))
    tmp.replace(path)


def snapshot(dest):
    dest.mkdir(parents=True)
    for name in WATCHED:
        src = CFG / name
        if src.exists():
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / name)
    if PROFILE.exists():
        shutil.copy2(PROFILE, dest / "Global Theme.profile")
    for f in ("theme-extras-original.json", "theme-extras-last"):
        if (STATE / f).exists():
            shutil.copy2(STATE / f, dest / f)


def restore_theme(original):
    if original.startswith(OURS):
        cmd = [str(HOME / ".local/bin/ashlar-wallpaper-theme"), "apply", original.removeprefix(OURS)]
    else:
        cmd = [str(HOME / ".local/bin/ashlar-theme-extras"), "switch", original]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    return r.returncode == 0, r.stdout + r.stderr


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    ev = Path(argv[0]).expanduser()
    if ev.exists():
        print(f"{ev} exists: give a new directory (evidence is never overwritten)")
        return 2
    if locked():
        print("screen is locked: not testing (clients keep stale sizes and nothing can be seen)")
        return 3
    ev.mkdir(parents=True)
    original = lnf()
    desktop = sh("qdbus6", "org.kde.KWin", "/KWin", "org.kde.KWin.currentDesktop")
    tiling_before = tiling_groups()
    btop_existed = (CFG / "btop/btop.conf").exists()
    themes_before = set(os.listdir(CFG / "btop/themes")) if (CFG / "btop/themes").is_dir() else set()
    snapshot(ev / "before")
    (ev / "original.txt").write_text(f"{original}\ndesktop {desktop}\n")
    sys.path.insert(0, str(PROJECT / "tools"))
    import ashlar_themepicker as tp
    offered = [t["id"] for t in tp.picker_data()["themes"]]
    target = next((t for t in (OURS + "ember", OURS + "beast", OURS + "mistwood") if t in offered and t != original),
                  next((t for t in offered if t != original), None))
    print(f"original {original}, offered {len(offered)}, target {target}", flush=True)
    konsole = None
    try:
        ok("target theme available", target)
        if not target:
            return 1
        invoke("DynamicDesktop5")     # dynamic-desktops: switches, creating desktop 5 if needed
        time.sleep(0.6)
        # a btop in Konsole, to see it follow the theme while running
        konsole = subprocess.Popen(["konsole", "--separate", "--hide-menubar", "--hide-tabbar", "-p",
                                    "tabtitle=themepicker-btop", "-e", "btop"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(3.0)
        shot(ev / "0-btop-before.png")

        # 1: open, screenshot, close with the key again
        invoke("ThemePicker")
        pid = wait_for(picker_pid, 6)
        ok("picker opens on invokeShortcut ThemePicker", pid)
        time.sleep(1.2)
        ok("screenshot of the open picker", shot(ev / "1-picker-open.png"))
        invoke("ThemePicker")
        ok("the key again closes it", wait_for(lambda: not picker_pid() and (pid == 0 or not Path(f"/proc/{pid}").exists()), 5))
        time.sleep(1.0)
        ok("closing changes nothing", lnf() == original, lnf())

        # 2: armed test pick
        FLAG.write_text(f"{target} 2500\n")
        invoke("ThemePicker")
        pid = wait_for(picker_pid, 6)
        ok("picker opens with the test pick armed", pid)
        ok("the helper consumed the one-shot flag", wait_for(lambda: not FLAG.exists(), 3))
        time.sleep(1.0)
        shot(ev / "2-picker-testpick.png")
        ok("picker closes after picking", wait_for(lambda: not picker_pid(), 10))
        ok("Global Theme switched", wait_for(lambda: lnf() == target, 60, 0.5), lnf())
        last = STATE / "theme-extras-last"
        ok("extras recorded the new theme", wait_for(lambda: last.read_text().strip() == target, 60, 0.5))
        plan = json.loads(sh(str(HOME / ".local/bin/ashlar-theme-extras"), "plan", "--id", target))
        ok("btop.conf follows", btop_line() == f'"{plan.get("btop")}"', btop_line())
        ok("btop theme file written", (CFG / "btop/themes" / f"{plan.get('btop')}.theme").exists())
        prof = sh("kreadconfig6", "--file", str(PROFILE), "--group", "Appearance", "--key", "ColorScheme")
        ok("Konsole follows", prof == plan.get("konsole"), prof)
        if plan["border"]:
            oc = sh("kreadconfig6", "--file", "kwinrc", "--group", "Round-Corners", "--key", "OutlineColor")
            want = plan["border"]["kwinrc"].get("OutlineColor")
            ok("focus border follows", want is None or oc == want, f"{oc} != {want}")
        time.sleep(2.5)
        shot(ev / "3-after-switch.png")
        journal = sh("journalctl", "--user", "--since", "-3 min", "-o", "cat", "--no-pager")
        hyprtheme = [l for l in journal.splitlines() if "HYPRTHEME" in l]
        (ev / "helper-journal.txt").write_text("\n".join(hyprtheme) + "\n")
        ok("helper logged the switch", any(f"switched to {target}" in l for l in hyprtheme))
    finally:
        FLAG.unlink(missing_ok=True)
        p = picker_pid()
        if p:
            os.kill(p, signal.SIGTERM)
        good, out = restore_theme(original)
        (ev / "restore.log").write_text(out)
        ok("original theme restored", good and lnf() == original, lnf())
        time.sleep(2.0)
        shot(ev / "4-btop-restored.png")
        if konsole and konsole.poll() is None:
            os.killpg(konsole.pid, signal.SIGTERM)
            try:
                konsole.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(konsole.pid, signal.SIGKILL)
        sh("qdbus6", "org.kde.KWin", "/KWin", "org.kde.KWin.setCurrentDesktop", desktop)
        # the test desktop may have left a [Tiling][uuid] group behind
        added = tiling_groups() - tiling_before
        if added:
            drop_tiling_groups(added)
        (ev / "tiling-groups-added.txt").write_text("\n".join(sorted(added)) + "\n")
        # btop: after restore it follows the original theme (the feature is on); new theme files we made go
        new_files = (set(os.listdir(CFG / "btop/themes")) if (CFG / "btop/themes").is_dir() else set()) - themes_before
        (ev / "btop-files-added.txt").write_text("\n".join(sorted(new_files)) + f"\nbtop.conf existed before: {btop_existed}\n")
        snapshot(ev / "after")
        diff = subprocess.run(["diff", "-r", str(ev / "before"), str(ev / "after")], capture_output=True, text=True)
        (ev / "config.diff").write_text(diff.stdout)
    failed = [n for n, c, _ in results if not c]
    print(f"{len(results) - len(failed)} passed, {len(failed)} failed; evidence in {ev}")
    return 1 if failed else 0


# ------------------------------------------------------------------ picker styles
STYLES = ("grid", "list", "carousel", "blades")


def style_raw():
    v = sh("kreadconfig6", "--file", "kwinrc", "--group", "Script-ashlar-theme-picker", "--key", "Style", "--default", "\x01absent")
    return None if v == "\x01absent" else v


def set_style(v):
    if v is None:
        sh("kwriteconfig6", "--file", "kwinrc", "--group", "Script-ashlar-theme-picker", "--key", "Style", "--delete")
    else:
        sh("kwriteconfig6", "--file", "kwinrc", "--group", "Script-ashlar-theme-picker", "--key", "Style", v)


def wallpaper_status():
    try:
        d = json.loads(sh(str(HOME / ".local/bin/ashlar-theme-extras"), "wallpaper", "status", timeout=30))
        return {k: d.get(k) for k in ("package", "count", "names", "recolour", "timer", "lockImage")}
    except (ValueError, subprocess.SubprocessError) as e:
        return {"error": str(e)}


def styles_main(argv):
    """live-test.py --styles <new dir> [pick style]: open every style (screenshot, close with the key
    again, nothing changes), then one real test-pick apply in <pick style> (default blades), restore the
    original theme, check the Phase 3 wallpaper state, put Style back exactly as it was."""
    if not argv:
        print(styles_main.__doc__)
        return 2
    ev = Path(argv[0]).expanduser()
    pick_style = argv[1] if len(argv) > 1 else "blades"
    if ev.exists():
        print(f"{ev} exists: give a new directory (evidence is never overwritten)")
        return 2
    if locked():
        print("screen is locked: not testing")
        return 3
    ev.mkdir(parents=True)
    original, style_before = lnf(), style_raw()
    desktop = sh("qdbus6", "org.kde.KWin", "/KWin", "org.kde.KWin.currentDesktop")
    tiling_before = tiling_groups()
    wall_before = wallpaper_status()
    snapshot(ev / "before")
    (ev / "original.txt").write_text(f"{original}\ndesktop {desktop}\nstyle {style_before!r}\n{json.dumps(wall_before)}\n")
    sys.path.insert(0, str(PROJECT / "tools"))
    import ashlar_themepicker as tp
    offered = [t["id"] for t in tp.picker_data(label="")["themes"]]
    target = next((t for t in (OURS + "ember", OURS + "beast", OURS + "mistwood") if t in offered and t != original),
                  next((t for t in offered if t != original), None))
    print(f"original {original}, style {style_before!r}, offered {len(offered)}, target {target}", flush=True)
    t_start = time.time()
    try:
        ok("target theme available", target)
        if not target:
            return 1
        invoke("DynamicDesktop5")
        time.sleep(0.8)
        ok("on a spare desktop", sh("qdbus6", "org.kde.KWin", "/KWin", "org.kde.KWin.currentDesktop") != desktop)
        for n, style in enumerate(STYLES, 1):
            if locked():
                ok("screen still unlocked", False)
                break
            set_style(style)
            invoke("ThemePicker")
            pid = wait_for(picker_pid, 6)
            ok(f"{style}: opens", pid)
            time.sleep(1.5)                       # images load, slide animations settle
            ok(f"{style}: screenshot", shot(ev / f"{n}-{style}.png"))
            invoke("ThemePicker")
            ok(f"{style}: the key again closes it",
               wait_for(lambda: not picker_pid() and (pid == 0 or not Path(f"/proc/{pid}").exists()), 5))
            time.sleep(0.8)
            ok(f"{style}: closing changes nothing", lnf() == original, lnf())
        # one real apply through the test hook in a non-grid style
        set_style(pick_style)
        FLAG.write_text(f"{target} 2500\n")
        invoke("ThemePicker")
        pid = wait_for(picker_pid, 6)
        ok(f"{pick_style}: opens with the test pick armed", pid)
        ok("the helper consumed the one-shot flag", wait_for(lambda: not FLAG.exists(), 3))
        time.sleep(1.0)
        shot(ev / f"5-{pick_style}-testpick.png")
        ok("picker closes after picking", wait_for(lambda: not picker_pid(), 10))
        ok("Global Theme switched", wait_for(lambda: lnf() == target, 60, 0.5), lnf())
        last = STATE / "theme-extras-last"
        ok("extras recorded the new theme", wait_for(lambda: last.read_text().strip() == target, 60, 0.5))
        time.sleep(2.0)
        shot(ev / "6-after-switch.png")
    finally:
        FLAG.unlink(missing_ok=True)
        p = picker_pid()
        if p:
            os.kill(p, signal.SIGTERM)
        set_style(style_before)
        ok("Style key back as it was", style_raw() == style_before, repr(style_raw()))
        if lnf() != original:
            good, out = restore_theme(original)
            (ev / "restore.log").write_text(out)
            ok("original theme restored", good and lnf() == original, lnf())
        time.sleep(2.0)
        wall_after = wallpaper_status()
        ok("Phase 3 wallpaper state intact", wall_after == wall_before, f"{wall_before} -> {wall_after}")
        journal = sh("journalctl", "--user", "--since", f"@{t_start - 1:.0f}", "-o", "cat", "--no-pager")
        lines = [l for l in journal.splitlines() if "HYPRTHEME" in l]
        (ev / "helper-journal.txt").write_text("\n".join(lines) + "\n")
        ok("no QML errors from the picker", not any("HYPRTHEME qml" in l for l in lines),
           "; ".join(l for l in lines if "HYPRTHEME qml" in l)[:400])
        sh("qdbus6", "org.kde.KWin", "/KWin", "org.kde.KWin.setCurrentDesktop", desktop)
        added = tiling_groups() - tiling_before
        if added:
            drop_tiling_groups(added)
        (ev / "tiling-groups-added.txt").write_text("\n".join(sorted(added)) + "\n")
        snapshot(ev / "after")
        diff = subprocess.run(["diff", "-r", str(ev / "before"), str(ev / "after")], capture_output=True, text=True)
        (ev / "config.diff").write_text(diff.stdout)
    failed = [n for n, c, _ in results if not c]
    print(f"{len(results) - len(failed)} passed, {len(failed)} failed; evidence in {ev}")
    return 1 if failed else 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--styles"]:
        sys.exit(styles_main(sys.argv[2:]))
    sys.exit(main(sys.argv[1:]))
