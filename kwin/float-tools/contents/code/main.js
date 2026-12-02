// Float tools: centre the focused floating window, cycle it through size presets.
// Tiled windows (Krohnkite sets keepBelow on tiles), scratchpads, PiP, fullscreen
// and maximized windows are left alone. Never changes layer or desktops (no pin).
var PLACEMENT_AREA = 0;  // KWin.PlacementArea: the output's work area without panels
var REASSERT_MS = 250;   // after Krohnkite's one-off float commit; geometry is set at once

function later(ms, fn) {
    var timer = new QTimer(); timer.singleShot = true; timer.interval = ms;
    timer.timeout.connect(fn); timer.start();
}
function isPiP(w) { return /picture-in-picture|picture in picture/i.test(w.caption || ''); }
function floating(w) {
    return !!w && !w.deleted && (w.normalWindow || w.dialog || w.utility) && !w.popupWindow
        && !w.keepBelow && !w.skipSwitcher && !isPiP(w) && !w.fullScreen
        && !w.maximizeMode && !w.minimized && w.moveable !== false;
}
function same(a, b) { return a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height; }
function rect(g) { return {x:g.x, y:g.y, width:g.width, height:g.height}; }
function centred(area, width, height) {
    return {x: Math.max(area.x, area.x + Math.round((area.width - width) / 2)),
            y: Math.max(area.y, area.y + Math.round((area.height - height) / 2)),
            width: width, height: height};
}

// Set geometry now; if a tiler commit puts it back within REASSERT_MS, set it once more.
// Only the newest placement per window may re-assert: on fast repeated presses an
// older timer would otherwise snap the window back to an earlier (e.g. large) size.
var placements = [];
function place(w, target, settled) {
    var dragged = false;
    var onDrag = function() { dragged = true; };
    var token = {};
    placements = placements.filter(function(p) { return p.window !== w; });
    placements.push({window: w, token: token});
    w.interactiveMoveResizeStarted.connect(onDrag);
    w.frameGeometry = target;
    later(REASSERT_MS, function() {
        w.interactiveMoveResizeStarted.disconnect(onDrag);
        var latest = placements.filter(function(p) { return p.window === w; })[0];
        if (!latest || latest.token !== token) return;
        placements = placements.filter(function(p) { return p.token !== token; });
        if (settled && !w.deleted) settled(w.frameGeometry);
        if (!dragged && floating(w) && !same(w.frameGeometry, target)) w.frameGeometry = target;
    });
}

function centre() {
    var w = workspace.activeWindow;
    if (!floating(w)) return;
    var g = w.frameGeometry, area = workspace.clientArea(PLACEMENT_AREA, w);
    place(w, centred(area, g.width, g.height));
}

// [Script-ashlar-float-tools] Sizes: percent of the work area, e.g. "40,60,80".
var DEFAULT_SIZES = [40, 60, 80];
function sizes() {
    var seen = {}, out = [];
    String(readConfig('Sizes', DEFAULT_SIZES.join(','))).split(/[,;\s]+/).forEach(function(s) {
        if (!/^\d+(\.\d+)?$/.test(s)) return;
        var p = Math.max(10, Math.min(100, Math.round(Number(s))));
        if (!seen[p]) { seen[p] = true; out.push(p); }
    });
    out.sort(function(a, b) { return a - b; });
    return out.length ? out : DEFAULT_SIZES.slice();
}

// Last preset index and the size it produced, per window, so clients with a
// maximum size still advance. Trusted only while the window keeps that size:
// any resize by the user, the tiler or another script falls back to the size.
var steps = [];
function stepFor(w) { return steps.filter(function(s) { return s.window === w; })[0]; }
function forget(w) { steps = steps.filter(function(s) { return s.window !== w; }); }
function fits(g, size) { return Math.abs(g.width - size.width) <= 2 && Math.abs(g.height - size.height) <= 2; }

function cycle(direction) {
    var w = workspace.activeWindow;
    if (!floating(w) || w.resizeable === false) return;
    var list = sizes(), area = workspace.clientArea(PLACEMENT_AREA, w), g = w.frameGeometry;
    var target = function(p) {
        return centred(area, Math.round(area.width * p / 100), Math.round(area.height * p / 100));
    };
    var index = -1, s = stepFor(w);
    if (s && s.index < list.length && (fits(g, s.size) || fits(g, s.settled))) index = (s.index + direction + list.length) % list.length;
    for (var i = 0; index < 0 && i < list.length; i++) {
        if (fits(g, target(list[i])))
            index = (i + direction + list.length) % list.length;
    }
    if (index < 0) {
        var size = 100 * Math.max(g.width / area.width, g.height / area.height);
        if (direction > 0) {
            index = 0;
            for (var j = 0; j < list.length; j++) if (list[j] > size + 0.5) { index = j; break; }
        } else {
            index = list.length - 1;
            for (var k = list.length - 1; k >= 0; k--) if (list[k] < size - 0.5) { index = k; break; }
        }
    }
    var goal = target(list[index]), step = {window: w, index: index, size: goal, settled: goal};
    forget(w); steps.push(step);
    place(w, goal, function(g) { step.settled = rect(g); });
}

// ---- Keyboard move, snap and resize steps -------------------------------------
// Steps read [Script-ashlar-float-tools] MoveStep / ResizeStep (px) per press; Shift = BIG x.
var BIG = 4, MIN_SIDE = 100, PENDING_MS = 400;
function stepPx(key) {
    var v = Number(readConfig(key, 40));
    return isFinite(v) && v >= 1 ? Math.min(1000, Math.round(v)) : 40;
}
function tileOrPad(w) {   // Krohnkite tile (keepBelow) or scratchpad window (skipSwitcher)
    return !!w && !w.deleted && w.normalWindow && !w.popupWindow && !w.minimized && !w.fullScreen
        && !w.maximizeMode && !isPiP(w) && (w.keepBelow || w.skipSwitcher);
}
function invoke(action) {
    callDBus('org.kde.kglobalaccel', '/component/kwin', 'org.kde.kglobalaccel.Component', 'invokeShortcut', action);
}
// Wayland: frameGeometry changes only when the client commits, so a held key would
// re-read the old frame. Until the frame moves (or PENDING_MS passes), build on the target.
var pending = [];
function basis(w) {
    var p = pending.filter(function(q) { return q.window === w; })[0];
    if (p && Date.now() - p.time < PENDING_MS && same(w.frameGeometry, p.before)) return rect(p.target);
    return rect(w.frameGeometry);
}
function step(w, target) {   // immediate, no re-assert; still the newest placement
    pending = pending.filter(function(q) { return q.window !== w; });
    pending.push({window: w, before: rect(w.frameGeometry), target: target, time: Date.now()});
    placements = placements.filter(function(p) { return p.window !== w; });
    w.frameGeometry = target;
}
function inside(area, r) {   // keep within the work area; oversized windows go to its origin
    r.x = Math.max(area.x, Math.min(r.x, area.x + area.width - r.width));
    r.y = Math.max(area.y, Math.min(r.y, area.y + area.height - r.height));
    return r;
}
var MOVES = {Left: [-1, 0], Right: [1, 0], Up: [0, -1], Down: [0, 1]};
function move(dir, big) {
    var w = workspace.activeWindow;
    if (!floating(w)) return;   // tiles and pads: ignored (Meta+Shift+arrows swaps those)
    var d = stepPx('MoveStep') * (big ? BIG : 1), g = basis(w);
    g.x += MOVES[dir][0] * d; g.y += MOVES[dir][1] * d;
    step(w, inside(workspace.clientArea(PLACEMENT_AREA, w), g));
}
var SNAPS = {   // [x, y, width, height] in halves of the work area
    Left: [0, 0, 1, 2], Right: [1, 0, 1, 2], Top: [0, 0, 2, 1], Bottom: [0, 1, 2, 1],
    TopLeft: [0, 0, 1, 1], TopRight: [1, 0, 1, 1], BottomLeft: [0, 1, 1, 1], BottomRight: [1, 1, 1, 1]
};
function snap(where) {
    var w = workspace.activeWindow;
    if (!floating(w) || w.resizeable === false) return;
    var a = workspace.clientArea(PLACEMENT_AREA, w), s = SNAPS[where];
    var hw = Math.round(a.width / 2), hh = Math.round(a.height / 2);
    var x = s[0] ? a.x + a.width - hw : a.x, y = s[1] ? a.y + a.height - hh : a.y;
    place(w, {x: x, y: y, width: s[2] === 2 ? a.width : hw, height: s[3] === 2 ? a.height : hh});
}
var RESIZES = {   // [axis, sign, resize-both action for tiles and pads]
    Wider: ['width', 1, 'ResizeWidthGrow'], Narrower: ['width', -1, 'ResizeWidthShrink'],
    Taller: ['height', 1, 'ResizeHeightGrow'], Shorter: ['height', -1, 'ResizeHeightShrink']
};
function resizeStep(kind, big) {
    var w = workspace.activeWindow, r = RESIZES[kind];
    if (!floating(w)) {
        if (tileOrPad(w) && w.resizeable !== false) for (var i = 0; i < (big ? BIG : 1); i++) invoke(r[2]);
        return;
    }
    if (w.resizeable === false) return;
    var a = workspace.clientArea(PLACEMENT_AREA, w), g = basis(w), axis = r[0];
    var min = Math.max(MIN_SIDE, (w.minSize && w.minSize[axis]) || 0);
    var max = axis === 'width' ? a.width : a.height;
    if (w.maxSize && w.maxSize[axis] > 0) max = Math.min(max, w.maxSize[axis]);
    g[axis] = Math.max(Math.min(min, max), Math.min(max, g[axis] + r[1] * stepPx('ResizeStep') * (big ? BIG : 1)));
    step(w, inside(a, g));   // top-left anchored; shifts back in only at the work-area edge
}

registerShortcut('ResizeMode', 'Tiling: Resize Mode (arrows/HJKL, Shift bigger, Alt move, Esc done)', 'Meta+R', function() {
    callDBus('org.kde.KWin', '/io/github/kal_thor/Ashlar/KeyMode', 'io.github.kal_thor.Ashlar.KeyMode', 'Toggle');
});
Object.keys(RESIZES).forEach(function(kind) {
    registerShortcut('ResizeMode' + kind, 'Tiling: Resize Mode Step: ' + kind, '', function() { resizeStep(kind, false); });
    registerShortcut('ResizeMode' + kind + 'Big', 'Tiling: Resize Mode Step: ' + kind + ' (big)', '', function() { resizeStep(kind, true); });
});
Object.keys(MOVES).forEach(function(dir) {
    registerShortcut('FloatMove' + dir, 'Tiling: Move Floating Window ' + dir, 'Meta+Ctrl+Alt+' + dir, function() { move(dir, false); });
    registerShortcut('FloatMoveBig' + dir, 'Tiling: Move Floating Window ' + dir + ' (big step)', 'Meta+Ctrl+Alt+Shift+' + dir, function() { move(dir, true); });
});
var SNAP_KEYS = {Left: 'H', Bottom: 'J', Top: 'K', Right: 'L', TopLeft: 'U', TopRight: 'I', BottomLeft: 'N', BottomRight: 'M'};
Object.keys(SNAP_KEYS).forEach(function(where) {
    registerShortcut('FloatSnap' + where, 'Tiling: Snap Floating Window ' + where, 'Meta+Ctrl+Alt+' + SNAP_KEYS[where], function() { snap(where); });
});
registerShortcut('FloatCenter', 'Tiling: Centre Floating Window', 'Meta+C', centre);
registerShortcut('FloatCycleSize', 'Tiling: Cycle Floating Window Size', 'Meta+Shift+C', function() { cycle(1); });
registerShortcut('FloatCycleSizeBack', 'Tiling: Cycle Floating Window Size Backwards', 'Meta+Ctrl+C', function() { cycle(-1); });
workspace.windowRemoved.connect(function(w) {
    forget(w);
    placements = placements.filter(function(p) { return p.window !== w; });
});
print('FLOATTOOLS: loaded');
