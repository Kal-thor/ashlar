.pragma library
// Menu animation for Ashlar's full-screen overlay menus: theme picker, power menu,
// cheat sheet, setup picker. Pure logic, shared by OverlayAnim.qml (the card, inside QML) and
// mirrored by kwin/overlay-fade (the dim = whole-window opacity; node tests check both agree).
//
// Source of truth: kwinrc [Effect-ashlar_overlay_fade] (the effect can only read its own
// group, so the shared keys live there). The helper reads them on every open
// (tools/ashlar_menuanim.py) and passes them as the JSON field "anim":
//   preset        MenuAnimation   fade | pop | slide | drop | blades | none | custom
//                                 absent = fade with the effect's FadeInDuration/FadeOutDuration
//                                 (100 ms: the look before menu animations); unknown = fade
//   speed         MenuSpeed       fast 160 | normal 260 (absent) | relaxed 400 ms card; dim 0.6x
//   dimDuration   CustomDimDuration   ms, custom only (default 150)
//   cardStyle     CustomCardStyle     fade | pop | slide | drop, custom only (default pop)
//   cardDuration  CustomCardDuration  ms, custom only (default 150)
//   easing        CustomEasing        OutCubic | OutBack | OutQuint | Linear, custom only
//   fadeIn/fadeOut FadeInDuration/FadeOutDuration (legacy, only when preset is absent)
//   factor        kdeglobals [KDE] AnimationDurationFactor (Plasma's animation speed; 0 = the
//                 battery saver's "no animations")
// Closing plays the reverse in CLOSE_FACTOR (0.7x) of the opening time.

var PRESETS = ["fade", "pop", "slide", "drop", "blades", "none", "custom"];
var SPEEDS = { fast: 160, normal: 260, relaxed: 400 };   // card motion (was 80/150/250, too subtle)
var CARD_STYLES = ["fade", "pop", "slide", "drop", "side"];
var EASINGS = ["OutCubic", "OutBack", "OutQuint", "Linear"];
var CLOSE_EASING = { OutCubic: "InCubic", OutBack: "InBack", OutQuint: "InQuint", Linear: "Linear" };
var CLOSE_FACTOR = 0.7;
var PRESET_EASING = { pop: "OutBack", slide: "OutQuint", drop: "OutBack", side: "OutCubic" };
var DIM_SHARE = 0.6;
var LEGACY_MS = 100;
var MAX_MS = 1000;
var POP_FROM = 0.82;        // card scale at the start of Pop (was 0.95)
var SLIDE = 0.12;           // Slide up / Drop distance, fraction of the screen height (~130 px at 1080p)
var SIDE = 0.6;             // Side slide (Blades sweep outside the Blades picker): starts this fraction of the width to the right
var SWEEP = 1.0;            // Blades sweep: how far (fraction of the width) a blade starts off to the right

function str(v) { return v === undefined || v === null ? "" : String(v).trim(); }

function ms(v, d) {
    var s = str(v);
    if (s === "") return d;
    var n = Number(s);
    if (!isFinite(n) || n < 0) return d;
    return Math.min(Math.round(n), MAX_MS);
}

function presetOf(cfg) {
    var p = str(cfg && cfg.preset).toLowerCase();
    if (p === "") return "";                       // absent: the look before menu animations
    return PRESETS.indexOf(p) >= 0 ? p : "fade";
}

function speedMs(cfg) {
    var s = str(cfg && cfg.speed).toLowerCase();
    return SPEEDS.hasOwnProperty(s) ? SPEEDS[s] : SPEEDS.normal;
}

function closeMs(v) { return Math.round(v * CLOSE_FACTOR); }

// The dim (whole-window opacity, run by the effect): { dimIn, dimOut } in ms, before Plasma's
// animation factor (the effect's animationTime() applies it). Copied verbatim into
// kwin/overlay-fade/contents/code/main.js; test.cjs checks the copies agree.
function dimDurations(cfg) {
    cfg = cfg || {};
    var p = presetOf(cfg);
    if (p === "") return { dimIn: ms(cfg.fadeIn, LEGACY_MS), dimOut: ms(cfg.fadeOut, LEGACY_MS) };
    if (p === "none") return { dimIn: 0, dimOut: 0 };
    // presets: the dim is quicker than the card so the card's motion is what you see
    var d = p === "custom" ? ms(cfg.dimDuration, SPEEDS.normal) : Math.round(speedMs(cfg) * DIM_SHARE);
    return { dimIn: d, dimOut: closeMs(d) };
}

function factorOf(cfg) {
    var f = Number(str(cfg && cfg.factor) === "" ? 1 : cfg.factor);
    return isFinite(f) && f >= 0 ? Math.min(f, 10) : 1;
}

// Everything the QML card needs. opts.sweep: the theme picker shows the Blades style.
// card: "static" (no card motion: the effect's fade carries it), "fade" | "pop" | "slide" |
// "drop" | "sweep". Durations here are already scaled by Plasma's animation factor.
function plan(cfg, opts) {
    cfg = cfg || {};
    opts = opts || {};
    var p = presetOf(cfg), f = factorOf(cfg), dims = dimDurations(cfg);
    var card = "static", cardIn = 0, easing = "OutCubic";
    if (p === "pop" || p === "slide" || p === "drop") {
        card = p; cardIn = speedMs(cfg);
        easing = PRESET_EASING[p];
    } else if (p === "blades") {
        // outside the Blades picker the whole menu slides in from the side (was Pop)
        card = opts.sweep ? "sweep" : "side"; cardIn = speedMs(cfg);
        if (card === "side") { easing = PRESET_EASING.side; cardIn = Math.round(cardIn * 1.5); }
        if (card === "sweep") cardIn = Math.round(cardIn * 2);   // staggered: the last blade needs room
    } else if (p === "custom") {
        var cs = str(cfg.cardStyle).toLowerCase();
        card = CARD_STYLES.indexOf(cs) >= 0 ? cs : "pop";
        cardIn = ms(cfg.cardDuration, SPEEDS.normal);
        var e = str(cfg.easing);
        easing = EASINGS.indexOf(e) >= 0 ? e : "OutCubic";
    }
    if (card === "sweep") easing = "Linear";       // each blade eases itself (bladeState)
    var r = {
        preset: p === "" ? "fade" : p,
        legacy: p === "",
        card: card,
        easing: easing,
        closeEasing: CLOSE_EASING[easing],
        factor: f,
        cardIn: Math.round(cardIn * f),
        cardOut: Math.round(closeMs(cardIn) * f),
        dimIn: Math.round(dims.dimIn * f),
        dimOut: Math.round(dims.dimOut * f),
    };
    if (card === "static") { r.cardIn = 0; r.cardOut = 0; }
    // How long the QML fades the dim when it animates the close: the effect's dimOut, except for
    // the sweep, whose blades take longer to leave and would otherwise float on no dim.
    r.closeDim = card === "sweep" ? Math.max(r.dimOut, r.cardOut) : r.dimOut;
    r.animated = r.card !== "static" && r.cardIn > 0;
    // Closing is animated in QML only when the card moves: the QML fades the dim itself in the
    // same time, then quits; the effect's close fade then runs on an already transparent window.
    // Static cards quit at once and the effect's close fade does it all (the look before menu animations).
    r.closeAnimated = r.card !== "static" && (r.cardOut > 0 || r.dimOut > 0);
    return r;
}

function clamp01(v) { return v < 0 ? 0 : v > 1 ? 1 : v; }

function cardOpacity(pl, p) { return pl.card === "static" || pl.card === "sweep" ? 1 : clamp01(p); }

function cardScale(pl, p) { return pl.card === "pop" ? POP_FROM + (1 - POP_FROM) * p : 1; }

function cardDx(pl, p, width) { return pl.card === "side" ? (1 - p) * SIDE * width : 0; }

function cardDy(pl, p, height) {
    if (pl.card === "slide") return (1 - p) * SLIDE * height;
    if (pl.card === "drop") return -(1 - p) * SLIDE * height;
    return 0;
}

function outCubic(t) { var u = 1 - t; return 1 - u * u * u; }

// Easing curves by name (the same shapes as Qt's Easing types), for the wall-clock driver in
// OverlayAnim.qml (Qt's per-frame animation clock lagged behind on a new window's slow
// first frames; time-based progress keeps the real duration and starts on frame 1).
function ease(name, t) {
    t = clamp01(t);
    var c1 = 1.70158, c3 = c1 + 1, u = t - 1;
    switch (name) {
    case "OutBack": return 1 + c3 * u * u * u + c1 * u * u;
    case "InBack": return c3 * t * t * t - c1 * t * t;
    case "OutQuint": return 1 - Math.pow(1 - t, 5);
    case "InQuint": return t * t * t * t * t;
    case "InCubic": return t * t * t;
    case "Linear": return t;
    }
    return outCubic(t);
}

// Blades sweep: blade k of n (left to right) at master progress p (linear 0..1).
// Each blade gets the same eased slide, starting `step` later than the one before it.
function bladeState(p, k, n, width) {
    n = Math.max(1, n);
    var step = n > 1 ? Math.min(0.09, 0.55 / (n - 1)) : 0;
    var span = 1 - step * (n - 1);
    var t = clamp01((p - k * step) / span);
    return { dx: (1 - outCubic(t)) * SWEEP * width, opacity: t, t: t };
}
