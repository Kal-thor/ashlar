// Fullscreen and fill (Hyprland `fullscreen 0` / `fullscreen 1`).
//
// Meta+Shift+F toggles real fullscreen on the focused window. Krohnkite treats a fullscreen
// window as NativeFullscreen: it keeps the window's dwindle leaf, lifts it out of the
// tiled layer, and lays the exact tile out again when fullscreen ends.
//
// Meta+F "fills" the focused window: it is natively maximized (Krohnkite keeps its
// tile slot: NativeMaximized) and covers the whole work area: no gaps, the panel stays
// visible. Pressing it again unmaximizes, so KWin restores the pre-fill geometry and
// Krohnkite re-tiles.
//
// Scratchpad windows (keepAbove + skipSwitcher) are left alone: the pad has its own
// overlay size. Pinned windows may use both modes and keep their pin flags.
var PLACEMENT_AREA = 0;   // KWin.PlacementArea: the output's work area without panels
var MAX_REASSERTS = 3;    // per fill: KWin re-fits maximized windows on work-area changes

function later(ms, fn) {
    var timer = new QTimer(); timer.singleShot = true; timer.interval = ms;
    timer.timeout.connect(fn); timer.start();
}
function log(s) { print("FULLSCREEN: " + s); }
function rect(g) { return {x: g.x, y: g.y, width: g.width, height: g.height}; }
function same(a, b) { return a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height; }
function isPad(w) { return !!(w.keepAbove && w.skipSwitcher); }
function isPiP(w) { return /picture-in-picture|picture in picture/i.test(w.caption || ''); }
function usable(w) {
    return !!w && !w.deleted && w.normalWindow && !w.popupWindow && !w.minimized && !isPad(w);
}
// The whole work area of the window's output (panels excluded, no gaps).
function fillRect(target) {
    return rect(workspace.clientArea(PLACEMENT_AREA, target));
}

// Filled windows: {window, rect, reasserts}.
var filled = [];
function entry(w) { for (var i = 0; i < filled.length; i++) if (filled[i].window === w) return filled[i]; return null; }
function forget(w) { filled = filled.filter(function (e) { return e.window !== w; }); }

var watched = [];   // QObject wrappers don't keep JS expando properties
function watch(w) {
    if (watched.indexOf(w) >= 0) return;
    watched.push(w);
    w.maximizedChanged.connect(function () {
        if (!w.maximizeMode && entry(w)) { forget(w); log("unmaximized: " + w.caption); }
    });
    w.frameGeometryChanged.connect(function () {
        var e = entry(w);
        if (!e || w.deleted || w.fullScreen || !w.maximizeMode || w.move || w.resize) return;
        if (same(w.frameGeometry, e.rect) || e.reasserts >= MAX_REASSERTS) return;
        e.reasserts++;
        later(0, function () {
            if (entry(w) === e && !w.deleted && !w.fullScreen && w.maximizeMode && !w.move && !w.resize
                && !same(w.frameGeometry, e.rect)) w.frameGeometry = e.rect;
        });
    });
}

function fill(w) {
    var target = fillRect(w);
    watch(w);
    forget(w);
    var e = {window: w, rect: target, reasserts: 0};
    filled.push(e);
    if (w.maximizeMode !== 3) w.setMaximize(true, true);
    w.frameGeometry = target;
    log("fill " + w.caption + " -> " + target.x + "," + target.y + " " + target.width + "x" + target.height);
}
function unfill(w) {
    forget(w);
    w.setMaximize(false, false);
    log("restore " + w.caption);
}

function toggleFullscreen() {
    var w = workspace.activeWindow;
    if (!usable(w) || !w.fullScreenable) return;
    w.fullScreen = !w.fullScreen;
    log((w.fullScreen ? "on " : "off ") + w.caption);
}
function toggleFill() {
    var w = workspace.activeWindow;
    if (!usable(w) || isPiP(w) || w.maximizable === false || w.resizeable === false) return;
    if (w.fullScreen) {
        w.fullScreen = false;
        if (entry(w)) return;        // it was filled before fullscreen: back to the fill
        fill(w);
        return;
    }
    if (entry(w) && w.maximizeMode) unfill(w);
    else fill(w);
}

registerShortcut("FullscreenToggle", "Fullscreen: toggle (Hyprland fullscreen 0)", "Meta+Shift+F", toggleFullscreen);
registerShortcut("FillToggle", "Fill the screen, keep the panel (Hyprland fullscreen 1)", "Meta+F", toggleFill);
workspace.windowRemoved.connect(function (w) {
    forget(w);
    watched = watched.filter(function (x) { return x !== w; });
});
log("loaded");
