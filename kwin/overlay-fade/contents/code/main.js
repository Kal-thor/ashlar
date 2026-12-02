"use strict";
// Ashlar's overlay menus (theme picker, power menu, cheat sheet, setup picker) are plain
// /usr/lib/qt6/bin/qml windows: class org.qt-project.qml, normal type, frameless, full
// screen, with a translucent dim as the window colour. KWin's Scale effect animates every
// managed undecorated normal window on open and close (scale 0.8 -> 1 plus opacity), so the
// whole dimmed backdrop visibly "grew in" with the menu. This effect claims exactly those
// windows (WindowAddedGrabRole / WindowClosedGrabRole: Scale checks both and cancels its own
// animation when another effect grabs later) and gives them a plain short opacity fade.
// Normal app windows are never touched, so they keep Scale's animation.
// kwinrc [Effect-ashlar_overlay_fade]: the menu animation keys (the one source of
// truth for the dim here AND the card inside the QML, see tools/overlay/overlayanim.js):
// MenuAnimation, MenuSpeed, CustomDimDuration; with MenuAnimation absent the old
// FadeInDuration / FadeOutDuration (ms, 0 = instant, default 100) still apply.

const OVERLAY_CLASS = "org.qt-project.qml";

// ---- copied verbatim from tools/overlay/overlayanim.js (test.cjs checks they agree) ----
var PRESETS = ["fade", "pop", "slide", "drop", "blades", "none", "custom"];
var SPEEDS = { fast: 160, normal: 260, relaxed: 400 };   // card motion (was 80/150/250, too subtle)
var CLOSE_FACTOR = 0.7;
var DIM_SHARE = 0.6;
var LEGACY_MS = 100;
var MAX_MS = 1000;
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
function dimDurations(cfg) {
    cfg = cfg || {};
    var p = presetOf(cfg);
    if (p === "") return { dimIn: ms(cfg.fadeIn, LEGACY_MS), dimOut: ms(cfg.fadeOut, LEGACY_MS) };
    if (p === "none") return { dimIn: 0, dimOut: 0 };
    // presets: the dim is quicker than the card so the card's motion is what you see
    var d = p === "custom" ? ms(cfg.dimDuration, SPEEDS.normal) : Math.round(speedMs(cfg) * DIM_SHARE);
    return { dimIn: d, dimOut: closeMs(d) };
}
// ---- end of copy ----

// Pure: is w one of our full-screen qml overlays? screen = {x,y,width,height} of its output.
function isOverlay(w, screen) {
    if (!w || !w.managed || w.hasDecoration || w.popupWindow) return false;
    if (!(w.normalWindow || w.dialog)) return false;          // only what Scale would animate
    const cls = String(w.windowClass || "").split(" ");
    if (cls[cls.length - 1] !== OVERLAY_CLASS) return false;
    if (w.fullScreen) return true;
    const g = w.geometry || w.frameGeometry;              // EffectWindow exposes `geometry`
    return !!(g && screen && g.width >= screen.width && g.height >= screen.height
              && g.x <= screen.x && g.y <= screen.y);
}

function screenOf(w) {
    try {
        if (w.screen && w.screen.geometry) return w.screen.geometry;
    } catch (e) { /* closed window without output */ }
    return null;
}

const overlayFade = {
    loadConfig() {
        const d = dimDurations({
            preset: effect.readConfig("MenuAnimation", ""), speed: effect.readConfig("MenuSpeed", ""),
            dimDuration: effect.readConfig("CustomDimDuration", ""),
            fadeIn: effect.readConfig("FadeInDuration", LEGACY_MS), fadeOut: effect.readConfig("FadeOutDuration", LEGACY_MS),
        });
        this.fadeIn = d.dimIn;
        this.fadeOut = d.dimOut;
    },
    added(w) {
        if (!isOverlay(w, screenOf(w))) return;
        w.hyprOverlay = true;                         // remembered for close (geometry may be gone)
        if (!effect.grab(w, Effect.WindowAddedGrabRole)) return;
        if (!w.visible || effects.hasActiveFullScreenEffect || this.fadeIn <= 0) return;
        w.hyprOverlayFadeIn = animate({
            window: w, curve: QEasingCurve.OutCubic, duration: animationTime(this.fadeIn),
            animations: [{ type: Effect.Opacity, from: 0 }]
        });
    },
    closed(w) {
        if (!w.hyprOverlay && !isOverlay(w, screenOf(w))) return;
        if (w.hyprOverlayFadeIn) { cancel(w.hyprOverlayFadeIn); delete w.hyprOverlayFadeIn; }
        if (!effect.grab(w, Effect.WindowClosedGrabRole)) return;
        if (!w.visible || w.skipsCloseAnimation || effects.hasActiveFullScreenEffect || this.fadeOut <= 0) return;
        animate({
            window: w, curve: QEasingCurve.InCubic, duration: animationTime(this.fadeOut),
            animations: [{ type: Effect.Opacity, to: 0 }]
        });
    },
};

overlayFade.loadConfig();
effect.configChanged.connect(() => overlayFade.loadConfig());
effects.windowAdded.connect(w => overlayFade.added(w));
effects.windowClosed.connect(w => overlayFade.closed(w));
console.info("OVERLAYFADE: loaded");
