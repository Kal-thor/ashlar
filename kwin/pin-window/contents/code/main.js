// Manual pinning uses stock Krohnkite's floatSkipPagerWindows integration.
// Unlike scratchpads, pins remain in the taskbar and switcher.
var pins = [];
function later(ms, fn) {
    var timer = new QTimer(); timer.singleShot = true; timer.interval = ms;
    timer.timeout.connect(fn); timer.start();
}
function entryFor(w) {
    return pins.filter(function(e) { return e.window === w; })[0];
}
function restore(e) {
    var w = e.window;
    pins = pins.filter(function(p) { return p !== e; });
    if (w.deleted) return;
    w.onAllDesktops = e.all;
    if (!e.all) {
        var surviving = e.desktops.filter(function(d) { return workspace.desktops.indexOf(d) !== -1; });
        w.desktops = surviving.length ? surviving : [workspace.currentDesktop];
    }
    w.skipPager = e.pager;
    w.keepAbove = e.above;
    print('PIN: restored ' + w.caption);
}
function togglePin() {
    var w = workspace.activeWindow, old = entryFor(w);
    if (old) { restore(old); return; }
    if (!w || w.deleted || !w.normalWindow || w.transient || w.skipPager || w.skipSwitcher || w.skipTaskbar
        || /picture-in-picture|picture in picture/i.test(w.caption)) return;
    var g = w.frameGeometry;
    var e = {window:w, pager:w.skipPager, above:w.keepAbove, all:w.onAllDesktops,
        desktops:w.desktops.map(function(d) { return d; }),
        tiled:w.keepBelow, moved:false, geometry:{x:g.x,y:g.y,width:g.width,height:g.height}};
    pins.push(e);
    if (e.tiled) w.skipPager = true;
    w.onAllDesktops = true;
    w.keepAbove = true;
    var area = workspace.clientArea(0, w);
    var percent = Math.max(20, Math.min(100, Number(readConfig('SizePercent', 60))));
    var size = {width:Math.round(area.width*percent/100), height:Math.round(area.height*percent/100)};
    size.x = area.x + Math.round((area.width-size.width)/2);
    size.y = area.y + Math.round((area.height-size.height)/2);
    if (e.tiled) w.frameGeometry = size;
    later(250, function() {
        if (w.deleted || entryFor(w) !== e) return;
        w.keepAbove = true;
        if (e.tiled && !e.moved) w.frameGeometry = size;
    });
    w.keepAboveChanged.connect(function() {
        if (!w.keepAbove && entryFor(w) === e) later(0, function() {
            if (!w.deleted && entryFor(w) === e) w.keepAbove = true;
        });
    });
    w.skipSwitcherChanged.connect(function() {
        // A scratchpad has taken ownership. Never fight its layer/desktop hooks.
        if (w.skipSwitcher) pins = pins.filter(function(p) { return p !== e; });
    });
    w.interactiveMoveResizeFinished.connect(function() { e.moved = true; });
    print('PIN: pinned ' + w.caption);
}
registerShortcut('PinWindow', 'Tiling: Pin / Unpin Window', 'Meta+Ctrl+P', togglePin);
registerShortcut('UnpinAllWindows', 'Tiling: Restore All Pinned Windows', '', function() { pins.slice().forEach(restore); });
workspace.windowRemoved.connect(function(w) { pins = pins.filter(function(e) { return e.window !== w; }); });
print('PIN: loaded');
