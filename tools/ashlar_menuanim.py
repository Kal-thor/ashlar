#!/usr/bin/env python3
"""Menu animation settings for Ashlar's overlay menus (docs/OVERLAY-FADE.md).

The one source of truth is kwinrc [Effect-ashlar_overlay_fade] (the KWin effect that fades the
dim can only read its own group). The helper calls current() on every open and puts the result in
each overlay's JSON as "anim"; tools/overlay/overlayanim.js turns it into the card motion, the
effect turns the same keys into the dim fade. No reload needed: the next open uses new values, the
effect needs `reconfigureEffect ashlar_overlay_fade` (the settings page's Apply does it).

Keys (all optional):
  MenuAnimation       fade | pop | slide | drop | blades | none | custom   (absent = fade at the old
                      FadeInDuration/FadeOutDuration timing, 100 ms)
  MenuSpeed           fast (160 ms) | normal (260, absent) | relaxed (400); the dim takes 0.6x
  CustomDimDuration   ms 0-1000            custom only
  CustomCardStyle     fade | pop | slide | drop | side
  CustomCardDuration  ms 0-1000
  CustomEasing        OutCubic | OutBack | OutQuint | Linear
Plasma's animation speed (kdeglobals [KDE] AnimationDurationFactor; the battery saver sets 0)
scales the card too.

Debug: while $XDG_RUNTIME_DIR/ashlar-menuanim-debug exists, the overlays log one
"MENUANIM ..." line per frame (progress, scale, y, opacity, dim) and the helper appends them to
$XDG_RUNTIME_DIR/ashlar-menuanim.log. ashlar-doctor warns when the flag is left behind.

  ashlar_menuanim.py            print what the next overlay gets (JSON)
"""
import json
import os
import sys

GROUP = "Effect-ashlar_overlay_fade"
KEYS = {"MenuAnimation": "preset", "MenuSpeed": "speed", "CustomDimDuration": "dimDuration",
        "CustomCardStyle": "cardStyle", "CustomCardDuration": "cardDuration", "CustomEasing": "easing",
        "FadeInDuration": "fadeIn", "FadeOutDuration": "fadeOut"}
PRESETS = ("fade", "pop", "slide", "drop", "blades", "none", "custom")
SPEEDS = {"fast": 160, "normal": 260, "relaxed": 400}
CARD_STYLES = ("fade", "pop", "slide", "drop", "side")
EASINGS = ("OutCubic", "OutBack", "OutQuint", "Linear")
DURATION_KEYS = ("CustomDimDuration", "CustomCardDuration", "FadeInDuration", "FadeOutDuration")
MAX_MS = 1000
DEBUG_FLAG = "ashlar-menuanim-debug"
DEBUG_LOG = "ashlar-menuanim.log"


def config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")


def runtime_dir():
    return os.environ.get("XDG_RUNTIME_DIR", "/tmp")


def read_group(name, group):
    """All keys of one plain [group] of a KConfig file, read directly (no kreadconfig6 process on
    the open path). {} when the file or group is missing."""
    want, inside, out = f"[{group}]", False, {}
    try:
        with open(os.path.join(config_home(), name), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                s = line.strip()
                if s.startswith("["):
                    inside = s == want
                elif inside and "=" in s:
                    k, _, v = s.partition("=")
                    out.setdefault(k.strip(), v.strip())
    except OSError:
        pass
    return out


def animation_factor(kde=None):
    kde = read_group("kdeglobals", "KDE") if kde is None else kde
    try:
        f = float(kde.get("AnimationDurationFactor", "1"))
    except ValueError:
        return 1.0
    return min(max(f, 0.0), 10.0) if f == f else 1.0


def debug_on():
    return os.path.exists(os.path.join(runtime_dir(), DEBUG_FLAG))


def anim_data(group, factor, debug=False):
    """The JSON "anim" object from the raw group (strings as written; the QML validates)."""
    d = {KEYS[k]: v for k, v in group.items() if k in KEYS}
    d["factor"] = factor
    if debug:
        d["debug"] = True
    return d


def current():
    return anim_data(read_group("kwinrc", GROUP), animation_factor(), debug_on())


def problems(group):
    """Human-readable problems with the keys (for ashlar-doctor): unknown names, bad durations."""
    out = []
    p = group.get("MenuAnimation")
    if p is not None and p.strip().lower() not in PRESETS:
        out.append(f"MenuAnimation={p!r} is not one of {', '.join(PRESETS)} (Fade is used)")
    s = group.get("MenuSpeed")
    if s is not None and s.strip().lower() not in SPEEDS:
        out.append(f"MenuSpeed={s!r} is not one of {', '.join(SPEEDS)} (Normal is used)")
    c = group.get("CustomCardStyle")
    if c is not None and c.strip().lower() not in CARD_STYLES:
        out.append(f"CustomCardStyle={c!r} is not one of {', '.join(CARD_STYLES)} (Pop is used)")
    e = group.get("CustomEasing")
    if e is not None and e.strip() not in EASINGS:
        out.append(f"CustomEasing={e!r} is not one of {', '.join(EASINGS)} (OutCubic is used)")
    for k in DURATION_KEYS:
        v = group.get(k)
        if v is None:
            continue
        try:
            n = float(v)
            ok = n == n and 0 <= n <= MAX_MS
        except ValueError:
            ok = False
        if not ok:
            out.append(f"{k}={v!r} is not a duration of 0-{MAX_MS} ms")
    return out


def append_debug(line):
    """One overlay stderr line -> the debug log (only MENUANIM lines, only while debugging)."""
    if "MENUANIM " not in line:
        return
    try:
        with open(os.path.join(runtime_dir(), DEBUG_LOG), "a", encoding="utf-8") as f:
            f.write(line.split("MENUANIM ", 1)[1].rstrip("\n") + "\n")
    except OSError:
        pass


def main(argv):
    if argv:
        print(__doc__)
        return 2
    print(json.dumps(current(), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
