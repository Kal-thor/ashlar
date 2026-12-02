#!/usr/bin/env python3
"""ktheme — make KDE Plasma Global Themes from a wallpaper, Opus-quality, by rules.

Commands (run with python3, from anywhere):
  ktheme.py analyze  WALLPAPER                 show accent candidates (numbers 1-4) + swatch image
  ktheme.py options  WALLPAPER [--mode dark]   render one preview per candidate side by side (to pick)
  ktheme.py presets                            list named accents (for grey/monochrome wallpapers)
  ktheme.py new --wallpaper W --name "Name" [--id x] [--accent auto|1-4|NAME|#hex]
                [--secondary ...] [--mode dark|light] [--tint none|soft|normal|strong]
                [--vivid muted|normal|bold] [--description "..."] [--still-at SEC] [--replace]
                                               create the theme entry, lint it, render preview
  ktheme.py derive (--id ID | --wallpaper W) [same knobs as new, plus --bg #hex --fg #hex] [--json]
                                               derive + lint without writing anything (Theme Manager preview)
  ktheme.py lint ID|all [-v]                   quality gate (exit 1 on FAIL)
  ktheme.py preview ID                         re-render preview PNG
  ktheme.py install ID                         build + install the Global Theme, verify files
  ktheme.py apply ID                           switch the desktop to it, verify, screenshot
  ktheme.py list                               all themes in themes.json
  ktheme.py remove ID                          delete a generated theme (entry + installed files)

Code (build.py, ashlar-wallpaper-theme) is the folder above this one (override: KTHEME_PROJECT);
themes.json, stills/ and previews/ live in ASHLAR_THEME_DATA (default ~/.local/share/ashlar/themes).
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from analyze import analyze as _analyze  # noqa: E402
from colorlib import oklch  # noqa: E402
from derive import ACCENTS, build_entry  # noqa: E402
from lint import lint_json, report  # noqa: E402

PROJECT = Path(os.environ.get("KTHEME_PROJECT") or Path(__file__).resolve().parent.parent).expanduser()
DATA = Path(os.environ.get("ASHLAR_THEME_DATA") or (PROJECT if os.environ.get("KTHEME_PROJECT") else
            Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "ashlar" / "themes")).expanduser()
THEMES_JSON = DATA / "themes.json"
SHARE = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
PKG_PREFIX = "io.github.kal_thor.ashlar.wallpapertheme."
# Themes made from Aether get their own prefix: they show in System Settings > Global Theme
# but not in the theme picker's default "ours" preset (which matches PKG_PREFIX only).
SOURCE_PREFIX = {"aether": "io.github.kal_thor.ashlar.aether."}


def pkg_of(t):
    return t.get("package") or PKG_PREFIX + t["id"]
SCRATCH = Path(os.environ.get("TMPDIR", "/tmp")) / "ktheme"
VIDEO_EXT = {".mp4", ".webm", ".mkv", ".mov"}


HEXRE = re.compile(r"^#[0-9a-fA-F]{6}$")


def analyze(path):
    """analyze.analyze(), cached by file (path, size, mtime): it's deterministic and takes ~2 s,
    which the Theme Manager's live preview can't wait for on every colour change."""
    import hashlib
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return _analyze(path)
    key = hashlib.sha1(f"{p.resolve()}|{st.st_size}|{st.st_mtime_ns}|v1".encode()).hexdigest()[:20]
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ktheme/analysis" / f"{key}.json"
    try:
        return json.loads(cache.read_text())
    except (OSError, ValueError):
        pass
    an = _analyze(path)
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps(an))
        tmp.replace(cache)
    except OSError:
        pass
    return an


def die(msg, code=2):
    print("ERROR:", msg)
    sys.exit(code)


def load():
    if not THEMES_JSON.exists():
        die(f"{THEMES_JSON} not found. Set ASHLAR_THEME_DATA to the folder holding themes.json.")
    return json.loads(THEMES_JSON.read_text())


def save(data):
    bak = THEMES_JSON.with_suffix(".json.bak")
    shutil.copy2(THEMES_JSON, bak)
    THEMES_JSON.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def find(data, tid):
    for t in data["themes"]:
        if t["id"] == tid:
            return t
    die(f"no theme '{tid}'. Known: {', '.join(t['id'] for t in data['themes'])}")


def build_mod():
    spec = importlib.util.spec_from_file_location("theme_build", PROJECT / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def scheme_name(name):
    return "".join(w[:1].upper() + w[1:] for w in re.findall(r"[A-Za-z0-9]+", name)) or "Theme"


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def resolve_wallpaper(path, tid, still_at):
    """-> (still image path, video path or None). Videos get a still extracted."""
    p = Path(path).expanduser().resolve()
    if not p.exists():
        die(f"wallpaper not found: {p}")
    if p.suffix.lower() in VIDEO_EXT:
        still = (SCRATCH if tid.startswith("_") else DATA / "stills") / f"{tid}.jpg"
        still.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(still_at or 0), "-i", str(p), "-frames:v", "1",
                        "-q:v", "2", str(still)], check=True)
        return still, p
    return p, None


def swatch(analysis, out):
    parts = []
    for i, c in enumerate(analysis["candidates"], 1):
        label = f"{i}" + (" neutral" if c.get("neutral") else "")
        parts += ["(", "-size", "220x120", f"xc:{c['hex']}", "-gravity", "south", "-fill",
                  "white" if c["L"] < 0.6 else "black", "-pointsize", "22", "-annotate", "+0+10",
                  f"{label} {c['hex']}", ")"]
    subprocess.run(["magick", *parts, "+append", str(out)], check=True)


def tilde(p):
    s = str(p)
    home = str(Path.home())
    return "~" + s[len(home):] if s.startswith(home) else s


# ------------------------------------------------------------------ commands
def cmd_analyze(a):
    still, _ = resolve_wallpaper(a.wallpaper, "_analyze", a.still_at)
    an = analyze(still)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    out = SCRATCH / "candidates.png"
    swatch(an, out)
    mono = an["colorfulness"] < 0.012
    print(f"wallpaper colourfulness {an['colorfulness']} ({'MONOCHROME - pick a preset name' if mono else 'colourful'})")
    for i, c in enumerate(an["candidates"], 1):
        print(f"  {i}: {c['hex']}  L{c['L']} C{c['C']} H{c['H']}{'  (neutral/bone option)' if c.get('neutral') else ''}"
              f"{'  <- auto' if i == 1 else ''}")
    print("swatch:", out)
    if mono:
        print("hint: monochrome picture. Use --accent with a preset name (ktheme.py presets) that fits the subject.")


def cmd_presets(a):
    from colorlib import from_oklch
    for k, (L, C, H) in ACCENTS.items():
        print(f"  {k:8} {from_oklch(L, C, H)}")


def make(a, data, tid, accent, mode, out_png=None):
    still, video = resolve_wallpaper(a.wallpaper, tid, a.still_at)
    an = analyze(still)
    bg, fg = getattr(a, "bg", None), getattr(a, "fg", None)
    entry = build_entry(an, tid=tid, name=a.name or tid, description=a.description or f"Generated from {still.name}",
                        wallpaper=tilde(still), accent=accent, secondary=getattr(a, "secondary", None),
                        mode=mode, tint=a.tint, vivid=a.vivid, video=tilde(video) if video else None,
                        still_at=a.still_at, bg=bg, fg=fg)
    entry["scheme"] = scheme_name(entry["name"])
    if tid.startswith("option-"):
        return entry
    entry["colour_keys"] = {"bg": bg, "fg": fg, "accent": accent, "secondary": getattr(a, "secondary", None),
                                "tint": a.tint, "vivid": a.vivid, "mode": mode}
    return entry


def check_hex(a):
    for k in ("bg", "fg"):
        v = getattr(a, k, None)
        if v is not None and not HEXRE.match(v):
            die(f"--{k} must be a colour like #1a1b26")
        if v:
            setattr(a, k, v.lower())


def cmd_options(a):
    data = load()
    still, _ = resolve_wallpaper(a.wallpaper, "_opt", a.still_at)
    an = analyze(still)
    b = build_mod()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    specs = [str(i) for i in range(1, len(an["candidates"]) + 1)] + list(a.extra or [])
    pngs, results = [], []
    for s in specs:
        a.name = f"Option {s}"
        t = make(a, data, "option-" + slug(s), s, a.mode)
        ok, score, rep = report(t)
        png = SCRATCH / f"option-{a.mode}-{slug(s)}.png"
        b.render_preview(t, png)
        subprocess.run(["magick", str(png), "-resize", "800x500", "-gravity", "north", "-background", "#000",
                        "-splice", "0x44", "-fill", "white", "-pointsize", "28", "-annotate", "+0+6",
                        f"--accent {s}   score {score}", str(png)], check=True)
        pngs.append(str(png))
        results.append((score, ok, s))
        print(f"option {s}: accent {t['accent']} score {score} {'PASS' if ok else 'FAIL'}")
    out = SCRATCH / f"options-{a.mode}.png"
    subprocess.run(["magick", "montage", *pngs, "-tile", "2x", "-geometry", "+6+6", "-background", "#000",
                    str(out)], check=True)
    print("compare image:", out)
    knobs = f" --mode {a.mode}" + (f" --tint {a.tint}" if a.tint != "normal" else "") + \
        (f" --vivid {a.vivid}" if a.vivid != "normal" else "")
    (SCRATCH / "last-options.json").write_text(json.dumps(
        {"wallpaper": str(Path(a.wallpaper).expanduser().resolve()), "mode": a.mode, "tint": a.tint, "vivid": a.vivid}))
    # highest score wins; ties go to the earliest option (most salient wallpaper colour), never the neutral
    passing = [r for r in results if r[1]]
    best = max(passing, key=lambda r: (r[0], -results.index(r)), default=None)
    print("next: show the image to the user and ask which option. Then run ONE of these (edit only NAME):")
    for score, ok, s in results:
        if ok:
            print(f'  {"BEST " if best and s == best[2] else "     "}ktheme new --wallpaper "{a.wallpaper}" '
                  f'--name "NAME" --accent {s}{knobs}')


def cmd_new(a):
    data = load()
    tid = a.id or slug(a.name)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", tid):
        die("id must be lowercase letters, digits and dashes")
    check_hex(a)
    exists = any(t["id"] == tid for t in data["themes"])
    if exists and not a.replace:
        die(f"theme '{tid}' exists. Add --replace to overwrite it, or pick another --id.")
    if exists and not find(data, tid).get("_generated_by") and not a.force:
        die(f"'{tid}' is a hand-tuned theme; refusing to replace it (use a new --id).")
    old = find(data, tid) if exists else {}
    if a.still_at is None:
        a.still_at = old.get("still_at", 3)
    if a.description is None and old.get("description"):
        a.description = old["description"]
    last = SCRATCH / "last-options.json"
    if last.exists():
        lo = json.loads(last.read_text())
        if lo["wallpaper"] == str(Path(a.wallpaper).expanduser().resolve()):
            for k in ("mode", "tint", "vivid"):
                if getattr(a, k) is None:
                    setattr(a, k, lo[k])
                    print(f"{k}: {lo[k]} (taken from your last `options` run for this wallpaper)")
    a.mode, a.tint, a.vivid = a.mode or "dark", a.tint or "normal", a.vivid or "normal"
    print(f"==> MODE: {a.mode.upper()}   tint: {a.tint}   vivid: {a.vivid}")
    entry = make(a, data, tid, a.accent if a.accent != "auto" else None, a.mode)
    others = {t.get("scheme") for t in data["themes"] if t["id"] != tid}
    if entry["scheme"] in others:
        entry["scheme"] += tid.capitalize()
    for k in ("scheme", "package", "source"):   # --replace keeps the files, package id and family it had
        if old.get(k):
            entry[k] = old[k]
    if a.source:
        entry["source"], entry["package"] = a.source, SOURCE_PREFIX[a.source] + tid
    ok, score, rep = report(entry)
    print(rep)
    if not ok and not a.force:
        die("lint failed; nothing written. Try a different --accent or --tint/--vivid, then run again.", 1)
    data["themes"] = [t for t in data["themes"] if t["id"] != tid] + [entry]
    save(data)
    png = DATA / "previews" / f"{tid}.png"
    png.parent.mkdir(exist_ok=True)
    build_mod().render_preview(entry, png)
    print(f"written: {THEMES_JSON} (backup .json.bak)   mode={entry['mode']} accent={entry['accent']}")
    print(f"preview: {png}")
    print(f"next: show the preview, then `ktheme.py install {tid}` and `ktheme.py apply {tid}`")


def derive_theme(*, wallpaper=None, base=None, accent=None, secondary=None, bg=None, fg=None, mode=None,
                 tint="normal", vivid="normal", still_at=None):
    """Derive + lint without writing anything. base = an existing themes.json entry (its wallpaper,
    mode, name and video are used). -> {entry, lint, effective, wallpaper}."""
    base = base or {}
    if wallpaper is None:
        wp = base.get("wallpaper")
        if not wp:
            raise SystemExit("ERROR: no wallpaper (give --wallpaper or a theme with one)")
        still, video = Path(os.path.expanduser(wp)), base.get("video")
        if not still.is_file():
            raise SystemExit(f"ERROR: wallpaper not found: {still}")
    else:
        still, video = resolve_wallpaper(wallpaper, "_derive", still_at if still_at is not None else 3)
        video = tilde(video) if video else None
    for k, v in (("bg", bg), ("fg", fg)):
        if v and not HEXRE.match(v):
            raise SystemExit(f"ERROR: --{k} must be a colour like #1a1b26")
    mode = mode or base.get("mode") or "dark"
    tid = base.get("id") or "preview"
    entry = build_entry(analyze(still), tid=tid, name=base.get("name") or tid,
                        description=base.get("description") or "", wallpaper=base.get("wallpaper") or tilde(still),
                        accent=None if accent in (None, "", "auto") else accent,
                        secondary=None if secondary in (None, "", "auto") else secondary,
                        mode=mode, tint=tint, vivid=vivid, video=video,
                        still_at=base.get("still_at", still_at), bg=(bg or "").lower() or None, fg=(fg or "").lower() or None)
    return {"entry": entry, "lint": lint_json(entry), "wallpaper": str(still),
            "effective": {"bg": entry["window"], "fg": entry["fg"], "accent": entry["accent"],
                          "secondary": entry["visited"]}}


def cmd_derive(a):
    base = find(load(), a.id) if a.id else None
    if not base and not a.wallpaper:
        die("give --id ID or --wallpaper W")
    out = derive_theme(wallpaper=a.wallpaper, base=base, accent=a.accent, secondary=a.secondary, bg=a.bg, fg=a.fg,
                       mode=a.mode, tint=a.tint or "normal", vivid=a.vivid or "normal", still_at=a.still_at)
    if a.json:
        print(json.dumps(out, ensure_ascii=False))
        return
    ok, score, rep = report(out["entry"])
    print(rep)
    print("(nothing written)")
    sys.exit(0 if ok else 1)


def cmd_lint(a):
    data = load()
    ts = data["themes"] if a.id == "all" else [find(data, a.id)]
    bad = 0
    for t in ts:
        ok, score, rep = report(t, a.verbose)
        print(rep)
        bad += not ok
    sys.exit(1 if bad else 0)


def cmd_preview(a):
    t = find(load(), a.id)
    png = DATA / "previews" / f"{a.id}.png"
    build_mod().render_preview(t, png)
    print("preview:", png)


def cmd_install(a):
    t = find(load(), a.id)
    ok, score, rep = report(t)
    print(rep)
    if not ok:
        die("lint FAIL; fix before installing", 1)
    r = subprocess.run([sys.executable, str(PROJECT / "build.py"), "--only", a.id], capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode:
        die("build.py failed:\n" + r.stderr[-2000:], 1)
    name = t.get("scheme") or "Ashlar" + "".join(p.capitalize() for p in t["id"].split("-"))
    pkg = pkg_of(t)
    files = [SHARE / "color-schemes" / f"{name}.colors", SHARE / "konsole" / f"{name}.colorscheme",
             SHARE / "wallpapers" / name / "metadata.json", SHARE / "plasma/look-and-feel" / pkg / "metadata.json",
             SHARE / "plasma/look-and-feel" / pkg / "contents/defaults",
             SHARE / "plasma/look-and-feel" / pkg / "contents/previews/preview.png"]
    missing = [str(f) for f in files if not f.exists()]
    if missing:
        die("missing after build: " + ", ".join(missing), 1)
    lst = subprocess.run(["kpackagetool6", "-t", "Plasma/LookAndFeel", "--list"], capture_output=True, text=True).stdout
    if pkg not in lst:
        die(f"kpackagetool6 does not list {pkg}; metadata.json is invalid", 1)
    print(f"INSTALLED OK: {pkg} (colours {name}); listed by kpackagetool6; {len(files)} files verified")


def cmd_apply(a):
    t = find(load(), a.id)
    pkg = pkg_of(t)
    name = t.get("scheme") or "Ashlar" + "".join(p.capitalize() for p in t["id"].split("-"))
    if not (SHARE / "plasma/look-and-feel" / pkg).exists():
        die(f"not installed; run `ktheme.py install {a.id}` first")
    tool = PROJECT / "ashlar-wallpaper-theme"
    if tool.exists():
        r = subprocess.run([sys.executable, str(tool), "apply", a.id], capture_output=True, text=True, timeout=120)
    else:
        r = subprocess.run(["plasma-apply-lookandfeel", "-a", pkg], capture_output=True, text=True, timeout=120)
    print((r.stdout + r.stderr).strip()[-1500:])
    time.sleep(2)
    rd = lambda f, g, k: subprocess.run(["kreadconfig6", "--file", f, "--group", g, "--key", k],
                                        capture_output=True, text=True).stdout.strip()
    got_pkg, got_scheme = rd("kdeglobals", "KDE", "LookAndFeelPackage"), rd("kdeglobals", "General", "ColorScheme")
    print(f"LookAndFeelPackage={got_pkg}  ColorScheme={got_scheme}")
    SCRATCH.mkdir(parents=True, exist_ok=True)
    shot = SCRATCH / f"applied-{a.id}.png"
    subprocess.run(["spectacle", "-b", "-n", "-f", "-o", str(shot)], capture_output=True, timeout=30)
    if shot.exists():
        print("screenshot:", shot)
    if got_pkg != pkg or got_scheme != name:
        die("theme did not take effect (values above differ)", 1)
    print("APPLIED OK")


def cmd_list(a):
    for t in load()["themes"]:
        tag = t.get("source") or ("generated" if t.get("_generated_by") else "hand-tuned")
        print(f"  {t['id']:14} {t['name']:28} {tag:10} {t.get('mode', 'dark'):5} accent {t['accent']}")


def cmd_remove(a):
    data = load()
    t = find(data, a.id)
    if not t.get("_generated_by") and not a.force:
        die("refusing to remove a hand-tuned theme")
    name, pkg = t.get("scheme"), pkg_of(t)
    for p in [SHARE / "plasma/look-and-feel" / pkg, SHARE / "wallpapers" / name]:
        shutil.rmtree(p, ignore_errors=True)
    for p in [SHARE / "color-schemes" / f"{name}.colors", SHARE / "konsole" / f"{name}.colorscheme",
              SHARE / "org.kde.syntax-highlighting/themes" / f"{name.lower()}.theme",
              DATA / "previews" / f"{a.id}.png"]:
        p.unlink(missing_ok=True)
    data["themes"] = [x for x in data["themes"] if x["id"] != a.id]
    save(data)
    print(f"removed {a.id}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("analyze"); s.add_argument("wallpaper"); s.add_argument("--still-at", type=float, default=3)
    s.set_defaults(f=cmd_analyze)
    sub.add_parser("presets").set_defaults(f=cmd_presets)
    for nm, fn in (("options", cmd_options), ("new", cmd_new)):
        s = sub.add_parser(nm)
        if nm == "options":
            s.add_argument("wallpaper")
            s.add_argument("--extra", nargs="*", help="also render these accents (preset names or #hex)")
        else:
            s.add_argument("--wallpaper", required=True)
            s.add_argument("--name", required=True)
            s.add_argument("--id")
            s.add_argument("--accent", default="auto")
            s.add_argument("--secondary")
            s.add_argument("--description")
            s.add_argument("--replace", action="store_true")
            s.add_argument("--force", action="store_true")
            s.add_argument("--source", choices=sorted(SOURCE_PREFIX), help="tag + package prefix (aether bridge)")
            s.add_argument("--bg", help="background colour #hex (default: from the wallpaper)")
            s.add_argument("--fg", help="text colour #hex (default: from the wallpaper)")
        d = (None, None, None) if nm == "new" else ("dark", "normal", "normal")
        s.add_argument("--mode", choices=["dark", "light"], default=d[0])
        s.add_argument("--tint", choices=["none", "soft", "normal", "strong"], default=d[1])
        s.add_argument("--vivid", choices=["muted", "normal", "bold"], default=d[2])
        s.add_argument("--still-at", type=float, default=None if nm == "new" else 3)
        s.set_defaults(f=fn, name=None, description=None, secondary=None, bg=None, fg=None)
    s = sub.add_parser("derive")
    s.add_argument("--id")
    s.add_argument("--wallpaper")
    for k in ("accent", "secondary", "bg", "fg"):
        s.add_argument("--" + k)
    s.add_argument("--mode", choices=["dark", "light"])
    s.add_argument("--tint", choices=["none", "soft", "normal", "strong"], default="normal")
    s.add_argument("--vivid", choices=["muted", "normal", "bold"], default="normal")
    s.add_argument("--still-at", type=float)
    s.add_argument("--json", action="store_true")
    s.set_defaults(f=cmd_derive)
    s = sub.add_parser("lint"); s.add_argument("id"); s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(f=cmd_lint)
    for nm, fn in (("preview", cmd_preview), ("install", cmd_install), ("apply", cmd_apply)):
        s = sub.add_parser(nm); s.add_argument("id"); s.set_defaults(f=fn)
    sub.add_parser("list").set_defaults(f=cmd_list)
    s = sub.add_parser("remove"); s.add_argument("id"); s.add_argument("--force", action="store_true")
    s.set_defaults(f=cmd_remove)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
