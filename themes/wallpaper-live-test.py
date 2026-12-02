#!/usr/bin/env python3
"""Live test of Theme Manager Phase 3 (wallpapers per theme) in the running session.

    python3 themes/wallpaper-live-test.py <new evidence dir>

Makes REAL changes to the theme in use and puts everything back: gives the current
theme two extra wallpapers (one with its own accent), cycles them with the real
KWin actions over D-Bus (invokeShortcut WallpaperNext / WallpaperPrevious, no
synthesised keys), checks desktop + lock screen + image<->video, recolour on/off
(kdeglobals colours and border keys), a specific lock picture, the timer (a real
1-minute tick) and the one-wallpaper hint. Screenshots are taken on a spare
desktop. Refuses a locked screen. At the end the wallpaper list goes back to only
the theme's own, the desktop's image-plugin key is put back, the cycle state file
and the extras journal are restored, added [Tiling] groups are removed, and the
user's config files are diffed against the before-copies (config.diff).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
CFG = HOME / ".config"
STATE = HOME / ".local/state/ashlar"
PROJECT = Path(__file__).resolve().parents[1]
THEMELIB = HOME / ".local/bin/ashlar-themelib"
EXTRAS = HOME / ".local/bin/ashlar-theme-extras"
WATCHED = ["kdeglobals", "kwinrc", "kscreenlockerrc", "kglobalshortcutsrc", "ashlar-themes.json", "ashlarrc",
           "plasma-org.kde.plasma.desktop-appletsrc"]
STATE_FILES = ["wallpaper-cycle.json", "theme-extras-original.json", "theme-extras-last"]
VIDEO_PLUGIN = "luisbocanegra.smart.video.wallpaper.reborn"
WALLS = HOME / "Pictures/Wallpapers"
# Three of your own pictures (ASHLAR_TEST_WALLPAPERS, default ~/Pictures/Wallpapers, searched recursively)
_PICS = sorted(p for p in Path(os.environ.get("ASHLAR_TEST_WALLPAPERS", WALLS)).expanduser().rglob("*")
               if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))[:3]
if len(_PICS) < 3:
    sys.exit("needs three pictures in ASHLAR_TEST_WALLPAPERS (default ~/Pictures/Wallpapers)")
IMG_A, IMG_B, LOCK_PIC = _PICS  # A gets its own accent, B uses the theme's, the third is the lock picture
ACCENT = "#3fa7c4"
ACCENT_RGB = "63,167,196"

results = []


def sh(*args, timeout=30):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, timeout=timeout)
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


def wait_for(fn, timeout, step=0.2):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    return fn()


def shot(path):
    sh("spectacle", "-b", "-n", "-f", "-o", path, timeout=20)
    return path.exists()


def desk():
    """(plugin, image-plugin Image, video VideoUrls) of the first desktop, from plasmashell."""
    js = ("var d=desktops()[0]; var p=d.wallpaperPlugin; d.currentConfigGroup=['Wallpaper','org.kde.image','General'];"
          "var i=d.readConfig('Image'); d.currentConfigGroup=['Wallpaper','" + VIDEO_PLUGIN + "','General'];"
          "print(JSON.stringify([p, String(i), String(d.readConfig('VideoUrls'))]));")
    out = sh("qdbus6", "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", js)
    try:
        return json.loads(out)
    except ValueError:
        return [None, None, None]


def set_image_key(value):
    """Put the image plugin's Image key back without switching the desktop's plugin."""
    js = ("var ds=desktops(); for (var i=0;i<ds.length;i++){ var d=ds[i];"
          " d.currentConfigGroup=['Wallpaper','org.kde.image','General']; d.writeConfig('Image', " + json.dumps(value) + "); }")
    sh("qdbus6", "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", js)


def lock_image():
    return sh("kreadconfig6", "--file", "kscreenlockerrc", "--group", "Greeter", "--group", "Wallpaper",
              "--group", "org.kde.image", "--group", "General", "--key", "Image")


def kread(file, group, key):
    return sh("kreadconfig6", "--file", file, "--group", group, "--key", key)


def journal_since(t0, pattern):
    out = sh("journalctl", "--user", "--since", t0, "-o", "cat", "--no-pager")
    return [l for l in out.splitlines() if pattern in l]


def themelib(*args):
    r = subprocess.run([str(THEMELIB), *args], capture_output=True, text=True, timeout=180)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"ok": False, "error": r.stderr[-300:]}


def set_walls(pkg, walls, **opts):
    spec = dict(wallpapers=walls, recolour=False, timer=0, lockImage="")
    spec.update(opts)
    return themelib("wallpapers-set", pkg, json.dumps(spec))


def colour_groups(text):
    out, g = {}, None
    for line in text.splitlines():
        if line.startswith("["):
            g = line.strip()
        elif g and g.startswith("[Colors:") and "=" in line:
            out.setdefault(g, []).append(line)
    return out


def tiling_groups():
    return set(re.findall(r"^\[Tiling\]\[([^\]]+)\]", (CFG / "kwinrc").read_text(), re.M))


def drop_tiling_groups(uuids):
    path = CFG / "kwinrc"
    out, skip = [], False
    for line in path.read_text().splitlines(keepends=True):
        s = line.strip()
        if s.startswith("["):
            skip = any(s.startswith(f"[Tiling][{u}]") for u in uuids)
        if not skip:
            out.append(line)
    tmp = path.with_name("kwinrc.wallpaper-test")
    tmp.write_text("".join(out))
    tmp.replace(path)


def snapshot(dest):
    dest.mkdir(parents=True)
    for name in WATCHED:
        if (CFG / name).exists():
            shutil.copy2(CFG / name, dest / name)
    for name in STATE_FILES:
        if (STATE / name).exists():
            shutil.copy2(STATE / name, dest / name)


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    ev = Path(argv[0]).expanduser()
    if ev.exists():
        print(f"{ev} exists: give a new directory (evidence is never overwritten)")
        return 2
    if locked():
        print("screen is locked: not testing")
        return 3
    for f in (IMG_A, IMG_B, LOCK_PIC):
        if not f.is_file():
            print(f"missing test picture {f}")
            return 2
    ev.mkdir(parents=True)
    pkg = lnf()
    desktop = sh("qdbus6", "org.kde.KWin", "/KWin", "org.kde.KWin.currentDesktop")
    tiling_before = tiling_groups()
    d0 = desk()
    lock0 = lock_image()
    snapshot(ev / "before")
    colours0 = colour_groups((CFG / "kdeglobals").read_text())
    border0 = {k: kread("kwinrc", "Round-Corners", k) for k in ("OutlineColor", "OutlineColor2")}
    (ev / "original.txt").write_text(f"{pkg}\ndesktop {desktop}\n{json.dumps(d0)}\nlock {lock0}\n")
    print(f"theme {pkg}, desktop {desktop}, wallpaper plugin {d0[0]}", flush=True)
    t0 = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        lib = themelib("state")
        th = next((t for t in lib["state"]["themes"] if t["id"] == pkg), None)
        ok("the current theme is in the library", th)
        own = th["wallpapers"]
        ok("migration: it has only its own wallpaper", len(own) == 1 and own[0]["own"] and own[0]["main"],
           json.dumps(own))
        own_video = own[0]["video"]
        invoke("DynamicDesktop5")                 # an empty spare desktop shows the wallpaper
        time.sleep(1.0)
        three = [{"own": True, "main": True}, {"path": str(IMG_A), "accent": ACCENT}, {"path": str(IMG_B)}]
        r = set_walls(pkg, three)
        ok("wallpapers-set with two more", r.get("ok"), r.get("error", ""))
        ok("saving the theme in use keeps the main wallpaper showing", desk()[0] == d0[0])
        shot(ev / "0-start.png")

        def cycled(n):
            return lambda: len(journal_since(t0, "HYPRWALL key")) >= n

        tk = time.monotonic()
        invoke("WallpaperNext")
        ok("Next: helper logged it", wait_for(cycled(1), 30))
        ok("Next: picture A on the desktop (image plugin)",
           wait_for(lambda: desk()[0] == "org.kde.image" and str(IMG_A) in desk()[1], 15), json.dumps(desk()))
        took = time.monotonic() - tk
        ok("Next: lock screen follows", lock_image() == "file://" + str(IMG_A), lock_image())
        time.sleep(1.5)
        shot(ev / "1-next-A.png")
        invoke("WallpaperNext")
        ok("Next again: picture B", wait_for(lambda: str(IMG_B) in desk()[1] and cycled(2)(), 30), json.dumps(desk()))
        ok("lock screen B", lock_image() == "file://" + str(IMG_B), lock_image())
        invoke("WallpaperNext")
        if own_video:
            ok("Next wraps to the theme's own video (video plugin)",
               wait_for(lambda: desk()[0] == VIDEO_PLUGIN and cycled(3)(), 30), json.dumps(desk()))
            ok("video: lock screen gets its still", lock_image() == "file://" + own[0]["still"], lock_image())
        else:
            ok("Next wraps to the theme's own picture", wait_for(lambda: own[0]["path"] in desk()[1], 30))
        time.sleep(2.0)
        shot(ev / "2-wrapped-own.png")
        invoke("WallpaperPrevious")
        ok("Previous wraps back to B", wait_for(lambda: str(IMG_B) in desk()[1] and desk()[0] == "org.kde.image", 30),
           json.dumps(desk()))
        ok("Previous: helper logged -1", wait_for(lambda: journal_since(t0, "HYPRWALL key -1"), 10))

        # recolour on: B has no accent (theme colours), A has #3fa7c4
        r = set_walls(pkg, three, recolour=True)
        ok("recolour on saved", r.get("ok"), r.get("error", ""))
        ok("B (no accent of its own) keeps the theme's colours",
           colour_groups((CFG / "kdeglobals").read_text()) == colours0)
        invoke("WallpaperPrevious")
        ok("Previous: A", wait_for(lambda: str(IMG_A) in desk()[1], 30), json.dumps(desk()))
        ok("recolour: kdeglobals has A's accent", wait_for(
            lambda: kread("kdeglobals", "Colors:View", "DecorationFocus") == ACCENT_RGB, 10),
           kread("kdeglobals", "Colors:View", "DecorationFocus"))
        ok("recolour: nothing persisted in [General] AccentColor", kread("kdeglobals", "General", "AccentColor") == "")
        custom = kread("ashlarrc", "General", "BorderPreset") == "custom"   # palette borders follow by themselves
        ok("recolour: focus border has the accent (written right after the colours)",
           not custom or wait_for(lambda: kread("kwinrc", "Round-Corners", "OutlineColor") == ACCENT_RGB, 10),
           kread("kwinrc", "Round-Corners", "OutlineColor"))
        time.sleep(1.5)
        shot(ev / "3-recolour-A.png")
        r = set_walls(pkg, three, recolour=False)
        ok("recolour off saved", r.get("ok"), r.get("error", ""))
        ok("recolour off: the theme's own colours exactly",
           colour_groups((CFG / "kdeglobals").read_text()) == colours0)
        ok("recolour off: the theme's border back",
           {k: kread("kwinrc", "Round-Corners", k) for k in border0} == border0)
        ok("recolour off: the picture stays", str(IMG_A) in desk()[1])
        shot(ev / "4-recolour-off.png")

        # specific lock picture, then back to following
        r = set_walls(pkg, three, lockImage=str(LOCK_PIC))
        ok("lock picture of its own", r.get("ok") and lock_image() == "file://" + str(LOCK_PIC), lock_image())
        r = set_walls(pkg, three)
        ok("lock follows the wallpaper again", lock_image() == "file://" + str(IMG_A), lock_image())

        # manager screenshot while the list has three
        mgr = ev / "5-manager-wallpapers.png"
        subprocess.run([str(PROJECT / "kcm/build-wallpapers/bin/backend_test"), "liveThemeManager"],
                       env=dict(os.environ, KCM_LIVE_THEME_MANAGER=str(mgr), KCM_LIVE_THEME_MANAGER_SELECT=pkg,
                                KCM_LIVE_THEME_MANAGER_WAIT="1"),
                       capture_output=True, text=True, timeout=90)
        ok("manager screenshot", mgr.exists())

        # the timer: a real 1-minute tick through the KWin script's QTimer
        tt = time.strftime("%Y-%m-%d %H:%M:%S")
        r = set_walls(pkg, three, timer=1)
        ok("timer 1 min mirrored into kwinrc", kread("kwinrc", "Script-ashlar-theme-picker", "WallpaperTimerMinutes") == "1")
        ok("the script re-read it", wait_for(lambda: journal_since(tt, "THEMEPICKER: wallpaper timer 1 min"), 15))
        ok("a timer tick changes the wallpaper (quietly)", wait_for(lambda: journal_since(tt, "HYPRWALL timer +1"), 90, 1))
        r = set_walls(pkg, three, timer=0)
        ok("timer off", kread("kwinrc", "Script-ashlar-theme-picker", "WallpaperTimerMinutes") == ""
           and wait_for(lambda: journal_since(tt, "THEMEPICKER: wallpaper timer off"), 15))

        # back to only its own: a no-op with a hint
        r = set_walls(pkg, [{"own": True, "main": True}])
        ok("list back to only its own", r.get("ok"), r.get("error", ""))
        ok("the desktop shows the theme's own wallpaper again",
           wait_for(lambda: (desk()[0] == VIDEO_PLUGIN) if own_video else (own[0]["path"] in desk()[1]), 20),
           json.dumps(desk()))
        tn = time.strftime("%Y-%m-%d %H:%M:%S")
        invoke("WallpaperNext")
        ok("one wallpaper: no change, hint", wait_for(lambda: journal_since(tn, "no change (1 wallpaper(s))"), 20))
        time.sleep(0.4)
        shot(ev / "6-one-wallpaper-hint.png")
        ok(f"key-to-picture time {took:.2f}s (measured)", True)
    finally:
        set_walls(pkg, [{"own": True, "main": True}])
        set_image_key(d0[1])                        # the image plugin's key we changed via the image steps
        for name in STATE_FILES:                    # cycle state + extras journal as they were
            src = ev / "before" / name
            if src.exists():
                shutil.copy2(src, STATE / name)
            else:
                (STATE / name).unlink(missing_ok=True)
        sh("qdbus6", "org.kde.KWin", "/KWin", "org.kde.KWin.setCurrentDesktop", desktop)
        time.sleep(1.0)
        added = tiling_groups() - tiling_before
        if added:
            drop_tiling_groups(added)
        (ev / "tiling-groups-added.txt").write_text("\n".join(sorted(added)) + "\n")
        ok("theme unchanged", lnf() == pkg, lnf())
        ok("desktop wallpaper back", desk() == d0, json.dumps(desk()))
        ok("lock screen back", lock_image() == lock0, lock_image())
        (ev / "journal.txt").write_text("\n".join(journal_since(t0, "HYPRWALL") + journal_since(t0, "THEMEPICKER")) + "\n")
        snapshot(ev / "after")
        diff = subprocess.run(["diff", "-r", str(ev / "before"), str(ev / "after")], capture_output=True, text=True)
        (ev / "config.diff").write_text(diff.stdout)
    failed = [n for n, c, _ in results if not c]
    print(f"{len(results) - len(failed)} passed, {len(failed)} failed; evidence in {ev}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
