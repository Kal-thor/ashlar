"""Collect the live Meta shortcuts for the keybind cheat sheet.

Reads every global shortcut straight from KDE's shortcut service (kglobalaccel,
over D-Bus), keeps the ones that use Meta, sorts them into groups and gives
them readable names (the app keys say which app they open).

    python3 ashlar_keys.py        print the cheat sheet as text
    python3 ashlar_keys.py --json print the JSON the cheat sheet window reads
"""
import configparser
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from jeepney import DBusAddress, new_method_call
from jeepney.io.blocking import open_dbus_connection

META, SHIFT, CTRL, ALT, KEYPAD = 0x10000000, 0x02000000, 0x04000000, 0x08000000, 0x20000000
SPECIAL = {
    0x01000000: "Esc", 0x01000001: "Tab", 0x01000002: "Tab", 0x01000003: "Backspace",
    0x01000004: "Return", 0x01000005: "Enter", 0x01000006: "Ins", 0x01000007: "Del",
    0x01000008: "Pause", 0x01000009: "Print", 0x01000010: "Home", 0x01000011: "End",
    0x01000012: "Left", 0x01000013: "Up", 0x01000014: "Right", 0x01000015: "Down",
    0x01000016: "PgUp", 0x01000017: "PgDown", 0x20: "Space",
}


def key_text(code: int) -> str:
    """Qt key code + modifiers -> "Meta+Shift+Return" (KDE's own spelling)."""
    key = code & ~(META | SHIFT | CTRL | ALT | KEYPAD)
    if key in SPECIAL:
        name = SPECIAL[key]
    elif 0x01000030 <= key <= 0x01000052:
        name = f"F{key - 0x01000030 + 1}"
    elif 0x20 < key < 0x7F:
        name = chr(key).upper()
    else:
        return ""  # media keys and the like; not cheat-sheet material
    mods = [m for bit, m in ((META, "Meta"), (CTRL, "Ctrl"), (ALT, "Alt"), (SHIFT, "Shift")) if code & bit]
    return "+".join(mods + [name])


def fetch() -> list[tuple]:
    """[(component, action, friendly name, [keys])] for every bound global shortcut."""
    conn = open_dbus_connection(bus="SESSION")
    try:
        accel = DBusAddress("/kglobalaccel", bus_name="org.kde.kglobalaccel", interface="org.kde.KGlobalAccel")
        paths = conn.send_and_get_reply(new_method_call(accel, "allComponents")).body[0]
        out = []
        for path in paths:
            comp = DBusAddress(path, bus_name="org.kde.kglobalaccel", interface="org.kde.kglobalaccel.Component")
            for info in conn.send_and_get_reply(new_method_call(comp, "allShortcutInfos")).body[0]:
                action, friendly, component = info[0], info[1], info[2]
                keys = [k for k in (key_text(c) for c in info[6]) if k]
                if keys:
                    out.append((component, action, friendly, keys))
        return out
    finally:
        conn.close()


def kwin_setting(group: str, key: str, default: str) -> str:
    out = subprocess.run(["kreadconfig6", "--file", "kwinrc", "--group", group, "--key", key,
                          "--default", default], capture_output=True, text=True).stdout.strip()
    return out or default


def app_name(app_id: str) -> str:
    dirs = [os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))]
    dirs += os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    for d in dirs:
        f = Path(d, "applications", app_id + ".desktop")
        if f.is_file():
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            cp.optionxform = str
            try:
                cp.read(f, encoding="utf-8")
                return cp["Desktop Entry"].get("Name", app_id)
            except (configparser.Error, KeyError, UnicodeDecodeError):
                break
    return app_id


# Same defaults as the scripts (kwin/launch-or-focus, the scratchpad's app pads).
LAUNCH_DEFAULTS = {1: "org.kde.konsole", 2: "chromium", 3: "org.kde.dolphin", 4: "firefox"}
PAD_DEFAULTS = {1: "org.kde.kcalc", 2: "org.kde.plasma-systemmonitor", 3: "org.kde.kwrite", 4: "discord"}

GROUPS = ["Apps", "Scratchpads", "Windows", "Tiling layouts", "Desktops", "System", "Other"]

# (component, action regex, group, label or None for KDE's own name). First match wins.
RULES = [
    ("kwin", r"SmartGapsToggle", "Windows", "Toggle smart gaps"),
    ("kwin", r"JumpLastWindow", "Windows", "Jump to last window"),
    ("kwin", r"ZenToggle", "Windows", "Zen mode (gaps / borders)"),
    ("kwin", r"PinWindow", "Windows", "Pin / unpin window"),
    ("kwin", r"FloatCenter", "Windows", "Centre floating window"),
    ("kwin", r"FloatCycleSize", "Windows", "Floating window: next size"),
    ("kwin", r"FloatCycleSizeBack", "Windows", "Floating window: previous size"),
    ("kwin", r"ResizeMode", "Windows", "Resize mode (arrows/HJKL, Shift bigger, Alt move, Esc done)"),
    ("kwin", r"FloatMove(Left|Right|Up|Down)", "Windows", "Nudge floating window {0}"),
    ("kwin", r"FloatMoveBig(Left|Right|Up|Down)", "Windows", "Nudge floating window far {0}"),
    # half snaps end in a direction word so merge_series folds them into one H/J/K/L row
    ("kwin", r"FloatSnapLeft", "Windows", "Snap floating window to a half Left"),
    ("kwin", r"FloatSnapRight", "Windows", "Snap floating window to a half Right"),
    ("kwin", r"FloatSnapTop", "Windows", "Snap floating window to a half Up"),
    ("kwin", r"FloatSnapBottom", "Windows", "Snap floating window to a half Down"),
    ("kwin", r"FloatSnapTopLeft", "Windows", "Snap floating window: top-left quarter"),
    ("kwin", r"FloatSnapTopRight", "Windows", "Snap floating window: top-right quarter"),
    ("kwin", r"FloatSnapBottomLeft", "Windows", "Snap floating window: bottom-left quarter"),
    ("kwin", r"FloatSnapBottomRight", "Windows", "Snap floating window: bottom-right quarter"),
    ("kwin", r"FullscreenToggle", "Windows", "Fullscreen"),
    ("kwin", r"FillToggle", "Windows", "Fill the screen (no gaps, keeps the panel, stays tiled)"),
    ("kwin", r"Preselect(Left|Right|Up|Down)", "Tiling layouts", "Dwindle: next window opens {0}"),
    ("kwin", r"ScratchpadMonocle", "Tiling layouts", "Monocle (the scratchpad when it's open, else the desktop)"),
    ("kwin", r"KrohnkiteRotatePart", "Tiling layouts", "Dwindle: toggle split direction (togglesplit)"),
    ("kwin", r"SetupPicker", "Desktops", "Saved setups"),
    ("kwin", r"SetupLoad(\d+)", "Desktops", "Load setup {0}"),
    ("kwin", r"ScratchpadFocus(Left|Right|Up|Down)", "Windows", "Focus {0}"),
    ("kwin", r"ScratchpadMove(Left|Right|Up|Down)", "Windows", "Move window {0}"),
    ("kwin", r"Scratchpad(Grow|Shrink)(Width|Height)", "Windows", "{0} {1}"),
    ("kwin", r"ResizeBoth(Grow|Shrink)", "Windows", "{0} window"),
    ("kwin", r"KrohnkiteToggleFloat", "Windows", "Float / tile window"),
    ("kwin", r"KrohnkiteFloatAll", "Windows", "Float / tile all windows"),
    ("kwin", r"Window Close", "Windows", "Close window"),
    ("kwin", r"Window Minimize", "Windows", "Minimize"),
    ("kwin", r"Window Maximize", "Windows", "Maximize"),
    ("kwin", r"RestoreLastMinimized", "Windows", "Restore last minimized"),
    ("kwin", r"Kill Window", "Windows", "Kill a frozen window (click it)"),
    ("kwin", r"Window to (Next|Previous) Screen", "Windows", "Window to {0} screen"),
    ("kwin", r"Switch Window (Left|Right|Up|Down)", "Windows", "Focus nearest window (ignores tiling) {0}"),
    ("kwin", r"Window Fullscreen", "Windows", "Fullscreen"),
    ("kwin", r"Window One Desktop (?:to the )?(Left|Right|Up|Down)", "Desktops", "Move window one desktop {0}"),
    ("kwin", r"Switch One Desktop (?:to the )?(Left|Right|Up|Down)", "Desktops", "Switch one desktop {0}"),
    ("kwin", r"Krohnkite.*", "Tiling layouts", None),
    ("kwin", r"ScratchpadToggle", "Scratchpads", "Scratchpad: open / close"),
    ("kwin", r"ScratchpadSend", "Scratchpads", "Send window to scratchpad / take it back"),
    ("kwin", r"WindowToDesktopFollow\d+", "Desktops", "Move window to desktop N and follow"),
    ("kwin", r"Window to Desktop \d+", "Desktops", "Move window to desktop N"),
    ("kwin", r"Switch to Desktop \d+", "Desktops", "Switch to desktop N"),
    # dynamic-desktops: same actions, but they make the desktop if it doesn't exist yet
    ("kwin", r"DynamicMoveFollow\d+", "Desktops", "Move window to desktop N and follow"),
    ("kwin", r"DynamicMove\d+", "Desktops", "Move window to desktop N"),
    ("kwin", r"DynamicDesktop\d+", "Desktops", "Switch to desktop N (makes it if needed)"),
    ("kwin", r"Grid View|Overview|Show Desktop|Expose.*", "Desktops", None),
    ("kwin", r"ShowCheatSheet", "System", "This cheat sheet"),
    ("kwin", r"PowerMenu", "System", "Power menu: lock, log out, suspend, reboot, shut down"),
    ("kwin", r"ThemePicker", "System", "Theme picker (Global Themes with previews)"),
    ("kwin", r"WallpaperNext", "System", "Next wallpaper of the theme"),
    ("kwin", r"WallpaperPrevious", "System", "Previous wallpaper of the theme"),
    ("kwin", r"view_.*", "System", None),
    ("plasmashell", r"activate task manager entry \d+", "System", "Taskbar entry N"),
    ("keybind-editor.desktop", r"_launch", "System", "Edit keyboard shortcuts"),
    ("org.kde.spectacle.desktop", r".*", "System", None),
    ("ksmserver", r".*", "System", None),
    ("klipper", r".*", "System", None),
    ("plasmashell", r"clipboard_action|show-on-mouse-pos|.*[Cc]lipboard.*", "System", None),
    ("org.kde.plasma.emojier.desktop", r".*", "System", None),
    ("systemsettings.desktop", r".*", "System", None),
]
NUMBERED = re.compile(r"\d+")


def describe(component: str, action: str, friendly: str) -> tuple[str, str]:
    m = re.fullmatch(r"LaunchOrFocus(\d+)", action)
    if component == "kwin" and m:
        n = int(m.group(1))
        app = kwin_setting("Script-ashlar-launch-or-focus", f"App{n}", LAUNCH_DEFAULTS.get(n, ""))
        return "Apps", f"{app_name(app)} (jump to it, again: next window)" if app else ""
    m = re.fullmatch(r"LaunchNew(\d+)", action)
    if component == "kwin" and m:
        n = int(m.group(1))
        app = kwin_setting("Script-ashlar-launch-or-focus", f"App{n}", LAUNCH_DEFAULTS.get(n, ""))
        return "Apps", f"{app_name(app)}: new window" if app else ""
    m = re.fullmatch(r"ScratchpadApp(\d+)", action)
    if component == "kwin" and m:
        n = int(m.group(1))
        app = kwin_setting("Script-ashlar-scratchpad", f"AppPad{n}", PAD_DEFAULTS.get(n, ""))
        return "Scratchpads", f"{app_name(app)} pop-up" if app else ""
    for comp, pattern, group, label in RULES:
        g = re.fullmatch(pattern, action)
        if comp == component and g:
            if label is None:
                label = friendly.removeprefix("Krohnkite: ").removeprefix("Tiling: ")
            return group, label.format(*g.groups())
    if component.endswith(".desktop") and action == "_launch":
        return "Apps", f"{friendly or app_name(component.removesuffix('.desktop'))}: start"
    return "Other", friendly


SHIFTED_DIGITS = set("!@#$%^&*()")
DIRECTIONS = ("Left", "Right", "Up", "Down")


def split_key(key: str) -> tuple[str, str]:
    prefix, _, last = key.rpartition("+")
    if last == "" and key.endswith("++"):
        return key[:-1], "+"
    return (prefix + "+" if prefix else ""), last


def compress(keys: list[str]) -> list[str]:
    """Meta+1..Meta+5 -> "Meta+1–5"; Meta+Left/Right/Up/Down -> "Meta+arrows";
    Meta+H/J/K/L -> "Meta+H/J/K/L". Shifted digits (Meta+!) are KDE's alternate
    spelling of Meta+Shift+1 and are dropped."""
    numbers: dict[str, list[int]] = {}
    fkeys: dict[str, list[int]] = {}
    arrows: dict[str, set] = {}
    vim: dict[str, set] = {}
    plain: list[str] = []
    for key in keys:
        prefix, last = split_key(key)
        if last in SHIFTED_DIGITS:
            continue
        if last.isdigit():
            numbers.setdefault(prefix, []).append(int(last))
        elif re.fullmatch(r"F\d+", last):
            fkeys.setdefault(prefix, []).append(int(last[1:]))
        elif last in DIRECTIONS:
            arrows.setdefault(prefix, set()).add(last)
        elif last in "HJKL" and len(last) == 1:
            vim.setdefault(prefix, set()).add(last)
        else:
            plain.append(key)
    out = []
    for prefix, ns in numbers.items():
        ns = sorted(set(ns))
        out.append(f"{prefix}{ns[0]}–{ns[-1]}" if len(ns) > 1 else f"{prefix}{ns[0]}")
    for prefix, ns in fkeys.items():
        ns = sorted(set(ns))
        out.append(f"{prefix}F{ns[0]}–F{ns[-1]}" if len(ns) > 1 else f"{prefix}F{ns[0]}")
    for prefix, ds in arrows.items():
        out.append(prefix + "arrows" if len(ds) == 4 else "/".join(prefix + d for d in DIRECTIONS if d in ds))
    for prefix, ls in vim.items():
        out.append(prefix + "/".join(l for l in "HJKL" if l in ls) if len(ls) > 1 else prefix + next(iter(ls)))
    return out + plain


def merge_series(rows: list[dict]) -> list[dict]:
    """"Switch to desktop N" x5 -> one row; "Focus Left/Right/Up/Down" -> "Focus"."""
    out, series = [], {}
    for row in rows:
        label = row["label"]
        words = label.rsplit(" ", 1)
        if " N" in label or label.endswith(" N"):
            series.setdefault(label, []).append(row)
        elif len(words) == 2 and words[1] in DIRECTIONS:
            series.setdefault(words[0], []).append(row)
        else:
            out.append(dict(row, keys=compress(row["keys"])))
    for label, items in series.items():
        keys = compress([k for r in items for k in r["keys"]])
        if len(items) == 1 and label in (r["label"].rsplit(" ", 1)[0] for r in items):
            label = items[0]["label"]  # a lone direction keeps its name
        if keys:
            out.append({"label": label, "keys": keys})
    return out


def build(rows: list[tuple] | None = None) -> dict:
    """Cheat-sheet data. rows: fetch() output if the caller already has it (ashlar-doctor)."""
    groups: dict[str, list] = {g: [] for g in GROUPS}
    for component, action, friendly, keys in (fetch() if rows is None else rows):
        meta = [k for k in keys if k.startswith("Meta")]
        if not meta:
            continue
        group, label = describe(component, action, friendly)
        if label:
            groups[group].append({"label": label, "keys": meta})
    result = []
    for name in GROUPS:
        rows = merge_series(groups[name])
        if rows:
            rows.sort(key=lambda r: r["label"].lower())
            result.append({"title": name, "rows": rows})
    return {"groups": result, "conflicts": conflicts(groups)}


def conflicts(groups: dict) -> list[dict]:
    """Keys bound to more than one action (KDE then runs only one of them)."""
    owners: dict[str, list[str]] = {}
    for rows in groups.values():
        for row in rows:
            for key in row["keys"]:
                owners.setdefault(key, []).append(row["label"])
    return [{"key": k, "labels": v} for k, v in sorted(owners.items()) if len(v) > 1]


if __name__ == "__main__":
    data = build()
    if "--json" in sys.argv:
        print(json.dumps(data, indent=1))
    else:
        for c in data["conflicts"]:
            print(f"!! {c['key']} is bound to: {', '.join(c['labels'])}")
        for g in data["groups"]:
            print(f"\n== {g['title']}")
            for r in g["rows"]:
                print(f"  {' / '.join(r['keys']):28} {r['label']}")
