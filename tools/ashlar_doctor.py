#!/usr/bin/env -S ${HOME}/.local/share/ashlar/venv/bin/python
"""Health check for the Ashlar Plasma setup (run it after KDE updates).

    ashlar-doctor            OK/WARN/FAIL per component, with a one-line fix each
    ashlar-doctor --quiet    only problems (and the summary)
    ashlar-doctor --json     machine-readable (the settings page uses this)
    ashlar-doctor --fix      also do the safe fixes: rebuild stale plugins (no live
                                 reload), load enabled-but-unloaded effects, start enabled
                                 scripts if Krohnkite is running, start stopped path units.
                                 Off by default; never touches Krohnkite itself.

Exit status: 0 all OK, 1 something failed, 2 only warnings.

Checks (read-only, about a second):
  KWin        running, our plugin path in its environment, not updated since login
  scripts     every KWin script installed, enabled per kwinrc, loaded (isScriptLoaded)
  effects     every effect installed, enabled, loaded (isEffectLoaded); effects the
              battery saver paused count as fine
  plugins     the C++ plugins (animated border, cursor follows focus) and the battery
              saver's watcher were built for this KWin/source (ashlar-rebuild
              stamps), and the journal shows this KWin loaded the installed build
  shortcuts   our global shortcuts are owned per the kglobalaccel daemon, no clashes
              (same data as the Meta+/ cheat sheet)
  services    systemd user units/path units active or off as configured, installed
              copies match the sources in this project
  Krohnkite   ashlar-krohnkite-guard (read-only: it doesn't record the version it saw)
  helper      io.github.kal_thor.Ashlar.Helper D-Bus activation answers
  config      kwinrc/kdeglobals keys we rely on are sane
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
PROJECT = TOOLS.parent
sys.path.insert(0, str(TOOLS))

HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config"))
LOCAL_PLUGINS = HOME / ".local/lib/qt6/plugins"
LOCAL_EFFECT_PLUGINS = LOCAL_PLUGINS / "kwin/effects/plugins"
SYSTEM_EFFECT_PLUGINS = Path("/usr/lib/qt6/plugins/kwin/effects/plugins")
LIBKWIN = Path("/usr/lib/libkwin.so.6")
BATTERY_STATE = HOME / ".local/state/ashlar/battery-saver.json"
FLOAT_MEMORY_STATE = HOME / ".local/state/ashlar/float-memory.conf"
HELPER_SERVICE = HOME / ".local/share/dbus-1/services/io.github.kal_thor.Ashlar.Helper.service"

SCRIPTS = ["krohnkite", "ashlar-scratchpad", "ashlar-restore-last-minimized", "ashlar-desktop-memory", "ashlar-dynamic-desktops",
           "ashlar-launch-or-focus", "ashlar-swallow", "ashlar-cheatsheet", "ashlar-pip", "ashlar-resize-both", "ashlar-app-rules", "ashlar-float-tools",
           "ashlar-jump-last-window", "ashlar-pin-window", "ashlar-smart-gaps", "ashlar-zen", "ashlar-power-menu", "ashlar-fullscreen-fill", "ashlar-dwindle-splits",
           "ashlar-float-memory", "ashlar-theme-picker"]

# effect id -> (kind, enabled when kwinrc has no key)
EFFECTS = {
    "ashlar_scratchpad_dim": ("js", True),
    "ashlar_resize_repaint": ("js", False),
    "ashlar_inactive_opacity": ("js", False),
    "ashlar_overlay_fade": ("js", True),
    "kwin4_effect_shapecorners": ("cpp", True),
    "ashlar_cursorfocus": ("cpp", False),
    "ashlar_keymode": ("cpp", True),
    "diminactive": ("builtin", False),
}
# C++ effects built by ashlar-rebuild: effect id -> rebuild target
REBUILT_EFFECTS = {"kwin4_effect_shapecorners": "border", "ashlar_cursorfocus": "cursorfocus",
                   "ashlar_keymode": "keymode"}

# ashlar-rebuild target -> effect it provides and the log line its build prints on load
MARKERS = {
    "border": ("kwin4_effect_shapecorners", r"ShapeCorners: ashlar build \(([^)\n]*)\)"),
    # [^\n\x00]: in the .so the marker is one C string among others (no NULs inside).
    "cursorfocus": ("ashlar_cursorfocus", r"ASHLAR_CURSORFOCUS: ([^\n\x00]*?) loaded"),
    "keymode": ("ashlar_keymode", r"ASHLAR_KEYMODE: ([^\n\x00]*?) loaded"),
}

# (component, action, default key, script that registers it)
EXPECTED_SHORTCUTS = [
    ("kwin", "ScratchpadToggle", "Meta+S", "ashlar-scratchpad"),
    ("kwin", "ScratchpadSend", "Meta+Alt+S", "ashlar-scratchpad"),
    *[("kwin", f"ScratchpadFocus{d}", f"Meta+{d}", "ashlar-scratchpad") for d in ("Left", "Right", "Up", "Down")],
    *[("kwin", f"ScratchpadMove{d}", f"Meta+Shift+{d}", "ashlar-scratchpad") for d in ("Left", "Right", "Up", "Down")],
    ("kwin", "ScratchpadGrowWidth", "Meta+Ctrl+L", "ashlar-scratchpad"),
    ("kwin", "ScratchpadShrinkWidth", "Meta+Ctrl+H", "ashlar-scratchpad"),
    ("kwin", "ScratchpadGrowHeight", "Meta+Ctrl+J", "ashlar-scratchpad"),
    ("kwin", "ScratchpadShrinkHeight", "Meta+Ctrl+K", "ashlar-scratchpad"),
    ("kwin", "ScratchpadApp1", "Meta+Alt+C", "ashlar-scratchpad"),
    ("kwin", "ScratchpadApp2", "Meta+Esc", "ashlar-scratchpad"),
    ("kwin", "ScratchpadApp3", "Meta+Alt+N", "ashlar-scratchpad"),
    ("kwin", "ScratchpadApp4", "Meta+Alt+D", "ashlar-scratchpad"),
    # Meta+M is the scratchpad's wrapper (Monocle for the pad when it is open,
    # Krohnkite's Monocle otherwise); tools/ashlar-pad-monocle-key binds it.
    ("kwin", "ScratchpadMonocle", "Meta+M", "ashlar-scratchpad"),
    ("kwin", "KrohnkiteToggleFloat", "Meta+T", "krohnkite"),
    ("kwin", "KrohnkiteFloatAll", "Meta+Shift+T", "krohnkite"),
    # KrohnkiteMonocleLayout deliberately has no key: ScratchpadMonocle owns Meta+M
    # and invokes it when the pad is closed.
    ("kwin", "KrohnkiteNextLayout", "Meta+\\", "krohnkite"),
    ("kwin", "KrohnkitePreviousLayout", "Meta+|", "krohnkite"),
    *[("kwin", f"DynamicDesktop{n}", f"Meta+{n}", "ashlar-dynamic-desktops") for n in range(1, 6)],
    *[("kwin", f"DynamicMoveFollow{n}", f"Meta+Shift+{n}", "ashlar-dynamic-desktops") for n in range(1, 6)],
    *[("kwin", f"DynamicMove{n}", f"Meta+Ctrl+Shift+{n}", "ashlar-dynamic-desktops") for n in range(1, 6)],
    ("kwin", "LaunchOrFocus1", "Meta+Return", "ashlar-launch-or-focus"),
    ("kwin", "LaunchOrFocus2", "Meta+B", "ashlar-launch-or-focus"),
    ("kwin", "LaunchOrFocus3", "Meta+E", "ashlar-launch-or-focus"),
    ("kwin", "LaunchOrFocus4", "Meta+Alt+B", "ashlar-launch-or-focus"),
    ("kwin", "LaunchNew1", "Meta+Shift+Return", "ashlar-launch-or-focus"),
    ("kwin", "RestoreLastMinimized", "Meta+PgUp", "ashlar-restore-last-minimized"),
    ("kwin", "ResizeBothGrow", "Meta+=", "ashlar-resize-both"),
    ("kwin", "ResizeBothShrink", "Meta+-", "ashlar-resize-both"),
    ("kwin", "ShowCheatSheet", "Meta+/", "ashlar-cheatsheet"),
    ("kwin", "PowerMenu", "Meta+X", "ashlar-power-menu"),
    ("kwin", "ThemePicker", "Meta+Ctrl+Shift+Space", "ashlar-theme-picker"),
    ("kwin", "WallpaperNext", "Meta+Ctrl+Shift+W", "ashlar-theme-picker"),
    ("kwin", "WallpaperPrevious", "Meta+Ctrl+Alt+Shift+W", "ashlar-theme-picker"),
    ("kwin", "SetupPicker", "Meta+O", "ashlar-app-rules"),
    ("kwin", "FloatCenter", "Meta+C", "ashlar-float-tools"),
    ("kwin", "FloatCycleSize", "Meta+Shift+C", "ashlar-float-tools"),
    ("kwin", "FloatCycleSizeBack", "Meta+Ctrl+C", "ashlar-float-tools"),
    ("kwin", "ResizeMode", "Meta+R", "ashlar-float-tools"),
    *[("kwin", f"FloatMove{d}", f"Meta+Ctrl+Alt+{d}", "ashlar-float-tools") for d in ("Left", "Right", "Up", "Down")],
    *[("kwin", f"FloatMoveBig{d}", f"Meta+Ctrl+Alt+Shift+{d}", "ashlar-float-tools")
      for d in ("Left", "Right", "Up", "Down")],
    *[("kwin", f"FloatSnap{w}", f"Meta+Ctrl+Alt+{k}", "ashlar-float-tools")
      for w, k in (("Left", "H"), ("Bottom", "J"), ("Top", "K"), ("Right", "L"), ("TopLeft", "U"),
                   ("TopRight", "I"), ("BottomLeft", "N"), ("BottomRight", "M"))],
    ("kwin", "JumpLastWindow", "Meta+Tab", "ashlar-jump-last-window"),
    ("kwin", "PinWindow", "Meta+Ctrl+P", "ashlar-pin-window"),
    ("kwin", "SmartGapsToggle", "Meta+Shift+Z", "ashlar-smart-gaps"),
    ("kwin", "ZenToggle", "Meta+Z", "ashlar-zen"),
    ("kwin", "FullscreenToggle", "Meta+Shift+F", "ashlar-fullscreen-fill"),
    ("kwin", "FillToggle", "Meta+F", "ashlar-fullscreen-fill"),
    ("kwin", "KrohnkiteRotatePart", "Meta+J", "krohnkite"),
    *[("kwin", f"Preselect{d}", f"Meta+Ctrl+Shift+{k}", "ashlar-dwindle-splits")
      for d, k in (("Left", "H"), ("Down", "J"), ("Up", "K"), ("Right", "L"))],
]

# unit -> (kind, source directory in this project)
UNITS = {
    "ashlar-battery-saver.service": ("daemon", "tools/systemd"),
    "ashlar-rebuild.path": ("watch-recommended", "tools/systemd"),
    "ashlar-rebuild.service": ("oneshot", "tools/systemd"),
    "ashlar-krohnkite-guard.path": ("watch", "tools/systemd"),
    "ashlar-krohnkite-guard.service": ("oneshot", "tools/systemd"),
    "ashlar-login-order.service": ("oneshot", "tools/systemd"),
    "ashlar-reopen.service": ("oneshot", "tools/systemd"),
    "ashlar-keybinds-pending.service": ("oneshot", "tools/systemd"),
    "ashlar-theme-extras.path": ("watch", "themes"),
    "ashlar-theme-extras.service": ("oneshot", "themes"),
}
OBSOLETE_UNITS = ["ashlar-border-rebuild.path", "ashlar-border-rebuild.service",
                  "ashlar-global-wallpaper.path", "ashlar-global-wallpaper.service"]


def R(area, name, status, message, fix="", action=None):
    r = {"area": area, "name": name, "status": status, "message": message, "fix": fix}
    if action:
        r["action"] = action
    return r


def truthy(value, default=False):
    return default if value is None else str(value).strip().lower() == "true"


# ----------------------------------------------------------------------------- checks

def check_kwin(f):
    k = f.get("kwin")
    if not k:
        return [R("KWin", "kwin", "fail", "KWin isn't answering on the session bus",
                  "Is this a Plasma Wayland session? Nothing else can be checked live.")]
    out = []
    if not k.get("plugin_path_ok"):
        out.append(R("KWin", "plugin path", "fail",
                     f"KWin's environment lacks QT_PLUGIN_PATH={LOCAL_PLUGINS}: our C++ plugins and the settings page "
                     "load the stock copies", "check ~/.config/plasma-workspace/env/ashlar.sh, then log out and in"))
    if k.get("libkwin_ctime") and k.get("started") and k["libkwin_ctime"] > k["started"]:
        out.append(R("KWin", "kwin updated", "warn",
                     f"KWin was updated to {k.get('version')} after this login; the old KWin is still running",
                     "log out and in (ashlar-rebuild has rebuilt the plugins for the new one)"))
    if not out or all(r["status"] == "warn" for r in out):
        out.insert(0, R("KWin", "kwin", "ok", f"KWin {k.get('version', '?')} running (pid {k.get('pid')}), "
                                              "our plugin path is set"))
    return out


def check_scripts(f):
    out = []
    for sid, s in f.get("scripts", {}).items():
        src = sid.removeprefix("ashlar-")          # package id ashlar-<x> is built from kwin/<x>
        name = f"script {src}"
        if not s["installed"]:
            out.append(R("scripts", name, "fail" if s["enabled"] else "warn", f"{sid} isn't installed",
                         f"kpackagetool6 --type=KWin/Script --install '{PROJECT}/kwin/{src}'"
                         if (PROJECT / "kwin" / src).is_dir() else "reinstall it (see the project docs)"))
        elif not s["enabled"]:
            out.append(R("scripts", name, "ok", f"{sid} off (disabled in settings)"))
        elif s["loaded"]:
            out.append(R("scripts", name, "ok", f"{sid} loaded"))
        elif sid == "krohnkite":
            out.append(R("scripts", name, "fail", "Krohnkite is enabled but not running",
                         "log out and in (never unload/reload Krohnkite live); then run ashlar-krohnkite-guard"))
        else:
            out.append(R("scripts", name, "fail", f"{sid} is enabled but not loaded",
                         "qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.start",
                         action=["qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start"]))
    return out


def check_effects(f):
    out = []
    for eid, e in f.get("effects", {}).items():
        name = f"effect {eid}"
        if not e["installed"]:
            out.append(R("effects", name, "fail" if e["enabled"] else "warn", f"{eid} isn't installed",
                         "ashlar-rebuild" if eid in REBUILT_EFFECTS
                         else "reinstall it (see the project docs)"))
        elif not e["enabled"]:
            out.append(R("effects", name, "ok", f"{eid} off (disabled in settings)"))
        elif e["loaded"]:
            out.append(R("effects", name, "ok", f"{eid} loaded"))
        elif e.get("paused"):
            out.append(R("effects", name, "ok", f"{eid} paused by the battery saver (Power Save profile)"))
        else:
            out.append(R("effects", name, "fail", f"{eid} is enabled but not loaded",
                         f"qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.loadEffect {eid}",
                         action=["qdbus6", "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.loadEffect", eid]))
    return out


def check_builds(f):
    out = []
    markers = f.get("markers", {})
    for b in f.get("builds", []):
        name = b["name"]
        if b["state"] in ("ok", "adopt"):
            what = f"built for {b['want']}"
            out.append(R("plugins", f"build {name}", "ok", f"{b['label']}: {what}"))
        elif b["state"] == "unavailable":
            out.append(R("plugins", f"build {name}", "warn", f"{b['label']}: can't build (its package isn't installed)",
                         "sudo pacman -S kwin-effect-rounded-corners-git (AUR), then ashlar-rebuild"))
        else:
            level = "fail" if b.get("kwin") else "warn"
            why = "not built" if b["state"] == "missing" else f"built for {b['have']}, need {b['want']}"
            fix = "ashlar-rebuild" + (", then log out and in" if b.get("kwin") else "")
            out.append(R("plugins", f"build {name}", level, f"{b['label']}: {why}", fix, action=["ashlar-rebuild"]))
        m = markers.get(name)
        if not m or not (m["enabled"] and m["loaded"]):
            continue
        if not m["running"]:
            out.append(R("plugins", f"loaded {name}", "warn",
                         f"{b['label']}: the running KWin loaded {m['effect']}, but not our build (stock plugin, "
                         "or the log was rotated)", "ashlar-rebuild --check, then log out and in"))
        elif m["installed"] and m["running"] != m["installed"]:
            out.append(R("plugins", f"loaded {name}", "warn",
                         f"{b['label']}: running build \"{m['running']}\"; the installed \"{m['installed']}\" loads at "
                         "the next login", "log out and in"))
        else:
            out.append(R("plugins", f"loaded {name}", "ok", f"{b['label']}: running build \"{m['running']}\""))
    return out


def check_shortcuts(f):
    sc = f.get("shortcuts", {})
    if "error" in sc:
        return [R("shortcuts", "kglobalaccel", "fail", f"can't read shortcuts from kglobalaccel: {sc['error']}",
                  "is kglobalacceld running? systemctl --user status plasma-kglobalaccel")]
    scripts = f.get("scripts", {})
    bound = {(c, a): keys for c, a, _, keys in sc.get("rows", [])}
    owner = {}
    for c, a, _, keys in sc.get("rows", []):
        for k in keys:
            owner.setdefault(k, []).append(f"{c}/{a}")
    out, good, total = [], 0, 0
    for comp, action, key, script in EXPECTED_SHORTCUTS:
        if script in scripts and not scripts[script]["enabled"]:
            continue
        total += 1
        keys = bound.get((comp, action))
        if keys and key in keys:
            good += 1
        elif keys:
            out.append(R("shortcuts", f"key {action}", "warn", f"{action} is on {', '.join(keys)}, not {key}",
                         "fine if you rebound it; otherwise set it back in System Settings > Shortcuts (Meta+K)"))
        else:
            taken = [o for o in owner.get(key, []) if o != f"{comp}/{action}"]
            msg = f"{action} ({script}) has no key" + (f"; {key} now belongs to {', '.join(taken)}" if taken
                                                       else f"; {key} is free")
            out.append(R("shortcuts", f"key {action}", "fail", msg,
                         f"rebind {key} to it in System Settings > Shortcuts (Meta+K)"
                         + ("" if taken else ", or log out and in so the script registers it again")))
    for c in sc.get("conflicts", []):
        out.append(R("shortcuts", f"clash {c['key']}", "warn", f"{c['key']} is bound to: {', '.join(c['labels'])}",
                     "keep one in System Settings > Shortcuts (Meta+K); the cheat sheet (Meta+/) shows them too"))
    out.insert(0, R("shortcuts", "shortcuts", "ok" if good == total else "warn",
                    f"{good} of {total} expected shortcuts owned by their action"))
    if good != total:
        out[0]["fix"] = "see the lines below"
    return out


def check_units(f):
    out = []
    for unit, u in f.get("units", {}).items():
        kind = UNITS.get(unit, ("obsolete", ""))[0] if unit not in OBSOLETE_UNITS else "obsolete"
        src = UNITS.get(unit, ("", "tools/systemd"))[1]
        name = f"unit {unit}"
        loaded = u.get("LoadState") == "loaded"
        enabled = u.get("UnitFileState") in ("enabled", "enabled-runtime", "linked", "linked-runtime", "static")
        active = u.get("ActiveState") == "active"
        failed = u.get("ActiveState") == "failed" or u.get("Result") not in (None, "", "success")
        logs = f"journalctl --user -u {unit} -n 30"
        if kind == "obsolete":
            if loaded:
                out.append(R("services", name, "warn", f"{unit} is obsolete (replaced by ashlar-rebuild / "
                             "theme extras)", f"systemctl --user disable --now {unit}; rm ~/.config/systemd/user/{unit}"))
            continue
        if not loaded:
            out.append(R("services", name, "fail", f"{unit} isn't installed",
                         f"cp '{PROJECT}/{src}/{unit}' ~/.config/systemd/user/ && systemctl --user daemon-reload && "
                         f"systemctl --user enable --now {unit}"))
            continue
        if kind == "daemon":
            r = (R("services", name, "ok", f"{unit} running") if active else
                 R("services", name, "fail", f"{unit} is enabled but {u.get('ActiveState')}",
                   f"systemctl --user restart {unit}; {logs}") if enabled else
                 R("services", name, "ok", f"{unit} off (by choice)"))
        elif kind.startswith("watch"):
            if active:
                r = R("services", name, "ok", f"{unit} watching")
            elif enabled:
                r = R("services", name, "fail", f"{unit} is enabled but not watching ({u.get('ActiveState')})",
                      f"systemctl --user start {unit}", action=["systemctl", "--user", "start", unit])
            elif kind == "watch-recommended":
                r = R("services", name, "warn", f"{unit} is off: KWin updates won't trigger plugin rebuilds",
                      f"systemctl --user enable --now {unit} (or the settings page: Background helpers)")
            else:
                r = R("services", name, "ok", f"{unit} off (by choice)")
        else:  # oneshot
            if failed:
                r = R("services", name, "fail", f"{unit} last run failed ({u.get('Result')})",
                      f"{logs}; then systemctl --user start {unit}")
            elif enabled:
                r = R("services", name, "ok", f"{unit} " + ("running now" if active else "OK (runs on its trigger)"))
            else:
                r = R("services", name, "ok", f"{unit} off (by choice)")
        if r["status"] == "ok" and u.get("matches_source") is False:
            r = R("services", name, "warn", f"{unit}: the installed copy differs from {src}/{unit}",
                  f"cp '{PROJECT}/{src}/{unit}' ~/.config/systemd/user/ && systemctl --user daemon-reload")
        out.append(r)
    return out


def check_guard(f):
    g = f.get("guard") or {"code": None, "summary": "didn't run"}
    level = {0: "ok", 1: "fail", 2: "warn"}.get(g["code"], "fail")
    fix = {"ok": "", "warn": "ashlar-krohnkite-guard (review the mirrored code), then ashlar-krohnkite-guard --accept",
           "fail": "ashlar-krohnkite-guard for details (a Krohnkite update dropped something we use)"}[level]
    return [R("Krohnkite", "ashlar-krohnkite-guard", level, f"ashlar-krohnkite-guard: {g['summary']}", fix)]


def check_helper(f):
    h = f.get("helper") or {"ok": False, "detail": "not checked", "ms": 0}
    if h["ok"]:
        return [R("helper", "dbus helper", "ok", f"io.github.kal_thor.Ashlar.Helper answers ({h['ms']} ms)")]
    return [R("helper", "dbus helper", "fail", f"io.github.kal_thor.Ashlar.Helper doesn't answer: {h['detail']}",
              f"check {HELPER_SERVICE} and run ~/.local/bin/ashlar-helper in a terminal for errors")]


POWER_DRY_RUN_FLAG = "ashlar-power-dryrun"   # same name as ashlar_power.DRY_RUN_FLAG


def check_power(f):
    """Dry-run flag left by a test, or a stale plasma-shutdown that blocks logging out."""
    out = []
    if f.get("power_dry_run"):
        out.append(R("power", "power menu", "warn", "the power menu (Meta+X) is in test mode: its entries only log",
                     f"rm \"$XDG_RUNTIME_DIR/{POWER_DRY_RUN_FLAG}\""))
    age = f.get("plasma_shutdown_age")
    if age is not None and age > 300:
        out.append(R("power", "logout", "warn",
                     f"plasma-shutdown has been idle for {age // 60} min; the next logout's greeter will quit and "
                     "logging out won't work",
                     "pkill -x plasma-shutdown   (only when you're not logging out)"))
    return out


THEME_TEST_PICK_FLAG = "ashlar-themepicker-testpick"   # same name as ashlar_themepicker.TEST_PICK_FLAG


def check_theme_picker(f):
    """A live test's one-shot pick left behind, or a picker configured with nothing to show."""
    tp = f.get("theme_picker") or {}
    out = []
    if tp.get("test_pick"):
        out.append(R("themes", "theme picker test", "warn",
                     "a theme-picker test pick is armed: the next Meta+Ctrl+Shift+Space applies a theme by itself",
                     f"rm \"$XDG_RUNTIME_DIR/{THEME_TEST_PICK_FLAG}\""))
    if "offered" in tp and tp.get("enabled", True):
        n = tp["offered"]
        if n == 0:
            out.append(R("themes", "theme picker", "warn", "the theme picker has no themes to show "
                         "(no theme has its picker toggle on, or their folders are switched off)",
                         "switch some on in Theme > Manage themes… on the settings page"))
        else:
            out.append(R("themes", "theme picker", "ok", f"theme picker offers {n} theme(s)"))
    out += check_picker_style(tp)
    return out


PICKER_STYLES = ("grid", "list", "carousel", "blades")   # = ashlar_themepicker.STYLES
THUMB_CACHE_MAX_MB = 200


def check_picker_style(tp):
    """Picker style: an unknown kwinrc Style (the picker falls back to the grid) and a
    sane Blades wallpaper cache (~/.cache/ashlar/picker-blades: size, stale temp files, magick)."""
    if "style" not in tp:
        return []
    out = []
    raw = tp.get("style")
    style = (raw or "grid").strip().lower()
    if style not in PICKER_STYLES:
        out.append(R("themes", "picker style", "warn",
                     f"kwinrc [Script-ashlar-theme-picker] Style={raw!r} is unknown: the picker shows the grid",
                     "pick a style in Theme > Picker style on the settings page, or "
                     "kwriteconfig6 --file kwinrc --group Script-ashlar-theme-picker --key Style --delete"))
        style = "grid"
    cache = tp.get("thumbs") or {}
    problems = []
    if cache.get("mb", 0) > THUMB_CACHE_MAX_MB:
        problems.append(f"the Blades wallpaper cache holds {cache['mb']:.0f} MB")
    if cache.get("stale_tmp", 0):
        problems.append(f"{cache['stale_tmp']} unfinished temp file(s) in the Blades wallpaper cache")
    if style == "blades" and not cache.get("magick", True):
        problems.append("ImageMagick (magick) is missing, so Blades loads full-size wallpapers")
    if problems:
        out.append(R("themes", "picker cache", "warn", "; ".join(problems),
                     "rm -r ~/.cache/ashlar/picker-blades (the next picker open remakes it)"
                     if cache.get("mb", 0) > THUMB_CACHE_MAX_MB or cache.get("stale_tmp") else "sudo pacman -S imagemagick"))
    elif not any(r["status"] == "warn" for r in out):
        miss = cache.get("missing", 0)
        out.append(R("themes", "picker style", "ok",
                     f"picker style {style}; Blades wallpaper cache {cache.get('files', 0)} file(s)"
                     + (f", {miss} made on the next open" if miss else "")))
    return out


def check_wallpapers(f):
    """Theme Manager Phase 3: the current theme's wallpaper list, the cycle state and the timer copy."""
    w = f.get("wallpapers")
    if not w:
        return []
    out = []
    if w.get("cycle_error"):
        out.append(R("themes", "wallpaper state", "warn", f"wallpaper-cycle.json is unreadable ({w['cycle_error']})",
                      "rm ~/.local/state/ashlar/wallpaper-cycle.json (the next wallpaper change writes a new one)"))
    if not w.get("managed", True):
        return out + [R("themes", "wallpapers", "ok", "Ashlar doesn't manage the wallpaper (Theme > Wallpaper is off)")]
    n, missing = w.get("count", 0), w.get("missing", [])
    if missing:
        out.append(R("themes", "wallpaper files", "warn",
                     f"{len(missing)} of the current theme's {n} wallpaper(s) are missing: {', '.join(missing[:3])}",
                     "put the files back, or remove them in Theme > Manage themes… > Wallpapers"))
    if w.get("timer", 0) != w.get("timer_config", 0):
        out.append(R("themes", "wallpaper timer", "warn",
                     f"the theme's wallpaper timer is {w.get('timer', 0)} min, but the copy KWin reads says "
                     f"{w.get('timer_config', 0)}", "ashlar-theme-extras wallpaper refresh"))
    timer = f"every {w['timer']} min" if w.get("timer") else "timer off"
    out.append(R("themes", "wallpapers", "ok",
                 f"current theme has {n} wallpaper(s)" + (f", showing {w['index'] + 1}" if n > 1 else "")
                 + f"; {timer}; recolour {'on' if w.get('recolour') else 'off'}"))
    return out


def _int(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def check_config(f):
    rc, out, n = f.get("kwinrc", {}), [], 0
    kk = rc.get("Script-krohnkite", {})

    def warn(name, msg, fix):
        out.append(R("config", name, "warn", msg, fix))

    n += 1
    if not truthy(kk.get("floatSkipPagerWindows")):
        out.append(R("config", "floatSkipPagerWindows", "fail",
                     "kwinrc [Script-krohnkite] floatSkipPagerWindows isn't true: scratchpad windows would tile",
                     "kwriteconfig6 --file kwinrc --group Script-krohnkite --key floatSkipPagerWindows true && "
                     "qdbus6 org.kde.KWin /KWin reconfigure"))
    for key, value in kk.items():
        if key.endswith("LayoutOrder"):
            n += 1
            v = _int(value)
            if v is None or not 1 <= v <= 12:
                warn(f"layout {key}", f"[Script-krohnkite] {key}={value}: must be 1-12 (0 re-enables the layout)",
                     "pick the layouts again on the settings page (Tiler) and Apply")
    n += 1
    policy = rc.get("Windows", {}).get("FocusPolicy")
    if policy in ("FocusUnderMouse", "FocusStrictlyUnderMouse"):
        warn("FocusPolicy", f"[Windows] FocusPolicy={policy} fights tiling (focus jumps on retile)",
             "use hover focus on the settings page (FocusFollowsMouse) or click to focus")
    sizes = rc.get("Script-ashlar-float-tools", {}).get("Sizes")
    if sizes is not None:
        n += 1
        vals = [_int(s) for s in sizes.split(",") if s.strip()]
        if not vals or any(v is None or not 10 <= v <= 100 for v in vals):
            warn("float sizes", f"[Script-ashlar-float-tools] Sizes={sizes}: want percentages 10-100",
                 "set the floating sizes again on the settings page")
    ft = rc.get("Script-ashlar-float-tools", {})
    for key, name, lo, hi in (("MoveStep", "float MoveStep", 1, 1000), ("ResizeStep", "float ResizeStep", 1, 1000),
                              ("ResizeModeTimeout", "resize mode timeout", 1, 60)):
        v = ft.get(key)
        if v is not None:
            n += 1
            if _int(v) is None or not lo <= _int(v) <= hi:
                warn(name, f"[Script-ashlar-float-tools] {key}={v}: want {lo}-{hi}",
                     "set it again on the settings page (Floating windows)")
    for key in ("XPercent", "YPercent"):
        v = rc.get("Effect-ashlar_cursorfocus", {}).get(key)
        if v is not None:
            n += 1
            if _int(v) is None or not 10 <= _int(v) <= 90:
                warn(f"cursor {key}", f"[Effect-ashlar_cursorfocus] {key}={v}: want 10-90",
                     "choose a cursor preset on the settings page (Focus and pointer)")
    v = rc.get("Script-ashlar-scratchpad", {}).get("OverlayPercent")
    if v is not None:
        n += 1
        if _int(v) is None or not 10 <= _int(v) <= 100:
            warn("pad size", f"[Script-ashlar-scratchpad] OverlayPercent={v}: want 10-100", "set it on the settings page")
    v = rc.get("Round-Corners", {}).get("OutlineGradientSpeed")
    if v is not None:
        n += 1
        try:
            bad = float(v) < 0
        except ValueError:
            bad = True
        if bad:
            warn("border speed", f"[Round-Corners] OutlineGradientSpeed={v}: want 0 or more",
                 "pick an Animate preset on the settings page")
    plugins = rc.get("Plugins", {})
    io = rc.get("Effect-ashlar_inactive_opacity", {})
    io_on = truthy(plugins.get("ashlar_inactive_opacityEnabled"))
    v = io.get("Opacity")
    if v is not None:
        n += 1
        if _int(v) is None or not 10 <= _int(v) <= 100:
            warn("transparency", f"[Effect-ashlar_inactive_opacity] Opacity={v}: want 10-100",
                 "pick a transparency preset on the settings page (Inactive transparency)")
    if io_on:
        n += 1
        if io.get("Mode") == "instead" and truthy(plugins.get("diminactiveEnabled")):
            warn("transparency mode", "inactive transparency is set to replace dimming (instead), but Dim "
                 "inactive is on too", "choose Alongside or Instead again on the settings page and Apply")
        n += 1
        native = _int(rc.get("Effect-translucency", {}).get("Inactive"))
        if truthy(plugins.get("translucencyEnabled")) and native is not None and native < 100:
            warn("translucency", "KDE's Translucency effect also makes inactive windows translucent "
                 f"(Inactive={native}): the two multiply", "set Translucency > Inactive windows to opaque, "
                 "or turn the Translucency desktop effect off")
    battery = f.get("battery", {})
    factor = f.get("kdeglobals", {}).get("KDE", {}).get("AnimationDurationFactor")
    n += 1
    if factor is not None and not battery.get("active"):
        try:
            if float(factor) == 0:
                warn("animations", "animations are off (AnimationDurationFactor=0) but the battery saver isn't on",
                     "set the animation speed in System Settings, or kwriteconfig6 --file kdeglobals --group KDE "
                     "--key AnimationDurationFactor --delete --notify")
        except ValueError:
            pass
    n += 1
    if battery.get("active") and battery.get("profile") and battery["profile"] != "power-saver":
        warn("battery saver", f"battery saver is still on although the profile is {battery['profile']}",
             "ashlar-battery-saver --off")
    if not out:
        out.append(R("config", "config", "ok", f"kwinrc/kdeglobals keys sane ({n} checked)"))
    return out


def check_float_memory(f):
    """kwin/float-memory: its float-rules copy, its state file, and its handler order."""
    fm, rc = f.get("float_memory") or {}, f.get("kwinrc", {})
    if not fm.get("enabled"):
        return []
    out = []
    ours = rc.get("Script-ashlar-float-memory", {}).get("FloatRules", "")
    if ours != rc.get("Script-krohnkite", {}).get("floatConfig", ""):
        out.append(R("float-memory", "float-memory rules", "warn",
                     "float-memory's copy of the float rules differs from Krohnkite's floatConfig, so it may "
                     "reopen a ruled app floating",
                     "kwriteconfig6 --file kwinrc --group Script-ashlar-float-memory --key FloatRules "
                     "\"$(kreadconfig6 --file kwinrc --group Script-krohnkite --key floatConfig)\" && "
                     "qdbus6 org.kde.KWin /KWin reconfigure  (or edit the rules on the settings page)"))
    try:
        apps = json.loads(fm.get("state") or "{}")
        if not isinstance(apps, dict):
            raise ValueError
    except ValueError:
        apps = None
        out.append(R("float-memory", "float-memory state", "warn",
                     f"{FLOAT_MEMORY_STATE} isn't valid: float-memory starts with nothing remembered",
                     "Forget all on the settings page (or delete the file)"))
    loaded, kk = fm.get("loaded_at"), fm.get("krohnkite_at")
    if loaded and kk and loaded > kk:
        out.append(R("float-memory", "float-memory order", "warn",
                     "float-memory started after Krohnkite's last reload: remembered apps open tiled",
                     "systemctl --user start ashlar-login-order"))
    if not out:
        n = len(apps or {})
        out.append(R("ashlar-float-memory", "ashlar-float-memory", "ok",
                     f"{n} app{'s' if n != 1 else ''} remembered floating; rules in step; runs before Krohnkite"))
    return out


def check_hover_focus(f):
    """Popup-aware focus follows mouse: kwinrc keeps KDE's FocusFollowsMouse as the
    fallback; a running v3+ cursor-focus plugin switches KWin to click-to-focus at
    runtime and does hover focus itself (supportInformation shows the runtime policy)."""
    rc = f.get("kwinrc", {})
    policy = rc.get("Windows", {}).get("FocusPolicy", "ClickToFocus")
    aware = truthy(rc.get("Effect-ashlar_cursorfocus", {}).get("HoverFocus"), False)
    effect = f.get("effects", {}).get("ashlar_cursorfocus", {})
    runtime = f.get("focus_runtime")
    name = "hover focus"
    if policy != "FocusFollowsMouse":
        return [R("config", name, "ok", f"hover focus off ({policy})")]
    if not aware:
        return [R("config", name, "ok", "KDE's native focus follows mouse (popups close when the pointer crosses "
                                        "another window)")]
    if not effect.get("enabled"):
        return [R("config", name, "warn", "popup-aware hover is chosen but ashlar_cursorfocus is disabled: KDE's "
                                          "native focus follows mouse closes popups",
                  "tick \"Keep popups open\" again on the settings page (Focus and pointer) and Apply")]
    if runtime is None or not effect.get("loaded"):
        # No KWin, or the enabled plugin isn't loaded (check_effects reports that).
        return [R("config", name, "ok", "popup-aware hover configured")]
    if runtime == "FocusFollowsMouse":
        return [R("config", name, "warn", "popup-aware hover is configured, but the running cursor-focus build "
                                          "predates it: KDE's native focus follows mouse is active until then",
                  "log out and in (the installed build takes over at the next login)")]
    return [R("config", name, "ok", f"popup-aware hover active (KWin runtime policy {runtime}, kwinrc {policy})")]


def check_overlay_fade(f):
    """The overlay menus (theme picker, power menu, cheat sheet, setup picker) are full-screen qml
    windows; without ashlar_overlay_fade, KWin's Scale effect zooms their dimmed backdrop in and out.
    Installed/enabled-but-not-loaded is reported by check_effects; this flags it switched off, bad
    menu animation keys (ashlar_menuanim.problems) and a left-behind debug flag."""
    out = []
    e = f.get("effects", {}).get("ashlar_overlay_fade")
    if e and e["installed"] and not e["enabled"] and f.get("scale_loaded"):
        out.append(R("effects", "overlay fade", "warn", "ashlar_overlay_fade is off, so the window open/close animation "
                                                        "(Scale) zooms the overlay menus' dimmed backdrop",
                     "kwriteconfig6 --file kwinrc --group Plugins --key ashlar_overlay_fadeEnabled true; "
                     "qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.loadEffect ashlar_overlay_fade"))
    import ashlar_menuanim as ma
    for problem in ma.problems(f.get("kwinrc", {}).get(ma.GROUP, {})):
        out.append(R("effects", "menu animation", "warn", problem,
                     "pick it again in System Settings > Ashlar > Look > Menu animation (or delete the key from "
                     f"kwinrc [{ma.GROUP}])"))
    if f.get("menuanim_debug"):
        out.append(R("effects", "menu animation debug", "warn",
                     "menu animation debug logging is on: every overlay menu logs each frame",
                     f"rm \"$XDG_RUNTIME_DIR/{MENUANIM_DEBUG_FLAG}\""))
    return out


MENUANIM_DEBUG_FLAG = "ashlar-menuanim-debug"   # = ashlar_menuanim.DEBUG_FLAG


CHECKS = [check_kwin, check_scripts, check_effects, check_builds, check_shortcuts, check_units, check_guard,
          check_helper, check_config, check_power, check_float_memory, check_hover_focus, check_theme_picker,
          check_wallpapers, check_overlay_fade]


def evaluate(facts):
    return [r for check in CHECKS for r in check(facts)]


def exit_code(results):
    levels = {r["status"] for r in results}
    return 1 if "fail" in levels else 2 if "warn" in levels else 0


def format_text(results, quiet=False):
    lines = []
    for r in results:
        if quiet and r["status"] == "ok":
            continue
        lines.append(f"{r['status'].upper():<5} {r['area']:<10} {r['message']}")
        if r.get("fix") and r["status"] != "ok":
            lines.append(f"{'':16}fix: {r['fix']}")
    counts = {s: sum(r["status"] == s for r in results) for s in ("ok", "warn", "fail")}
    lines.append(f"{counts['ok']} ok, {counts['warn']} warning(s), {counts['fail']} failure(s)")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- facts

def parse_kconfig(text):
    groups, cur = {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            cur = groups.setdefault(line[1:-1], {})
        elif cur is not None and "=" in line:
            k, v = line.split("=", 1)
            cur[re.sub(r"\[\$[a-z]+\]$", "", k.strip())] = v.strip()
    return groups


def read_kconfig(name):
    try:
        return parse_kconfig((CONFIG / name).read_text(errors="replace"))
    except OSError:
        return {}


class Bus:
    """Tiny jeepney wrapper: call(bus_name, path, iface, method, sig, args) -> body or raises."""

    def __init__(self, which="SESSION"):
        from jeepney.io.blocking import open_dbus_connection
        self.conn = open_dbus_connection(bus=which)

    def call(self, name, path, iface, method, sig=None, args=(), timeout=3.0):
        from jeepney import DBusAddress, MessageType, new_method_call
        msg = new_method_call(DBusAddress(path, bus_name=name, interface=iface), method, sig, tuple(args))
        reply = self.conn.send_and_get_reply(msg, timeout=timeout)
        if reply.header.message_type == MessageType.error:
            raise RuntimeError(str(reply.body[0]) if reply.body else "D-Bus error")
        return reply.body

    def close(self):
        self.conn.close()


def metadata_enabled_default(pkg_dir):
    try:
        return bool(json.loads((pkg_dir / "metadata.json").read_text()).get("KPlugin", {}).get("EnabledByDefault"))
    except (OSError, ValueError):
        return False


def binary_marker(path, pattern):
    try:
        m = re.search(pattern.encode(), path.read_bytes())
    except OSError:
        return None
    return m.group(1).decode(errors="replace") if m else None


def journal_marker(pid, pattern):
    r = subprocess.run(["journalctl", "--user", f"_PID={pid}", "-g", pattern, "-o", "cat", "--no-pager", "-q"],
                       capture_output=True, text=True)
    found = [m.group(1) for line in r.stdout.splitlines() if (m := re.search(pattern, line))]
    return found[-1] if found else None


def journal_last_time(pid, pattern):
    """Unix time of this process's last journal line matching pattern, or None."""
    r = subprocess.run(["journalctl", "--user", f"_PID={pid}", "-g", pattern, "-o", "short-unix", "--no-pager", "-q"],
                       capture_output=True, text=True)
    lines = r.stdout.strip().splitlines()
    try:
        return float(lines[-1].split()[0]) if lines else None
    except ValueError:
        return None


def float_memory_state():
    """The JSON text float-memory keeps under [General] apps= (QSettings ini, maybe quoted)."""
    try:
        for line in FLOAT_MEMORY_STATE.read_text().splitlines():
            if line.startswith("apps="):
                v = line[5:]
                try:
                    return json.loads(v) if v.startswith('"') else v
                except ValueError:
                    return v   # reported as broken by the check
    except OSError:
        return None
    return "{}"


def process_start(pid):
    """Start time of a process in epoch seconds (works for KWin, whose /proc/pid/exe isn't readable)."""
    stat = Path(f"/proc/{pid}/stat").read_text()
    ticks = int(stat.rsplit(")", 1)[1].split()[19])
    btime = next(int(line.split()[1]) for line in Path("/proc/stat").read_text().splitlines()
                 if line.startswith("btime"))
    return btime + ticks / os.sysconf("SC_CLK_TCK")


def unit_facts(names):
    r = subprocess.run(["systemctl", "--user", "show", *names, "-p",
                        "Id,LoadState,ActiveState,SubState,UnitFileState,Result,FragmentPath"],
                       capture_output=True, text=True)
    units = {}
    for block in r.stdout.strip().split("\n\n"):
        props = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if props.get("Id"):
            units[props["Id"]] = props
    for name in names:
        u = units.setdefault(name, {"LoadState": "not-found"})
        src = PROJECT / UNITS.get(name, ("", "tools/systemd"))[1] / name
        frag = Path(u.get("FragmentPath") or "/nonexistent")
        if name in UNITS and src.exists() and frag.exists():
            u["matches_source"] = frag.read_bytes() == src.read_bytes()
    return {n: units[n] for n in names}


def thumb_cache_facts(d, missing=0, now=None):
    """Read-only look at the picker's Blades wallpaper cache."""
    now = now or time.time()
    files, size, stale = 0, 0, 0
    try:
        for e in os.scandir(d):
            if not e.is_file():
                continue
            st = e.stat()
            size += st.st_size
            if e.name.startswith(".") and ".tmp." in e.name:
                stale += now - st.st_mtime > 600
            else:
                files += 1
    except OSError:
        pass
    return {"files": files, "mb": size / 1e6, "stale_tmp": stale, "missing": missing,
            "magick": shutil.which("magick") is not None}


def wallpaper_facts(kwinrc):
    """Read-only: the library (load(write=False)), the cycle state file, kwinrc's timer copy."""
    try:
        import ashlar_themelib as tl
        pkg = tl.current_package()
        info = tl.theme_wallpapers(pkg)
    except Exception:  # noqa: BLE001
        return None
    facts = {"package": pkg, "count": len(info["items"]), "timer": info["timer"], "recolour": info["recolour"],
             "missing": [w["name"] for w in info["items"] if not w["exists"]], "index": 0}
    managed = read_kconfig("ashlarrc").get("Theme", {}).get("Wallpaper", "true").strip().lower() != "false"
    facts["managed"] = managed
    if not managed:
        facts["timer"] = 0
    p = tl.cycle_path()
    if p.exists():
        try:
            st = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(st, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as e:
            facts["cycle_error"] = str(e)[:80]
    if info["items"]:
        facts["index"] = tl.current_index(tl.load_cycle(), pkg, info["items"])
    facts["timer_config"] = _int(kwinrc.get("Script-ashlar-theme-picker", {}).get("WallpaperTimerMinutes", "0")) or 0
    return facts


def gather():
    """Collect every fact the checks need. Read-only: no config writes, no (un)loading."""
    facts = {}
    guard = subprocess.Popen([str(TOOLS / "ashlar-krohnkite-guard"), "--quiet", "--read-only"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    kwinrc = read_kconfig("kwinrc")
    facts["kwinrc"] = kwinrc
    facts["kdeglobals"] = read_kconfig("kdeglobals")
    plugins = kwinrc.get("Plugins", {})
    try:
        battery = json.loads(BATTERY_STATE.read_text())
    except (OSError, ValueError):
        battery = {"active": False, "saved": []}
    paused = {s.get("effect") for s in battery.get("saved", []) if battery.get("active")}

    import ashlar_rebuild
    pkgs = ashlar_rebuild.packages()

    try:
        bus = Bus("SESSION")
    except Exception as e:  # noqa: BLE001  no session bus: report it, keep going
        bus, facts["kwin"] = None, None
        facts["shortcuts"] = {"error": str(e)}

    def kwin_bool(path, iface, method, arg):
        try:
            return bool(bus.call("org.kde.KWin", path, iface, method, "s", (arg,))[0])
        except Exception:  # noqa: BLE001
            return False

    kwin_ok = False
    if bus:
        try:
            pid = bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                           "GetConnectionUnixProcessID", "s", ("org.kde.KWin",))[0]
            env = subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, text=True).stdout
            path_line = next((line for line in env.splitlines() if line.startswith("QT_PLUGIN_PATH=")), "")
            facts["kwin"] = {"pid": pid, "started": process_start(pid), "version": pkgs.get("kwin", "?"),
                             "libkwin_ctime": LIBKWIN.stat().st_ctime if LIBKWIN.exists() else None,
                             "plugin_path_ok": str(LOCAL_PLUGINS) in path_line.split("=", 1)[-1].split(":")}
            kwin_ok = True
        except Exception:  # noqa: BLE001
            facts["kwin"] = None

    scripts = {}
    for sid in SCRIPTS:
        pkg = next((d for d in (HOME / ".local/share/kwin/scripts" / sid, Path("/usr/share/kwin/scripts") / sid)
                    if (d / "metadata.json").exists()), None)
        enabled = truthy(plugins.get(f"{sid}Enabled"), metadata_enabled_default(pkg) if pkg else False)
        loaded = kwin_ok and kwin_bool("/Scripting", "org.kde.kwin.Scripting", "isScriptLoaded", sid)
        scripts[sid] = {"installed": pkg is not None, "enabled": enabled, "loaded": loaded}
    facts["scripts"] = scripts

    effects = {}
    for eid, (kind, default) in EFFECTS.items():
        if kind == "js":
            pkg = HOME / ".local/share/kwin/effects" / eid
            installed = (pkg / "metadata.json").exists()
            default = metadata_enabled_default(pkg) if installed else default
        elif kind == "cpp":
            installed = (LOCAL_EFFECT_PLUGINS / f"{eid}.so").exists() or (SYSTEM_EFFECT_PLUGINS / f"{eid}.so").exists()
        else:
            installed = Path(f"/usr/share/kwin/builtin-effects/{eid}.json").exists()
        enabled = truthy(plugins.get(f"{eid}Enabled"), default)
        loaded = kwin_ok and kwin_bool("/Effects", "org.kde.kwin.Effects", "isEffectLoaded", eid)
        effects[eid] = {"installed": installed, "enabled": enabled, "loaded": loaded, "paused": eid in paused}
    facts["effects"] = effects
    # KWin's Scale effect zooms every undecorated normal window; overlay-fade grabs our overlays from it.
    facts["scale_loaded"] = kwin_ok and kwin_bool("/Effects", "org.kde.kwin.Effects", "isEffectLoaded", "scale")

    builds = [ashlar_rebuild.status(t, pkgs) for t in ashlar_rebuild.targets()]
    facts["builds"] = builds
    markers = {}
    for name, (eid, pattern) in MARKERS.items():
        target = next(b for b in builds if b["name"] == name)
        e = effects[eid]
        markers[name] = {"effect": eid, "enabled": e["enabled"], "loaded": e["loaded"],
                         "installed": binary_marker(Path(target["installed"]), pattern),
                         "running": journal_marker(facts["kwin"]["pid"], pattern)
                         if (kwin_ok and e["loaded"]) else None}
    facts["markers"] = markers

    # KWin's runtime focus policy (the cursor-focus plugin overrides kwinrc's at runtime).
    facts["focus_runtime"] = None
    if kwin_ok:
        try:
            info = bus.call("org.kde.KWin", "/KWin", "org.kde.KWin", "supportInformation", None, ())[0]
            facts["focus_runtime"] = next((line.split(":", 1)[1].strip() for line in info.splitlines()
                                           if line.startswith("focusPolicy:")), None)
        except Exception:  # noqa: BLE001
            pass
    if bus:
        try:
            import ashlar_keys
            rows = ashlar_keys.fetch()
            facts["shortcuts"] = {"rows": rows, "conflicts": ashlar_keys.build(rows)["conflicts"]}
        except Exception as e:  # noqa: BLE001
            facts["shortcuts"] = {"error": str(e)}
        t0 = time.monotonic()
        try:
            unit = bus.call("io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper", "UnitOfPid", "i", (os.getpid(),),
                            timeout=5)[0]
            facts["helper"] = {"ok": True, "detail": unit, "ms": round((time.monotonic() - t0) * 1000)}
        except Exception as e:  # noqa: BLE001
            facts["helper"] = {"ok": False, "detail": str(e) or type(e).__name__,
                               "ms": round((time.monotonic() - t0) * 1000)}
        bus.close()

    facts["units"] = unit_facts(list(UNITS) + OBSOLETE_UNITS)
    facts["power_dry_run"] = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), POWER_DRY_RUN_FLAG).exists()
    facts["menuanim_debug"] = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), MENUANIM_DEBUG_FLAG).exists()
    facts["theme_picker"] = {"test_pick": Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), THEME_TEST_PICK_FLAG).exists(),
                             "enabled": scripts.get("ashlar-theme-picker", {}).get("enabled", False),
                             "style": kwinrc.get("Script-ashlar-theme-picker", {}).get("Style")}
    try:
        import ashlar_themepicker
        missing = []
        d = ashlar_themepicker.picker_data(current="", label="", missing=missing)
        facts["theme_picker"].update(offered=len(d["themes"]))
        facts["theme_picker"]["thumbs"] = thumb_cache_facts(ashlar_themepicker.thumb_dir(), len(missing))
    except Exception:  # noqa: BLE001
        pass
    facts["wallpapers"] = wallpaper_facts(kwinrc)
    facts["plasma_shutdown_age"] = None
    try:
        r = subprocess.run(["ps", "-C", "plasma-shutdown", "-o", "etimes="], capture_output=True, text=True, timeout=3)
        ages = [int(x) for x in r.stdout.split() if x.isdigit()]
        facts["plasma_shutdown_age"] = max(ages) if ages else None
    except (OSError, subprocess.SubprocessError):
        pass
    facts["units"] = {n: u for n, u in facts["units"].items()
                      if n in UNITS or u.get("LoadState") == "loaded"}

    profile = None
    try:
        sysbus = Bus("SYSTEM")
        profile = sysbus.call("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles",
                              "org.freedesktop.DBus.Properties", "Get", "ss",
                              ("net.hadess.PowerProfiles", "ActiveProfile"))[0][1]
        sysbus.close()
    except Exception:  # noqa: BLE001
        pass
    facts["battery"] = {"active": bool(battery.get("active")), "profile": profile}

    fm = scripts.get("ashlar-float-memory", {})
    facts["float_memory"] = {"enabled": fm.get("enabled", False), "state": float_memory_state() or "",
                             "loaded_at": None, "krohnkite_at": None}
    if fm.get("enabled") and facts.get("kwin"):
        pid = facts["kwin"]["pid"]
        facts["float_memory"]["loaded_at"] = journal_last_time(pid, "FLOATMEM: loaded")
        facts["float_memory"]["krohnkite_at"] = journal_last_time(
            pid, "KROHNKITE: (starting the script|configuration reloaded)")

    out, _ = guard.communicate(timeout=30)
    summary = out.strip().splitlines()[-1] if out.strip() else "no output"
    facts["guard"] = {"code": guard.returncode, "summary": summary}
    return facts


# ----------------------------------------------------------------------------- fixes

def apply_fixes(results, facts):
    """Safe, opt-in fixes. Never touches Krohnkite: Scripting.start only runs if it is already loaded."""
    done, seen = [], set()
    krohnkite_up = facts.get("scripts", {}).get("krohnkite", {}).get("loaded", False)
    stale = {b["name"] for b in facts.get("builds", []) if b["state"] in ("stale", "missing")}
    for r in results:
        act = r.get("action")
        if r["status"] == "ok" or not act or tuple(act) in seen:
            continue
        if act[:3] == ["qdbus6", "org.kde.KWin", "/Scripting"] and not krohnkite_up:
            continue
        if act[-1] in REBUILT_EFFECTS and REBUILT_EFFECTS[act[-1]] in stale:
            continue  # rebuild first; a stale plugin can't load
        seen.add(tuple(act))
        p = subprocess.run(act, capture_output=True, text=True)
        done.append(f"{' '.join(act)} -> {'ok' if p.returncode == 0 else 'exit ' + str(p.returncode)}")
    return done


def main(argv):
    t0 = time.monotonic()
    facts = gather()
    results = evaluate(facts)
    fixed = []
    if "--fix" in argv:
        fixed = apply_fixes(results, facts)
        if fixed:
            time.sleep(0.5)
            facts = gather()
            results = evaluate(facts)
    code = exit_code(results)
    if "--json" in argv:
        counts = {s: sum(r["status"] == s for r in results) for s in ("ok", "warn", "fail")}
        print(json.dumps({"status": {0: "ok", 1: "fail", 2: "warn"}[code], "exit": code, "counts": counts,
                          "results": results, "fixed": fixed, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                          "tookMs": round((time.monotonic() - t0) * 1000)}, indent=1))
    else:
        for line in fixed:
            print(f"fixed: {line}")
        print(format_text(results, quiet="--quiet" in argv))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
