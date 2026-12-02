"""Wallpaper -> colour analysis (pure Python + ImageMagick).

Reads a downscaled copy of the image, clusters the pixels in OKLab (k-means),
and reports what a designer would look at: the dark "mood" colour for surfaces,
the highlight colour for text, and ranked accent candidates.
"""
import math
import random
import subprocess

from colorlib import from_oklch, hexs, hue_dist, rgb_to_oklab


def load_pixels(path, w=120):
    out = subprocess.run(["magick", str(path) + "[0]", "-resize", f"{w}x{w}", "-depth", "8", "rgb:-"],
                         capture_output=True, check=True).stdout
    return [tuple(out[i:i + 3]) for i in range(0, len(out) - 2, 3)]


def kmeans(points, k=12, iters=14, seed=7):
    rnd = random.Random(seed)
    cents = rnd.sample(points, k)
    for _ in range(iters):
        groups = [[] for _ in cents]
        for p in points:
            j = min(range(len(cents)), key=lambda i: (p[0] - cents[i][0]) ** 2 * 2 + (p[1] - cents[i][1]) ** 2
                    + (p[2] - cents[i][2]) ** 2)
            groups[j].append(p)
        cents = [tuple(sum(v[d] for v in g) / len(g) for d in range(3)) if g else cents[i]
                 for i, g in enumerate(groups)]
    return [(c, len(g) / len(points)) for c, g in zip(cents, groups) if g]


def lch(lab):
    L, a, b = lab
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def avg_tint(labs):
    """Mean (L, chroma, hue) of a pixel set; chroma is of the mean a/b vector, so
    mixed hues cancel out (a grey-ish mix gives low chroma, as it should)."""
    if not labs:
        return 0.2, 0.0, 0.0
    n = len(labs)
    L = sum(p[0] for p in labs) / n
    a = sum(p[1] for p in labs) / n
    b = sum(p[2] for p in labs) / n
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def analyze(path, max_candidates=4):
    labs = [rgb_to_oklab(p) for p in load_pixels(path)]
    n = len(labs)
    # surfaces follow the dark half of the picture, text follows the highlights
    by_l = sorted(labs, key=lambda p: p[0])
    dark = by_l[: n * 2 // 5]
    light = by_l[-n // 10:]
    dL, dC, dH = avg_tint(dark)
    lL, lC, lH = avg_tint(light)
    overall_C = sum(math.hypot(p[1], p[2]) for p in labs) / n

    clusters = kmeans(labs)
    cands = []
    for c, wgt in clusters:
        L, C, H = lch(c)
        if wgt < 0.004 or L < 0.25 or C < 0.025:   # greys are not accents
            continue
        # salience: vivid beats big, but a speck is not an accent; mid lightness preferred
        score = C ** 1.4 * (wgt ** 0.35) * (1 - abs(L - 0.62) * 0.8)
        cands.append({"hex": hexs_lab(c), "L": round(L, 3), "C": round(C, 3), "H": round(H, 1),
                      "weight": round(wgt, 4), "score": score})
    # also offer the vivid tail: the most chromatic 1% of pixels, which k-means can
    # average away (small red emblem on a black picture, etc.)
    vivid = sorted(labs, key=lambda p: -math.hypot(p[1], p[2]))[: max(8, n // 100)]
    vL, vC, vH = avg_tint(vivid)
    if vC > 0.06:
        cands.append({"hex": from_oklch(vL, vC, vH), "L": round(vL, 3), "C": round(vC, 3), "H": round(vH, 1),
                      "weight": 0.01, "score": vC ** 1.4 * (0.01 ** 0.35) * (1 - abs(vL - 0.62) * 0.8)})
    cands.sort(key=lambda d: -d["score"])
    picked = []
    for d in cands:  # distinct hues only
        if all(hue_dist(d["H"], p["H"]) > 28 or abs(d["C"] - p["C"]) > 0.08 for p in picked):
            picked.append(d)
    # a neutral "bone/steel" option drawn from the highlights, always last
    picked = picked[: max_candidates - 1]
    picked.append({"hex": from_oklch(max(0.78, lL), min(lC, 0.035), lH), "L": round(max(0.78, lL), 3),
                   "C": round(min(lC, 0.035), 3), "H": round(lH, 1), "weight": 0, "score": 0, "neutral": True})
    for d in picked:
        d.pop("score", None)
    return {
        "dark": {"L": round(dL, 3), "C": round(dC, 4), "H": round(dH, 1)},
        "light": {"L": round(lL, 3), "C": round(lC, 4), "H": round(lH, 1)},
        "colorfulness": round(overall_C, 4),
        "candidates": picked,
    }


def hexs_lab(lab):
    from colorlib import _gam, oklab_to_rgb_raw
    return hexs(tuple(_gam(max(0, min(1, v))) for v in oklab_to_rgb_raw(*lab)))
