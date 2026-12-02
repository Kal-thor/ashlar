#!/usr/bin/env python3
"""Zen mode (Meta+Z): no gaps and no focus border / rounded corners.

The KWin script kwin/zen registers the key and asks the D-Bus helper
(tools/ashlar-helper) to do the work, because KWin scripts can't write
config files. This module is that work, plus a small CLI.

What Zen changes, all of it config-only and stock (no Krohnkite code change):

  Gaps     kwinrc [Script-krohnkite] srfDefineCfg      += "hyprzen=..."   (a surface label)
           kwinrc [Script-krohnkite] gapsOverrideConfig += "hyprzen:l=0,r=0,t=0,b=0,e=0"
           Session scope: "hyprzen=" matches every output and desktop.
           Desktop scope: "hyprzen=:Desktop 2,Desktop 4" (Krohnkite matches desktop
           *names*). Our lines go first, so they win over any user override.
           Krohnkite reloads itself on KWin reconfigure (layouts/float state reset!).
  Borders  kwinrc [Round-Corners] ZenDesktops = "*" or desktop ids. Read by our patched
           rounded-corners effect (rounded-corners/animated-gradient.patch); only the
           effect is reconfigured, Krohnkite is not touched.

Settings, kwinrc [Script-ashlar-zen] (Ashlar settings page, Zen section):
  Scope    session (default) | desktop
  Gaps     true    remove gaps
  Gap      0       gap size while in Zen (px), when Gaps is on
  Borders  true    remove the focus border and rounding
  Osd      false   show a short on-screen notice

State: ~/.local/state/ashlar/zen.json keeps the original raw values of every key
it changes and what it wrote. Turning Zen off writes the originals back exactly
(or deletes keys that weren't set). If a key was edited while Zen was on, only our
own lines are removed. Zen does not survive a logout: the first call in a new KWin
session (the script calls Startup when it loads) restores everything.

    ashlar-zen --status | --on | --off | --toggle [--desktop ID]
"""
from __future__ import annotations

import json
import fcntl
from functools import wraps
import os
import subprocess
import sys
from pathlib import Path

LABEL = "hyprzen"
TILER = "Script-krohnkite"
CORNERS = "Round-Corners"
GROUP = "Script-ashlar-zen"
DEFAULTS = {"Scope": "session", "Gaps": True, "Gap": 0, "Borders": True, "Osd": False}
# (group, key) -> how it's managed
KEYS = {(TILER, "srfDefineCfg"): "lines", (TILER, "gapsOverrideConfig"): "lines",
        (CORNERS, "ZenDesktops"): "own"}
# Whole-session compatibility: the currently resident pre-Zen effect understands
# these keys too. No Plugins changes: battery saver remains the sole enable owner.
BORDER_KEYS = ("Size", "InactiveCornerRadius", "OutlineThickness", "InactiveOutlineThickness",
               "SecondOutlineThickness", "InactiveSecondOutlineThickness")
KEYS.update({(CORNERS, key): "own" for key in BORDER_KEYS})
UNSET = "__ashlar_unset__"


def state_path() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(base) / "ashlar/zen.json"


# ---------------------------------------------------------------- config i/o

def read(group: str, key: str, file: str = "kwinrc") -> str | None:
    out = subprocess.run(["kreadconfig6", "--file", file, "--group", group, "--key", key, "--default", UNSET],
                         capture_output=True, text=True).stdout
    out = out[:-1] if out.endswith("\n") else out
    return None if out == UNSET else out


def write(group: str, key: str, value: str | None, file: str = "kwinrc") -> None:
    cmd = ["kwriteconfig6", "--file", file, "--group", group, "--key", key]
    subprocess.run(cmd + (["--delete"] if value is None else [value]), check=True)


def settings() -> dict:
    s = {}
    for key, default in DEFAULTS.items():
        raw = read(GROUP, key)
        if raw is None or raw == "":
            s[key] = default
        elif isinstance(default, bool):
            s[key] = raw.strip().lower() == "true"
        elif isinstance(default, int):
            try:
                s[key] = max(0, min(200, int(raw)))
            except ValueError:
                s[key] = default
        else:
            s[key] = raw.strip().lower()
    if s["Scope"] not in ("session", "desktop"):
        s["Scope"] = "session"
    return s


def kwin_session() -> str:
    """Identity of the running KWin (pid + start time), to spot a new login."""
    if os.environ.get("ASHLAR_ZEN_SESSION"):
        return os.environ["ASHLAR_ZEN_SESSION"]
    out = subprocess.run(["busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                          "org.freedesktop.DBus", "GetConnectionUnixProcessID", "s", "org.kde.KWin"],
                         capture_output=True, text=True).stdout.split()
    if len(out) != 2:
        return ""
    try:
        stat = Path(f"/proc/{out[1]}/stat").read_text()
        return f"{out[1]}:{stat.rsplit(')', 1)[1].split()[19]}"
    except (OSError, IndexError):
        return out[1]


def kwin_call(path: str, iface: str, method: str, *args: str) -> None:
    if os.environ.get("ASHLAR_ZEN_NO_KWIN"):
        return
    subprocess.run(["qdbus6", "org.kde.KWin", path, f"{iface}.{method}", *args], capture_output=True)


def osd(text: str) -> None:
    if os.environ.get("ASHLAR_ZEN_NO_KWIN"):
        return
    subprocess.run(["qdbus6", "org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService.showText",
                    "view-fullscreen", text], capture_output=True)


# ---------------------------------------------------------------- state

def load() -> dict:
    try:
        st = json.loads(state_path().read_text())
        if isinstance(st, dict):
            st.setdefault("all", False)
            st.setdefault("desktops", {})
            st.setdefault("saved", {})
            st.setdefault("written", {})
            return st
    except (OSError, ValueError):
        pass
    return {"session": "", "all": False, "desktops": {}, "saved": {}, "written": {}}


def store(st: dict) -> None:
    p = state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1))
    tmp.replace(p)


def active(st: dict) -> bool:
    return bool(st["all"] or st["desktops"])


# ---------------------------------------------------------------- pure logic

def strip_ours(value: str | None) -> list[str]:
    """User lines of a newline list, without our label's lines."""
    if not value:
        return []
    return [ln for ln in value.split("\n")
            if ln.strip() and not ln.strip().startswith((LABEL + "=", LABEL + ":"))]


def gap_name_ok(name: str) -> bool:
    # Krohnkite splits the definition on ':' and the desktop list on ','.
    return bool(name.strip()) and not any(c in name for c in ':,\n\r') and name == name.strip()


def desired(st: dict, cfg: dict) -> dict:
    """(group,key) -> our own part: a list of lines to prepend, or a value; None = nothing."""
    out: dict = {k: None for k in KEYS}
    if not active(st):
        return out
    if cfg["Gaps"]:
        if st["all"]:
            define = f"{LABEL}="
        else:
            names = sorted({n for n in st["desktops"].values() if gap_name_ok(n)})
            define = f"{LABEL}=:{','.join(names)}" if names else None
        if define:
            g = cfg["Gap"]
            out[(TILER, "srfDefineCfg")] = [define]
            out[(TILER, "gapsOverrideConfig")] = [f"{LABEL}:l={g},r={g},t={g},b={g},e={g}"]
    if cfg["Borders"]:
        out[(CORNERS, "ZenDesktops")] = "*" if st["all"] else ",".join(sorted(st["desktops"]))
        if st["all"]:
            out.update({(CORNERS, key): "0" for key in BORDER_KEYS})
    return out


def compose(kind: str, ours, user_value: str | None) -> str | None:
    if kind == "own":
        return ours
    lines = list(ours) + strip_ours(user_value)
    return "\n".join(lines) if lines else None


# ---------------------------------------------------------------- apply

def apply(st: dict, cfg: dict | None = None) -> dict:
    """Make the config match the state. Returns {'tiler': changed, 'corners': changed}."""
    cfg = cfg or settings()
    want = desired(st, cfg)
    changed = {"tiler": False, "corners": False}
    for (group, key), kind in KEYS.items():
        sk = f"{group}/{key}"
        current = read(group, key)
        ours = want[(group, key)]
        if ours is None:
            if sk not in st["saved"]:
                continue
            original = st["saved"].pop(sk)
            written = st["written"].pop(sk, None)
            if current == written:
                new = original                     # untouched since: exact original back
            elif kind == "lines":
                new = compose(kind, [], current)   # edited meanwhile: drop only our lines
                if new is None and original is not None and not strip_ours(original):
                    new = original                 # keep e.g. an originally empty value
            else:
                new = current                      # never erase an unrelated concurrent edit
        else:
            if sk not in st["saved"]:
                st["saved"][sk] = current
                user = current
            elif current == st["written"].get(sk):
                user = st["saved"][sk]
            else:                                  # edited while Zen was on: that's the new original
                user = current
                st["saved"][sk] = compose(kind, [], current) if kind == "lines" else current
            new = compose(kind, ours, user)
            st["written"][sk] = new
            store(st)                              # journal the original BEFORE changing config
        if new != current:
            write(group, key, new)
            changed["tiler" if group == TILER else "corners"] = True
    if not active(st):
        st["saved"], st["written"] = {}, {}
    return changed


def commit(st: dict, cfg: dict | None = None, notice: str | None = None) -> None:
    cfg = cfg or settings()
    changed = apply(st, cfg)
    store(st)
    if changed["corners"]:
        kwin_call("/Effects", "org.kde.kwin.Effects", "reconfigureEffect", "kwin4_effect_shapecorners")
    if changed["tiler"]:
        kwin_call("/KWin", "org.kde.KWin", "reconfigure")   # Krohnkite reloads its config
    if notice and cfg["Osd"]:
        osd(notice)


def parse_desktops(desktops_json: str) -> dict:
    try:
        names = {d["id"]: d.get("name", "") for d in json.loads(desktops_json or "[]") if d.get("id")}
        # Stock Krohnkite matches names, not ids: refuse ambiguous names rather
        # than accidentally changing an unrelated desktop's gaps.
        return {i: n if list(names.values()).count(n) == 1 else "" for i, n in names.items()}
    except (ValueError, TypeError, AttributeError):
        return {}


def serialized(fn):
    @wraps(fn)
    def locked(*args, **kwargs):
        p = state_path().with_suffix(".lock")
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return fn(*args, **kwargs)
    return locked


@serialized
def toggle_smart_gaps() -> bool:
    """Toggle the stock baseline, independent of Zen's temporary overrides.

    Zen never owns soleWindowNoGaps, so the choice survives turning Zen off.
    Share its lock to avoid racing a Zen config transaction.
    """
    enabled = (read(TILER, "soleWindowNoGaps") or "false").lower() != "true"
    write(TILER, "soleWindowNoGaps", "true" if enabled else "false")
    kwin_call("/KWin", "org.kde.KWin", "reconfigure")
    return enabled


@serialized
def toggle(desktop_id: str = "", desktops_json: str = "") -> bool:
    """Meta+Z. Returns whether Zen is now on (for the current desktop in desktop scope)."""
    cfg = settings()
    st = load()
    st["session"] = kwin_session()
    names = parse_desktops(desktops_json)
    if cfg["Scope"] == "desktop" and desktop_id:
        st["all"] = False
        if desktop_id in st["desktops"]:
            del st["desktops"][desktop_id]
            now = False
        else:
            st["desktops"][desktop_id] = names.get(desktop_id, "")
            now = True
    else:
        st["desktops"] = {}
        st["all"] = not st["all"]
        now = st["all"]
    commit(st, cfg, "Zen mode on" if now else "Zen mode off")
    return now


@serialized
def set_all(on: bool) -> bool:
    st = load()
    st["session"] = kwin_session()
    st["desktops"] = {}
    st["all"] = on
    commit(st)
    return on


@serialized
def sync(desktops_json: str) -> bool:
    """Desktops added/removed/renamed or settings changed: re-derive the config."""
    st = load()
    if not active(st) and not st["saved"]:
        return False
    cfg = settings()
    names = parse_desktops(desktops_json)
    if names:
        st["desktops"] = {i: names[i] for i in st["desktops"] if i in names}
    if cfg["Scope"] == "desktop":
        st["all"] = False
    else:
        st["desktops"] = {}
    commit(st, cfg)
    return active(st)


@serialized
def startup() -> bool:
    """Called when the KWin script loads. Zen doesn't survive a new KWin session."""
    st = load()
    if not active(st) and not st["saved"]:
        return False
    if st.get("session") and st["session"] == kwin_session():
        return active(st)          # only the script was reloaded: keep Zen
    st["all"], st["desktops"] = False, {}
    commit(st)
    return False


def status() -> dict:
    st = load()
    return {"active": active(st), "all": st["all"], "desktops": st["desktops"], "settings": settings()}


def main(argv: list[str]) -> int:
    if "--on" in argv:
        set_all(True)
    elif "--off" in argv:
        set_all(False)
    elif "--toggle" in argv:
        d = argv[argv.index("--desktop") + 1] if "--desktop" in argv else ""
        toggle(d)
    elif "--startup" in argv:
        startup()
    print(json.dumps(status(), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
