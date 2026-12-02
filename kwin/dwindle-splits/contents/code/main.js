// Dwindle split controls: preselect where the next window opens (Hyprland
// `layoutmsg preselect l|r|u|d`), built only on stock Krohnkite shortcuts.
//
// Krohnkite's BTree (dwindle) layout splits the focused tile along its longer side and
// puts the new window in the second half. After the new window has settled into the
// anchor's old tile, this script flips that new split with KrohnkiteRotatePart (stock
// "togglesplit") when the orientation differs, and moves the new window toward its lone
// sibling with KrohnkiteShift<dir> when it should go first; BTree turns that move into a
// side swap. The correction is visible as one extra relayout right after the window
// appears; a native preselect needs an upstream change (docs/upstream/ (dwindle-preselect)).
//
// One-shot like Hyprland: the next tiled window on the anchor's desktop uses it. Floating
// windows don't use it up. Focus moving to another existing window, a desktop switch or
// the anchor closing clears it. Pads, floating and minimized windows can't be anchors.
var POLL_MS = 15;

function later(ms, fn) {
    var timer = new QTimer(); timer.singleShot = true; timer.interval = ms;
    timer.timeout.connect(fn); timer.start();
}
function log(s) { print("SPLITS: " + s); }
function cfg(key, def) { var v = readConfig(key, def); return v === undefined || v === null ? def : v; }
function bool(v) { return v === true || v === "true" || v === 1 || v === "1"; }
function rect(g) { return {x: g.x, y: g.y, width: g.width, height: g.height}; }
function isTile(w) {
    return !!w && !w.deleted && w.normalWindow && !w.popupWindow && w.keepBelow && !w.minimized
        && !w.skipSwitcher && !w.fullScreen;
}
function onDesktop(w, desktop) {
    if (w.onAllDesktops) return true;
    var ds = w.desktops || [];
    for (var i = 0; i < ds.length; i++) if (ds[i] === desktop || (ds[i] && desktop && ds[i].id === desktop.id)) return true;
    return false;
}
function invoke(action) {
    callDBus("org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component", "invokeShortcut", action);
}
var LABEL = {left: "left", right: "right", up: "above", down: "below"};
var ICON = {left: "view-split-left-right", right: "view-split-left-right", up: "view-split-top-bottom", down: "view-split-top-bottom"};
function osd(icon, text) {
    if (!bool(cfg("PreselectOsd", true))) return;
    callDBus("org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService", "showText", icon, text);
}

var pre = null;         // {anchor, dir, rect, desktop, existing}
// Only windows that already existed when the preselection was made cancel it on focus:
// KWin may activate a new window before its windowAdded.
function clear(reason) {
    if (!pre) return;
    log("cleared (" + reason + ")");
    pre = null;
}

function arm(dir) {
    var w = workspace.activeWindow;
    if (!isTile(w)) { log("ignored: focused window is not a tile"); return; }
    if (pre && pre.anchor === w && pre.dir === dir) {
        clear("pressed again");
        osd(ICON[dir], "Preselection cleared");
        return;
    }
    pre = {anchor: w, dir: dir, rect: rect(w.frameGeometry), desktop: workspace.currentDesktop,
           existing: workspace.windowList().slice()};
    log("next window " + dir + " of " + w.caption);
    osd(ICON[dir], "Next window: " + LABEL[dir]);
}

var TOL = 3;
function inside(g, r) {
    return g.x >= r.x - TOL && g.y >= r.y - TOL && g.x + g.width <= r.x + r.width + TOL
        && g.y + g.height <= r.y + r.height + TOL;
}
function overlap(a1, a2, b1, b2) { return Math.min(a2, b2) - Math.max(a1, b1); }
// How Krohnkite split the anchor's old tile, or null while it hasn't settled (or isn't a split).
function splitOf(old, a, n) {
    if (!inside(a, old) || !inside(n, old)) return null;
    if (a.width * a.height >= old.width * old.height * 0.95) return null;   // anchor not shrunk yet
    var ox = overlap(a.x, a.x + a.width, n.x, n.x + n.width);
    var oy = overlap(a.y, a.y + a.height, n.y, n.y + n.height);
    if (ox > 0 && oy > 0) return null;                                    // still overlapping
    // The two halves must share the anchor's old tile between them (only a gap apart);
    // other layouts move third windows in, or don't split the anchor at all.
    var GAP = 80, h = oy > 0;
    if (!h && !(ox > 0)) return null;
    var span = h ? a.width + n.width : a.height + n.height, full = h ? old.width : old.height;
    var crossA = h ? a.height : a.width, crossN = h ? n.height : n.width, cross = h ? old.height : old.width;
    if (span > full + TOL || span < full - GAP) return null;
    if (Math.abs(crossA - cross) > 2 * TOL || Math.abs(crossN - cross) > 2 * TOL) return null;
    return h ? {horizontal: true, newSecond: n.x > a.x} : {horizontal: false, newSecond: n.y > a.y};
}

function apply(p, w) {
    var want = {horizontal: p.dir === "left" || p.dir === "right", newSecond: p.dir === "right" || p.dir === "down"};
    var waited = 0, limit = Math.max(0, Number(cfg("PreselectSettleMs", 400)) || 0);
    var step = function () {
        if (w.deleted || p.anchor.deleted) return;
        var s = splitOf(p.rect, rect(p.anchor.frameGeometry), rect(w.frameGeometry));
        if (!s) {
            if (waited >= limit) { log("not a dwindle split of " + p.anchor.caption + "; preselection dropped"); return; }
            waited += POLL_MS; later(POLL_MS, step); return;
        }
        var actions = [];
        if (s.horizontal !== want.horizontal) actions.push("KrohnkiteRotatePart");
        if (s.newSecond !== want.newSecond) {
            var active = workspace.activeWindow;
            // Move toward the lone sibling: BTree swaps the two sides of the new split.
            var newMoves = active === w, anchorMoves = active === p.anchor;
            if (!newMoves && !anchorMoves) log("swap skipped: neither tile is focused");
            else {
                // The mover heads toward the other half. New window second: it moves left/up;
                // anchor (then first) moves right/down. Mirrored when the new window is first.
                var towardFirst = newMoves ? s.newSecond : !s.newSecond;
                actions.push(want.horizontal ? (towardFirst ? "KrohnkiteShiftLeft" : "KrohnkiteShiftRight")
                                             : (towardFirst ? "KrohnkiteShiftUp" : "KrohnkiteShiftDown"));
            }
        }
        log("applied " + p.dir + " to " + w.caption + " after " + waited + " ms: " + (actions.join(", ") || "already there"));
        actions.forEach(invoke);
    };
    step();
}

function onAdded(w) {
    if (!pre || !w || w.deleted || w === pre.anchor) return;
    if (!isTile(w)) return;                                 // floats keep the preselection
    if (!onDesktop(w, pre.desktop)) return;
    if (!isTile(pre.anchor)) { clear("anchor no longer a tile"); return; }
    var p = pre;
    pre = null;
    apply(p, w);
}

registerShortcut("PreselectLeft", "Dwindle: next window opens left", "Meta+Ctrl+Shift+H", function () { arm("left"); });
registerShortcut("PreselectDown", "Dwindle: next window opens below", "Meta+Ctrl+Shift+J", function () { arm("down"); });
registerShortcut("PreselectUp", "Dwindle: next window opens above", "Meta+Ctrl+Shift+K", function () { arm("up"); });
registerShortcut("PreselectRight", "Dwindle: next window opens right", "Meta+Ctrl+Shift+L", function () { arm("right"); });

workspace.windowAdded.connect(function (w) {
    if (!pre) return;
    // Run after every windowAdded handler, so Krohnkite has already tiled it.
    later(0, function () { onAdded(w); });
});
workspace.windowActivated.connect(function (w) {
    if (!pre || !w || w === pre.anchor || pre.existing.indexOf(w) < 0) return;
    clear("focus moved");
});
workspace.currentDesktopChanged.connect(function () { clear("desktop switched"); });
workspace.windowRemoved.connect(function (w) { if (pre && w === pre.anchor) clear("anchor closed"); });
log("loaded");
