#!/usr/bin/python3 -I
"""Theme library: folders, picker toggles, names, order, favourites, hiding, duplicate,
delete (to a restorable trash) for KDE Global Themes. Used by the Theme Manager window
(settings page), the settings page's theme grid and the theme picker.

State: ~/.config/ashlar-themes.json; theme definitions: ~/.local/share/ashlar/themes/themes.json
  {"version": 1,
   "folders": [{"id", "name", "smart": "ours"|"aether"|"other"|null, "picker": bool}],
   "themes": {"<package id>": {"picker", "folders": [ids], "alias", "favourite", "hidden"}},
   "order": ["<package id>", ...]}
Trash: ~/.local/share/ashlar/theme-trash/<stamp>-<id>/ (manifest.json + moved files)

Rules (see docs/THEME-MANAGER.md):
- A theme is in the picker iff its own toggle is on, it isn't hidden, and it is in no
  folder ("Unsorted") or in at least one folder whose picker toggle is on.
- New themes start OFF. The first run migrates: themes the old picker offered start ON.
- New themes are filed into the smart folder matching their family (if it still exists).
- Ashlar-built themes (themes.json) are renamed for real (themes.json + KDE metadata);
  other themes get an alias that only Ashlar shows.
- System themes (/usr/share) can't be deleted, only hidden. The active theme can't be deleted.

Wallpapers (Phase 3), per theme in the same entry:
  "wallpapers": [{"own": true} | {"path", "still"?}, + "main"?: true, "accent"?: "auto"|"#rrggbb",
                 "autoAccent"?: "#rrggbb"], "recolour"?: bool, "wallpaperTimer"?: minutes,
  "lockImage"?: path
  {"own": true} is the theme's own wallpaper from themes.json (follows rebuilds). Migration gives
  every theme only its own wallpaper (none for third-party themes, so applying them still leaves
  the wallpaper alone until one is added). Which wallpaper shows now is runtime state, kept apart
  from the library: ~/.local/state/ashlar/wallpaper-cycle.json (theme-extras.py writes it).

CLI (prints JSON {"ok", "error"?, "state", ...}):
  state | set ID picker|favourite|hidden 0|1 | rename ID NAME | move ID BEFORE_ID|""
  tag ID FOLDER 0|1 | folder-add NAME | folder-rename FID NAME | folder-delete FID
  folder-picker FID 0|1 | folder-move FID BEFORE_FID|"" | duplicate ID
  aether-links ID | delete ID [--aether] | restore TRASH_ID | purge TRASH_ID | apply ID
  wallpapers-set ID JSON | wallpaper-probe PATH [--accent]
  colour-preview ID [KEYS_JSON] | colour-save ID KEYS_JSON [--in-place] | colour-snapshot ID
  colour-revert ID | colour-copy ID
  wizard-analyze PATH | wizard-preview JSON | wizard-create JSON | aether-open
  export ID|folder:FID FILE | import FILE
    wizard JSON = {"wallpaper", "name", "accent": "1"-"4"|preset name|"#rrggbb"|null (auto), "mode", "tint", "vivid"}
    FILE = one .ashlartheme (zip: manifest.json + files/ + packages/), see the comment above ARCHIVE_FORMAT.
    KEYS_JSON = {"bg", "fg", "accent", "secondary": "#rrggbb"|null (null = from the wallpaper),
                 "tint": none|soft|normal|strong, "vivid": muted|normal|bold}; a light bg makes a light theme.

Colours (Phase 4): see the comment above colour_preview(). Snapshots of hand-tuned themes edited in
place: ~/.local/share/ashlar/theme-snapshots/<theme id>/ (manifest.json = exact themes.json entry
and its index, files/ = built files); colour-revert puts both back byte-for-byte and drops the snapshot.
"""
import copy
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
PREFIX_OURS = "io.github.kal_thor.ashlar.wallpapertheme."
PREFIX_AETHER = "io.github.kal_thor.ashlar.aether."
SMART = (("mine", "My themes", "ours"), ("aether", "Aether", "aether"), ("kde", "KDE / third-party", "other"))
FAMILY_NAMES = {"ours": "Made from a wallpaper", "aether": "Made with Aether", "other": "Third-party"}
EXTRAS_TOOL = Path.home() / ".local/bin/ashlar-theme-extras"


def extras_tool():
    return Path(os.environ.get("ASHLAR_EXTRAS_TOOL") or EXTRAS_TOOL)
MAX_NAME = 60


# ------------------------------------------------------------------ paths
def config_home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def data_home():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")


def data_dirs():
    return [data_home()] + [Path(p) for p in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if p]


def lib_path():
    return config_home() / "ashlar-themes.json"


def trash_dir():
    return data_home() / "ashlar/theme-trash"


def themes_dir():
    """Theme code (build.py); ASHLAR_THEMES_DIR overrides (tests)."""
    return Path(os.environ.get("ASHLAR_THEMES_DIR") or HERE.parent / "themes")


def theme_data_dir():
    """Where the user's own theme definitions live (themes.json, stills/, previews/).
    ASHLAR_THEME_DATA overrides; default $XDG_DATA_HOME/ashlar/themes."""
    env = os.environ.get("ASHLAR_THEME_DATA")
    if env:
        return Path(env).expanduser()
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "ashlar" / "themes"


def aether_dir():
    return config_home() / "aether"


class LibError(Exception):
    pass


# ------------------------------------------------------------------ installed themes
def installed_themes(dirs=None):
    """Valid installed Global Themes as plasma-apply-lookandfeel -l lists them (metadata.json with a
    KPlugin Id; a user copy hides the system one). Ours first, then by name."""
    seen, out = set(), []
    user = data_home().resolve()
    for d in dirs or data_dirs():
        base = d / "plasma/look-and-feel"
        if not base.is_dir():
            continue
        for pkg in sorted(base.iterdir()):
            try:
                meta = json.loads((pkg / "metadata.json").read_text(encoding="utf-8"))
                kp = meta.get("KPlugin") or {}
                pid = str(kp.get("Id") or "")
            except (OSError, ValueError, AttributeError):
                continue
            if not pid or pid in seen or not (pkg / "contents").is_dir():
                continue
            if meta.get("KPackageStructure", "Plasma/LookAndFeel") != "Plasma/LookAndFeel":
                continue
            seen.add(pid)
            previews = pkg / "contents/previews"
            preview = next((str(previews / n) for n in ("preview.png", "fullscreenpreview.jpg", "fullscreenpreview.png")
                            if (previews / n).is_file()), "")
            try:
                is_user = pkg.resolve().is_relative_to(user)
            except OSError:
                is_user = False
            out.append({"id": pid, "name": str(kp.get("Name") or pid), "description": str(kp.get("Description") or ""),
                        "preview": preview, "ours": pid.startswith(PREFIX_OURS), "path": str(pkg), "user": is_user})
    out.sort(key=lambda t: (not t["ours"], t["name"].casefold()))
    return out


def load_entries():
    """themes.json entries by package id ({} when the project isn't there)."""
    f = theme_data_dir() / "themes.json"
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {(t.get("package") or PREFIX_OURS + t["id"]): t for t in data.get("themes", [])}


def family(theme, entry):
    if theme["id"].startswith(PREFIX_AETHER) or (entry or {}).get("source") == "aether":
        return "aether"
    if entry is not None or theme["id"].startswith(PREFIX_OURS):
        return "ours"
    return "other"


# ------------------------------------------------------------------ wallpapers (Phase 3)
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
VIDEO_EXT = (".mp4", ".webm", ".mkv", ".mov")
MAX_TIMER = 24 * 60          # minutes
MAX_WALLPAPERS = 50
HEX = re.compile(r"^#[0-9a-f]{6}$")


def state_home():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")


def cycle_path():
    """Runtime state (which wallpaper shows now, per theme; the accent we set). Not the library."""
    return state_home() / "ashlar/wallpaper-cycle.json"


def stills_dir():
    return data_home() / "ashlar/wallpaper-stills"


def is_video(path):
    return str(path).lower().endswith(VIDEO_EXT)


def expand(p):
    return str(Path(os.path.expanduser(str(p))))


def own_wallpaper(entry):
    """The wallpaper an Ashlar theme was built from: {"path", "still"} (video themes: path = video)."""
    if not entry:
        return None
    wp, vid = entry.get("wallpaper"), entry.get("video")
    if vid:
        return {"path": expand(vid), "still": expand(wp) if wp else ""}
    if wp:
        return {"path": expand(wp), "still": ""}
    return None


def seed_wallpapers(entry):
    return [{"own": True, "main": True}] if own_wallpaper(entry) else []


def resolve_wallpapers(e, entry):
    """Library wallpaper list -> what the UI and theme-extras use. Exactly one is main."""
    raw = e.get("wallpapers")
    if raw is None:
        raw = seed_wallpapers(entry)
    out = []
    for w in raw:
        if not isinstance(w, dict):
            continue
        if w.get("own"):
            o = own_wallpaper(entry)
            if not o:
                continue
            path, still = o["path"], o["still"]
        elif w.get("path"):
            path, still = expand(w["path"]), w.get("still") or ""
        else:
            continue
        video = is_video(path)
        accent = w.get("accent") or ""
        auto = w.get("autoAccent") or ""
        eff = accent if HEX.match(accent) else (auto if accent == "auto" and HEX.match(auto) else "")
        thumb = still if video else path
        out.append({"own": bool(w.get("own")), "path": path, "still": still, "video": video,
                    "name": Path(path).name, "main": bool(w.get("main")), "accent": accent,
                    "autoAccent": auto, "effectiveAccent": eff, "exists": Path(path).is_file(),
                    "image": thumb, "thumbUrl": file_url(thumb) if thumb and Path(thumb).is_file() else ""})
    mains = [i for i, w in enumerate(out) if w["main"]]
    for i, w in enumerate(out):
        w["main"] = i == (mains[0] if mains else 0)
    return out


def main_index(items):
    return next((i for i, w in enumerate(items) if w["main"]), 0)


def wallpaper_settings(e):
    t = e.get("wallpaperTimer") or 0
    t = t if isinstance(t, int) and 0 <= t <= MAX_TIMER else 0
    return {"recolour": bool(e.get("recolour")), "timer": t, "lockImage": e.get("lockImage") or ""}


def theme_wallpapers(pkg, lib=None, entries=None):
    """{items, main, recolour, timer, lockImage} for one theme, from a read-only library load."""
    if lib is None:
        lib, _, entries = load(write=False)
    e = lib["themes"].get(pkg) or {}
    items = resolve_wallpapers(e, (entries or {}).get(pkg))
    return dict(items=items, main=main_index(items), **wallpaper_settings(e))


def load_cycle():
    try:
        st = json.loads(cycle_path().read_text(encoding="utf-8"))
        if not isinstance(st, dict):
            raise ValueError
    except (OSError, ValueError):
        st = {}
    if not isinstance(st.get("themes"), dict):
        st["themes"] = {}
    st.setdefault("accent", None)
    return st


def save_cycle(st):
    p = cycle_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def current_index(st, pkg, items):
    """Index showing now for this theme: the remembered file if it's still in the list, else main."""
    rec = st["themes"].get(pkg) or {}
    paths = [w["path"] for w in items]
    if rec.get("path") in paths:
        return paths.index(rec["path"])
    i = rec.get("index")
    return i if isinstance(i, int) and 0 <= i < len(items) and not rec.get("path") else main_index(items)


def step_index(items, idx, step):
    """Move `step` places (negative = back) in list order, wrapping, skipping files that are gone."""
    n = len(items)
    if n == 0:
        return 0
    sign = 1 if step >= 0 else -1
    for _ in range(abs(step) or 1):
        for _ in range(n):
            idx = (idx + sign) % n
            if items[idx]["exists"]:
                break
    return idx


def make_still(video, at=3):
    """A frame of the video (thumbnail, lock screen, colour analysis), cached by path."""
    import hashlib
    out = stills_dir() / (hashlib.sha1(str(video).encode()).hexdigest()[:16] + ".jpg")
    if out.is_file() and out.stat().st_mtime >= Path(video).stat().st_mtime:
        return str(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    for t in (at, 0):
        try:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                            "-vf", "scale=1920:-2", str(out)], capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return ""
        if out.is_file() and out.stat().st_size > 0:
            return str(out)
    return ""


def ktheme_scripts():
    env = os.environ.get("KTHEME_SCRIPTS")
    if env:
        return Path(env)
    return themes_dir() / "ktheme" if (themes_dir() / "ktheme").is_dir() else HERE.parent / "themes" / "ktheme"


def auto_accent(image):
    """The accent ktheme would pick first for this picture ("" when it has no usable colour).
    Same analysis as `ktheme analyze` (candidate 1) and the same lift derive.py's resolve()
    gives a numbered candidate; nothing here is hand-picked."""
    scripts = str(ktheme_scripts())
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    try:
        from analyze import analyze
        from colorlib import from_oklch
        an = analyze(image)
    except Exception:  # noqa: BLE001 - no magick, unreadable picture, skill missing
        return ""
    if an["colorfulness"] < 0.012:
        return ""
    c = next((c for c in an["candidates"] if not c.get("neutral")), None)
    if not c:
        return ""
    L = max(c["L"], 0.72 if 50 <= c["H"] <= 110 else 0.60)
    return str(from_oklch(L, min(c["C"] * 1.25, 0.20), c["H"])).lower()

# ------------------------------------------------------------------ library file
def _blank():
    return {"version": 1, "folders": [], "themes": {}, "order": []}


def read_lib():
    try:
        lib = json.loads(lib_path().read_text(encoding="utf-8"))
        if not isinstance(lib, dict) or lib.get("version") != 1:
            raise ValueError
    except (OSError, ValueError):
        return None
    for k, v in _blank().items():
        lib.setdefault(k, copy.deepcopy(v))
    return lib


def write_lib(lib):
    p = lib_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(lib, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, p)


class locked:
    """Exclusive lock for read-modify-write of the library and themes.json."""
    def __enter__(self):
        lp = lib_path().with_suffix(".lock")
        lp.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(lp, "w")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def old_picker_ids(themes):
    """What the pre-library picker offered (kwinrc [Script-ashlar-theme-picker] Preset/Themes)."""
    def kread(key):
        try:
            a = subprocess.run(["kreadconfig6", "--file", "kwinrc", "--group", "Script-ashlar-theme-picker", "--key", key,
                                "--default", "\x01absent"], capture_output=True, text=True, timeout=5).stdout.rstrip("\n")
        except (OSError, subprocess.SubprocessError):
            return None
        return None if a == "\x01absent" else a
    preset, ids = (kread("Preset") or "").strip().lower(), kread("Themes")
    if preset not in ("ours", "all", "custom"):
        preset = "custom" if ids is not None else "ours"
    if preset == "all":
        return {t["id"] for t in themes}
    if preset == "custom":
        return {x.strip() for x in (ids or "").split(",") if x.strip()}
    ours = {t["id"] for t in themes if t["ours"]}
    return ours or {t["id"] for t in themes}


def sync(lib, themes, entries, migrate=None):
    """Bring the library in line with what is installed. Returns (lib, changed)."""
    changed = False
    if lib is None:
        lib = _blank()
        lib["folders"] = [{"id": i, "name": n, "smart": s, "picker": True} for i, n, s in SMART]
        on = migrate(themes) if migrate else set()
        lib["migrated"] = time.strftime("%Y-%m-%d %H:%M")
        lib["themes"] = {t["id"]: {"picker": t["id"] in on} for t in themes}
        changed = True
    fids = {f["id"] for f in lib["folders"]}
    installed = {t["id"] for t in themes}
    for t in themes:
        e = lib["themes"].get(t["id"])
        if e is None:
            e = lib["themes"][t["id"]] = {"picker": False}
            changed = True
        if "folders" not in e:   # first sight: file into the matching smart folder
            fam = family(t, entries.get(t["id"]))
            e["folders"] = [f["id"] for f in lib["folders"] if f.get("smart") == fam]
            changed = True
        if "wallpapers" not in e:   # Phase 3 migration (once): only the theme's own wallpaper
            e["wallpapers"] = seed_wallpapers(entries.get(t["id"]))
            changed = True
        keep = [f for f in e["folders"] if f in fids]
        if keep != e["folders"]:
            e["folders"] = keep
            changed = True
    for pid in list(lib["themes"]):
        if pid not in installed:
            del lib["themes"][pid]
            changed = True
    order = [p for p in lib["order"] if p in installed]
    order += [t["id"] for t in themes if t["id"] not in order]
    if order != lib["order"]:
        lib["order"] = order
        changed = True
    return lib, changed


def in_picker(lib, pid):
    e = lib["themes"].get(pid) or {}
    if not e.get("picker") or e.get("hidden"):
        return False
    fs = e.get("folders") or []
    if not fs:
        return True     # Unsorted counts as on
    on = {f["id"] for f in lib["folders"] if f.get("picker", True)}
    return any(f in on for f in fs)


def current_package():
    try:
        v = subprocess.run(["kreadconfig6", "--file", "kdeglobals", "--group", "KDE", "--key", "LookAndFeelPackage"],
                           capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        v = ""
    if v:
        return v
    f = config_home() / "kdedefaults/package"
    return f.read_text().strip() if f.exists() else "org.kde.breeze.desktop"


def file_url(p):
    return "file://" + quote(str(p)) if p else ""


def stamped_url(p):
    """file:// URL plus ?v=<mtime>, so a rebuilt preview (colour editor) isn't served from QML's image cache."""
    if not p:
        return ""
    try:
        return file_url(p) + f"?v={Path(p).stat().st_mtime_ns // 1000000}"
    except OSError:
        return file_url(p)


def load(write=True):
    """(lib, themes, entries) synced with the disk; writes the library when it changed."""
    themes, entries = installed_themes(), load_entries()
    lib, changed = sync(read_lib(), themes, entries, migrate=old_picker_ids)
    if changed and write:
        write_lib(lib)
    return lib, themes, entries


def ordered(lib, themes):
    """Favourites first, each group in library order."""
    pos = {p: i for i, p in enumerate(lib["order"])}
    return sorted(themes, key=lambda t: (not lib["themes"].get(t["id"], {}).get("favourite", False),
                                         pos.get(t["id"], 1 << 30)))


def view(lib, themes, entries, current=None):
    """Everything the manager, the settings grid and the picker need."""
    current = current if current is not None else current_package()
    cycle = load_cycle()
    out = []
    for t in ordered(lib, themes):
        e, entry = lib["themes"].get(t["id"], {}), entries.get(t["id"])
        fam = family(t, entry)
        name = (entry or {}).get("name") if entry else None
        name = e.get("alias") or name or t["name"]
        wps = resolve_wallpapers(e, entry)
        ws = wallpaper_settings(e)
        out.append({
            "id": t["id"], "name": name, "kdeName": t["name"], "description": t["description"],
            "preview": t["preview"], "previewUrl": stamped_url(t["preview"]), "ours": fam == "ours",
            "family": fam, "origin": FAMILY_NAMES[fam], "ashlar": entry is not None,
            "handTuned": entry is not None and not entry.get("_generated_by"),
            "system": not t["user"], "current": t["id"] == current,
            "picker": bool(e.get("picker")), "inPicker": in_picker(lib, t["id"]),
            "favourite": bool(e.get("favourite")), "hidden": bool(e.get("hidden")),
            "folders": list(e.get("folders") or []), "alias": e.get("alias", ""),
            "canDelete": t["user"] and t["id"] != current,
            "deleteBlock": ("It's the theme in use: switch to another one first." if t["id"] == current else
                            "" if t["user"] else "Installed with the system: it can only be hidden."),
            "wallpapers": wps, "wallpaperIndex": current_index(cycle, t["id"], wps) if wps else -1,
            "recolour": ws["recolour"], "wallpaperTimer": ws["timer"], "lockImage": ws["lockImage"],
            "lockImageUrl": file_url(ws["lockImage"]) if ws["lockImage"] else "",
            "accent": (entry or {}).get("accent", ""),
            "colourKind": colour_kind(entry), "snapshot": has_snapshot(entry),
        })
    aether = bool(aether_command())
    counts = {f["id"]: 0 for f in lib["folders"]}
    for t in out:
        for f in t["folders"]:
            counts[f] = counts.get(f, 0) + 1
    folders = [dict(f, picker=f.get("picker", True), count=counts.get(f["id"], 0)) for f in lib["folders"]]
    return {"current": current, "folders": folders, "themes": out,
            "unsorted": sum(1 for t in out if not t["folders"] and not t["hidden"]),
            "pickerCount": sum(1 for t in out if t["inPicker"]), "trash": list_trash(),
            "aetherAvailable": aether}


# ------------------------------------------------------------------ helpers for mutations
def need(lib, pid):
    if pid not in lib["themes"]:
        raise LibError(f"no installed theme {pid!r}")
    return lib["themes"][pid]


def need_folder(lib, fid):
    for f in lib["folders"]:
        if f["id"] == fid:
            return f
    raise LibError(f"no folder {fid!r}")


def clean_name(name):
    name = " ".join((name or "").split())
    if len(name) > MAX_NAME:
        raise LibError(f"names can be at most {MAX_NAME} characters")
    return name


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "folder"


def save_entries_file(mutator):
    """Load themes.json, let mutator change the dict, write it the way ktheme does (keeps a .bak)."""
    f = theme_data_dir() / "themes.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    mutator(data)
    shutil.copy2(f, f.with_suffix(".json.bak"))
    f.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def set_meta_name(meta_file, name):
    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    meta.setdefault("KPlugin", {})["Name"] = name
    meta_file.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def scheme_of(entry):
    return entry.get("scheme") or "Ashlar" + "".join(p.capitalize() for p in entry["id"].split("-"))


def scheme_name(name):
    return "".join(w[:1].upper() + w[1:] for w in re.findall(r"[A-Za-z0-9]+", name)) or "Theme"


# ------------------------------------------------------------------ commands
def cmd_set(lib, pid, what, value):
    if what not in ("picker", "favourite", "hidden"):
        raise LibError("set: picker, favourite or hidden")
    need(lib, pid)[what] = value in ("1", "true", "on")


def cmd_rename(lib, pid, name, themes, entries):
    e, name = need(lib, pid), clean_name(name)
    entry = entries.get(pid)
    if entry is None:                       # third-party: alias only Ashlar shows
        if name:
            e["alias"] = name
        else:
            e.pop("alias", None)
        return
    if not name:
        raise LibError("a name can't be empty")
    def mut(data):
        for t in data["themes"]:
            if (t.get("package") or PREFIX_OURS + t["id"]) == pid:
                t["name"] = name
    save_entries_file(mut)
    t = next(t for t in themes if t["id"] == pid)
    set_meta_name(Path(t["path"]) / "metadata.json", name)
    set_meta_name(data_home() / "wallpapers" / scheme_of(entry) / "metadata.json", name)
    e.pop("alias", None)


def cmd_move(lib, pid, before):
    need(lib, pid)
    order = [p for p in lib["order"] if p != pid]
    order.insert(order.index(before) if before in order else len(order), pid)
    lib["order"] = order


def cmd_tag(lib, pid, fid, on):
    e = need(lib, pid)
    need_folder(lib, fid)
    fs = [f for f in e.get("folders", []) if f != fid]
    if on in ("1", "true", "on"):
        fs.append(fid)
    e["folders"] = fs


def cmd_folder_add(lib, name):
    name = clean_name(name)
    if not name:
        raise LibError("a folder needs a name")
    ids = {f["id"] for f in lib["folders"]}
    fid, n = slug(name), 2
    while fid in ids:
        fid, n = f"{slug(name)}-{n}", n + 1
    lib["folders"].append({"id": fid, "name": name, "smart": None, "picker": True})
    return fid


def cmd_folder_rename(lib, fid, name):
    name = clean_name(name)
    if not name:
        raise LibError("a folder needs a name")
    need_folder(lib, fid)["name"] = name


def cmd_folder_delete(lib, fid):
    need_folder(lib, fid)
    lib["folders"] = [f for f in lib["folders"] if f["id"] != fid]
    for e in lib["themes"].values():
        e["folders"] = [f for f in e.get("folders", []) if f != fid]


def cmd_folder_picker(lib, fid, on):
    need_folder(lib, fid)["picker"] = on in ("1", "true", "on")


def cmd_folder_move(lib, fid, before):
    f = need_folder(lib, fid)
    rest = [x for x in lib["folders"] if x["id"] != fid]
    idx = next((i for i, x in enumerate(rest) if x["id"] == before), len(rest))
    rest.insert(idx, f)
    lib["folders"] = rest


def unique(base, taken):
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


def cmd_duplicate(lib, pid, themes, entries, views):
    e = need(lib, pid)
    t = next(x for x in themes if x["id"] == pid)
    shown = next(v["name"] for v in views if v["id"] == pid)
    names = {v["name"] for v in views}
    name = f"{shown} (copy)"
    n = 2
    while name in names:
        name, n = f"{shown} (copy {n})", n + 1
    entry = entries.get(pid)
    installed = {x["id"] for x in themes}
    if entry is not None:
        data = json.loads((theme_data_dir() / "themes.json").read_text(encoding="utf-8"))
        ids = {x["id"] for x in data["themes"]}
        nid = unique(entry["id"] + "-copy", ids | {i.rsplit(".", 1)[-1] for i in installed})
        new = copy.deepcopy(entry)
        new.update(id=nid, name=name, _generated_by=f"theme manager (duplicate of {entry['id']})",
                   duplicated_from=entry["id"])
        schemes = {scheme_of(x) for x in data["themes"]}
        new["scheme"] = unique(scheme_name(name), schemes)
        if entry.get("package"):
            new["package"] = entry["package"][: -len(entry["id"])] + nid
        new_pid = new.get("package") or PREFIX_OURS + nid
        save_entries_file(lambda d: d["themes"].append(new))
        r = subprocess.run([sys.executable, str(themes_dir() / "build.py"), "--only", nid],
                           capture_output=True, text=True, timeout=600)
        if r.returncode or not (data_home() / "plasma/look-and-feel" / new_pid / "metadata.json").exists():
            save_entries_file(lambda d: d.__setitem__("themes", [x for x in d["themes"] if x["id"] != nid]))
            raise LibError("building the copy failed: " + (r.stderr or r.stdout).strip()[-500:])
    else:
        new_pid = unique(pid + ".copy", installed)
        dest = data_home() / "plasma/look-and-feel" / new_pid
        shutil.copytree(t["path"], dest, symlinks=True)
        meta = json.loads((dest / "metadata.json").read_text(encoding="utf-8"))
        meta.setdefault("KPlugin", {}).update(Id=new_pid, Name=name)
        (dest / "metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lib["themes"][new_pid] = {"picker": False, "folders": list(e.get("folders", [])), "favourite": False}
    for k in ("wallpapers", "recolour", "wallpaperTimer", "lockImage"):   # the copy keeps its wallpapers
        if k in e:
            lib["themes"][new_pid][k] = copy.deepcopy(e[k])
    order = [p for p in lib["order"] if p != new_pid]
    order.insert(order.index(pid) + 1 if pid in order else len(order), new_pid)
    lib["order"] = order
    return new_pid


def aether_links(pid, entries):
    """Aether's own copies of an Aether-made theme: saved blueprints and generated theme folders
    that use the same wallpaper file."""
    entry = entries.get(pid) or {}
    wp = Path(os.path.expanduser(entry.get("wallpaper", ""))).name
    out = {"wallpaper": wp, "blueprints": [], "folders": []}
    if not wp:
        return out
    for f in sorted((aether_dir() / "blueprints").glob("*.json")):
        try:
            bp = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if Path(str((bp.get("palette") or {}).get("wallpaper", ""))).name == wp:
            out["blueprints"].append({"name": bp.get("name") or f.stem, "path": str(f)})
    for d in sorted((aether_dir() / "themes").glob("*")):
        if (d / "backgrounds" / wp).exists():
            out["folders"].append({"name": d.name, "path": str(d)})
    return out


def list_trash():
    out = []
    for d in sorted(trash_dir().glob("*/manifest.json"), reverse=True):
        try:
            m = json.loads(d.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"trashId": d.parent.name, "id": m["id"], "name": m["name"], "time": m["time"],
                    "previewUrl": file_url(d.parent / m["preview"]) if m.get("preview") else "",
                    "aether": bool(m.get("aether"))})
    return out


def cmd_delete(lib, pid, themes, entries, views, with_aether=False):
    t = next((x for x in themes if x["id"] == pid), None)
    if t is None:
        raise LibError(f"no installed theme {pid!r}")
    v = next(x for x in views if x["id"] == pid)
    if not v["canDelete"]:
        raise LibError(v["deleteBlock"])
    entry = entries.get(pid)
    tid = time.strftime("%Y%m%d-%H%M%S") + "-" + re.sub(r"[^A-Za-z0-9.-]+", "_", pid)
    box = trash_dir() / tid
    (box / "files").mkdir(parents=True)
    moved = []

    def move(src):
        src = Path(src)
        if not src.exists() and not src.is_symlink():
            return
        rel = f"files/{len(moved)}-{src.name}"
        shutil.move(str(src), str(box / rel))
        moved.append([str(src), rel])

    preview = ""
    if t["preview"]:
        shutil.copy2(t["preview"], box / "preview.png")
        preview = "preview.png"
    move(t["path"])
    if entry is not None:
        sch = scheme_of(entry)
        for p in (data_home() / "wallpapers" / sch, data_home() / "color-schemes" / f"{sch}.colors",
                  data_home() / "konsole" / f"{sch}.colorscheme",
                  data_home() / "org.kde.syntax-highlighting/themes" / f"{sch.lower()}.theme",
                  theme_data_dir() / "previews" / f"{entry['id']}.png"):
            move(p)
        save_entries_file(lambda d: d.__setitem__("themes", [x for x in d["themes"] if x["id"] != entry["id"]]))
    aether = None
    if with_aether:
        aether = aether_links(pid, entries)
        for x in aether["blueprints"] + aether["folders"]:
            move(x["path"])
    pos = lib["order"].index(pid) if pid in lib["order"] else len(lib["order"])
    manifest = {"id": pid, "name": v["name"], "time": time.strftime("%Y-%m-%d %H:%M"), "moved": moved,
                "entry": entry, "lib": lib["themes"].get(pid), "order": pos, "preview": preview, "aether": aether}
    (box / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lib["themes"].pop(pid, None)
    lib["order"] = [p for p in lib["order"] if p != pid]


def cmd_restore(lib, trash_id, themes):
    box = trash_dir() / Path(trash_id).name
    try:
        m = json.loads((box / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise LibError(f"nothing in the trash called {trash_id!r}")
    if any(t["id"] == m["id"] for t in themes):
        raise LibError(f"a theme with the id {m['id']} is installed again; delete or rename it first")
    for src, rel in m["moved"]:
        if Path(src).exists():
            raise LibError(f"{src} exists again; not overwriting it")
    entry = m.get("entry")
    if entry is not None:
        data = json.loads((theme_data_dir() / "themes.json").read_text(encoding="utf-8"))
        if any(x["id"] == entry["id"] for x in data["themes"]):
            raise LibError(f"themes.json already has an entry {entry['id']!r}")
    for src, rel in m["moved"]:
        Path(src).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(box / rel), src)
    if entry is not None:
        save_entries_file(lambda d: d["themes"].append(entry))
    if m.get("lib"):
        lib["themes"][m["id"]] = m["lib"]
    order = [p for p in lib["order"] if p != m["id"]]
    order.insert(min(m.get("order", len(order)), len(order)), m["id"])
    lib["order"] = order
    shutil.rmtree(box)


def cmd_purge(trash_id):
    box = trash_dir() / Path(trash_id).name
    if not (box / "manifest.json").exists():
        raise LibError(f"nothing in the trash called {trash_id!r}")
    shutil.rmtree(box)


def cmd_apply(pid, themes):
    if not any(t["id"] == pid for t in themes):
        raise LibError(f"no installed theme {pid!r}")
    r = subprocess.run([str(extras_tool()), "switch", pid], capture_output=True, text=True, timeout=180)
    if r.returncode:
        raise LibError("switching failed: " + (r.stderr or r.stdout).strip()[-400:])


def check_file(p, exts, what):
    p = Path(os.path.expanduser(str(p or "")))
    if not p.is_absolute():
        raise LibError(f"{what}: needs a full path")
    if not p.suffix.lower() in exts:
        raise LibError(f"{what}: {p.name} isn't a picture or video Ashlar can show "
                       f"({', '.join(e.lstrip('.') for e in exts)})")
    if not p.is_file():
        raise LibError(f"{what}: {p} doesn't exist")
    return str(p)


def cmd_wallpapers_set(lib, pid, raw, entries):
    """Replace a theme's wallpaper list and options in one go (the manager's Save)."""
    e = need(lib, pid)
    try:
        spec = json.loads(raw)
    except ValueError:
        raise LibError("wallpapers-set: the data isn't JSON")
    if not isinstance(spec, dict) or not isinstance(spec.get("wallpapers", []), list):
        raise LibError("wallpapers-set: expected {wallpapers: [...], recolour, timer, lockImage}")
    items = spec.get("wallpapers", [])
    if len(items) > MAX_WALLPAPERS:
        raise LibError(f"at most {MAX_WALLPAPERS} wallpapers per theme")
    old = {w.get("path"): w for w in e.get("wallpapers") or [] if isinstance(w, dict) and w.get("path")}
    old_own = next((w for w in e.get("wallpapers") or [] if isinstance(w, dict) and w.get("own")), {})
    entry = entries.get(pid)
    new, seen = [], set()
    for w in items:
        if not isinstance(w, dict):
            raise LibError("wallpapers-set: each wallpaper is an object")
        if w.get("own"):
            o = own_wallpaper(entry)
            if not o:
                raise LibError("this theme has no wallpaper of its own")
            item, key, prev = {"own": True}, o["path"], old_own
            image = o["still"] if is_video(o["path"]) else o["path"]
        else:
            path = check_file(w.get("path"), IMAGE_EXT + VIDEO_EXT, "wallpaper")
            item, key, prev = {"path": path}, path, old.get(path, {})
            image = path
            if is_video(path):
                still = prev.get("still") if prev.get("still") and Path(prev["still"]).is_file() else make_still(path)
                if still:
                    item["still"] = still
                image = still
        if key in seen:
            raise LibError(f"{Path(key).name} is in the list twice")
        seen.add(key)
        accent = str(w.get("accent") or "").strip().lower()
        if accent not in ("", "auto") and not HEX.match(accent):
            raise LibError(f"accent {accent!r}: use none, auto or #rrggbb")
        if accent:
            item["accent"] = accent
        if accent == "auto":
            given = str(w.get("autoAccent") or "").lower()
            auto = (given if HEX.match(given) else
                    prev.get("autoAccent") if prev.get("accent") == "auto" and prev.get("autoAccent") else
                    auto_accent(image) if image else "")
            if auto:
                item["autoAccent"] = auto
        if w.get("main"):
            item["main"] = True
        new.append(item)
    mains = [w for w in new if w.get("main")]
    if len(mains) > 1:
        raise LibError("only one wallpaper can be the main one")
    if new and not mains:
        new[0]["main"] = True
    e["wallpapers"] = new
    if spec.get("recolour"):
        e["recolour"] = True
    else:
        e.pop("recolour", None)
    timer = spec.get("timer", 0) or 0
    if not isinstance(timer, int) or isinstance(timer, bool) or not 0 <= timer <= MAX_TIMER:
        raise LibError(f"timer: whole minutes from 0 (off) to {MAX_TIMER}")
    if timer:
        e["wallpaperTimer"] = timer
    else:
        e.pop("wallpaperTimer", None)
    lock = spec.get("lockImage") or ""
    if lock:
        e["lockImage"] = check_file(lock, IMAGE_EXT, "lock screen picture")
    else:
        e.pop("lockImage", None)


def cmd_wallpaper_probe(path, with_accent):
    """Thumbnail (a still for videos) and, if asked, the auto accent of a file before it's saved."""
    path = check_file(path, IMAGE_EXT + VIDEO_EXT, "wallpaper")
    image = make_still(path) if is_video(path) else path
    out = {"path": path, "video": is_video(path), "image": image, "thumbUrl": file_url(image) if image else ""}
    if with_accent:
        out["accent"] = auto_accent(image) if image else ""
    return out


def refresh_wallpaper():
    """After a save for the theme in use: theme-extras shows the right wallpaper/accent/lock/timer."""
    r = subprocess.run([str(extras_tool()), "wallpaper", "refresh"], capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise LibError("saved, but updating the desktop failed: " + (r.stderr or r.stdout).strip()[-400:])


# ------------------------------------------------------------------ colours (Phase 4)
# The editor works on key colours only: bg, fg, accent, secondary (+ tint, vivid; mode follows bg).
# Everything else comes from ktheme's rules (derive.py) and is lint-gated (lint.py); nothing here
# picks a hex value. How a save is written depends on the theme:
#   generated  (ktheme made it)          -> `ktheme new --replace` with the keys, then build.py --only
#   tuned      (a copy made by Ashlar)   -> derive, replace only what the changed keys feed (merge_edit)
#   handTuned  (mistwood/eclipse/...)    -> like tuned, but only with --in-place, after a snapshot of
#                                           the exact themes.json entry + built files ("Revert to original")
#   third      (not in themes.json)      -> never edited; colour-copy makes a new generated theme from it
COLOUR_KEYS = ("bg", "fg", "accent", "secondary", "tint", "vivid", "mode")
TINTS, VIVIDS, MODES = ("none", "soft", "normal", "strong"), ("muted", "normal", "bold"), ("dark", "light")
GEN_PREFIX = ("ktheme", "kde-global-theme-maker")  # the second is what older ktheme copies wrote
SPEC = re.compile(r"^(#[0-9a-f]{6}|[1-9]|[a-z]{2,12})$")
PALETTE_KEYS = ("window", "view", "button", "header", "fg", "fg_inactive", "accent", "accent_fg", "hover", "link",
                "visited", "negative", "neutral", "positive", "term_bg", "term_fg")


def snapshots_dir():
    return data_home() / "ashlar/theme-snapshots"


def ktheme_py():
    return ktheme_scripts() / "ktheme.py"


_KT = None


def ktheme_mod():
    """ktheme.py as a module (derive + lint, nothing written), pointed at our themes.json."""
    global _KT
    if _KT is None:
        os.environ["KTHEME_PROJECT"] = str(themes_dir())
        os.environ["ASHLAR_THEME_DATA"] = str(theme_data_dir())
        scripts = str(ktheme_scripts())
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        import importlib.util
        spec = importlib.util.spec_from_file_location("ktheme_for_themelib", ktheme_py())
        _KT = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_KT)
    return _KT


def colour_kind(entry):
    if entry is None:
        return "third"
    g = str(entry.get("_generated_by") or "")
    return "handTuned" if not g else "generated" if g.startswith(GEN_PREFIX) else "tuned"


def has_snapshot(entry):
    return bool(entry) and (snapshots_dir() / entry["id"] / "manifest.json").is_file()


def _hex_l(v):
    return str(v).lower() if isinstance(v, str) and HEX.match(str(v).lower()) else None


def norm_keys(raw, base):
    """Editor keys from the UI (partial is fine) on top of `base`. null = from the wallpaper."""
    if not isinstance(raw, dict):
        raise LibError("colours: expected {bg, fg, accent, secondary, tint, vivid}")
    k = dict(base)
    for name in ("bg", "fg"):
        if name in raw:
            v = raw[name]
            if v in (None, "", "auto"):
                k[name] = None
            elif _hex_l(v):
                k[name] = _hex_l(v)
            else:
                raise LibError(f"{name}: use a colour like #1a1b26")
    for name in ("accent", "secondary"):
        if name in raw:
            v = raw[name]
            v = None if v in (None, "", "auto") else str(v).strip().lower()
            if v is not None and not SPEC.match(v):
                raise LibError(f"{name}: use a colour like #3fa7c4")
            k[name] = v
    for name, allowed in (("tint", TINTS), ("vivid", VIVIDS), ("mode", MODES)):
        if name in raw:
            if raw[name] not in allowed:
                raise LibError(f"{name}: one of {', '.join(allowed)}")
            k[name] = raw[name]
    if raw.get("bg") and "mode" not in raw:            # a light background makes a light theme
        from colorlib import oklch
        k["mode"] = "light" if oklch(k["bg"])[0] > 0.6 else "dark"
    return k


def infer_keys(entry, km):
    """Keys for a ktheme theme made before keys were recorded: bg/fg came from the wallpaper (no
    --bg/--fg existed); try the tint/vivid/secondary combinations and keep the closest re-derivation."""
    from colorlib import delta_e
    mode = entry.get("mode") or "dark"
    best = None
    for tint in TINTS:
        for vivid in VIVIDS:
            for sec in (None, entry.get("visited")):
                try:
                    e = km.derive_theme(base=entry, accent=entry.get("accent"), secondary=sec, mode=mode,
                                        tint=tint, vivid=vivid)["entry"]
                except (SystemExit, Exception):  # noqa: BLE001 - missing wallpaper etc.
                    return None
                d = sum(delta_e(entry[x], e[x]) for x in PALETTE_KEYS if x in entry)
                if best is None or d < best[0]:
                    best = (d, {"bg": None, "fg": None, "accent": _hex_l(entry.get("accent")), "secondary": sec,
                                "tint": tint, "vivid": vivid, "mode": mode})
    return best[1] if best else None


def base_keys(entry, km=None):
    """What the editor opens with for an Ashlar theme."""
    ck = entry.get("colour_keys")
    seed = {"bg": _hex_l(entry.get("window")), "fg": _hex_l(entry.get("fg")), "accent": _hex_l(entry.get("accent")),
            "secondary": _hex_l(entry.get("visited")), "tint": "normal", "vivid": "normal",
            "mode": entry.get("mode") or "dark"}
    if isinstance(ck, dict):
        k = {"bg": None, "fg": None, "accent": None, "secondary": None, "tint": "normal", "vivid": "normal",
             "mode": entry.get("mode") or "dark"}
        k.update({x: ck[x] for x in COLOUR_KEYS if x in ck})
        if isinstance(k["accent"], str):
            k["accent"] = k["accent"].lower()
        if isinstance(k["secondary"], str):
            k["secondary"] = k["secondary"].lower()
        return k
    if colour_kind(entry) == "generated":
        return infer_keys(entry, km or ktheme_mod()) or seed
    return seed


def colour_preview(pid, entries, raw=None):
    """-> {kind, keys, baseKeys, changed, entry (exactly what Save writes), palette, lint, ...}. No writes."""
    entry = entries.get(pid)
    kind = colour_kind(entry)
    if kind == "third":
        raise LibError("A third-party theme's colours can't be edited; use “Edit a copy”.")
    km = ktheme_mod()
    base = base_keys(entry, km)
    keys = norm_keys(raw or {}, base)
    changed = [k for k in COLOUR_KEYS if keys[k] != base[k]]
    effective_wp = ""
    if not changed:
        new = copy.deepcopy(entry)
    else:
        try:
            d = km.derive_theme(base=entry, accent=keys["accent"], secondary=keys["secondary"], bg=keys["bg"],
                                fg=keys["fg"], mode=keys["mode"], tint=keys["tint"], vivid=keys["vivid"])
        except SystemExit as e:
            raise LibError(str(e).replace("ERROR: ", ""))
        effective_wp = d["wallpaper"]
        if kind == "generated":           # what `ktheme new --replace` will write (it keeps these)
            new = d["entry"]
            for k in ("name", "description", "scheme", "package", "source", "still_at", "video"):
                if k in entry:
                    new[k] = entry[k]
            new["_generated_by"] = entry.get("_generated_by")
        else:
            from derive import merge_edit
            new = merge_edit(entry, d["entry"], changed)
        new["colour_keys"] = keys
    from lint import lint_json
    lj = lint_json(new)
    view_keys = {"window", "view", "button", "header", "fg", "fg_inactive", "accent", "accent_fg", "hover", "link",
                 "visited", "negative", "neutral", "positive", "term_bg", "term_fg", "term", "border", "mode"}
    return {"id": pid, "themeId": entry["id"], "kind": kind, "keys": keys, "baseKeys": base, "changed": changed,
            "palette": {k: new[k] for k in view_keys if k in new}, "lint": lj, "entry": new,
            "effective": {"bg": new.get("window"), "fg": new.get("fg"), "accent": new.get("accent"),
                          "secondary": new.get("visited")},
            "canSave": bool(changed) and lj["ok"], "snapshot": has_snapshot(entry),
            "aether": entry.get("source") == "aether" or pid.startswith(PREFIX_AETHER),
            "wallpaper": effective_wp or expand(entry.get("wallpaper") or "")}


def built_files(entry, pid):
    """Everything build.py writes for one theme (the snapshot keeps exact copies)."""
    sch = scheme_of(entry)
    d = data_home()
    return [d / "plasma/look-and-feel" / pid, d / "wallpapers" / sch, d / "color-schemes" / f"{sch}.colors",
            d / "konsole" / f"{sch}.colorscheme", d / "org.kde.syntax-highlighting/themes" / f"{sch.lower()}.theme",
            theme_data_dir() / "previews" / f"{entry['id']}.png"]


def take_snapshot(pid, entries):
    """Durable copy of the theme's exact themes.json entry (and its place) plus its built files.
    Only the first one counts: later edits never overwrite the original."""
    entry = entries.get(pid)
    if entry is None:
        raise LibError("only Ashlar themes have a snapshot")
    box = snapshots_dir() / entry["id"]
    if (box / "manifest.json").is_file():
        return False
    data = json.loads((theme_data_dir() / "themes.json").read_text(encoding="utf-8"))
    index = next(i for i, t in enumerate(data["themes"]) if t["id"] == entry["id"])
    tmp = box.with_name(box.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / "files").mkdir(parents=True)
    files = []
    for i, src in enumerate(built_files(entry, pid)):
        rel = f"files/{i}-{src.name}"
        if src.is_dir():
            shutil.copytree(src, tmp / rel, symlinks=True)
            files.append([str(src), rel, "dir"])
        elif src.exists():
            shutil.copy2(src, tmp / rel)
            files.append([str(src), rel, "file"])
        else:
            files.append([str(src), rel, "missing"])
    manifest = {"id": entry["id"], "package": pid, "time": time.strftime("%Y-%m-%d %H:%M"), "index": index,
                "entry": data["themes"][index], "files": files}
    (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    shutil.rmtree(box, ignore_errors=True)
    os.replace(tmp, box)
    return True


def run_build(tid):
    r = subprocess.run([sys.executable, str(themes_dir() / "build.py"), "--only", tid],
                       capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise LibError("building the theme failed: " + (r.stderr or r.stdout).strip()[-500:])


def reapply_if_current(pid):
    if pid != current_package():
        return False
    r = subprocess.run([str(extras_tool()), "switch", pid, "--keep-wallpaper"], capture_output=True, text=True,
                       timeout=180)
    if r.returncode:
        raise LibError("saved, but re-applying the theme failed: " + (r.stderr or r.stdout).strip()[-400:])
    return True


def put_entry(entry, index=None):
    """Replace the themes.json entry with the same id (keeping its place), or insert it at index."""
    def mut(data):
        ts = data["themes"]
        at = next((i for i, t in enumerate(ts) if t["id"] == entry["id"]), None)
        if at is None:
            ts.insert(min(index if index is not None else len(ts), len(ts)), entry)
        else:
            ts[at] = entry
    save_entries_file(mut)


def colour_save(pid, entries, raw, in_place=False):
    p = colour_preview(pid, entries, raw)
    if not p["changed"]:
        raise LibError("Nothing changed.")
    if not p["lint"]["ok"]:
        bad = next(i for i in p["lint"]["items"] if i["level"] == "FAIL")
        raise LibError(f"Not saved: {bad['message']}. {bad['fix']}")
    entry, keys = entries[pid], p["keys"]
    if p["kind"] == "handTuned":
        if not in_place:
            raise LibError("This is a hand-tuned theme: choose “Edit a copy” or “Edit in place”.")
        take_snapshot(pid, entries)
    old = copy.deepcopy(entry)
    try:
        if p["kind"] == "generated":
            wp = expand(entry.get("video") or entry["wallpaper"])
            cmd = [sys.executable, str(ktheme_py()), "new", "--wallpaper", wp, "--name", entry["name"],
                   "--id", entry["id"], "--replace", "--mode", keys["mode"], "--tint", keys["tint"],
                   "--vivid", keys["vivid"]]
            for k in ("accent", "secondary", "bg", "fg"):
                if keys[k]:
                    cmd += [f"--{k}", keys[k]]
            if entry.get("still_at") is not None:
                cmd += ["--still-at", str(entry["still_at"])]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300,
                               env=dict(os.environ, KTHEME_PROJECT=str(themes_dir()), ASHLAR_THEME_DATA=str(theme_data_dir())))
            if r.returncode:
                raise LibError("ktheme refused: " + (r.stdout + r.stderr).strip()[-500:])
        else:
            put_entry(p["entry"])
        run_build(entry["id"])
    except LibError:
        put_entry(old)                       # nothing half-written stays behind
        raise
    return reapply_if_current(pid)


def colour_revert(pid, entries):
    entry = entries.get(pid)
    box = snapshots_dir() / (entry["id"] if entry else "")
    try:
        m = json.loads((box / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        raise LibError("There's no original to go back to.")
    put_entry(m["entry"], m.get("index"))
    run_build(m["id"])
    for src, rel, kind in m["files"]:        # then the exact original bytes (previews aren't reproducible)
        src = Path(src)
        if src.is_dir() and not src.is_symlink():
            shutil.rmtree(src)
        elif src.exists() or src.is_symlink():
            src.unlink()
        if kind == "dir":
            shutil.copytree(box / rel, src, symlinks=True)
        elif kind == "file":
            src.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(box / rel, src)
    shutil.rmtree(box)
    return reapply_if_current(m["package"])


# ---- third-party: a new Ashlar theme seeded from its palette
def _ini(path):
    out, group = {}, None
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            group = line
            out.setdefault(group, {})
        elif "=" in line and group:
            k, v = line.split("=", 1)
            out[group][k.strip()] = v.strip()
    return out


def _kc_hex(v):
    try:
        parts = [int(x) for x in str(v).split(",")[:3]]
        return "#%02x%02x%02x" % tuple(parts) if len(parts) == 3 else None
    except ValueError:
        return None


def package_palette(t):
    """{bg, fg, accent, secondary} from a Global Theme's colour scheme ({} if it has none we can read)."""
    defaults = _ini(Path(t["path"]) / "contents/defaults")
    name = (defaults.get("[kdeglobals][General]") or {}).get("ColorScheme")
    if not name:
        return {}
    for d in data_dirs():
        f = d / "color-schemes" / f"{name}.colors"
        if f.is_file():
            c = _ini(f)
            pal = {"bg": _kc_hex((c.get("[Colors:Window]") or {}).get("BackgroundNormal")),
                   "fg": _kc_hex((c.get("[Colors:Window]") or {}).get("ForegroundNormal")),
                   "accent": _kc_hex((c.get("[Colors:Selection]") or {}).get("BackgroundNormal")),
                   "secondary": _kc_hex((c.get("[Colors:View]") or {}).get("ForegroundVisited"))}
            return {k: v for k, v in pal.items() if v}
    return {}


def package_wallpaper(t):
    """The picture a Global Theme package names in [Wallpaper] Image (largest file of that wallpaper)."""
    name = (_ini(Path(t["path"]) / "contents/defaults").get("[Wallpaper]") or {}).get("Image")
    if not name:
        return ""
    if name.startswith(("/", "file://")):
        p = Path(name.removeprefix("file://"))
        return str(p) if p.is_file() else ""
    for d in data_dirs():
        imgs = [p for p in (d / "wallpapers" / name / "contents/images").glob("*") if p.suffix.lower() in IMAGE_EXT]
        if imgs:
            def area(p):
                m = re.match(r"(\d+)x(\d+)", p.stem)
                return int(m[1]) * int(m[2]) if m else 0
            return str(max(imgs, key=area))
    return ""


def colour_copy(lib, pid, themes, entries, views):
    """'Edit a copy'. Ashlar themes: a duplicate. Third-party: a new generated Ashlar theme whose wallpaper is
    the theme's current one and whose key colours are seeded from its palette."""
    if entries.get(pid) is not None:
        return cmd_duplicate(lib, pid, themes, entries, views)
    t = next((x for x in themes if x["id"] == pid), None)
    if t is None:
        raise LibError(f"no installed theme {pid!r}")
    e = lib["themes"].get(pid) or {}
    items = resolve_wallpapers(e, None)
    wp = ""
    if items:
        w = items[current_index(load_cycle(), pid, items) if pid == current_package() else main_index(items)]
        wp = w["path"] if w["exists"] else ""
    wp = wp or package_wallpaper(t)
    if not wp:
        raise LibError("This theme has no wallpaper to build a copy from: add one under Wallpapers first.")
    shown = next(v["name"] for v in views if v["id"] == pid)
    data = json.loads((theme_data_dir() / "themes.json").read_text(encoding="utf-8"))
    taken = {x["id"] for x in data["themes"]} | {i.rsplit(".", 1)[-1] for i in (x["id"] for x in themes)}
    names = {v["name"] for v in views}
    name, n = f"{shown} (Ashlar)", 2
    while name in names:
        name, n = f"{shown} (Ashlar {n})", n + 1
    nid = unique(slug(shown) + "-ashlar", taken)
    pal = package_palette(t)
    ktheme_mod()                           # puts the skill's scripts on sys.path
    from colorlib import oklch
    mode = "light" if pal.get("bg") and oklch(pal["bg"])[0] > 0.6 else "dark"
    base = [sys.executable, str(ktheme_py()), "new", "--wallpaper", wp, "--name", name, "--id", nid,
            "--mode", mode, "--tint", "normal", "--vivid", "normal",
            "--description", f"Ashlar copy of {shown}"]
    tries = [sum(([f"--{k}", v] for k, v in pal.items()), []), []]
    if pal.get("bg"):
        tries.insert(1, ["--bg", pal["bg"]] + (["--fg", pal["fg"]] if pal.get("fg") else []))
    env = dict(os.environ, KTHEME_PROJECT=str(themes_dir()), ASHLAR_THEME_DATA=str(theme_data_dir()))
    err = ""
    for extra in tries:                    # the palette as is; then its surfaces + an auto accent; then all auto
        r = subprocess.run(base + extra, capture_output=True, text=True, timeout=300, env=env)
        if r.returncode == 0:
            break
        err = (r.stdout + r.stderr).strip()[-400:]
    else:
        raise LibError("couldn't make a copy that passes the colour checks: " + err)
    try:
        run_build(nid)
    except LibError:
        save_entries_file(lambda d: d.__setitem__("themes", [x for x in d["themes"] if x["id"] != nid]))
        raise
    new_pid = PREFIX_OURS + nid
    lib["themes"][new_pid] = {"picker": False, "folders": [f["id"] for f in lib["folders"] if f.get("smart") == "ours"],
                              "favourite": False}
    order = [p for p in lib["order"] if p != new_pid]
    order.insert(order.index(pid) + 1 if pid in order else len(order), new_pid)
    lib["order"] = order
    return new_pid


# ------------------------------------------------------------------ Phase 5: new-theme wizard, Aether, export/import
# New theme from a wallpaper = the ktheme flow as a GUI:
#   wizard-analyze PATH  read-only: accent options (ktheme analyze candidates 1-4 + named presets for grey
#                        pictures), the still a video is analysed from, a suggested name
#   wizard-preview JSON  read-only, no state: ktheme derive + lint, exactly what wizard-create would write
#   wizard-create JSON   `ktheme new` (lint-gated) + build.py --only; never applied; picker OFF, in My themes
#     JSON = {"wallpaper", "name", "accent": "1".."4"|preset|"#rrggbb"|null (= auto), "mode", "tint", "vivid"}
# Aether: the state carries aetherAvailable; aether-open starts it detached. What it makes comes in through
# ashlar-aether-bridge (ktheme new --source aether), the manager re-reads the library when it's activated.
WIZARD_PALETTE = ("window", "view", "button", "header", "fg", "fg_inactive", "accent", "accent_fg", "hover", "link",
                  "visited", "negative", "neutral", "positive", "term_bg", "term_fg", "term", "border", "mode")
GREY = 0.012                  # ktheme analyze: below this colourfulness a picture counts as monochrome
NAME_NOISE = {"wallpaper", "wallpapers", "background", "backgrounds", "hd", "4k", "8k", "uhd", "desktop", "wp"}
THEME_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def wizard_still(video):
    """The frame `ktheme new` analyses for a video: the same ffmpeg call (3 s in, full size), so the preview's
    colours are the ones Create gets. Cached by file (path, size, mtime) next to the wallpaper stills."""
    import hashlib
    p = Path(video)
    st = p.stat()
    key = hashlib.sha1(f"{p.resolve()}|{st.st_size}|{st.st_mtime_ns}|kt3".encode()).hexdigest()[:16]
    out = stills_dir() / f"wizard-{key}.jpg"
    if out.is_file() and out.stat().st_size > 0:
        return str(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.jpg")
    for at in ("3", "0"):           # a clip shorter than 3 s: its first frame
        try:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", at, "-i", str(p), "-frames:v", "1", "-q:v", "2",
                            str(tmp)], capture_output=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            break
        if tmp.is_file() and tmp.stat().st_size > 0:
            os.replace(tmp, out)
            return str(out)
    tmp.unlink(missing_ok=True)
    return ""


def nice_name(path):
    """A theme name from a wallpaper file name (same rule as ashlar-aether-bridge)."""
    words = [w for w in re.split(r"[^A-Za-z0-9]+", Path(path).stem) if w]
    keep = [w for w in words if w.lower() not in NAME_NOISE and not re.fullmatch(r"(wp)?\d+|[0-9a-f]{6,}", w.lower())
            and not re.fullmatch(r"\d+x\d+", w.lower())]
    return " ".join(w.capitalize() if w.islower() else w for w in keep[:4]) or "New theme"


def accent_options(an):
    """Candidates 1-N as derive.py turns them into an accent (same lift), and the named presets."""
    ktheme_mod()                    # ktheme's scripts on sys.path
    from colorlib import from_oklch
    from derive import ACCENTS
    cands = []
    for i, c in enumerate(an["candidates"], 1):
        if c.get("neutral"):
            L, C, H = c["L"], c["C"], c["H"]
        else:
            L, C, H = max(c["L"], 0.72 if 50 <= c["H"] <= 110 else 0.60), min(c["C"] * 1.25, 0.20), c["H"]
        cands.append({"spec": str(i), "hex": str(from_oklch(L, C, H)).lower(), "neutral": bool(c.get("neutral")),
                      "picture": str(c.get("hex", "")).lower()})
    presets = [{"spec": k, "hex": str(from_oklch(*v)).lower()} for k, v in ACCENTS.items()]
    return cands, presets


def analysed_image(path):
    """The picture ktheme analyses for a wallpaper (a video: its still)."""
    if not is_video(path):
        return path
    still = wizard_still(path)
    if not still:
        raise LibError("Couldn't read a frame of the video (is ffmpeg installed?).")
    return still


def wizard_analyze(path):
    path = check_file(path, IMAGE_EXT + VIDEO_EXT, "wallpaper")
    image = analysed_image(path)
    km = ktheme_mod()
    try:
        an = km.analyze(image)
    except (SystemExit, Exception) as e:  # noqa: BLE001 - magick missing, unreadable picture
        raise LibError(f"Couldn't analyse the picture: {e}")
    cands, presets = accent_options(an)
    grey = an["colorfulness"] < GREY
    return {"path": path, "video": is_video(path), "image": image, "imageUrl": file_url(image),
            "colorfulness": an["colorfulness"], "grey": grey, "candidates": cands, "presets": presets,
            "name": nice_name(path), "suggested": "1"}


def wizard_spec(raw, need_name=False):
    if not isinstance(raw, dict):
        raise LibError("wizard: expected {wallpaper, name, accent, mode, tint, vivid}")
    s = {"wallpaper": check_file(raw.get("wallpaper"), IMAGE_EXT + VIDEO_EXT, "wallpaper")}
    acc = raw.get("accent")
    acc = None if acc in (None, "", "auto") else str(acc).strip().lower()
    if acc is not None and not SPEC.match(acc):
        raise LibError("accent: a candidate number, a named accent or a colour like #3fa7c4")
    s["accent"] = acc
    for name, allowed, default in (("mode", MODES, "dark"), ("tint", TINTS, "normal"), ("vivid", VIVIDS, "normal")):
        v = raw.get(name) or default
        if v not in allowed:
            raise LibError(f"{name}: one of {', '.join(allowed)}")
        s[name] = v
    s["name"] = clean_name(raw.get("name") or "")
    if need_name and not s["name"]:
        raise LibError("Give the new theme a name.")
    return s


def wizard_preview(raw):
    """-> {spec, palette, lint, effective, canCreate}: what wizard-create writes, nothing written."""
    s = wizard_spec(raw)
    km = ktheme_mod()
    try:
        d = km.derive_theme(wallpaper=analysed_image(s["wallpaper"]), accent=s["accent"], mode=s["mode"],
                            tint=s["tint"], vivid=s["vivid"])
    except SystemExit as e:
        raise LibError(str(e).replace("ERROR: ", ""))
    e = d["entry"]
    return {"spec": s, "palette": {k: e[k] for k in WIZARD_PALETTE if k in e}, "lint": d["lint"],
            "effective": d["effective"], "canCreate": bool(d["lint"]["ok"])}


def read_entries_file():
    f = theme_data_dir() / "themes.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"themes": []}
    except (OSError, ValueError) as e:
        raise LibError(f"{f} can't be read: {e}")


class Undo:
    """Remembers what an import/create is about to change, so a failure part-way can put it all back:
    files get their old bytes (or go, if they were new), new directories are removed."""
    def __init__(self):
        self.saved, self.dirs, self.paths = {}, [], []

    def keep(self, *paths):
        for p in map(Path, paths):
            if p not in self.saved:
                self.saved[p] = p.read_bytes() if p.is_file() else None

    def mkdir(self, path):
        """mkdir -p that records every directory it made."""
        path, missing = Path(path), []
        p = path
        while not p.exists() and p != p.parent:
            missing.append(p)
            p = p.parent
        path.mkdir(parents=True, exist_ok=True)
        self.dirs.extend(reversed(missing))
        return path

    def made(self, path):
        self.paths.append(Path(path))
        return Path(path)

    def rollback(self):
        for p in reversed(self.paths):
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p, ignore_errors=True)
            else:
                p.unlink(missing_ok=True)
        for p, data in self.saved.items():
            if data is None:
                if p.is_dir() and not p.is_symlink():
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    p.unlink(missing_ok=True)
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
        for d in reversed(self.dirs):          # deepest first; only if nothing else landed there meanwhile
            try:
                d.rmdir()
            except OSError:
                pass


def keep_build_outputs(undo, entry, pid):
    """Before build.py runs for a new theme: everything it writes, and the folders it may create."""
    for f in built_files(entry, pid):
        if not f.parent.exists():
            undo.mkdir(f.parent)
        if not f.is_dir():          # absent ones are recorded as absent: a rollback removes what build made there
            undo.keep(f)


def wizard_create(lib, raw, themes):
    s = wizard_spec(raw, need_name=True)
    p = wizard_preview(raw)                   # the same lint gate the preview shows (ktheme new checks again)
    if not p["lint"]["ok"]:
        bad = next(i for i in p["lint"]["items"] if i["level"] == "FAIL")
        raise LibError(f"Not created: {bad['message']}. {bad['fix']}")
    data = read_entries_file()
    undo, tj = Undo(), theme_data_dir() / "themes.json"
    taken = {x["id"] for x in data["themes"]} | {t["id"].rsplit(".", 1)[-1] for t in themes}
    base = re.sub(r"[^a-z0-9]+", "-", s["name"].lower()).strip("-")[:48].strip("-")
    tid = unique(base if THEME_ID.match(base or "") else "theme", taken)
    try:
        undo.mkdir(theme_data_dir())
        undo.mkdir(theme_data_dir() / "previews")
        undo.mkdir(theme_data_dir() / "stills")
        undo.keep(tj, tj.with_suffix(".json.bak"), theme_data_dir() / "previews" / f"{tid}.png",
                  theme_data_dir() / "stills" / f"{tid}.jpg")
        if not tj.is_file():
            tj.write_text('{\n  "themes": []\n}\n', encoding="utf-8")
        cmd = [sys.executable, str(ktheme_py()), "new", "--wallpaper", s["wallpaper"], "--name", s["name"],
               "--id", tid, "--accent", s["accent"] or "auto", "--mode", s["mode"], "--tint", s["tint"],
               "--vivid", s["vivid"]]
        env = dict(os.environ, KTHEME_PROJECT=str(themes_dir()), ASHLAR_THEME_DATA=str(theme_data_dir()))
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600, env=env)
        if r.returncode:
            out = (r.stdout + r.stderr).strip()
            bad = [ln.strip() for ln in out.splitlines() if ln.strip().startswith(("FAIL", "ERROR"))]
            raise LibError("ktheme refused it: " + ("; ".join(bad) if bad else out[-400:]))
        entry = next(x for x in read_entries_file()["themes"] if x["id"] == tid)
        pid = entry.get("package") or PREFIX_OURS + tid
        keep_build_outputs(undo, entry, pid)
        run_build(tid)
        if not (data_home() / "plasma/look-and-feel" / pid / "metadata.json").is_file():
            raise LibError("building the theme failed: no Global Theme package was installed")
    except BaseException:
        undo.rollback()                     # nothing half-made stays behind
        raise
    lib["themes"][pid] = {"picker": False, "folders": [f["id"] for f in lib["folders"] if f.get("smart") == "ours"],
                          "favourite": False}
    lib["order"] = [p for p in lib["order"] if p != pid] + [pid]
    return pid


def aether_command():
    """Aether's executable, or "" if it isn't installed. ASHLAR_AETHER overrides (tests; "" = not installed)."""
    env = os.environ.get("ASHLAR_AETHER")
    if env is not None:
        return env if env and os.access(env, os.X_OK) and Path(env).is_file() else ""
    return shutil.which("aether") or ""


def aether_open():
    """Start Aether detached (its own session, no pipes to us). Through its .desktop file with kioclient when
    there is one, like the Ashlar helper's Launch, so it gets its own app scope; else the binary itself."""
    exe = aether_command()
    if not exe:
        raise LibError("Aether isn't installed.")
    desktop = None
    if os.environ.get("ASHLAR_AETHER") is None:
        desktop = next((d / "applications/aether.desktop" for d in data_dirs()
                        if (d / "applications/aether.desktop").is_file()), None)
    kio = shutil.which("kioclient")
    cmd = [kio, "exec", str(desktop)] if desktop and kio else [exe]
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
    except OSError as e:
        raise LibError(f"Couldn't start Aether: {e}")
    return {"command": Path(cmd[0]).name}


# ---- export / import: one self-contained .ashlartheme file
# A zip (stdlib, random access: the manifest is read and checked before anything is extracted; pictures and
# videos are stored as they are, JSON is deflated):
#   manifest.json  {"format": "ashlar-theme", "version": 1, "created", "folder": {"name"} | null,
#                   "themes": [{"package", "name", "kind": "ashlar"|"third", "family",
#                               "entry": themes.json entry (ashlar; paths blanked) , "entryFiles": {field: key},
#                               "packageDir": "packages/<n>/" + "colourScheme": {"name", "file": key} (third),
#                               "library": {"wallpapers": [{"own"} | {"file": key}, + main/accent/autoAccent],
#                                           "recolour", "wallpaperTimer", "lockImage": key, "alias"}}],
#                   "files": {key: {"path": "files/<key>", "name", "size"}}}
#   files/<key>    every wallpaper/still/lock picture/colour scheme, once each (deduplicated by real path)
#   packages/<n>/  a third-party theme's look-and-feel package, as installed
# Import never overwrites: a clashing id becomes <id>-2 (name " (2)"), wallpapers go to
# ~/.local/share/ashlar/wallpapers/<theme id>/, Ashlar themes are rebuilt with build.py --only. Picker OFF.
# The archive is validated (names, sizes, manifest version, theme data) before anything is written, and a
# failure part-way removes everything the import made.
ARCHIVE_FORMAT, ARCHIVE_VERSION, ARCHIVE_EXT = "ashlar-theme", 1, ".ashlartheme"
MAX_ARCHIVE_BYTES = 64 << 30          # 64 GiB of wallpapers is already absurd
MAX_MEMBERS = 20000
MAX_THEMES = 500
MAX_MANIFEST = 16 << 20
STORED_EXT = IMAGE_EXT + VIDEO_EXT + (".gif", ".avif", ".zip")
FILE_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,150}$")
PACKAGE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,150}$")
SCHEME_ID = re.compile(r"^[A-Za-z0-9]{1,80}$")
COLOUR_SCHEME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,79}$")
PATH_FIELDS = ("wallpaper", "video")   # themes.json fields that name a file


def wallpapers_root():
    return data_home() / "ashlar/wallpapers"


def safe_file_name(name):
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(str(name)).name).strip("._") or "file"
    return name[:100]


class _Bundle:
    """Writes files into the archive once each."""
    def __init__(self, zf):
        self.zf, self.by_path, self.files = zf, {}, {}

    def add(self, path):
        p = Path(path).resolve()
        if str(p) in self.by_path:
            return self.by_path[str(p)]
        key = f"{len(self.files)}-{safe_file_name(p.name)}"
        arc = "files/" + key
        self.zf.write(p, arc, compress_type=zipfile.ZIP_STORED if p.suffix.lower() in STORED_EXT
                      else zipfile.ZIP_DEFLATED)
        self.files[key] = {"path": arc, "name": p.name, "size": p.stat().st_size}
        self.by_path[str(p)] = key
        return key


def package_colour_scheme(pkg_dir):
    return (_ini(Path(pkg_dir) / "contents/defaults").get("[kdeglobals][General]") or {}).get("ColorScheme") or ""


def export_theme(b, n, pid, lib, themes, entries, views, skipped):
    t = next(x for x in themes if x["id"] == pid)
    v = next(x for x in views if x["id"] == pid)
    e, entry = lib["themes"].get(pid) or {}, entries.get(pid)
    item = {"package": pid, "name": v["name"], "kind": "ashlar" if entry is not None else "third", "family": v["family"]}
    if entry is not None:
        ent, files = copy.deepcopy(entry), {}
        for k in PATH_FIELDS:
            if not ent.get(k):
                continue
            p = Path(expand(ent[k]))
            if p.is_file():
                files[k] = b.add(p)
            elif not (k == "wallpaper" and ent.get("video")):   # a video theme's still is made again on build
                raise LibError(f"“{v['name']}” can't be exported: its wallpaper {p.name} is missing.")
            ent[k] = ""                                         # the importer fills in its own paths
        item["entry"], item["entryFiles"] = ent, files
    else:
        pkg = Path(t["path"])
        prefix = f"packages/{n}/"
        for root, dirs, names in os.walk(pkg):
            dirs.sort()
            for fn in sorted(names):
                f = Path(root) / fn
                if f.is_file():
                    b.zf.write(f, prefix + f.relative_to(pkg).as_posix(), compress_type=zipfile.ZIP_STORED
                               if f.suffix.lower() in STORED_EXT else zipfile.ZIP_DEFLATED)
        item["packageDir"] = prefix
        scheme = package_colour_scheme(pkg)
        f = data_home() / "color-schemes" / f"{scheme}.colors"
        if scheme and COLOUR_SCHEME.match(scheme) and f.is_file():
            item["colourScheme"] = {"name": scheme, "file": b.add(f)}
    wl = []
    for w in e.get("wallpapers") or []:
        if not isinstance(w, dict):
            continue
        x = {k: w[k] for k in ("main", "accent", "autoAccent") if k in w}
        if w.get("own"):
            if entry is None:
                continue
            x["own"] = True
        elif w.get("path"):
            p = Path(expand(w["path"]))
            if not p.is_file():
                skipped.append(f"{v['name']}: {p.name} (missing)")
                continue
            x["file"] = b.add(p)
        else:
            continue
        wl.append(x)
    li = {"wallpapers": wl}
    if e.get("recolour"):
        li["recolour"] = True
    if e.get("wallpaperTimer"):
        li["wallpaperTimer"] = e["wallpaperTimer"]
    if e.get("lockImage"):
        p = Path(expand(e["lockImage"]))
        if p.is_file():
            li["lockImage"] = b.add(p)
        else:
            skipped.append(f"{v['name']}: lock screen picture {p.name} (missing)")
    if entry is None and e.get("alias"):
        li["alias"] = e["alias"]
    item["library"] = li
    return item


def cmd_export(lib, target, out, themes, entries, views):
    if target.startswith("folder:"):
        f = need_folder(lib, target[7:])
        pids = [p for p in lib["order"] if f["id"] in ((lib["themes"].get(p) or {}).get("folders") or [])]
        if not pids:
            raise LibError(f"The folder “{f['name']}” is empty: nothing to export.")
        folder = {"name": f["name"]}
    else:
        need(lib, target)
        pids, folder = [target], None
    out = Path(os.path.expanduser(str(out or "")))
    if not out.is_absolute():
        raise LibError("export: needs a full path for the file")
    if out.suffix.lower() != ARCHIVE_EXT:
        out = out.with_name(out.name + ARCHIVE_EXT)
    if not out.parent.is_dir():
        raise LibError(f"export: the folder {out.parent} doesn't exist")
    part = out.with_name(out.name + ".part")
    skipped = []
    try:
        with zipfile.ZipFile(part, "w", allowZip64=True) as zf:
            b = _Bundle(zf)
            items = [export_theme(b, n, pid, lib, themes, entries, views, skipped) for n, pid in enumerate(pids)]
            manifest = {"format": ARCHIVE_FORMAT, "version": ARCHIVE_VERSION, "app": "Ashlar",
                        "created": time.strftime("%Y-%m-%d %H:%M"), "folder": folder, "themes": items,
                        "files": b.files}
            zf.writestr("manifest.json", json.dumps(manifest, indent=1, ensure_ascii=False),
                        compress_type=zipfile.ZIP_DEFLATED)
        os.replace(part, out)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return {"path": str(out), "size": out.stat().st_size, "themes": len(items), "files": len(b.files),
            "skipped": skipped}


def _safe_member(name):
    if not name or "\\" in name or "\x00" in name or name.startswith("/"):
        return False
    parts = name.split("/")
    if parts[-1] == "":            # a directory entry
        parts = parts[:-1]
    return bool(parts) and all(p not in ("", ".", "..") for p in parts) and ":" not in parts[0]


def _bad_strings(v):
    """True if any string in the value has a line break or NUL (they'd inject keys into built config files)."""
    if isinstance(v, str):
        return any(c in v for c in "\n\r\x00")
    if isinstance(v, dict):
        return any(_bad_strings(k) or _bad_strings(x) for k, x in v.items())
    if isinstance(v, list):
        return any(_bad_strings(x) for x in v)
    return False


def read_archive(path):
    """Open and check an .ashlartheme file without writing anything. -> (ZipFile, manifest)."""
    p = Path(os.path.expanduser(str(path or "")))
    if not p.is_absolute() or not p.is_file():
        raise LibError(f"import: {p} doesn't exist")
    bad = LibError(f"{p.name} isn't an Ashlar theme file.")
    if not zipfile.is_zipfile(p):
        raise bad
    zf = zipfile.ZipFile(p)
    try:
        infos = zf.infolist()
        if len(infos) > MAX_MEMBERS:
            raise LibError(f"{p.name} holds too many files ({len(infos)}).")
        members, total = {}, 0
        import stat as _stat
        for i in infos:
            if not _safe_member(i.filename):
                raise LibError(f"{p.name} is unsafe: it has a file named {i.filename!r} (absolute path or “..”).")
            if _stat.S_ISLNK(i.external_attr >> 16):
                raise LibError(f"{p.name} is unsafe: {i.filename} is a link.")
            if i.flag_bits & 0x1:
                raise LibError(f"{p.name} is encrypted.")
            if i.filename in members:
                raise LibError(f"{p.name} is damaged: {i.filename} is in it twice.")
            if i.file_size > (1 << 20) and i.file_size > 200 * max(i.compress_size, 1):
                raise LibError(f"{p.name} is unsafe: {i.filename} unpacks to {i.file_size} bytes.")
            members[i.filename] = i
            total += i.file_size
        if total > MAX_ARCHIVE_BYTES:
            raise LibError(f"{p.name} unpacks to {total >> 30} GiB; that's more than Ashlar imports.")
        free_at = data_home()
        while not free_at.exists() and free_at != free_at.parent:
            free_at = free_at.parent
        if total + (256 << 20) > shutil.disk_usage(free_at).free:
            raise LibError(f"Not enough free disk space to import {p.name} ({total >> 20} MiB).")
        mi = members.get("manifest.json")
        if mi is None or mi.file_size > MAX_MANIFEST:
            raise bad
        try:
            m = json.loads(zf.read(mi).decode("utf-8"))
        except (ValueError, UnicodeDecodeError, zipfile.BadZipFile):
            raise bad
        if not isinstance(m, dict) or m.get("format") != ARCHIVE_FORMAT:
            raise bad
        ver = m.get("version")
        if not isinstance(ver, int) or isinstance(ver, bool) or ver < 1:
            raise bad
        if ver > ARCHIVE_VERSION:
            raise LibError(f"{p.name} was made by a newer Ashlar (format {ver}); update Ashlar to import it.")
        check_manifest(m, members, p.name, zf)
        return zf, m
    except BaseException:
        zf.close()
        raise


def check_manifest(m, members, fname, zf):
    def no(why):
        raise LibError(f"{fname} is damaged: {why}.")
    files = m.get("files")
    if not isinstance(files, dict):
        no("no file list")
    for k, f in files.items():
        if not FILE_KEY.match(k) or not isinstance(f, dict) or f.get("path") != "files/" + k:
            no(f"bad file entry {k!r}")
        if f["path"] not in members or members[f["path"]].file_size != f.get("size"):
            no(f"{k} is missing or the wrong size")
        if not isinstance(f.get("name"), str) or _bad_strings(f["name"]):
            no(f"bad name for {k}")

    def key(v, what):
        if not isinstance(v, str) or v not in files:
            no(f"{what} points at a file that isn't in it")
        return v
    folder = m.get("folder")
    if folder is not None and (not isinstance(folder, dict) or not isinstance(folder.get("name"), str)
                               or _bad_strings(folder["name"])):
        no("bad folder")
    ts = m.get("themes")
    if not isinstance(ts, list) or not 1 <= len(ts) <= MAX_THEMES:
        no("no themes")
    lint_json = None
    for n, it in enumerate(ts):
        if not isinstance(it, dict) or it.get("kind") not in ("ashlar", "third"):
            no(f"theme {n + 1} has no kind")
        if not isinstance(it.get("package"), str) or not PACKAGE_ID.match(it["package"]):
            no(f"theme {n + 1} has a bad package id")
        if not isinstance(it.get("name"), str) or _bad_strings(it["name"]) or len(it["name"]) > 200:
            no(f"theme {n + 1} has a bad name")
        if it["kind"] == "ashlar":
            ent, ef = it.get("entry"), it.get("entryFiles") or {}
            if not isinstance(ent, dict) or not isinstance(ent.get("id"), str) or not THEME_ID.match(ent["id"]):
                no(f"“{it['name']}” has no valid theme data")
            if _bad_strings(ent) or not isinstance(ent.get("name"), str):
                no(f"“{it['name']}” has broken theme data")
            if not isinstance(ef, dict) or any(k not in PATH_FIELDS for k in ef):
                no(f"“{it['name']}” names unknown files")
            for k, v in ef.items():
                key(v, f"“{it['name']}” {k}")
            if ("video" if "video" in ent else "wallpaper") not in ef:     # a video theme's still is optional
                no(f"“{it['name']}” has no wallpaper")
            for k, rx in (("scheme", SCHEME_ID), ("icons", re.compile(r"^[A-Za-z0-9._-]{1,80}$")),
                          ("package", PACKAGE_ID)):
                if k in ent and not (isinstance(ent[k], str) and rx.match(ent[k])):
                    no(f"“{it['name']}” has a bad {k}")
            if ent.get("source") not in (None, "aether"):
                no(f"“{it['name']}” has an unknown source")
            if lint_json is None:
                ktheme_mod()
                from lint import lint_json
            try:
                lj = lint_json(dict(ent, wallpaper=ent.get("wallpaper") or "x"))
            except Exception:  # noqa: BLE001 - wrong types in the colours
                no(f"“{it['name']}” has broken colours")
            if not lj["ok"]:
                bad = next(i for i in lj["items"] if i["level"] == "FAIL")
                raise LibError(f"“{it['name']}” in {fname} fails Ashlar's colour checks: {bad['message']}.")
        else:
            pd = it.get("packageDir")
            if pd != f"packages/{n}/" or pd + "metadata.json" not in members \
                    or not any(x.startswith(pd + "contents/") for x in members):
                no(f"“{it['name']}” has no Global Theme package")
            try:
                meta = json.loads(zf.read(members[pd + "metadata.json"]).decode("utf-8"))
                if not isinstance(meta, dict) or not isinstance(meta.get("KPlugin", {}), dict):
                    raise ValueError
            except (ValueError, UnicodeDecodeError, zipfile.BadZipFile):
                no(f"“{it['name']}” has an unreadable metadata.json")
            cs = it.get("colourScheme")
            if cs is not None and (not isinstance(cs, dict) or not isinstance(cs.get("name"), str)
                                   or not COLOUR_SCHEME.match(cs["name"])):
                no(f"“{it['name']}” has a bad colour scheme")
            if cs is not None:
                key(cs.get("file"), f"“{it['name']}” colour scheme")
        li = it.get("library")
        if not isinstance(li, dict) or not isinstance(li.get("wallpapers", []), list) \
                or len(li.get("wallpapers", [])) > MAX_WALLPAPERS:
            no(f"“{it['name']}” has bad wallpaper data")
        for w in li.get("wallpapers", []):
            if not isinstance(w, dict) or (not w.get("own") and "file" not in w):
                no(f"“{it['name']}” has a bad wallpaper")
            if w.get("own") and it["kind"] != "ashlar":
                no(f"“{it['name']}” has a bad wallpaper")
            if "file" in w:
                key(w["file"], f"“{it['name']}” wallpaper")
                if not files[w["file"]]["name"].lower().endswith(IMAGE_EXT + VIDEO_EXT):
                    no(f"“{it['name']}” has a wallpaper that isn't a picture or video")
            acc = str(w.get("accent") or "").lower()
            if acc not in ("", "auto") and not HEX.match(acc):
                no(f"“{it['name']}” has a bad accent")
            if w.get("autoAccent") and not HEX.match(str(w["autoAccent"]).lower()):
                no(f"“{it['name']}” has a bad accent")
        t = li.get("wallpaperTimer", 0)
        if not isinstance(t, int) or isinstance(t, bool) or not 0 <= t <= MAX_TIMER:
            no(f"“{it['name']}” has a bad timer")
        if li.get("lockImage") is not None:
            key(li["lockImage"], f"“{it['name']}” lock screen picture")
        if li.get("alias") is not None and (not isinstance(li["alias"], str) or _bad_strings(li["alias"])):
            no(f"“{it['name']}” has a bad name")


def cmd_import(lib, path, themes):
    zf, m = read_archive(path)          # everything is checked before anything is written
    with zf:
        return import_into(lib, zf, m, themes)


def numbered(name, k):
    """A name that fits MAX_NAME, with " (k)" when an import had to rename it."""
    name = " ".join(str(name).split())[: MAX_NAME - 6].strip() or "Imported theme"
    return f"{name} ({k})" if k > 1 else name


def tilde(p):
    s, home = str(p), str(Path.home())
    return "~" + s[len(home):] if s.startswith(home + "/") else s


def import_into(lib, zf, m, themes):
    files = m["files"]
    data_file = theme_data_dir() / "themes.json"
    orig = data_file.read_bytes() if data_file.is_file() else None
    data = json.loads(orig) if orig else {"themes": []}
    installed = {t["id"] for t in themes}
    lnf, cs_dir, home = data_home() / "plasma/look-and-feel", data_home() / "color-schemes", data_home()
    ids = {x["id"] for x in data["themes"]}
    taken_schemes = {scheme_of(x).lower() for x in data["themes"]}
    for d, pat in ((cs_dir, "*.colors"), (home / "konsole", "*.colorscheme"), (home / "wallpapers", "*"),
                   (home / "org.kde.syntax-highlighting/themes", "*.theme")):
        taken_schemes |= {x.stem.lower() if x.is_file() else x.name.lower() for x in d.glob(pat)} if d.is_dir() else set()
    undo, extracted, new_entries, results, renamed = Undo(), {}, [], [], []

    def place(k, dest):
        name = safe_file_name(files[k]["name"])
        target, n = dest / name, 2
        while target.exists():
            target, n = dest / f"{Path(name).stem}-{n}{Path(name).suffix}", n + 1
        if k in extracted:
            try:
                os.link(extracted[k], target)          # a video shared by several themes: no second copy
            except OSError:
                shutil.copy2(extracted[k], target)
        else:
            with zf.open(files[k]["path"]) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
            extracted[k] = target
        return target

    def wall_dir(tid):
        return undo.made(undo.mkdir(wallpapers_root() / tid))   # new and ours: the clash checks make sure of that

    def pid_of(ent, tid):
        if ent.get("package"):
            old = ent["package"]
            stem = old[: -len(ent["id"])] if old.endswith(ent["id"]) else old.rsplit(".", 1)[0] + "."
            return stem + tid
        return PREFIX_OURS + tid

    try:
        for n, it in enumerate(m["themes"]):
            li = it["library"]
            if it["kind"] == "ashlar":
                ent = copy.deepcopy(it["entry"])
                old, k = ent["id"], 1
                tid = old

                def clash(i):
                    pid = pid_of(ent, i)
                    return (i in ids or pid in installed or (lnf / pid).exists() or (wallpapers_root() / i).exists()
                            or (theme_data_dir() / "previews" / f"{i}.png").exists())
                while clash(tid):
                    k += 1
                    tid = f"{old}-{k}"
                name = numbered(ent["name"], k)
                pid = pid_of(ent, tid)
                base_s = ent.get("scheme") or scheme_of(ent)
                sch, j = base_s, 1
                while sch.lower() in taken_schemes:
                    j += 1
                    sch = f"{base_s}{j}"
                taken_schemes.add(sch.lower())
                ent.update(id=tid, name=name, scheme=sch)
                if ent.get("package"):
                    ent["package"] = pid
                ids.add(tid)
                dest = wall_dir(tid)
                for field, key in it["entryFiles"].items():
                    ent[field] = tilde(place(key, dest))
                if ent.get("video") and not ent.get("wallpaper"):
                    ent["wallpaper"] = tilde(dest / f"{tid}-still.jpg")     # build.py extracts it there
                new_entries.append(ent)
                fam = "aether" if ent.get("source") == "aether" else "ours"
            else:
                old, k = it["package"], 1
                pid = old
                while pid in installed or (lnf / pid).exists() or (wallpapers_root() / pid).exists():
                    k += 1
                    pid = f"{old}-{k}"
                name = numbered(it["name"], k)
                pdir = undo.made(undo.mkdir(lnf / pid))
                prefix = it["packageDir"]
                for member in zf.namelist():
                    if not member.startswith(prefix) or member.endswith("/"):
                        continue
                    target = pdir / member[len(prefix):]
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(member) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
                meta_f = pdir / "metadata.json"
                meta = json.loads(meta_f.read_text(encoding="utf-8"))
                meta.setdefault("KPlugin", {})["Id"] = pid
                if k > 1:
                    meta["KPlugin"]["Name"] = f"{meta['KPlugin'].get('Name') or old} ({k})"
                meta_f.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                cs = it.get("colourScheme")
                if cs:
                    want = zf.read(files[cs["file"]]["path"])
                    sname, j = cs["name"], 1
                    while (cs_dir / f"{sname}.colors").exists() and (cs_dir / f"{sname}.colors").read_bytes() != want:
                        j += 1
                        sname = f"{cs['name']}{j}"
                    target = cs_dir / f"{sname}.colors"
                    if not target.exists():
                        undo.mkdir(cs_dir)
                        undo.made(target).write_bytes(want)
                    if sname != cs["name"]:        # renamed: the package must point at the new file
                        dfile = pdir / "contents/defaults"
                        if dfile.is_file():
                            txt = dfile.read_text(encoding="utf-8", errors="replace")
                            dfile.write_text(re.sub(r"(?m)^ColorScheme=.*$", f"ColorScheme={sname}", txt),
                                             encoding="utf-8")
                installed.add(pid)
                dest = None
                fam = "other"
            if k > 1:
                renamed.append({"from": it["package"], "to": pid, "name": name})
            le = {"picker": False, "folders": [f["id"] for f in lib["folders"] if f.get("smart") == fam],
                  "favourite": False}
            wl = []
            for w in li.get("wallpapers", []):
                x = {kk: w[kk] for kk in ("main", "accent", "autoAccent") if w.get(kk)}
                if w.get("own"):
                    x["own"] = True
                else:
                    if dest is None:
                        dest = wall_dir(pid)
                    x["path"] = str(place(w["file"], dest))
                if x.get("accent"):
                    x["accent"] = str(x["accent"]).lower()
                wl.append(dict(sorted(x.items(), key=lambda kv: kv[0] not in ("own", "path"))))
            le["wallpapers"] = wl
            if li.get("recolour"):
                le["recolour"] = True
            if li.get("wallpaperTimer"):
                le["wallpaperTimer"] = li["wallpaperTimer"]
            if li.get("lockImage"):
                if dest is None:
                    dest = wall_dir(pid)
                le["lockImage"] = str(place(li["lockImage"], dest))
            if it["kind"] == "third" and li.get("alias"):
                le["alias"] = numbered(li["alias"], k)
            results.append((pid, le))
        if new_entries:
            undo.mkdir(theme_data_dir())
            undo.keep(data_file, data_file.with_suffix(".json.bak"))
            data["themes"] = data["themes"] + new_entries
            if orig is not None:
                shutil.copy2(data_file, data_file.with_suffix(".json.bak"))
            data_file.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            for ent in new_entries:
                pid = ent.get("package") or PREFIX_OURS + ent["id"]
                keep_build_outputs(undo, ent, pid)
                run_build(ent["id"])
                if not (lnf / pid / "metadata.json").is_file():
                    raise LibError(f"building “{ent['name']}” failed: no Global Theme package was installed")
    except BaseException:
        undo.rollback()                       # everything the import made goes; themes.json is as it was
        raise
    fid = ""
    if m.get("folder"):
        names = {f["name"] for f in lib["folders"]}
        fname = numbered(m["folder"]["name"], 1)
        nm, k = fname, 2
        while nm in names:
            nm, k = f"{fname} ({k})", k + 1
        fid = cmd_folder_add(lib, nm)
    for pid, le in results:
        if fid:
            le["folders"].append(fid)
        for w in le["wallpapers"]:            # thumbnails and lock screen for videos (a cache; never fatal)
            if w.get("path") and is_video(w["path"]):
                still = make_still(w["path"])
                if still:
                    w["still"] = still
        lib["themes"][pid] = le
        lib["order"] = [p for p in lib["order"] if p != pid] + [pid]
    return {"themes": [pid for pid, _ in results], "folder": fid, "renamed": renamed}


# ------------------------------------------------------------------ entry point
def colour_json(raw):
    try:
        v = json.loads(raw or "{}")
    except ValueError:
        raise LibError("colours: the data isn't JSON")
    return v if v is not None else {}


def run(argv):
    """-> result dict. Mutations hold the lock; every result carries the fresh state."""
    if not argv:
        raise LibError("missing command")
    cmd, a = argv[0], argv[1:]

    def arg(i):
        if i >= len(a):
            raise LibError(f"{cmd}: missing argument")
        return a[i]

    # read-only and answered without the library state (and without the lock: the wizard's live preview
    # mustn't wait behind a long export or import)
    if cmd == "wizard-analyze":
        return dict(ok=True, analysis=wizard_analyze(arg(0)))
    if cmd == "wizard-preview":
        return dict(ok=True, preview=wizard_preview(colour_json(arg(0))))
    if cmd == "aether-open":
        return dict(ok=True, aether=aether_open())

    extra = {}
    with locked():
        lib, themes, entries = load()
        if cmd == "state":
            pass
        elif cmd == "set":
            cmd_set(lib, arg(0), arg(1), arg(2))
        elif cmd == "rename":
            cmd_rename(lib, arg(0), arg(1), themes, entries)
        elif cmd == "move":
            cmd_move(lib, arg(0), a[1] if len(a) > 1 else "")
        elif cmd == "tag":
            cmd_tag(lib, arg(0), arg(1), arg(2))
        elif cmd == "folder-add":
            extra["folder"] = cmd_folder_add(lib, arg(0))
        elif cmd == "folder-rename":
            cmd_folder_rename(lib, arg(0), arg(1))
        elif cmd == "folder-delete":
            cmd_folder_delete(lib, arg(0))
        elif cmd == "folder-picker":
            cmd_folder_picker(lib, arg(0), arg(1))
        elif cmd == "folder-move":
            cmd_folder_move(lib, arg(0), a[1] if len(a) > 1 else "")
        elif cmd == "duplicate":
            extra["theme"] = cmd_duplicate(lib, arg(0), themes, entries, view(lib, themes, entries)["themes"])
        elif cmd == "aether-links":
            extra["links"] = aether_links(arg(0), entries)
        elif cmd == "delete":
            cmd_delete(lib, arg(0), themes, entries, view(lib, themes, entries)["themes"], "--aether" in a[1:])
        elif cmd == "restore":
            cmd_restore(lib, arg(0), themes)
        elif cmd == "purge":
            cmd_purge(arg(0))
        elif cmd == "apply":
            cmd_apply(arg(0), themes)
        elif cmd == "wallpapers-set":
            cmd_wallpapers_set(lib, arg(0), arg(1), entries)
        elif cmd == "wallpaper-probe":
            extra["probe"] = cmd_wallpaper_probe(arg(0), "--accent" in a[1:])
        elif cmd == "colour-preview":   # no state: the live preview mustn't reload the whole grid each time
            return dict(ok=True, preview=colour_preview(arg(0), entries, colour_json(a[1] if len(a) > 1 else "{}")))
        elif cmd == "colour-save":
            extra["reapplied"] = colour_save(arg(0), entries, colour_json(arg(1)), "--in-place" in a[2:])
        elif cmd == "colour-snapshot":
            extra["created"] = take_snapshot(arg(0), entries)
        elif cmd == "colour-revert":
            extra["reapplied"] = colour_revert(arg(0), entries)
        elif cmd == "colour-copy":
            extra["theme"] = colour_copy(lib, arg(0), themes, entries, view(lib, themes, entries)["themes"])
        elif cmd == "wizard-create":
            extra["theme"] = wizard_create(lib, colour_json(arg(0)), themes)
        elif cmd == "export":
            extra["export"] = cmd_export(lib, arg(0), arg(1), themes, entries, view(lib, themes, entries)["themes"])
        elif cmd == "import":
            extra["imported"] = cmd_import(lib, arg(0), themes)
        else:
            raise LibError(f"unknown command {cmd!r}")
        if cmd not in ("state", "wallpaper-probe", "aether-links", "colour-preview", "export"):
            write_lib(lib)
            lib, themes, entries = load()
        if cmd in ("colour-save", "colour-revert"):     # the editor starts again from what was saved
            extra["preview"] = colour_preview(arg(0), entries)
        if cmd == "wallpapers-set" and arg(0) == current_package():
            refresh_wallpaper()     # the theme in use: show the change now (lock held: no other edit races it)
        return dict(ok=True, state=view(lib, themes, entries), **extra)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    try:
        out = run(argv)
    except LibError as e:
        if argv[0] in ("colour-preview", "wizard-analyze", "wizard-preview", "aether-open"):
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
            return 1
        try:
            lib, themes, entries = load(write=False)
            state = view(lib, themes, entries)
        except Exception:      # noqa: BLE001 - report the original error regardless
            state = None
        out = {"ok": False, "error": str(e), "state": state}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
