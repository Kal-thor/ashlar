"""Palette -> full themes.json entry, using rules measured from five hand-tuned
(Claude Opus) themes. Every number here is a design decision; see
references/design-rules.md for the why.
"""
from colorlib import contrast, ensure_contrast, from_oklch, hue_dist, hue_lerp, oklch

# Named accents for monochrome wallpapers or when the user asks for a colour by name.
# (L, C, H) in OKLCH, tuned for dark themes; light themes darken them automatically.
ACCENTS = {
    "crimson": (0.52, 0.19, 22), "blood": (0.47, 0.15, 28), "rose": (0.62, 0.14, 8),
    "ember": (0.64, 0.17, 38), "amber": (0.76, 0.13, 70), "brass": (0.66, 0.09, 80),
    "gold": (0.80, 0.13, 88), "bone": (0.82, 0.033, 83), "moss": (0.68, 0.10, 130),
    "jade": (0.72, 0.11, 165), "teal": (0.72, 0.09, 200), "mist": (0.73, 0.085, 215),
    "steel": (0.70, 0.05, 245), "azure": (0.68, 0.14, 245), "indigo": (0.60, 0.15, 280),
    "violet": (0.66, 0.14, 305), "sakura": (0.72, 0.11, 355), "ice": (0.86, 0.05, 220),
}

TINT = {"none": 0.0, "soft": 0.5, "normal": 1.0, "strong": 1.6}
VIVID = {"muted": 0.65, "normal": 1.0, "bold": 1.3}


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def build_entry(analysis, *, tid, name, description, wallpaper, accent=None, secondary=None,
                mode="dark", tint="normal", vivid="normal", video=None, still_at=None, bg=None, fg=None):
    """accent / secondary: None = auto, int = candidate number (1-based), "#hex", or preset name.
    bg / fg: None = from the wallpaper, or "#hex". bg gives the surfaces' hue and chroma (x tint) and moves
    the whole lightness ladder so `window` sits at bg's lightness (clamped to the mode's range); fg gives
    the text's hue/chroma/lightness (still pushed to contrast >= 11). Theme Manager colour editor."""
    dark = mode == "dark"
    tk, vk = TINT[tint], VIVID[vivid]
    cands = analysis["candidates"]

    def resolve(spec, default_idx):
        if spec is None:
            spec = default_idx
        if isinstance(spec, str) and spec.isdigit():
            spec = int(spec)
        if isinstance(spec, int):
            c = cands[min(spec, len(cands)) - 1]
            if c.get("neutral"):
                return c["L"], c["C"], c["H"]
            # clustering averages pixels, which dulls them; designers pick the
            # vivid version. Yellows/ambers need extra light or they turn to mud.
            L = max(c["L"], 0.72 if 50 <= c["H"] <= 110 else 0.60)
            return L, min(c["C"] * 1.25, 0.20), c["H"]
        if spec.startswith("#"):
            return oklch(spec)
        if spec in ACCENTS:
            return ACCENTS[spec]
        raise SystemExit(f"unknown colour '{spec}'. Use 1-{len(cands)}, #rrggbb, or one of: {', '.join(ACCENTS)}")

    aL, aC, aH = resolve(accent, 1)
    chromatic = [i + 1 for i, c in enumerate(cands) if not c.get("neutral") and hue_dist(c["H"], aH) > 35]
    if secondary is None:
        secondary = chromatic[0] if chromatic else None
    s2L, s2C, s2H = resolve(secondary, 1) if secondary is not None else (0.70, min(aC, 0.04), hue_lerp(aH, 80, 0.6))
    accent_neutral = aC < 0.045

    # ---------------------------------------------------------- surfaces
    dk, lt = analysis["dark"], analysis["light"]
    w = clamp(dk["C"] / 0.04, 0, 1)                       # how much the dark pixels have a colour of their own
    sHue = hue_lerp(aH, dk["H"], w) if aC > 0.03 else dk["H"]
    sC = clamp(max(dk["C"] * 0.65, 0.006 if aC > 0.06 else dk["C"] * 0.65), 0, 0.055) * tk
    if dark:
        base = {"header": 0.170, "term_bg": 0.175, "view": 0.183, "window": 0.217, "button": 0.262}
        cmul = {"header": 0.95, "term_bg": 0.95, "view": 0.95, "window": 1.0, "button": 1.2}
    else:
        base = {"header": 0.905, "term_bg": 0.985, "view": 0.985, "window": 0.955, "button": 0.972}
        cmul = {"header": 1.3, "term_bg": 0.4, "view": 0.4, "window": 1.0, "button": 0.7}
    if bg:                                                 # explicit background: same ladder, moved to bg
        bL, bC, bH = oklch(bg)
        wL = clamp(bL, 0.13, 0.30) if dark else clamp(bL, 0.90, 0.955)
        base = {k: L - base["window"] + wL for k, L in base.items()}
        sHue = bH if bC >= 0.008 or aC <= 0.03 else aH     # a grey bg has no hue of its own
        sC = clamp(bC, 0, 0.055) * tk
    if not dark:
        sC = min(sC, 0.03)
    surf = {k: from_oklch(L, sC * cmul[k], sHue) for k, L in base.items()}

    # ---------------------------------------------------------- text
    fL = 0.91 if dark else 0.25
    if fg:                                                 # explicit text colour (lightness kept if it suits the mode)
        gL, fC, fH = oklch(fg)
        fC = min(fC, 0.06)
        fL = gL if (gL >= 0.6 if dark else gL <= 0.45) else fL
    elif lt["C"] > 0.01:
        fH, fC = lt["H"], clamp(lt["C"] * 0.45, 0.008, 0.05) * tk
    else:                                                  # grey highlights: borrow warmth from the accent
        fH, fC = aH, 0.014 * tk
    fg_given = bool(fg)
    fg = from_oklch(fL, fC, fH)
    fg = ensure_contrast(fg, surf["window"], 11)
    fi = from_oklch(0.65 if dark else 0.50, fC * 0.6 + 0.008 * tk, hue_lerp(fH, sHue, 0.5))
    fi = ensure_contrast(fi, surf["window"], 4.6)

    # ---------------------------------------------------------- accent family
    if dark:
        aL2 = clamp(aL, 0.50 if aC > 0.15 else 0.60, 0.82)
    else:
        aL2 = clamp(aL, 0.42, 0.58)
    aC2 = min(aC, 0.20)
    acc = from_oklch(aL2, aC2, aH)
    acc = ensure_contrast(acc, surf["window"], 2.8)
    aL2 = oklch(acc)[0]
    light_txt = from_oklch(0.975, min(fC, 0.02), fH)
    dark_txt = from_oklch(0.185, max(min(aC2 * 0.15, 0.03), 0.004), aH)
    use_light = contrast(light_txt, acc) >= contrast(dark_txt, acc)
    for _ in range(30):                                    # selected text must stay readable (>= 4.5)
        accent_fg = light_txt if use_light else dark_txt
        if contrast(accent_fg, acc) >= 4.5:
            break
        aL2 += -0.01 if use_light else 0.01
        acc = from_oklch(aL2, aC2, aH)
    hover = from_oklch(aL2 + (0.07 if dark else -0.06), aC2, aH)
    if accent_neutral:
        link = from_oklch(0.75 if dark else 0.48, 0.09, hue_lerp(aH, 80, 0.3))
    else:
        link = from_oklch((0.80 if aC2 < 0.13 else 0.68) if dark else 0.48, aC2 * (0.75 if aC2 < 0.13 else 0.85), aH)
    link = ensure_contrast(link, surf["view"], 6 if dark else 5)
    visited = from_oklch(0.70 if dark else 0.50, clamp(s2C, 0.03, 0.09), s2H)
    visited = ensure_contrast(visited, surf["view"], 4.5)

    # ---------------------------------------------------------- status colours
    colorful = analysis["colorfulness"]
    stC = (0.065 + min(colorful, 0.035) * 1.2) * vk
    sl = 0.0 if dark else -0.17

    def status(L, C, H):
        if hue_dist(H, aH) < 40 and not accent_neutral:   # harmonise with a nearby accent
            H = hue_lerp(H, aH, 0.3)
        return from_oklch(L + sl, C, H)
    negative = status(0.63, 0.16 * vk, 27)
    neutral = status(0.75, stC + 0.01, 78)
    positive = status(0.72, stC, 135)
    negative, neutral, positive = (ensure_contrast(c, surf["view"], 4.3) for c in (negative, neutral, positive))

    # ---------------------------------------------------------- terminal
    tbg = surf["term_bg"]
    slots = {1: 27, 2: 135, 3: 78, 4: 245, 5: 340, 6: 195}
    hues = {}
    for i, h in slots.items():
        if not accent_neutral and hue_dist(h, aH) < 30:
            h = aH                                          # the accent owns its nearest ANSI slot
        elif not accent_neutral and hue_dist(h, aH) < 60:
            h = hue_lerp(h, aH, 0.35)
        if i == 4 and sC > 0.02:
            h = hue_lerp(h, sHue, 0.3)                      # blue leans to the mood colour
        hues[i] = h
    tC = {1: 0.15 * vk, 2: stC, 3: stC + 0.005, 4: stC * 0.85, 5: stC * 0.9, 6: stC * 0.7}
    tL = ({1: 0.57, 2: 0.69, 3: 0.74, 4: 0.62, 5: 0.60, 6: 0.70} if dark else
          {1: 0.50, 2: 0.50, 3: 0.55, 4: 0.48, 5: 0.48, 6: 0.52})
    normal = [None] * 8
    bright = [None] * 8
    for i in slots:
        normal[i] = ensure_contrast(from_oklch(tL[i], tC[i], hues[i]), tbg, 3.2 if dark else 3.5)
        nL = oklch(normal[i])[0]
        bright[i] = ensure_contrast(from_oklch(nL + (0.10 if dark else -0.08), tC[i] * 0.95, hues[i]), tbg,
                                    4.8 if dark else 4.5)
    if dark:
        normal[0] = from_oklch(0.255, sC * 1.4 + 0.004, sHue)
        normal[7] = from_oklch(0.83, fC * 0.9, fH)
        bright[0] = ensure_contrast(from_oklch(0.47, sC * 0.8 + 0.008, sHue), tbg, 2.6)
        bright[7] = from_oklch(0.955, fC, fH)
    else:
        normal[0] = from_oklch(0.30, sC + 0.01, sHue)
        # light terminals: "white" slots are mid greys (GitHub Light / Catppuccin Latte convention)
        normal[7] = ensure_contrast(from_oklch(0.56, sC * 0.6 + 0.005, sHue), tbg, 3.0)
        bright[0] = from_oklch(0.45, sC + 0.01, sHue)
        bright[7] = from_oklch(0.66, sC * 0.6 + 0.005, sHue)
    term = normal + bright

    entry = {
        "id": tid, "name": name, "description": description, "wallpaper": wallpaper,
        "mode": mode, "icons": "breeze-dark" if dark else "breeze",
        **surf,
        "fg": fg, "fg_inactive": fi, "accent": acc, "accent_fg": accent_fg, "hover": hover,
        "link": link, "visited": visited, "negative": negative, "neutral": neutral, "positive": positive,
        "border": {"a1": hover, "a2": visited if not accent_neutral else from_oklch(0.45, sC + 0.01, sHue),
                   "angle": 45, "alpha": 238,
                   "i": from_oklch(base["button"] + (0.11 if dark else -0.12), sC * 1.3 + 0.005, sHue),
                   "ialpha": 170},
        "term_fg": fg if dark or fg_given else from_oklch(0.25, fC, fH),
        "term": term,
        "_generated_by": "ktheme",
    }
    entry["term_bg"] = tbg
    if video:
        entry["video"] = video
        entry["still_at"] = still_at or 0
    return entry



# ---------------------------------------------------------------------------- editing tuned themes
# Which entry values each editor key feeds. Editing a theme that isn't fully generated (a hand-tuned
# one, or a copy of one) replaces only these, so the rest of its tuning stays. "term.N" is one ANSI
# slot, "border.a1" one border field. bg/tint/mode reshape every surface, so they take everything.
PALETTE = ["window", "view", "button", "header", "term_bg", "fg", "fg_inactive", "accent", "accent_fg", "hover",
           "link", "visited", "negative", "neutral", "positive", "term_fg", "term", "border", "mode", "icons"]
DEPENDS = {
    "bg": PALETTE, "tint": PALETTE, "mode": PALETTE,
    "fg": ["fg", "fg_inactive", "term_fg", "accent_fg", "term.7", "term.15"],
    "accent": ["accent", "accent_fg", "hover", "link", "border.a1"],
    "secondary": ["visited", "border.a2"],
    "vivid": ["negative", "neutral", "positive"] + [f"term.{i}" for i in (1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 14)],
}


def merge_edit(base, derived, changed):
    """base entry with the values that depend on the `changed` editor keys taken from `derived`.
    Keys base has that the rules never make (accent_variants, video, preview_files, notes...) stay."""
    out = {k: (list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v) for k, v in base.items()}
    for key in changed:
        for path in DEPENDS.get(key, []):
            top, _, sub = path.partition(".")
            if top not in derived:
                continue
            if not sub:
                v = derived[top]
                out[top] = list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v
            elif top == "term" and isinstance(out.get("term"), list) and len(out["term"]) == 16:
                out["term"][int(sub)] = derived["term"][int(sub)]
            elif top == "border" and isinstance(out.get("border"), dict):
                out["border"][sub] = derived["border"][sub]
            else:
                out[top] = derived[top]
    return out
