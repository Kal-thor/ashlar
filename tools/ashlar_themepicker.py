#!/usr/bin/env python3
"""Global Theme picker (Meta+Ctrl+Shift+Space, kwin/theme-picker): the data it
shows and the one thing it may do.

The helper (tools/ashlar-helper, ToggleThemePicker) writes picker_data() to
a JSON file and starts tools/themepicker/themepicker.qml. The window prints
"HYPRTHEME apply <id>" when a theme is chosen; apply() then switches only if
that id was in the list it offered, through the same path as `ashlar-wallpaper-theme
apply` (themes/theme-extras.py `switch`: plasma-apply-lookandfeel, then border,
Konsole, Kate, btop and wallpaper extras).

Which themes are offered: the theme library (tools/ashlar_themelib.py, edited in the
Theme Manager window of the settings page): a theme's own picker toggle AND (no folder or
at least one folder switched on), never hidden ones; favourites first, then the manager's order.
Names are the manager's names (aliases for third-party themes).

Tabs (Theme Manager Phase 2): "All", then one per folder whose picker toggle is on and that
holds an offered theme, then "Unsorted" if non-empty and different from All. The QML builds
them (tools/themepicker/nav.js tabs()); tab_ids() mirrors the rule only to validate the
last-used tab, which the picker reports as "HYPRTHEME tab <id>" and the helper saves in
$XDG_STATE_HOME/ashlar/themepicker-tab (a separate tiny file, so loading the library
stays read-only). The picker opens on that tab, or on All if it no longer exists.

Test hook: a one-shot file $XDG_RUNTIME_DIR/ashlar-themepicker-testpick
containing "<id> [ms]" makes the next opened picker choose <id> by itself after
ms (default 1500) - only if <id> is offered. "tab <tab id> [ms]" instead switches
to that tab after ms and stays open (only if the tab exists). The helper deletes
the file when it reads it; ashlar-doctor warns if one is left behind.

Styles: kwinrc [Script-ashlar-theme-picker] Style = grid (default, also for an absent or
unknown value) | list | carousel | blades, read on every open (no reload needed) and passed as
"style"; themepicker.qml loads the matching component. Every theme also carries "accent" (its
colour scheme's Selection colour: the themes.json accent for Ashlar themes, else the scheme's
[Colors:Selection] BackgroundNormal), "fullscreen" (+fullW/fullH; falls back to the preview) and
"wallpaper" (+wallW/wallH): the library's main wallpaper (its still for videos) as a cached ~700 px
copy in ~/.cache/ashlar/picker-blades/ keyed by path+mtime. On a cache miss the picker gets the
original picture (or the preview for themes without a library wallpaper) and the helper makes the
copy in the background (make_thumbnails), so opening never waits for it.

  ashlar_themepicker.py [--json]   what the picker would show now
  ashlar_themepicker.py --thumbnails   make the missing Blades wallpaper copies now
"""
import hashlib
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ashlar_themelib as themelib  # noqa: E402

PREFIX = themelib.PREFIX_OURS
TEST_PICK_FLAG = "ashlar-themepicker-testpick"
LAST_TAB_NAME = "themepicker-tab"
EXTRAS_TOOL = Path.home() / ".local/bin/ashlar-theme-extras"
data_dirs = themelib.data_dirs
STYLES = ("grid", "list", "carousel", "blades")
STYLE_GROUP, STYLE_KEY = "Script-ashlar-theme-picker", "Style"
THUMB_HEIGHT = 700


# ------------------------------------------------------------------ style
def config_home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def raw_config_value(name, group, key):
    """A key from the user's own KConfig file, read directly (no kreadconfig6 process: the picker
    opens on a key press). None when absent. Only plain [group] headers, which is all we need."""
    want, inside = f"[{group}]", False
    try:
        with open(config_home() / name, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                s = line.strip()
                if s.startswith("["):
                    inside = s == want
                elif inside and "=" in s:
                    k, _, v = s.partition("=")
                    if k.strip() == key:
                        return v.strip()
    except OSError:
        pass
    return None


def normal_style(value):
    v = (value or "").strip().lower()
    return v if v in STYLES else "grid"


def picker_style():
    """kwinrc [Script-ashlar-theme-picker] Style; grid when absent or unknown."""
    return normal_style(raw_config_value("kwinrc", STYLE_GROUP, STYLE_KEY))


# ------------------------------------------------------------------ images
def image_size(path):
    """(w, h) from a PNG/JPEG header without decoding it; None when unknown."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(26)
            if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
                w, h = struct.unpack(">II", head[16:24])
                return (w, h) if w and h else None
            if head[:2] != b"\xff\xd8":
                return None
            fh.seek(2)
            for _ in range(500):
                b = fh.read(1)
                while b and b != b"\xff":
                    b = fh.read(1)
                while b == b"\xff":
                    b = fh.read(1)
                if not b:
                    return None
                marker = b[0]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    continue
                seglen = struct.unpack(">H", fh.read(2))[0]
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">xHH", fh.read(5))
                    return (w, h) if w and h else None
                fh.seek(seglen - 2, 1)
    except (OSError, struct.error):
        pass
    return None


def thumb_dir():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ashlar/picker-blades"


def thumb_key(path):
    """'<path hash>-<mtime ns>' for a wallpaper, None when it doesn't exist."""
    try:
        mtime = Path(path).stat().st_mtime_ns
    except OSError:
        return None
    return hashlib.sha1(str(path).encode()).hexdigest()[:16] + f"-{mtime}"


def cached_thumbs():
    """{key: (file, w, h)} for the finished copies (names '<key>-<w>x<h>.jpg')."""
    out = {}
    try:
        names = os.listdir(thumb_dir())
    except OSError:
        return out
    for n in names:
        if not n.endswith(".jpg"):
            continue
        key, _, size = n[:-4].rpartition("-")
        w, _, h = size.partition("x")
        if key and w.isdigit() and h.isdigit():
            out[key] = (str(thumb_dir() / n), int(w), int(h))
    return out


def make_thumbnail(src, runner=None):
    """Write the ~700 px copy of src into the cache (atomic), dropping older copies of the same
    path. Returns the new file or None. Runs `magick` niced; never called on the open path."""
    key = thumb_key(src)
    if not key:
        return None
    d = thumb_dir()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f".{key}.{os.getpid()}.tmp.jpg"
    cmd = ["nice", "-n", "19", "magick", str(src) + "[0]", "-auto-orient", "-resize", f"x{THUMB_HEIGHT}>",
           "-strip", "-quality", "85", str(tmp)]
    run = runner or (lambda c: subprocess.run(c, capture_output=True, text=True, timeout=60))
    try:
        r = run(cmd)
        size = image_size(tmp) if r.returncode == 0 and tmp.exists() else None
        if not size:
            tmp.unlink(missing_ok=True)
            return None
        final = d / f"{key}-{size[0]}x{size[1]}.jpg"
        os.replace(tmp, final)
    except (OSError, subprocess.SubprocessError):
        tmp.unlink(missing_ok=True)
        return None
    prefix = key.partition("-")[0] + "-"
    for n in os.listdir(d):         # the same wallpaper at an older mtime
        if n.startswith(prefix) and not n.startswith(key + "-"):
            (d / n).unlink(missing_ok=True)
    return str(final)


def make_thumbnails(paths, runner=None):
    """Make the missing copies (the helper calls this in a thread after the picker opened)."""
    done = []
    have = cached_thumbs()
    for p in dict.fromkeys(paths):
        k = thumb_key(p)
        if k and k not in have:
            f = make_thumbnail(p, runner)
            if f:
                done.append(f)
    return done


# ------------------------------------------------------------------ accent
def _kcolor_hex(value):
    try:
        parts = [int(x) for x in value.split(",")[:3]]
    except ValueError:
        return ""
    if len(parts) != 3 or not all(0 <= x <= 255 for x in parts):
        return ""
    return "#%02x%02x%02x" % tuple(parts)


def _ini_value(text, group, key):
    inside = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("["):
            inside = s == group
        elif inside and s.partition("=")[0].strip() == key:
            return s.partition("=")[2].strip()
    return None


def scheme_accent(package_dir, current=False):
    """Selection colour of a third-party Global Theme's colour scheme (like theme-extras
    scheme_palette): the theme in use reads kdeglobals (accent overrides included), others
    their contents/colors or the ColorScheme its defaults name. "" when unknown."""
    if current:
        try:
            v = _ini_value((config_home() / "kdeglobals").read_text(errors="replace"), "[Colors:Selection]",
                           "BackgroundNormal")
            if v:
                return _kcolor_hex(v)
        except OSError:
            pass
    pkg = Path(package_dir)
    texts = []
    try:
        scheme = _ini_value((pkg / "contents/defaults").read_text(errors="replace"), "[kdeglobals][General]",
                            "ColorScheme")
    except OSError:
        scheme = None
    if scheme:
        for d in data_dirs():
            p = d / "color-schemes" / f"{scheme}.colors"
            if p.is_file():
                texts.append(p.read_text(errors="replace"))
                break
    if (pkg / "contents/colors").is_file():
        texts.append((pkg / "contents/colors").read_text(errors="replace"))
    for text in reversed(texts):     # inline colours win, like scheme_palette
        v = _ini_value(text, "[Colors:Selection]", "BackgroundNormal")
        if v:
            return _kcolor_hex(v)
    return ""


# ------------------------------------------------------------------ per-theme extras
def theme_images(t, current, thumbs, missing):
    """accent/fullscreen/wallpaper fields for one library theme (see the module doc)."""
    preview = t.get("preview") or ""
    out = {"accent": t.get("accent") or ""}
    pkg_dir = Path(preview).parents[2] if preview else None
    if not out["accent"] and pkg_dir:
        out["accent"] = scheme_accent(pkg_dir, current=t["id"] == current)
    full = ""
    if preview:
        for n in ("fullscreenpreview.jpg", "fullscreenpreview.png"):
            p = Path(preview).parent / n
            if p.is_file():
                full = str(p)
                break
    full = full or preview
    fs = image_size(full) if full else None
    out.update(fullscreen=full, fullW=fs[0] if fs else 0, fullH=fs[1] if fs else 0)
    wps = t.get("wallpapers") or []
    main = next((w for w in wps if w.get("main")), wps[0] if wps else None)
    src = (main or {}).get("image") or ""          # the still for videos
    wall, size = "", None
    if src and Path(src).is_file():
        hit = thumbs.get(thumb_key(src) or "")
        if hit:
            wall, size = hit[0], (hit[1], hit[2])
        else:
            size = image_size(src)
            if size:
                wall = src
                missing.append(src)
    if not wall:                                    # no library wallpaper: the preview
        wall, size = preview, image_size(preview) if preview else None
    out.update(wallpaper=wall, wallW=size[0] if size else 0, wallH=size[1] if size else 0)
    return out


def installed_themes(dirs=None):
    """Valid installed Global Themes (see ashlar_themelib.installed_themes)."""
    return themelib.installed_themes(dirs)


def offered(state):
    """The themes the picker shows, from a theme-library view (ashlar_themelib.view)."""
    return [{k: t[k] for k in ("id", "name", "description", "preview", "ours", "favourite", "folders")}
            for t in state["themes"] if t["inPicker"]]


def kread(file, group, key, default=None):
    """None when the key is absent (kreadconfig6 can't tell absent from empty, so
    ask with two different defaults)."""
    def ask(d):
        return subprocess.run(["kreadconfig6", "--file", file, "--group", group, "--key", key, "--default", d],
                              capture_output=True, text=True, timeout=5).stdout.rstrip("\n")
    a = ask("\x01absent")
    if a == "\x01absent" and ask("\x02absent") == "\x02absent":
        return default
    return a


def current_package():
    value = kread("kdeglobals", "KDE", "LookAndFeelPackage")
    if value:
        return value
    config = Path(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"))
    package_file = config / "kdedefaults/package"
    return package_file.read_text().strip() if package_file.exists() else "org.kde.breeze.desktop"


def key_label():
    r = raw_config_value("kglobalshortcutsrc", "kwin", "ThemePicker") or ""   # no kreadconfig6 on the open path
    key = r.split(",")[0]
    return "" if key == "none" else key.replace("\\t", " ")


def consume_test_pick():
    """{"id", "ms"} or {"tab", "ms"} from the one-shot test file, which is deleted; None without one."""
    path = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), TEST_PICK_FLAG)
    try:
        text = path.read_text().split()
        path.unlink()
    except OSError:
        return None
    if not text:
        return None
    if text[0] == "tab":
        if len(text) < 2:
            return None
        ms = int(text[2]) if len(text) > 2 and text[2].isdigit() else 1500
        return {"tab": text[1], "ms": ms}
    ms = int(text[1]) if len(text) > 1 and text[1].isdigit() else 1500
    return {"id": text[0], "ms": ms}


def tab_ids(themes, folders):
    """Ids of the tabs the picker shows for these offered themes (same rule as nav.js tabs())."""
    ids = ["all"]
    for f in folders:
        if f.get("picker", True) and any(f["id"] in (t.get("folders") or []) for t in themes):
            ids.append("f:" + f["id"])
    unsorted = sum(1 for t in themes if not t.get("folders"))
    if unsorted and unsorted < len(themes):
        ids.append("unsorted")
    return ids


def last_tab_path():
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return state / "ashlar" / LAST_TAB_NAME


def load_last_tab():
    try:
        return last_tab_path().read_text(encoding="utf-8").strip()[:200]
    except OSError:
        return ""


def save_last_tab(tab, valid):
    """Remember the tab used last, only if it is one the picker offered. True when written."""
    tab = (tab or "").strip()
    if tab not in valid:
        return False
    if tab == load_last_tab():
        return True
    p = last_tab_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(tab + "\n", encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        return False
    return True


def picker_data(state=None, current=None, label=None, test_pick=None, last_tab=None, style=None, missing=None):
    """Everything the QML needs. state = a theme-library view; None reads (and syncs) the live library.
    missing: a list that receives the wallpapers whose Blades copy isn't cached yet (read-only here)."""
    if state is None:
        lib, themes, entries = themelib.load(write=False)   # read-only: the manager owns writes
        state = themelib.view(lib, themes, entries, current)
    shown = offered(state)
    cur = current if current is not None else state["current"]
    thumbs, miss = cached_thumbs(), []
    by_id = {t["id"]: t for t in state["themes"]}
    for t in shown:
        t.update(theme_images(by_id[t["id"]], cur, thumbs, miss))
    if missing is not None:
        missing.extend(dict.fromkeys(miss))
    folders = [{"id": f["id"], "name": f["name"], "picker": True} for f in state["folders"] if f["picker"]]
    tabs = tab_ids(shown, folders)
    last = load_last_tab() if last_tab is None else last_tab
    data = {"themes": shown, "current": cur,
            "keyLabel": label if label is not None else key_label(),
            "style": normal_style(style) if style is not None else picker_style(),
            "folders": folders, "tabs": tabs, "lastTab": last if last in tabs else "all"}
    if test_pick and ("tab" in test_pick and test_pick["tab"] in tabs
                      or any(t["id"] == test_pick.get("id") for t in shown)):
        data["testPick"] = test_pick
    return data


def apply(theme_id, allowed, current=None, log=print, runner=None):
    """Switch to theme_id if (and only if) the picker offered it. Picking the
    theme that is already active does nothing. True when the switch ran fine."""
    theme_id = (theme_id or "").strip()
    if theme_id not in allowed:
        log(f"HYPRTHEME refused: {theme_id!r} was not offered")
        return False
    if theme_id == (current if current is not None else current_package()):
        log(f"HYPRTHEME {theme_id} is already the Global Theme: nothing to do")
        return True
    cmd = [str(EXTRAS_TOOL), "switch", theme_id]
    log("HYPRTHEME run: " + " ".join(cmd))
    run = runner or (lambda c: subprocess.run(c, capture_output=True, text=True, timeout=180))
    try:
        r = run(cmd)
    except (OSError, subprocess.SubprocessError) as e:
        log(f"HYPRTHEME failed: {e}")
        return False
    if r.returncode:
        log(f"HYPRTHEME failed (exit {r.returncode}): {(r.stderr or '').strip()[-400:]}")
        return False
    log(f"HYPRTHEME switched to {theme_id}")
    return True


def main(argv):
    if argv and argv[0] not in ("--json", "--thumbnails"):
        print(__doc__)
        return 2
    if argv and argv[0] == "--thumbnails":
        missing = []
        picker_data(label="", missing=missing)
        for f in make_thumbnails(missing):
            print(f)
        return 0
    print(json.dumps(picker_data(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
