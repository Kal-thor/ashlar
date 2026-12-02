"use strict";
// Inactive transparency, like Hyprland's inactive_opacity: unfocused windows are
// slightly see-through, the focused one stays opaque.
//
// Why not KDE's own Translucency effect ("Inactive" key): it can't leave out
// scratchpads, picture-in-picture, pinned windows or a list of apps, it multiplies
// per-app opacity rules, and its fade length is fixed. Same mechanism here
// (a persistent set() Opacity animation per window), with those exclusions.
//
// Settings: kwinrc [Effect-ashlar_inactive_opacity]
//   Opacity          percent for unfocused windows (default 90, clamped 10-100)
//   FadeDuration     ms (default 150; scaled by the global animation speed)
//   KeepAboveOpaque  pinned / always-on-top windows stay opaque (default true)
//   ExcludeClasses   comma-separated window classes that stay opaque
//   Mode             alongside|instead (of Dim Inactive); used by the settings page only
// Turning it off = unloading the effect, which cancels every animation it holds.

var DEFAULT_EXCLUDE = "mpv,vlc,org.kde.haruna,celluloid,io.github.celluloid_player.celluloid,smplayer,totem,org.gnome.totem";
// Our own full-screen overlays (cheat sheet, setup picker) and the launcher.
var ALWAYS_EXCLUDE = ["org.qt-project.qml", "krunner", "org.kde.krunner"];
var PIP = /picture.in.picture/i;

var cfg = { opacity: 0.9, fade: 150, keepAboveOpaque: true, classes: {} };
var active = null;

function loadConfig() {
    var pct = Number(effect.readConfig("Opacity", 90));
    if (!(pct > 0)) pct = 90;
    cfg.opacity = Math.min(100, Math.max(10, pct)) / 100;
    cfg.fade = Math.max(0, Number(effect.readConfig("FadeDuration", 150)) || 0);
    var keep = effect.readConfig("KeepAboveOpaque", true);
    cfg.keepAboveOpaque = !(keep === false || String(keep) === "false");
    var list = String(effect.readConfig("ExcludeClasses", DEFAULT_EXCLUDE));
    cfg.classes = {};
    list.split(",").concat(ALWAYS_EXCLUDE).forEach(function (c) {
        c = c.trim().toLowerCase();
        if (c) cfg.classes[c] = true;
    });
}

function classExcluded(w) {
    // EffectWindow.windowClass is "resourceName resourceClass".
    var parts = String(w.windowClass || "").toLowerCase().split(/\s+/);
    for (var i = 0; i < parts.length; i++) {
        if (parts[i] && cfg.classes[parts[i]]) return true;
    }
    return false;
}

// Opacity this window should have now (1 = leave it alone).
function wanted(w) {
    if (w.opacity < 0.999) w.hyprIoOwnOpacity = true;          // explicit per-app opacity rule
    if (cfg.opacity >= 1 || w === active) return 1;
    if (w.deleted || w.minimized || w.managed === false || w.lockScreen || w.outline) return 1;
    // Off the current desktop: KWin's AnimationEffect force-paints any window that
    // holds an animation, so a held set() would show other desktops' windows through.
    if (w.visible === false || w.onCurrentDesktop === false) return 1;
    if (!(w.normalWindow || w.dialog)) return 1;               // shell, OSD, notifications, menus, tooltips
    if (w.popupWindow || w.appletPopup || w.desktopWindow || w.dock || w.splash) return 1;
    if (w.fullScreen) return 1;                                // games, video
    if (PIP.test(String(w.caption || ""))) return 1;           // picture-in-picture
    if (w.keepAbove && (w.skipSwitcher || cfg.keepAboveOpaque)) return 1;  // pads always; pins optional
    if (w.hyprIoOwnOpacity) return 1;
    if (classExcluded(w)) return 1;
    return cfg.opacity;
}

function duration() {
    return Math.max(1, animationTime(cfg.fade));
}

function apply(w) {
    if (!w) return;
    var target = wanted(w);
    var current = w.hyprIoAnim !== undefined ? w.hyprIoTarget : 1;
    if (target === current) return;
    if (w.hyprIoAnim !== undefined) {
        cancel(w.hyprIoAnim);
        w.hyprIoAnim = undefined;
    }
    if (target < 1) {
        w.hyprIoAnim = set({
            window: w,
            duration: duration(),
            keepAlive: false,
            curve: QEasingCurve.OutCubic,
            animations: [{ type: Effect.Opacity, from: current, to: target }]
        });
        w.hyprIoTarget = target;
    } else if (!w.deleted && !w.minimized && w.visible !== false && w.onCurrentDesktop !== false) {
        // fade back to opaque
        animate({
            window: w,
            duration: duration(),
            keepAlive: false,
            curve: QEasingCurve.OutCubic,
            animations: [{ type: Effect.Opacity, from: current, to: 1 }]
        });
    }
}

function applyAll() {
    var list = effects.stackingOrder;
    for (var i = 0; i < list.length; i++) apply(list[i]);
}

function forget(w) {
    if (w && w.hyprIoAnim !== undefined) {
        cancel(w.hyprIoAnim);
        w.hyprIoAnim = undefined;
    }
}

function manage(w) {
    var again = function () { apply(w); };
    w.windowFullScreenChanged.connect(again);
    w.windowKeepAboveChanged.connect(again);   // pads, pins and late-titled PiP get keepAbove
    w.minimizedChanged.connect(again);
    w.windowDesktopsChanged.connect(again);
    w.windowOpacityChanged.connect(function (win, oldOpacity, newOpacity) {
        if (newOpacity < 0.999) w.hyprIoOwnOpacity = true;
        apply(w);
    });
}

loadConfig();
active = effects.activeWindow;
effect.configChanged.connect(function () { loadConfig(); applyAll(); });
effects.windowAdded.connect(function (w) { manage(w); apply(w); });
effects.windowClosed.connect(forget);
effects.windowActivated.connect(function (w) { active = w; applyAll(); });
effects.desktopChanged.connect(applyAll);
effects.stackingOrder.forEach(manage);
applyAll();
print("INACTIVEOPACITY: loaded, opacity " + Math.round(cfg.opacity * 100) + "%, fade " + cfg.fade + " ms");
