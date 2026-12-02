#!/usr/bin/env python3
"""Global Theme extras: make the rest of the desktop follow KDE's Global Theme.

KDE stays the source of truth: whatever sets the Global Theme (System Settings,
plasma-apply-lookandfeel, the Ashlar page) only changes
kdeglobals [KDE] LookAndFeelPackage. ashlar-theme-extras.path notices the
write and runs `sync` once. When the theme *ID* changed since the last run it
applies the extras that a Global Theme package can't carry:

  focus border   kwinrc [Round-Corners] colour/palette/gradient keys only
  Konsole        default profile "Global Theme" -> matching colour scheme
  Kate/KWrite    [KTextEditor Renderer] Color Theme in katerc/kwriterc
  btop           ~/.config/btop/themes/ashlar-<id>.theme + color_theme in
                 btop.conf; running btops get SIGUSR2 (btop reloads its config
                 and theme on it), others pick it up when they start
  wallpaper      desktop + lock screen from the theme's wallpaper list in the
                 theme library (Ashlar themes start with their own picture,
                 third-party ones with none); videos play a live wallpaper and
                 the lock screen gets the still unless the theme sets a lock
                 picture. A theme apply starts at the main wallpaper; with
                 "Recolour with wallpaper" on, a wallpaper's own accent is
                 swapped in (plasma-apply-colorscheme -a + border keys)

Our themes (themes.json) use hand-tuned values. Any other Global Theme gets
derived extras: the border follows the palette, Konsole/Kate use a matching
stock scheme when one exists or a scheme generated from the theme's colours.

Manual changes are safe: nothing happens unless the theme ID changes. The first
change records the exact previous values; `reset` puts them all back.

  theme-extras sync            (the path unit) act only if the theme ID changed
  theme-extras apply [--id ID] apply extras for the current theme now
  theme-extras switch ID       switch the Global Theme (plasma-apply-lookandfeel)
                               and apply its extras in one go (theme picker)
     [--reapply]               ... even if it's the theme in use (starts at its main wallpaper)
     [--keep-wallpaper]        ... re-apply the theme in use but keep the wallpaper showing now
  theme-extras plan  [--id ID] print what apply would write (JSON), no changes
  theme-extras reset           restore the recorded originals and Global Theme
  theme-extras status
  theme-extras wallpaper next|prev|refresh|status
                               the theme's wallpaper list (theme library, Theme Manager):
                               cycle in list order (wrapping), or re-sync after an edit

Settings: ashlarrc [Theme] BorderMode (tuned|palette|accent|keep|custom),
Konsole, Editor, Wallpaper, Btop (true/false). Custom border colours per theme:
ashlarrc [ThemeBorder-<package id>] Active, Active2, Inactive ("r,g,b[,a]").
"""
import colorsys
import configparser
import fcntl
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
THEME_DATA = Path(os.environ.get("ASHLAR_THEME_DATA") or
                  Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "ashlar" / "themes").expanduser()
HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "ashlar"
LAST = STATE_DIR / "theme-extras-last"
LEGACY_LAST = STATE_DIR / "global-wallpaper-theme"   # the old wallpaper-only watcher
ORIGINAL = STATE_DIR / "theme-extras-original.json"
LOCK = STATE_DIR / "theme-extras.lock"
PREFIX = "io.github.kal_thor.ashlar.wallpapertheme."
PROFILE = "Global Theme"
LOCK_GROUP = ["Greeter", "Wallpaper", "org.kde.image", "General"]
RC = "Round-Corners"
# Live wallpapers ("video" in themes.json) play through Smart Video Wallpaper
# Reborn, built into ~/.local (see README). Without it the still is used.
VIDEO_PLUGIN = "luisbocanegra.smart.video.wallpaper.reborn"
VIDEO_SETTINGS = {           # plugin kcfg keys; see its contents/config/main.xml
    "FillMode": "2",           # crop to fill
    "PauseMode": "2",          # pause while any window is visible: tiled windows cover
                               # the desktop without being "maximized", so mode 0 would
                               # keep decoding behind them (~27% of a core on this laptop)
    "MuteMode": "5",           # always muted
    "BatteryPausesVideo": "true", "PauseBatteryLevel": "20",
    "ResumeLastVideo": "false",
}

# Border modes. The settings page mirrors these ids (presets array in main.qml);
# add a mode here and there.
BORDER_MODES = ("tuned", "palette", "accent", "keep", "custom")
# Every key the border writes. Thickness, radius, animation speed belong to the
# user (and the Zen-mode code) and are never touched here.
BORDER_KEYS = [
    "ActiveOutlineUsePalette", "ActiveOutlinePalette", "ActiveOutlineUseCustom", "OutlineColor",
    "ActiveOutlineAlpha", "OutlineIsGradient", "OutlineColor2", "OutlineGradientAngle",
    "ActiveOutlineColor2UsePalette", "InactiveOutlineUsePalette", "InactiveOutlinePalette",
    "InactiveOutlineUseCustom", "InactiveOutlineColor", "InactiveOutlineAlpha", "InactiveOutlineIsGradient",
]
# btop.conf isn't a KConfig file ("key = value" lines); this file name marks its
# key in the originals journal, read and written by btop_read/btop_write.
BTOP_FILE = "btop.conf"
BTOP_GROUP = ("btop",)
# Stock pairings for colour schemes whose Konsole twin has another name.
KONSOLE_MATCH = {"BreezeDark": "Breeze", "BreezeClassic": "Breeze"}


# ------------------------------------------------------------------ helpers
def run(*args, check=True, timeout=30):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(args[:3])}: exit {r.returncode}: {r.stderr.strip()}")
    return r.stdout.strip()


def cfg_file(name):
    return Path(name) if os.path.isabs(name) else CONFIG / name


def raw_read(file, groups, key):
    """The value as written in the user's own file, or None when absent.
    (kreadconfig6 also reads kdedefaults//etc/xdg, which isn't what we restore.)"""
    path = cfg_file(file)
    if not path.exists():
        return None
    want = "".join(f"[{g}]" for g in groups)
    group, value = None, None
    for line in path.read_text(errors="replace").splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            group = s
        elif group == want and "=" in s and not s.startswith("#"):
            k, v = s.split("=", 1)
            if k.strip() == key:
                value = v
    return value


def kwrite(file, groups, key, value):
    """value None deletes the key."""
    path = cfg_file(file)
    path.parent.mkdir(parents=True, exist_ok=True)
    args = ["kwriteconfig6", "--file", str(path)]
    for g in groups:
        args += ["--group", g]
    args += ["--key", key]
    args += ["--delete"] if value is None else [str(value)]
    run(*args)


def kread_effective(file, group, key, default=""):
    return run("kreadconfig6", "--file", file, "--group", group, "--key", key, "--default", default, check=False)


def themes():
    return {t.get("package") or PREFIX + t["id"]: t for t in json.loads((THEME_DATA / "themes.json").read_text())["themes"]}


_THEMELIB = None


def themelib():
    """tools/ashlar_themelib.py: the theme library holds each theme's wallpaper list."""
    global _THEMELIB
    if _THEMELIB is None:
        spec = importlib.util.spec_from_file_location("ashlar_themelib_x", HERE.parent / "tools/ashlar_themelib.py")
        _THEMELIB = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_THEMELIB)
    return _THEMELIB


def wallpaper_info(pkg):
    """{items, main, recolour, timer, lockImage}; a theme the library doesn't know (yet) gets
    its own wallpaper only, like the migration gives it."""
    tl = themelib()
    try:
        lib, _, entries = tl.load(write=False)
    except Exception as e:  # noqa: BLE001 - never let the library break a theme switch
        print(f"theme extras: theme library unreadable ({e}); using the theme's own wallpaper", file=sys.stderr)
        lib, entries = tl._blank(), tl.load_entries()
    return tl.theme_wallpapers(pkg, lib, entries)


def build_module():
    spec = importlib.util.spec_from_file_location("theme_build", HERE / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def hexs(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in c)


def mix(a, b, t):
    return hexs(tuple(x + (y - x) * t for x, y in zip(rgb(a), rgb(b))))


def luminance(h):
    r, g, b = (v / 255 for v in rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def kcolor(h, alpha=None):
    """KConfig colour: "r,g,b" or "r,g,b,a" (what the KCM writes too)."""
    parts = list(rgb(h)) + ([alpha] if alpha is not None else [])
    return ",".join(str(int(v)) for v in parts)


def parse_kcolor(s):
    """'r,g,b[,a]' or '#rrggbb' -> (hex, alpha|None)."""
    s = (s or "").strip()
    if s.startswith("#"):
        return s[:7], (int(s[7:9], 16) if len(s) == 9 else None)
    p = [int(x) for x in s.split(",") if x.strip()]
    if len(p) < 3:
        raise ValueError(s)
    return hexs(p[:3]), (p[3] if len(p) > 3 else None)


def setting(key, default):
    v = raw_read("ashlarrc", ["Theme"], key)
    if v is None:
        return default
    if isinstance(default, bool):
        return v.strip().lower() in ("true", "1", "yes", "on")
    return v.strip()


# ------------------------------------------------------------ the theme's data
def data_dirs():
    dirs = [DATA] + [Path(p) for p in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if p]
    return dirs


def find_lookandfeel(pkg):
    for d in data_dirs():
        p = d / "plasma/look-and-feel" / pkg
        if (p / "metadata.json").exists() or (p / "contents").exists():
            return p
    return None


def package_color_scheme(pkg):
    """ColorScheme the package sets, or the effective one when it sets none."""
    p = find_lookandfeel(pkg)
    if p and (p / "contents/defaults").exists():
        cp = configparser.ConfigParser(strict=False, interpolation=None)
        cp.optionxform = str
        try:
            text = (p / "contents/defaults").read_text(errors="replace")
            # its groups look like [kdeglobals][General]
            cp.read_string(text.replace("][", "/"))
            if cp.has_option("kdeglobals/General", "ColorScheme"):
                return cp.get("kdeglobals/General", "ColorScheme").strip()
        except configparser.Error:
            pass
    return kread_effective("kdeglobals", "General", "ColorScheme", "BreezeLight")


def find_colors(scheme):
    for d in data_dirs():
        p = d / "color-schemes" / f"{scheme}.colors"
        if p.exists():
            return p
    return None


BREEZE = {  # fallback roles when a scheme file leaves them out
    "window": "#202326", "view": "#141618", "button": "#292c30", "fg": "#fcfcfc",
    "fg_inactive": "#a1a9b1", "accent": "#3daee9", "accent_fg": "#fcfcfc", "hover": "#3daee9",
    "link": "#1d99f3", "visited": "#9b59b6", "negative": "#da4453", "neutral": "#f67400", "positive": "#27ae60",
}


def scheme_palette(scheme, package=None):
    """A themes.json-like palette derived from a KDE colour scheme, so the same
    generators that build our tuned themes can build Konsole/Kate schemes."""
    path = find_colors(scheme)
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    if path:
        cp.read_string(path.read_text(errors="replace"))
    # Some packages supply inline contents/colors instead of a named scheme.
    directory = find_lookandfeel(package) if package else None
    inline = directory / "contents/colors" if directory else None
    if inline and inline.is_file():
        cp.read_string(inline.read_text(errors="replace"))
    # KDE already applied the theme: active colours also include accent overrides.
    # Use these for missing/inline schemes, not arbitrary dark fallback colours.
    active = CONFIG / "kdeglobals"
    if package and package == current_package() and active.exists():
        cp.read_string(active.read_text(errors="replace"))

    def c(section, key, fallback):
        try:
            return parse_kcolor(cp.get(section, key))[0]
        except (configparser.Error, ValueError):
            return fallback

    b = BREEZE
    view = c("Colors:View", "BackgroundNormal", b["view"])
    window = c("Colors:Window", "BackgroundNormal", b["window"])
    fg = c("Colors:View", "ForegroundNormal", b["fg"])
    p = {
        "id": "auto-" + re.sub(r"[^A-Za-z0-9]+", "-", scheme).strip("-").lower(),
        "scheme": scheme,
        "name": (cp.get("General", "Name", fallback=scheme) if path else scheme).strip(),
        "window": window, "view": view, "button": c("Colors:Button", "BackgroundNormal", window),
        "header": c("Colors:Header", "BackgroundNormal", window), "fg": fg,
        "fg_inactive": c("Colors:View", "ForegroundInactive", mix(fg, view, 0.4)),
        "accent": c("Colors:Selection", "BackgroundNormal", b["accent"]),
        "accent_fg": c("Colors:Selection", "ForegroundNormal", b["accent_fg"]),
        "hover": c("Colors:View", "DecorationHover", b["hover"]),
        "link": c("Colors:View", "ForegroundLink", b["link"]),
        "visited": c("Colors:View", "ForegroundVisited", b["visited"]),
        "negative": c("Colors:View", "ForegroundNegative", b["negative"]),
        "neutral": c("Colors:View", "ForegroundNeutral", b["neutral"]),
        "positive": c("Colors:View", "ForegroundPositive", b["positive"]),
        "term_bg": view, "term_fg": fg, "found": bool(path),
    }
    dark = luminance(view) < 0.5
    p["dark"] = dark
    cyan = mix(p["link"], p["positive"], 0.5)
    normal = [mix(view, fg, 0.18) if dark else mix(fg, view, 0.1), p["negative"], p["positive"], p["neutral"],
              p["link"], p["visited"], cyan, mix(fg, view, 0.15) if dark else mix(view, fg, 0.3)]
    toward = "#ffffff" if dark else "#000000"
    bright = [mix(view, fg, 0.42) if dark else mix(fg, view, 0.35)]
    bright += [mix(x, toward, 0.25 if dark else 0.2) for x in normal[1:7]]
    bright += [mix(fg, "#ffffff", 0.5) if dark else mix(view, fg, 0.12)]
    p["term"] = normal + bright
    return p


def list_editor_themes():
    out = run("ksyntaxhighlighter6", "--list-themes", check=False)
    return [l.strip() for l in out.splitlines() if l.strip()]


def konsole_scheme_exists(name):
    return any((d / "konsole" / f"{name}.colorscheme").exists() for d in data_dirs())


# ---------------------------------------------------------------------- btop
def btop_conf():
    return CONFIG / "btop" / "btop.conf"     # btop: $XDG_CONFIG_HOME/btop, else ~/.config/btop


def btop_read(key):
    """Raw value of `key = value` in btop.conf (quotes kept), None when absent."""
    p = btop_conf()
    if not p.exists():
        return None
    value = None
    for line in p.read_text(errors="replace").splitlines():
        s = line.strip()
        if s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        if k.strip() == key:
            value = v.strip()
    return value


def btop_write(key, raw):
    """Set `key = raw` (raw as it appears in the file, quotes included) keeping every
    other line; None removes the key."""
    p = btop_conf()
    lines = p.read_text(errors="replace").splitlines() if p.exists() else []
    out, done = [], False
    for line in lines:
        s = line.strip()
        if not s.startswith("#") and "=" in s and s.split("=", 1)[0].strip() == key:
            if raw is not None and not done:
                out.append(f"{key} = {raw}")
                done = True
            continue
        out.append(line)
    if raw is not None and not done:
        out.append(f"{key} = {raw}")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".ashlar-tmp")
    tmp.write_text("\n".join(out) + ("\n" if out else ""))
    tmp.replace(p)


def btop_conf_is_empty():
    p = btop_conf()
    return p.exists() and not any(l.strip() and not l.strip().startswith("#")
                                  for l in p.read_text(errors="replace").splitlines())


SIGUSR2_BIT = 1 << (signal.SIGUSR2 - 1)


def btop_pids():
    """Our running btops that have a SIGUSR2 handler installed. btop (1.3+) reloads
    its config and theme on SIGUSR2; a btop still starting up (no handler yet) or an
    old one would be killed by it, so those are left alone (SigCgt in /proc)."""
    out = []
    uid = os.getuid()
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            if (d / "comm").read_text().strip() != "btop" or d.stat().st_uid != uid:
                continue
            status = (d / "status").read_text()
            caught = int(re.search(r"^SigCgt:\s*([0-9a-fA-F]+)", status, re.M).group(1), 16)
            if caught & SIGUSR2_BIT:
                out.append(int(d.name))
        except (OSError, ValueError, AttributeError):
            continue
    return out


def signal_btop():
    n = 0
    for pid in btop_pids():
        try:
            os.kill(pid, signal.SIGUSR2)
            n += 1
        except OSError:
            pass
    return n


# ------------------------------------------------------------------- planning
def border_plan(pkg, theme, mode):
    """kwinrc [Round-Corners] key -> value (None deletes), plus BorderPreset."""
    if mode == "keep":
        return {}
    explicit = None
    if mode == "custom":
        a1 = raw_read("ashlarrc", [f"ThemeBorder-{pkg}"], "Active")
        if a1:
            a2 = raw_read("ashlarrc", [f"ThemeBorder-{pkg}"], "Active2") or ""
            ic = raw_read("ashlarrc", [f"ThemeBorder-{pkg}"], "Inactive") or ""
            h1, al1 = parse_kcolor(a1)
            explicit = {"a1": h1, "alpha": 255 if al1 is None else al1, "angle": 45}
            if a2.strip():
                h2, al2 = parse_kcolor(a2)
                explicit.update(a2=h2, alpha2=al2)
            if ic.strip():
                hi, ali = parse_kcolor(ic)
                explicit.update(i=hi, ialpha=255 if ali is None else ali)
        mode = "tuned"   # no custom colours stored for this theme: use the tuned ones
    if explicit is None and mode == "tuned" and theme and theme.get("border"):
        explicit = dict(theme["border"])
    if explicit:
        b = explicit
        plan = {
            "ActiveOutlineUsePalette": "false", "ActiveOutlineUseCustom": "true",
            "OutlineColor": kcolor(b["a1"]), "ActiveOutlineAlpha": str(b.get("alpha", 238)),
            "OutlineIsGradient": "true" if b.get("a2") else "false",
            "ActiveOutlineColor2UsePalette": "false",
        }
        if b.get("a2"):
            plan["OutlineColor2"] = kcolor(b["a2"], b.get("alpha2") if b.get("alpha2") is not None else b.get("alpha", 238))
            plan["OutlineGradientAngle"] = str(b.get("angle", 45))
        if b.get("i"):
            plan.update({"InactiveOutlineUsePalette": "false", "InactiveOutlineUseCustom": "true",
                         "InactiveOutlineColor": kcolor(b["i"]), "InactiveOutlineAlpha": str(b.get("ialpha", 170)),
                         "InactiveOutlineIsGradient": "false"})
        else:
            plan.update({"InactiveOutlineUsePalette": "true", "InactiveOutlineUseCustom": "false",
                         "InactiveOutlinePalette": "5", "InactiveOutlineAlpha": str(b.get("ialpha", 170)),
                         "InactiveOutlineIsGradient": "false"})
        return {"kwinrc": plan, "BorderPreset": "custom"}
    # Palette modes: the border takes the theme's own Highlight / Mid colours,
    # so it fits any Global Theme. Gradient + second role are the user's choice
    # from the Focus border section (ThemeBorderGradient, ActiveOutlinePalette2).
    gradient = mode != "accent" and (raw_read("ashlarrc", ["General"], "ThemeBorderGradient") or "false").lower() == "true"
    plan = {
        "ActiveOutlineUsePalette": "true", "ActiveOutlinePalette": "12", "ActiveOutlineUseCustom": "false",
        "ActiveOutlineAlpha": "238", "OutlineIsGradient": "true" if gradient else "false",
        "ActiveOutlineColor2UsePalette": "true" if gradient else "false",
        "InactiveOutlineUsePalette": "true", "InactiveOutlinePalette": "5", "InactiveOutlineUseCustom": "false",
        "InactiveOutlineAlpha": "170", "InactiveOutlineIsGradient": "false",
    }
    return {"kwinrc": plan, "BorderPreset": "theme"}


def plan_for(pkg, keep_current=False):
    """Everything apply() would do for this Global Theme, as plain data."""
    all_themes = themes()
    theme = all_themes.get(pkg)
    mode = setting("BorderMode", "tuned")
    if mode not in BORDER_MODES:
        mode = "tuned"
    plan = {"package": pkg, "ours": bool(theme), "border_mode": mode, "border": border_plan(pkg, theme, mode),
            "generate": {}}
    if theme:
        name = theme.get("scheme") or "Ashlar" + "".join(x.capitalize() for x in theme["id"].split("-"))
        plan["konsole"] = name
        plan["editor"] = theme["name"]
        plan["btop"] = f"ashlar-{theme['id']}"
        plan["generate"]["btop"] = theme
    else:
        scheme = package_color_scheme(pkg)
        pal = scheme_palette(scheme, pkg)
        plan["scheme"] = scheme
        if konsole_scheme_exists(scheme):
            plan["konsole"] = scheme
        elif scheme in KONSOLE_MATCH:
            plan["konsole"] = KONSOLE_MATCH[scheme]
        else:
            plan["konsole"] = "Ashlar-" + re.sub(r"[^A-Za-z0-9]+", "", scheme)
            plan["generate"]["konsole"] = pal
        editors = list_editor_themes()
        if pal["name"] in editors:
            plan["editor"] = pal["name"]
        else:
            plan["editor"] = f"{pal['name']} (auto)"
            plan["generate"]["editor"] = pal
        plan["btop"] = f"ashlar-{pal['id']}"
        plan["generate"]["btop"] = pal
    # Wallpaper: the theme's main wallpaper from the library (Ashlar themes start with their own;
    # third-party themes have none until one is added, so applying them leaves the desktop alone).
    # keep_current: an extras refresh of the theme in use keeps the wallpaper showing now; a theme
    # apply (switch, re-apply, System Settings) starts at the main one.
    plan["wallpaper"] = None
    info = wallpaper_info(pkg)
    if info["items"]:
        tl = themelib()
        idx = tl.current_index(tl.load_cycle(), pkg, info["items"]) if keep_current else info["main"]
        if not info["items"][idx]["exists"]:
            idx = tl.step_index(info["items"], idx, 1)   # main file gone: the next one that's there
        add_wallpaper(plan, info, idx)
    plan["timer"] = info["timer"]
    if not setting("Konsole", True):
        plan.pop("konsole"); plan["generate"].pop("konsole", None)
    if not setting("Editor", True):
        plan.pop("editor"); plan["generate"].pop("editor", None)
    if not setting("Wallpaper", True):
        plan["wallpaper"], plan["timer"] = None, 0
        for k in ("video", "lock", "accent", "wallpaperIndex", "wallpaperPath", "wallpaperCount", "wallpaperName",
                  "recolour"):
            plan.pop(k, None)
    if not setting("Btop", True):
        plan.pop("btop"); plan["generate"].pop("btop", None)
    return plan


def add_wallpaper(plan, info, idx):
    """Put wallpaper `idx` of the theme's list into a plan: picture (a video's still), video,
    lock-screen picture and, with "Recolour with wallpaper" on, the accent to swap in."""
    w = info["items"][idx]
    plan["wallpaper"] = w["image"] or w["path"]
    if w["video"]:
        plan["video"] = w["path"]
    plan["wallpaperIndex"], plan["wallpaperPath"], plan["wallpaperCount"] = idx, w["path"], len(info["items"])
    plan["wallpaperName"] = w["name"]
    plan["lock"] = info["lockImage"] if info["lockImage"] and Path(info["lockImage"]).is_file() else plan["wallpaper"]
    plan["recolour"] = info["recolour"]
    plan["accent"] = (w["effectiveAccent"] or None) if info["recolour"] else None
    return plan


# ------------------------------------------------------------------- applying
def desktop_wallpaper():
    js = ('var d=desktops()[0]; d.currentConfigGroup=["Wallpaper","org.kde.image","General"];'
          'print(d.readConfig("Image"));')
    return run("qdbus6", "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", js,
               check=False).strip()


def video_plugin_installed():
    return any((d / "plasma/wallpapers" / VIDEO_PLUGIN / "metadata.json").exists() for d in data_dirs())


def apply_video_wallpaper(video):
    """Switch every desktop to the video plugin playing this one file, looped."""
    urls = json.dumps([{"filename": Path(video).as_uri(), "enabled": True, "duration": 0,
                        "customDuration": 0, "playbackRate": 0.0, "alternativePlaybackRate": 0.0,
                        "loop": True, "dayNightCycleAssignment": 0}])
    settings = {**VIDEO_SETTINGS, "VideoUrls": urls}
    js = ("var s=" + json.dumps(settings) + "; var ds=desktops();"
          "for (var i=0;i<ds.length;i++){ var d=ds[i]; d.wallpaperPlugin=" + json.dumps(VIDEO_PLUGIN) + ";"
          " d.currentConfigGroup=['Wallpaper'," + json.dumps(VIDEO_PLUGIN) + ",'General'];"
          " for (var k in s) d.writeConfig(k, s[k]); }")
    # No reloadConfig(): the plugin watches its configuration and re-evaluates;
    # reloading (or toggling the plugin) left it playing behind windows at ~80% CPU.
    run("qdbus6", "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", js)


def profile_path():
    return DATA / "konsole" / f"{PROFILE}.profile"


def touched_keys(plan):
    keys = []
    if plan["border"]:
        keys += [("kwinrc", (RC,), k) for k in plan["border"]["kwinrc"]]
        keys.append(("ashlarrc", ("General",), "BorderPreset"))
    if "konsole" in plan:
        keys += [("konsolerc", ("Desktop Entry",), "DefaultProfile"),
                 (str(profile_path()), ("Appearance",), "ColorScheme"),
                 (str(profile_path()), ("General",), "Name"),
                 (str(profile_path()), ("General",), "Parent")]
    if "editor" in plan:
        for rc in ("katerc", "kwriterc"):
            keys += [(rc, ("KTextEditor Renderer",), "Auto Color Theme Selection"),
                     (rc, ("KTextEditor Renderer",), "Color Theme")]
    if "btop" in plan:
        keys.append((BTOP_FILE, BTOP_GROUP, "color_theme"))
    if plan.get("wallpaper"):
        keys += [("kscreenlockerrc", tuple(LOCK_GROUP), "Image"),
                 ("kscreenlockerrc", tuple(LOCK_GROUP), "PreviewImage")]
    if plan.get("recolour"):
        keys.append(("kdeglobals", ("General",), "AccentColor"))
    return keys


def key_id(file, groups, key):
    return "\x1f".join([file, "/".join(groups), key])


def record_originals(plan, previous):
    """First write wins: originals are the values from before we ever touched them."""
    o = json.loads(ORIGINAL.read_text()) if ORIGINAL.exists() else {
        "lookandfeel": previous, "keys": {}, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "profile_existed": profile_path().exists(),
        "profile_parent": kread_effective("konsolerc", "Desktop Entry", "DefaultProfile", "FALLBACK/")}
    if o.get("lookandfeel") is None:
        o["lookandfeel"] = previous
    for f, g, k in touched_keys(plan):
        if key_id(f, g, k) not in o["keys"]:
            o["keys"][key_id(f, g, k)] = btop_read(k) if f == BTOP_FILE else raw_read(f, g, k)
    if "btop" in plan and "btop_conf_existed" not in o:
        o["btop_conf_existed"] = btop_conf().exists()
    if plan.get("wallpaper") and "wallpaper" not in o:
        o["wallpaper"] = desktop_wallpaper()
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = ORIGINAL.with_suffix(".tmp")
    tmp.write_text(json.dumps(o, indent=2))
    tmp.replace(ORIGINAL)


def apply_plan(plan, previous, fresh=True):
    """fresh: a Global Theme apply just rewrote every colour (so no accent of ours is left)."""
    record_originals(plan, previous)
    gen = plan["generate"]
    if "konsole" in gen:
        build = build_module()
        out = DATA / "konsole" / f"{plan['konsole']}.colorscheme"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build.konsole_scheme({**gen["konsole"], "name": gen["konsole"]["name"] + " (auto)"}))
    if "editor" in gen:
        build = build_module()
        out = DATA / "org.kde.syntax-highlighting/themes" / f"ashlar-{gen['editor']['id']}.theme"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(build.editor_theme({**gen["editor"], "name": plan["editor"]}), indent=2))
    if plan["border"]:
        for k, v in plan["border"]["kwinrc"].items():
            kwrite("kwinrc", [RC], k, v)
        kwrite("ashlarrc", ["General"], "BorderPreset", plan["border"]["BorderPreset"])
        run("qdbus6", "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.reconfigureEffect",
            "kwin4_effect_shapecorners", check=False)
    if "konsole" in plan:
        prof = str(profile_path())
        kwrite(prof, ["General"], "Name", PROFILE)
        parent = json.loads(ORIGINAL.read_text()).get("profile_parent") or "FALLBACK/"
        if parent == f"{PROFILE}.profile": parent = "FALLBACK/"
        kwrite(prof, ["General"], "Parent", parent)
        kwrite(prof, ["Appearance"], "ColorScheme", plan["konsole"])
        kwrite("konsolerc", ["Desktop Entry"], "DefaultProfile", f"{PROFILE}.profile")
    if "editor" in plan:
        for rc in ("katerc", "kwriterc"):
            kwrite(rc, ["KTextEditor Renderer"], "Auto Color Theme Selection", "false")
            kwrite(rc, ["KTextEditor Renderer"], "Color Theme", plan["editor"])
    if "btop" in plan:
        out = btop_conf().parent / "themes" / f"{plan['btop']}.theme"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build_module().btop_theme(gen["btop"]))
        btop_write("color_theme", f'"{plan["btop"]}"')
        signal_btop()   # running btops reload; new ones read btop.conf
    if plan.get("wallpaper"):
        if set_wallpaper(plan):
            remember_wallpaper(plan)
    apply_accent(plan["package"], plan.get("accent"), fresh=fresh, border_reset=bool(plan["border"]))
    sync_timer(plan.get("timer", 0))


def set_wallpaper(plan):
    """Desktop (image or video, either way round) + lock screen for a plan from add_wallpaper()."""
    img = plan["wallpaper"]
    if not Path(img).is_file():
        print(f"theme extras: wallpaper missing, skipped: {img}", file=sys.stderr, flush=True)
        return False
    if plan.get("video") and Path(plan["video"]).is_file() and video_plugin_installed():
        apply_video_wallpaper(plan["video"])
    else:
        run("plasma-apply-wallpaperimage", img)   # also switches a desktop back to the image plugin
    lock = plan.get("lock") or img
    kwrite("kscreenlockerrc", LOCK_GROUP, "Image", "file://" + lock)
    kwrite("kscreenlockerrc", LOCK_GROUP, "PreviewImage", "file://" + lock)
    return True


def remember_wallpaper(plan):
    tl = themelib()
    st = tl.load_cycle()
    st["themes"][plan["package"]] = {"index": plan["wallpaperIndex"], "path": plan["wallpaperPath"]}
    tl.save_cycle(st)


# ------------------------------------------------- recolour with wallpaper (fast path)
COLOUR_GROUP = re.compile(r"^\[(Colors:|ColorEffects:|WM\])")


def _ini_groups(text):
    """[[header or None, [lines]], ...] in file order (KConfig ini, nested groups stay one header)."""
    out = [[None, []]]
    for line in text.splitlines():
        if line.startswith("["):
            out.append([line.strip(), []])
        else:
            out[-1][1].append(line)
    return out


def snapshot_colours():
    """The colour groups of kdeglobals as written now (the theme's own colours)."""
    p = CONFIG / "kdeglobals"
    text = p.read_text(errors="replace") if p.exists() else ""
    snap = {h: [l for l in lines if l.strip()] for h, lines in _ini_groups(text) if h and COLOUR_GROUP.match(h)}
    return {"groups": snap, "AccentColor": raw_read("kdeglobals", ["General"], "AccentColor")}


def _gv(s):
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'").replace("\x1d", "\\u001d") + "'"


def notify_colours(groups):
    """What plasma-apply-colorscheme sends after writing colours: KConfig's change notice for the
    keys and KGlobalSettings PaletteChanged, so apps, Plasma and window decorations repaint."""
    items = []
    for h, lines in groups.items():
        name = "\x1d".join(re.findall(r"\[([^\]]*)\]", h))
        keys = [l.split("=", 1)[0].strip() for l in lines if "=" in l]
        items.append(f"{_gv(name)}: [{', '.join('b' + _gv(k) for k in keys)}]")
    run("gdbus", "emit", "--session", "--object-path", "/kdeglobals", "--signal",
        "org.kde.kconfig.notify.ConfigChanged", "@a{saay} {" + ", ".join(items) + "}", check=False)
    run("gdbus", "emit", "--session", "--object-path", "/KGlobalSettings", "--signal",
        "org.kde.KGlobalSettings.notifyChange", "0", "0", check=False)


def restore_colours(snap, notify=True):
    """Put the snapshot's colour groups back exactly (other groups untouched), then notify."""
    p = CONFIG / "kdeglobals"
    groups = _ini_groups(p.read_text(errors="replace") if p.exists() else "")
    want = dict(snap["groups"])
    for g in groups:
        if g[0] in want:
            g[1] = want.pop(g[0]) + [""]
    for h, lines in want.items():
        groups.append([h, lines + [""]])
    text = "\n".join("\n".join(([g[0]] if g[0] else []) + g[1]) for g in groups if g[0] or g[1])
    tmp = p.with_name(p.name + ".ashlar-tmp")
    tmp.write_text(text.rstrip("\n") + "\n")
    tmp.replace(p)
    if raw_read("kdeglobals", ["General"], "AccentColor") != snap.get("AccentColor"):
        kwrite("kdeglobals", ["General"], "AccentColor", snap.get("AccentColor"))
    if notify:
        notify_colours(snap["groups"])


def write_border(b):
    for k, v in b["kwinrc"].items():
        kwrite("kwinrc", [RC], k, v)
    kwrite("ashlarrc", ["General"], "BorderPreset", b["BorderPreset"])
    run("qdbus6", "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.reconfigureEffect",
        "kwin4_effect_shapecorners", check=False)


def theme_border(pkg):
    mode = setting("BorderMode", "tuned")
    return border_plan(pkg, themes().get(pkg), mode if mode in BORDER_MODES else "tuned")


def accent_border(pkg, accent):
    """The theme's focus border with the wallpaper's accent swapped in. Palette borders follow the
    new Highlight by themselves; tuned/custom ones get the accent and a darker shade of it."""
    b = theme_border(pkg)
    if not b:
        return {}
    kw = dict(b["kwinrc"])
    if b["BorderPreset"] == "custom":
        kw["OutlineColor"] = kcolor(accent)
        if kw.get("OutlineIsGradient") == "true":
            alpha = parse_kcolor(kw.get("OutlineColor2", ""))[1] if kw.get("OutlineColor2") else None
            kw["OutlineColor2"] = kcolor(mix(accent, "#000000", 0.4), alpha)
    return {"kwinrc": kw, "BorderPreset": b["BorderPreset"]}


def apply_accent(pkg, want, fresh=False, border_reset=False):
    """Swap in a wallpaper's accent (want = "#rrggbb") or go back to the theme's own (want None).
    Fast path: plasma-apply-colorscheme --accent-color + border keys, no theme rebuild. The
    theme's colours are snapshotted before the first swap and put back exactly.
    border_reset: the caller just wrote the theme's own border, so an accent border goes back on."""
    tl = themelib()
    st = tl.load_cycle()
    cur = st.get("accent")
    if cur and (fresh or cur.get("pkg") != pkg):
        cur = None                      # a Global Theme apply rewrote every colour since
    if want:
        if cur and cur.get("hex") == want:
            if border_reset:
                b = accent_border(pkg, want)
                if b:
                    write_border(b)
            return False
        snap = cur["snapshot"] if cur else snapshot_colours()
        run("plasma-apply-colorscheme", "-a", want)
        b = accent_border(pkg, want)
        if b:
            write_border(b)
        st["accent"] = {"pkg": pkg, "hex": want, "snapshot": snap}
    elif cur:
        restore_colours(cur["snapshot"])
        b = theme_border(pkg)
        if b:
            write_border(b)
        st["accent"] = None
    elif st.get("accent") is not None:
        st["accent"] = None
    else:
        return False
    tl.save_cycle(st)
    return True


# ------------------------------------------------------------ cycling + timer
TIMER_GROUP = ["Script-ashlar-theme-picker"]
TIMER_KEY = "WallpaperTimerMinutes"


def sync_timer(minutes):
    """Mirror the theme's timer into kwinrc for the theme-picker KWin script (its QTimer), and tell
    the running script to re-read it (keyless action WallpaperTimerSync). Only when it changed."""
    want = str(int(minutes)) if minutes else None
    if raw_read("kwinrc", TIMER_GROUP, TIMER_KEY) == want:
        return False
    kwrite("kwinrc", TIMER_GROUP, TIMER_KEY, want)
    run("qdbus6", "org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component.invokeShortcut",
        "WallpaperTimerSync", check=False)
    return True


def wallpaper_plan(pkg, info, idx):
    plan = {"package": pkg, "border": theme_border(pkg) if info["recolour"] else {}, "timer": info["timer"]}
    return add_wallpaper(plan, info, idx)


def cycle(step):
    """Next (+1) / previous (-1) wallpaper of the theme in use, wrapping. -> result dict."""
    with Locked():
        pkg = current_package()
        if not setting("Wallpaper", True):     # Ashlar doesn't manage the wallpaper (settings page)
            return {"changed": False, "count": 0, "package": pkg, "disabled": True}
        info = wallpaper_info(pkg)
        items = info["items"]
        usable = [w for w in items if w["exists"]]
        if len(usable) <= 1:
            return {"changed": False, "count": len(items), "package": pkg}
        tl = themelib()
        idx = tl.step_index(items, tl.current_index(tl.load_cycle(), pkg, items), step)
        plan = wallpaper_plan(pkg, info, idx)
        record_originals(plan, pkg)
        set_wallpaper(plan)
        remember_wallpaper(plan)
        apply_accent(pkg, plan.get("accent"))
        print(f"theme extras: wallpaper {idx + 1}/{len(items)} {plan['wallpaperName']}", flush=True)
        return {"changed": True, "index": idx, "count": len(items), "name": plan["wallpaperName"], "package": pkg}


def refresh():
    """The theme in use was edited in the manager: keep showing the same file if it's still in the
    list (else the main one), and bring lock screen, accent and timer in line."""
    with Locked():
        pkg = current_package()
        info = wallpaper_info(pkg)
        sync_timer(info["timer"] if setting("Wallpaper", True) else 0)
        if not info["items"] or not setting("Wallpaper", True):
            apply_accent(pkg, None)
            return {"changed": False, "count": len(info["items"])}
        tl = themelib()
        st = tl.load_cycle()
        before = (st["themes"].get(pkg) or {}).get("path")
        idx = tl.current_index(st, pkg, info["items"])
        plan = wallpaper_plan(pkg, info, idx)
        record_originals(plan, pkg)
        if plan["wallpaperPath"] != before:
            set_wallpaper(plan)
        else:                       # same picture: only the lock screen may have changed
            kwrite("kscreenlockerrc", LOCK_GROUP, "Image", "file://" + plan["lock"])
            kwrite("kscreenlockerrc", LOCK_GROUP, "PreviewImage", "file://" + plan["lock"])
        remember_wallpaper(plan)
        apply_accent(pkg, plan.get("accent"))
        return {"changed": True, "index": idx, "count": len(info["items"]), "name": plan["wallpaperName"]}


def wallpaper_status():
    pkg = current_package()
    info = wallpaper_info(pkg)
    tl = themelib()
    st = tl.load_cycle()
    return {"package": pkg, "index": tl.current_index(st, pkg, info["items"]) if info["items"] else -1,
            "count": len(info["items"]), "names": [w["name"] for w in info["items"]],
            "recolour": info["recolour"], "timer": info["timer"], "lockImage": info["lockImage"],
            "accent": (st.get("accent") or {}).get("hex"),
            "timerConfig": raw_read("kwinrc", TIMER_GROUP, TIMER_KEY)}


def write_last(pkg):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = LAST.with_suffix(".tmp")
    tmp.write_text(pkg + "\n")
    tmp.replace(LAST)


def read_last():
    for p in (LAST, LEGACY_LAST):
        if p.exists():
            return p.read_text().strip() or None
    return None


def current_package():
    # Breeze is KDE's built-in default. Applying it can DELETE the explicit
    # LookAndFeelPackage key rather than writing org.kde.breeze.desktop.
    value = kread_effective("kdeglobals", "KDE", "LookAndFeelPackage", "")
    if value:
        return value
    package_file = CONFIG / "kdedefaults/package"
    return package_file.read_text().strip() if package_file.exists() else "org.kde.breeze.desktop"


class Locked:
    def __enter__(self):
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.f = open(LOCK, "w")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def sync(delay=0.4):
    """Path-unit entry point: act only when the Global Theme ID changed."""
    time.sleep(delay)  # coalesce the burst of writes a Global Theme apply makes
    with Locked():
        pkg = current_package()
        previous = read_last()
        if not pkg or pkg == previous:
            return None
        plan = plan_for(pkg)
        apply_plan(plan, previous)
        write_last(pkg)
        print(f"theme extras: {previous} -> {pkg} ({'tuned' if plan['ours'] else 'derived'}, "
              f"border {plan['border_mode']})", flush=True)
        return plan


def apply_now(pkg=None):
    with Locked():
        current = current_package()
        pkg = pkg or current
        previous = read_last() or current
        plan = plan_for(pkg, keep_current=pkg == current)   # extras refresh: keep the wallpaper showing now
        apply_plan(plan, previous, fresh=False)
        if pkg == current:
            write_last(pkg)
        print(f"theme extras applied for {pkg}", flush=True)
        return plan


def switch(pkg, reapply=False, keep_wallpaper=False):
    """Switch the Global Theme and apply its extras in one go (theme picker,
    ashlar-wallpaper-theme; the settings page does the same from C++). The lock is held
    across plasma-apply-lookandfeel, so the path watcher's sync waits, then finds
    the new ID already recorded and does nothing. The same theme again only
    refreshes the extras unless reapply is set.
    keep_wallpaper (Theme Manager colour editor, theme in use): re-apply the rebuilt
    colours but stay on the wallpaper showing now; its accent is put back on top
    if "Recolour with wallpaper" is on (the apply rewrote every colour)."""
    with Locked():
        current = current_package()
        # originals before KDE touches anything (first write wins)
        record_originals(plan_for(pkg), current)
        fresh = pkg != current or reapply or keep_wallpaper
        if fresh:
            run("plasma-apply-lookandfeel", "-a", pkg, timeout=90)
        keep = not fresh or (keep_wallpaper and pkg == current)
        plan = plan_for(pkg, keep_current=keep)   # again: derived palettes read the now-active colours
        apply_plan(plan, current, fresh=fresh)   # a (re-)applied theme starts at its main wallpaper
        write_last(pkg)
        print(f"theme extras: switched {current} -> {pkg}", flush=True)
        return plan


def reset():
    with Locked():
        if not ORIGINAL.exists():
            print("nothing to reset")
            return False
        o = json.loads(ORIGINAL.read_text())
        lnf = o.get("lookandfeel")
        tl = themelib()
        st = tl.load_cycle()
        if st.get("accent"):          # a wallpaper accent of ours: put the theme's colours back first
            if st["accent"].get("pkg") == current_package():
                restore_colours(st["accent"]["snapshot"])
            st["accent"] = None
            tl.save_cycle(st)
        if lnf and current_package() != lnf:
            write_last(lnf)   # so the watcher sees no change and leaves things alone
            run("plasma-apply-lookandfeel", "-a", lnf, timeout=60)
        border = btop = False
        for kid, value in o["keys"].items():
            f, g, k = kid.split("\x1f")
            if f == BTOP_FILE:
                btop_write(k, value)
                btop = True
                continue
            kwrite(f, g.split("/"), k, value)
            border = border or (f == "kwinrc" and g == RC)
        if not o.get("profile_existed", True) and profile_path().exists():
            profile_path().unlink()
        if btop:
            if not o.get("btop_conf_existed", True) and btop_conf_is_empty():
                btop_conf().unlink()     # we created it, and only our line was in it
            signal_btop()
        if border:
            run("qdbus6", "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.reconfigureEffect",
                "kwin4_effect_shapecorners", check=False)
        if o.get("wallpaper"):
            run("plasma-apply-wallpaperimage", o["wallpaper"].removeprefix("file://"), check=False)
        if lnf:
            write_last(lnf)
            sync_timer(wallpaper_info(lnf)["timer"])
        ORIGINAL.unlink()
        print("restored the look from before the first theme change", flush=True)
        return True


def main(argv):
    cmd = argv[0] if argv else "sync"
    pkg = None
    if "--id" in argv:
        pkg = argv[argv.index("--id") + 1]
    if cmd == "sync":
        sync()
    elif cmd == "apply":
        apply_now(pkg)
    elif cmd == "switch" and (pkg or len([a for a in argv[1:] if not a.startswith("--")]) == 1):
        pkg = pkg or next(a for a in argv[1:] if not a.startswith("--"))
        switch(pkg, reapply="--reapply" in argv, keep_wallpaper="--keep-wallpaper" in argv)
    elif cmd == "wallpaper" and len(argv) >= 2 and argv[1] in ("next", "prev", "previous", "refresh", "status"):
        if argv[1] == "refresh":
            out = refresh()
        elif argv[1] == "status":
            out = wallpaper_status()
        else:
            out = cycle(1 if argv[1] == "next" else -1)
        print(json.dumps(out, indent=2))
    elif cmd == "plan":
        print(json.dumps(plan_for(pkg or current_package()), indent=2, default=str))
    elif cmd == "reset":
        reset()
    elif cmd == "status":
        print(json.dumps({"current": current_package(), "last": read_last(),
                          "originals_recorded": ORIGINAL.exists(),
                          "border_mode": setting("BorderMode", "tuned")}, indent=2))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
