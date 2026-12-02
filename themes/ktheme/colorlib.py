"""Pure-Python colour maths for the KDE theme maker (no numpy needed).

OKLCH is used for every decision because equal steps in L look equal to the eye,
which is what makes a palette feel "designed" instead of random.
"""
import math

# ---------------------------------------------------------------- hex / rgb


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def hexs(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in c)


def mix(a, b, t):
    a, b = rgb(a), rgb(b)
    return hexs(tuple(x + (y - x) * t for x, y in zip(a, b)))


# ---------------------------------------------------------------- OKLab / OKLCH


def _lin(c):
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c):
    c = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
    return c * 255


def rgb_to_oklab(c):
    r, g, b = (_lin(v) for v in c)
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l, m, s = (math.copysign(abs(v) ** (1 / 3), v) for v in (l, m, s))
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def oklab_to_rgb_raw(L, a, b):
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    bb = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    return r, g, bb


def oklch(h):
    """hex -> (L 0..1, C 0..~0.37, H degrees)."""
    L, a, b = rgb_to_oklab(rgb(h))
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def from_oklch(L, C, H):
    """(L, C, H) -> hex. Out-of-gamut colours keep L and H and lose chroma
    (binary search), so hues never shift when a colour is too vivid."""
    L = max(0.0, min(1.0, L))
    lo, hi = 0.0, max(0.0, C)
    def ok(c):
        a, b = c * math.cos(math.radians(H)), c * math.sin(math.radians(H))
        return all(-1e-4 <= v <= 1 + 1e-4 for v in oklab_to_rgb_raw(L, a, b))
    if not ok(hi):
        for _ in range(24):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if ok(mid) else (lo, mid)
        C = lo
    a, b = C * math.cos(math.radians(H)), C * math.sin(math.radians(H))
    return hexs(tuple(_gam(max(0, min(1, v))) for v in oklab_to_rgb_raw(L, a, b)))


def delta_e(h1, h2):
    """OKLab distance x100 (roughly: <2 identical, 2-5 close, >10 clearly different)."""
    a, b = rgb_to_oklab(rgb(h1)), rgb_to_oklab(rgb(h2))
    return 100 * math.dist(a, b)


def hue_dist(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def hue_lerp(a, b, t):
    d = ((b - a + 180) % 360) - 180
    return (a + d * t) % 360


# ---------------------------------------------------------------- WCAG contrast


def rel_lum(h):
    r, g, b = (_lin(v) for v in rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((rel_lum(a), rel_lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def ensure_contrast(fg, bg, target, max_steps=60):
    """Move fg's OKLCH lightness away from bg until contrast >= target.
    Hue and (as far as gamut allows) chroma are kept."""
    L, C, H = oklch(fg)
    up = rel_lum(fg) >= rel_lum(bg) if abs(rel_lum(fg) - rel_lum(bg)) > 1e-3 else rel_lum(bg) < 0.18
    out = fg
    for _ in range(max_steps):
        if contrast(out, bg) >= target:
            return out
        L = L + 0.01 if up else L - 0.01
        if not 0 <= L <= 1:
            break
        out = from_oklch(L, C, H)
    return out
