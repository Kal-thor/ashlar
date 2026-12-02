"""Quality gate for a themes.json entry. Every FAIL/WARN names the ktheme.py knob
that fixes it, so a small model never has to hand-edit hex values."""
import re

from colorlib import contrast, delta_e, hue_dist, oklch

KEYS = ["id", "name", "description", "wallpaper", "window", "view", "button", "header", "fg", "fg_inactive",
        "accent", "accent_fg", "hover", "link", "visited", "negative", "neutral", "positive", "term_bg",
        "term_fg", "term", "border"]
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def lint(t):
    """-> (score 0-100, [(level, message)]) ; level in PASS/WARN/FAIL."""
    out = []

    def check(ok, level, msg):
        out.append(("PASS" if ok else level, msg))
        return ok

    missing = [k for k in KEYS if k not in t]
    if not check(not missing, "FAIL", f"required keys present {missing or ''}"):
        return 0, out
    check(bool(re.fullmatch(r"[a-z0-9][a-z0-9-]*", t["id"])), "FAIL", "id is lowercase letters/digits/dashes")
    bad = [k for k in KEYS[4:20] if not HEX.match(str(t[k]))]
    bad += [f"term[{i}]" for i, c in enumerate(t["term"]) if not HEX.match(str(c))]
    if not check(not bad and len(t["term"]) == 16, "FAIL", f"colours are #rrggbb and term has 16 {bad or ''}"):
        return 0, out

    dark = oklch(t["window"])[0] < 0.5
    c = lambda a, b: contrast(t[a], t[b])
    check(c("fg", "window") >= 7, "FAIL", f"text on window contrast {c('fg', 'window'):.1f} >= 7")
    check(c("fg", "view") >= 7, "FAIL", f"text on view contrast {c('fg', 'view'):.1f} >= 7")
    check(c("fg", "button") >= 6, "FAIL", f"text on button contrast {c('fg', 'button'):.1f} >= 6")
    check(c("fg_inactive", "window") >= 4.5, "WARN", f"inactive text contrast {c('fg_inactive', 'window'):.1f} >= 4.5")
    check(c("fg_inactive", "window") >= 3.5, "FAIL", "inactive text readable (>= 3.5)")
    check(c("accent_fg", "accent") >= 4.5, "WARN", f"selected text on accent {c('accent_fg', 'accent'):.1f} >= 4.5")
    check(c("accent_fg", "accent") >= 3.5, "FAIL", "selected text on accent readable (>= 3.5)")
    check(c("accent", "window") >= 2.5, "FAIL",
          f"accent visible on window {c('accent', 'window'):.1f} >= 2.5 (fix: brighter accent / other --accent)")
    check(c("accent", "window") >= 3, "WARN", "accent stands out (>= 3)")
    check(c("link", "view") >= 4.5, "FAIL", f"link contrast {c('link', 'view'):.1f} >= 4.5")
    for k in ("negative", "neutral", "positive", "visited"):
        check(c(k, "view") >= 3.5, "FAIL", f"{k} contrast {c(k, 'view'):.1f} >= 3.5")
    check(c("term_fg", "term_bg") >= 7, "FAIL", f"terminal text contrast {c('term_fg', 'term_bg'):.1f} >= 7")
    for i in list(range(1, 8)):
        check(contrast(t["term"][i], t["term_bg"]) >= 2.8, "FAIL", f"term colour {i} readable "
              f"({contrast(t['term'][i], t['term_bg']):.1f} >= 2.8)")
    for i in range(9, 16 if dark else 15):
        check(contrast(t["term"][i], t["term_bg"]) >= 4.0, "WARN", f"bright term colour {i} "
              f"({contrast(t['term'][i], t['term_bg']):.1f} >= 4)")

    # surface ladder: header/view darkest, window, then button (reversed for light)
    L = {k: oklch(t[k])[0] for k in ("header", "view", "window", "button", "term_bg")}
    if dark:
        check(L["view"] < L["window"] < L["button"], "FAIL", "surface order view < window < button")
        check(L["window"] - L["view"] >= 0.015 and L["button"] - L["window"] >= 0.025, "WARN",
              "surfaces are distinguishable (lightness steps)")
        check(L["window"] <= 0.32, "WARN", "dark theme window is actually dark (L <= 0.32)")
    else:
        check(L["header"] < L["window"] < L["view"], "FAIL", "light surface order header < window < view")
        check(L["window"] >= 0.88, "WARN", "light theme window is actually light (L >= 0.88)")
    for k in ("window", "view", "button"):
        check(oklch(t[k])[1] <= 0.07, "WARN", f"{k} not garishly saturated (chroma {oklch(t[k])[1]:.3f} <= 0.07)"
              " (fix: --tint soft)")

    # semantic hues: red means error everywhere
    hn, hu, hp = oklch(t["negative"])[2], oklch(t["neutral"])[2], oklch(t["positive"])[2]
    check(hue_dist(hn, 27) <= 25, "FAIL", f"negative is red-ish (hue {hn:.0f})")
    check(hue_dist(hu, 78) <= 30, "WARN", f"neutral is amber/yellow (hue {hu:.0f})")
    check(hue_dist(hp, 138) <= 35, "FAIL", f"positive is green-ish (hue {hp:.0f})")
    check(delta_e(t["accent"], t["negative"]) >= 6, "WARN", "accent distinguishable from error red")

    # terminal: six colours must be tellable apart, brights must be brighter
    tt = t["term"]
    close = [(i, j) for i in range(1, 7) for j in range(i + 1, 7) if delta_e(tt[i], tt[j]) < 6]
    check(not close, "WARN", f"ANSI colours 1-6 distinct {close or ''} (fix: --vivid bold)")
    if dark:
        dim = [i for i in range(1, 8) if oklch(tt[i + 8])[0] < oklch(tt[i])[0]]
        check(not dim, "WARN", f"bright colours brighter than normal {dim or ''}")

    weights = {"FAIL": 12, "WARN": 3}
    score = max(0, 100 - sum(weights.get(lv, 0) for lv, _ in out))
    return score, out


# The SKILL.md fix table, per message: (text the message contains, ktheme knob, Theme Manager wording).
FIXES = [
    ("accent visible on window", "different --accent (a lighter or more colourful one)",
     "Pick a lighter or more colourful accent."),
    ("accent stands out", "different --accent (a lighter or more colourful one)",
     "Pick a lighter or more colourful accent."),
    ("ANSI colours 1-6 distinct", "--vivid bold", "Set Vivid to Bold."),
    ("not garishly saturated", "--tint soft", "Set Tint to Soft, or pick a greyer background."),
    ("accent distinguishable from error red", "it is fine (WARN), or pick a non-red accent",
     "Fine as a warning; or pick an accent that isn't red."),
    ("selected text on accent", "different --accent", "Pick a lighter or darker accent."),
    ("text on", "--tint normal --vivid normal with another --accent", "Pick a darker background or a lighter text colour."),
    ("inactive text", "--tint normal --vivid normal with another --accent", "Pick a darker background or a lighter text colour."),
    ("surface", "--tint normal --vivid normal with another --accent", "Pick a different background lightness."),
]
OTHER_FIX = ("try --tint normal --vivid normal with another --accent",
             "Try Tint Normal and Vivid Normal with another accent.")


def fix_for(msg):
    """-> (ktheme hint, Theme Manager hint) for a lint message."""
    for needle, cli, gui in FIXES:
        if needle in msg:
            return cli, gui
    return OTHER_FIX


def lint_json(t):
    """Machine-readable lint for the Theme Manager: {ok, score, fails, warns, items: [{level, message, fix}]}."""
    score, out = lint(t)
    items = [{"level": lv, "message": re.sub(r"\s*\(fix: [^)]*\)", "", m), "fix": fix_for(m)[1] if lv != "PASS" else ""}
             for lv, m in out]
    fails = sum(1 for i in items if i["level"] == "FAIL")
    warns = sum(1 for i in items if i["level"] == "WARN")
    return {"ok": not fails, "score": score, "fails": fails, "warns": warns, "items": items,
            "level": "FAIL" if fails else "WARN" if warns else "PASS"}


def report(t, verbose=False):
    score, out = lint(t)
    fails = [m for lv, m in out if lv == "FAIL"]
    warns = [m for lv, m in out if lv == "WARN"]
    lines = [f"{t.get('id', '?')}: score {score}/100  {'FAIL' if fails else 'PASS'}  "
             f"({len(fails)} fail, {len(warns)} warn, {sum(1 for lv, _ in out if lv == 'PASS')} pass)"]
    lines += [f"  FAIL {m}" for m in fails] + [f"  WARN {m}" for m in warns]
    if verbose:
        lines += [f"  pass {m}" for lv, m in out if lv == "PASS"]
    return not fails, score, "\n".join(lines)
