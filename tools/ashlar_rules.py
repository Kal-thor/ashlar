#!/usr/bin/env -S ${HOME}/.local/share/ashlar/venv/bin/python
"""Per-app rules and saved setups for the Ashlar Plasma setup.

The settings page keeps the rules as one JSON list in kwinrc
[Script-ashlar-app-rules] RuleList. `apply` turns each rule into the place that can
actually do it:

  KDE window rules (kwinrulesrc, groups "ashlar-*", also on KDE's own
  Window Rules page): open maximized, all desktops, always on top, opacity,
  no title bar.
  Krohnkite float rules (floatConfig, and the scratchpad's copy FloatRules):
  float / tile, between "# ashlar-app-rules" markers after your own rules.
  Rounded-corners Exclusions: no focus border.
  The app-rules KWin script ([Script-ashlar-app-rules] Rules): open on desktop N
  (KDE rules pin a desktop by an id that dynamic desktops don't keep) and
  centred at a size.
  The scratchpad ([Script-ashlar-scratchpad] PadRules, AppPadN): open in a pad.

Saved setups live in [Script-ashlar-app-rules] Setups (JSON) and are loaded by the
app-rules script (picker on Meta+O, or the "Setups: Load setup N" actions).

    ashlar_rules.py apply          rules -> everywhere, then KWin reconfigure
    ashlar_rules.py snapshot       what's open now, as setup JSON
    ashlar_rules.py save NAME      save what's open now as a setup
"""
import json
import re
import subprocess
import sys
from pathlib import Path

PREFIX = "ashlar-"
BLOCK_BEGIN = "# ashlar-app-rules (made by the settings page; edit rules there)"
BLOCK_END = "# ashlar-app-rules end"
APP_PAD_SLOTS = 6
SCRIPT = "Script-ashlar-app-rules"
STATE = Path.home() / ".local/state/ashlar/desktop-memory.conf"
SKIP = ["kcm_", "org.kde.spectacle", "spectacle", "org.kde.krunner", "krunner", "org.kde.kdialog", "kdialog",
        "org.kde.polkit-kde-authentication-agent-1", "xdg-desktop-portal-kde",
        "org.freedesktop.impl.portal.desktop.kde", "org.kde.plasmashell", "plasmashell", "kwin_wayland",
        "org.qt-project.qml"]

# KWin Rules enums: SetRule Apply=3 (initially), Force=2; StringMatch Exact=1. NET::NormalMask=1.
APPLY, FORCE, EXACT, NORMAL_WINDOWS = 3, 2, 1, 1


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "rule"


def _on(rule: dict, key: str) -> bool:
    return bool(rule.get(key, False))


def compile_rules(rules: list, app_pads: dict) -> dict:
    """Rule list -> {kwin: {group: {key: value}}, float: [lines], exclusions: [cls],
    script: [...], pads: [...], appPads: {slot: app} newly assigned}."""
    out = {"kwin": {}, "float": [], "exclusions": [], "script": [], "pads": [], "appPads": {}, "ruledClasses": []}
    pads = {int(k): v for k, v in app_pads.items()}
    for r in rules:
        if not r.get("enabled", True) or not r.get("cls"):
            continue
        cls, app = r["cls"], r.get("app", "")
        pad = r.get("pad", "none")
        if pad in ("main", "own"):
            target = "main"
            if pad == "own":
                slot = next((s for s, a in pads.items() if a and a == app), None)
                if slot is None:
                    slot = next((s for s in range(1, APP_PAD_SLOTS + 1) if not pads.get(s)), None)
                    if slot is not None:
                        pads[slot] = app
                        out["appPads"][slot] = app
                target = slot if slot is not None else "main"
            out["pads"].append({"app": app, "cls": cls, "pad": target})
        else:
            desktop = int(r.get("desktop", 0) or 0)
            centered = r.get("open") == "centered"
            if desktop > 0 or centered:
                out["script"].append({"app": app, "cls": cls, "desktop": max(desktop, 0),
                                      "sizePercent": int(r.get("sizePercent", 60)) if centered else 0})
            tiling = r.get("tiling", "default")
            # Krohnkite puts tiled windows on the bottom layer, so on-top means floating.
            if tiling == "float" or centered or _on(r, "above"):
                out["float"].append(f"{cls}:")
            elif tiling == "tile":
                out["float"].append(f"{cls}:f=false")

        g = {}
        if pad == "none" and r.get("open") == "maximized":
            g.update(maximizehoriz="true", maximizehorizrule=APPLY, maximizevert="true", maximizevertrule=APPLY)
        if pad == "none" and int(r.get("desktop", 0) or 0) == -1:
            g.update(desktops="", desktopsrule=APPLY)
        if _on(r, "above"):
            g.update(above="true", aboverule=FORCE)  # Krohnkite's float commit would clear it
        for key, kde in (("opacityActive", "opacityactive"), ("opacityInactive", "opacityinactive")):
            value = int(r.get(key, 100) or 100)
            if value < 100:
                g[kde], g[kde + "rule"] = value, FORCE
        if _on(r, "noTitleBar"):
            g.update(noborder="true", noborderrule=FORCE)
        if g:
            gid, n = PREFIX + _slug(r.get("name") or cls), 2
            while gid in out["kwin"]:
                gid, n = f"{PREFIX}{_slug(r.get('name') or cls)}-{n}", n + 1
            out["kwin"][gid] = {"Description": "Ashlar: " + (r.get("name") or cls), "wmclass": cls,
                                "wmclassmatch": EXACT, "wmclasscomplete": "false", "types": NORMAL_WINDOWS, **g}
        if _on(r, "noFocusBorder"):
            out["exclusions"].append(cls)
    # Float memory never overrides an app with a rule (kwinrc [Script-ashlar-float-memory]).
    out["ruledClasses"] = sorted({x.lower() for r in rules if r.get("enabled", True) and r.get("cls")
                                  for x in (r["cls"], r.get("app", "")) if x})
    return out


def merge_float_block(text: str, lines: list) -> str:
    """Our lines go after the user's own rules (Krohnkite uses the first match)."""
    kept, inside = [], False
    for line in text.split("\n"):
        if line == BLOCK_BEGIN:
            inside = True
        elif line == BLOCK_END:
            inside = False
        elif not inside:
            kept.append(line)
    while kept and kept[-1] == "":
        kept.pop()
    if lines:
        kept += [BLOCK_BEGIN, *lines, BLOCK_END]
    return "\n".join(kept)


def merge_exclusions(current: list, ours_before: list, ours_now: list) -> list:
    mine = [c for c in current if c and c not in ours_before]
    return mine + [c for c in ours_now if c not in mine]


def _parse_groups(text: str) -> list:
    """[(name or None for the preamble, [lines])] in file order."""
    groups, name, lines = [], None, []
    for line in text.splitlines():
        m = re.fullmatch(r"\[(.*)\]", line.strip())
        if m:
            groups.append((name, lines))
            name, lines = m.group(1), []
        else:
            lines.append(line)
    groups.append((name, lines))
    return groups


def merge_kwinrules(text: str, ours: dict) -> str:
    """kwinrulesrc with our (ashlar-*) groups replaced; the user's kept as they are."""
    order, keep = [], []
    for name, lines in _parse_groups(text):
        if name is None or name.startswith(PREFIX):
            continue
        if name == "General":
            for line in lines:
                if line.startswith("rules="):
                    order = [x for x in line[6:].split(",") if x and not x.startswith(PREFIX)]
            continue
        while lines and lines[-1].strip() == "":
            lines = lines[:-1]
        keep.append((name, lines))
    order = [x for x in order if any(n == x for n, _ in keep)] + list(ours)
    parts = [f"[General]\ncount={len(order)}\nrules={','.join(order)}\n"]
    for name, lines in keep:
        parts.append(f"[{name}]\n" + "".join(line + "\n" for line in lines))
    for name, keys in ours.items():
        parts.append(f"[{name}]\n" + "".join(f"{k}={v}\n" for k, v in keys.items()))
    return "\n".join(parts)


def snapshot(records: list, resolve) -> list:
    """Desktop-memory window records -> [{app, cls, desktop (1-based), count}], by desktop."""
    counts, info = {}, {}
    for w in records:
        cls = w.get("cls") or ""
        if w.get("closedAt") or w.get("all") or not cls or any(cls.startswith(s) for s in SKIP):
            continue
        app = resolve(w.get("app", ""), cls)
        if not app:
            continue
        key = (int(w.get("index", 0)) + 1, app)
        counts[key] = counts.get(key, 0) + 1
        info[key] = cls
    keys = list(counts)
    return [{"app": app, "cls": info[(d, app)], "desktop": d, "count": counts[(d, app)]}
            for d, app in sorted(keys, key=lambda k: (k[0], keys.index(k)))]


def save_setup(setups: list, name: str, apps: list) -> list:
    name = name.strip()
    out, replaced = [], False
    for s in setups:
        if s.get("name", "").lower() == name.lower():
            out.append({"name": s["name"], "apps": apps})
            replaced = True
        else:
            out.append(s)
    if not replaced:
        if len(out) >= 20:
            raise ValueError("A maximum of 20 setups can be saved; remove one or replace an existing name.")
        out.append({"name": name, "apps": apps})
    return out


# ---- I/O ------------------------------------------------------------------

def kread(file: str, group: str, key: str, default: str = "") -> str:
    return subprocess.run(["kreadconfig6", "--file", file, "--group", group, "--key", key, "--default", default],
                          capture_output=True, text=True).stdout.rstrip("\n")


def kwrite(file: str, group: str, key: str, value: str) -> None:
    subprocess.run(["kwriteconfig6", "--file", file, "--group", group, "--key", key, value], check=True)


def _json(text: str, default):
    try:
        return json.loads(text) if text else default
    except ValueError:
        return default


def reconfigure() -> None:
    subprocess.run(["qdbus6", "org.kde.KWin", "/KWin", "org.kde.KWin.reconfigure"], capture_output=True)


def apply() -> dict:
    rules = _json(kread("kwinrc", SCRIPT, "RuleList", "[]"), [])
    pads = {s: kread("kwinrc", "Script-ashlar-scratchpad", f"AppPad{s}", "__default__") for s in range(1, APP_PAD_SLOTS + 1)}
    # Slots 1-4 have defaults inside the scratchpad script (calculator, monitor, KWrite, Discord).
    defaults = {1: "org.kde.kcalc", 2: "org.kde.plasma-systemmonitor", 3: "org.kde.kwrite", 4: "discord"}
    pads = {s: (defaults.get(s, "") if v == "__default__" else v) for s, v in pads.items()}
    out = compile_rules(rules, pads)

    path = Path.home() / ".config/kwinrulesrc"
    path.write_text(merge_kwinrules(path.read_text() if path.exists() else "", out["kwin"]))
    float_text = merge_float_block(kread("kwinrc", "Script-krohnkite", "floatConfig"), out["float"])
    kwrite("kwinrc", "Script-krohnkite", "floatConfig", float_text)
    kwrite("kwinrc", "Script-ashlar-scratchpad", "FloatRules", float_text)
    kwrite("kwinrc", "Script-ashlar-float-memory", "FloatRules", float_text)
    kwrite("kwinrc", "Script-ashlar-float-memory", "RuledClasses", json.dumps(out["ruledClasses"]))
    current = [x for x in kread("kwinrc", "Round-Corners", "Exclusions").split(",") if x]
    before = _json(kread("kwinrc", SCRIPT, "ManagedExclusions", "[]"), [])
    kwrite("kwinrc", "Round-Corners", "Exclusions", ",".join(merge_exclusions(current, before, out["exclusions"])))
    kwrite("kwinrc", SCRIPT, "ManagedExclusions", json.dumps(out["exclusions"]))
    kwrite("kwinrc", SCRIPT, "Rules", json.dumps(out["script"]))
    kwrite("kwinrc", "Script-ashlar-scratchpad", "PadRules", json.dumps(out["pads"]))
    for slot, app in out["appPads"].items():
        kwrite("kwinrc", "Script-ashlar-scratchpad", f"AppPad{slot}", app)
    reconfigure()
    subprocess.run(["qdbus6", "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.reconfigureEffect",
                    "kwin4_effect_shapecorners"], capture_output=True)
    return out


def window_records() -> list:
    try:
        m = re.search(r"^windows=(.*)$", STATE.read_text(encoding="utf-8"), re.M)
        return json.loads(json.loads(m.group(1))) if m else []
    except (OSError, ValueError, TypeError):
        return []


def resolver():
    """app/class -> .desktop id, using the reopen tool's launcher matching."""
    import importlib.util
    from importlib.machinery import SourceFileLoader
    path = str(Path(__file__).resolve().parent / "ashlar-reopen")
    loader = SourceFileLoader("ashlar_reopen", path)
    spec = importlib.util.spec_from_loader("ashlar_reopen", loader)
    reopen = importlib.util.module_from_spec(spec)
    loader.exec_module(reopen)
    files = reopen.desktop_files()

    def resolve(app, cls):
        f = reopen.resolve(app, cls, files)
        return f.name[:-len(".desktop")] if f else None
    return resolve


def main(argv: list) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "apply":
        out = apply()
        print(f"applied: {len(out['kwin'])} KDE rules, {len(out['float'])} float/tile, "
              f"{len(out['script'])} desktop/size, {len(out['pads'])} scratchpad, {len(out['exclusions'])} no-border")
    elif cmd == "snapshot":
        print(json.dumps(snapshot(window_records(), resolver()), indent=1))
    elif cmd == "save" and len(argv) > 2 and argv[2].strip():
        apps = snapshot(window_records(), resolver())
        try:
            setups = save_setup(_json(kread("kwinrc", SCRIPT, "Setups", "[]"), []), argv[2], apps)
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 1
        kwrite("kwinrc", SCRIPT, "Setups", json.dumps(setups))
        reconfigure()
        print(f"saved '{argv[2].strip()}': {sum(a['count'] for a in apps)} windows")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
