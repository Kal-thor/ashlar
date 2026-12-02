// Isolated-test helper for the popup-aware hover scenarios (nested KWin only).
// Three columns: cfA | cfB | cfC (popupclient.qml). Prints CFSTATE (pointer +
// active caption) and CFPOPUP lines for windows that open/close.
function byCaption(c) {
    var ws = workspace.windowList();
    for (var i = 0; i < ws.length; i++) if (ws[i].caption === c) return ws[i];
    return null;
}
function place() {
    var a = byCaption("cfA"), b = byCaption("cfB"), c = byCaption("cfC");
    if (a) a.frameGeometry = {x: 0, y: 0, width: 400, height: 800};
    if (b) b.frameGeometry = {x: 440, y: 0, width: 400, height: 800};
    if (c) c.frameGeometry = {x: 880, y: 0, width: 400, height: 800};
}
function swapAB() { // windows move under a still pointer
    var a = byCaption("cfA"), b = byCaption("cfB");
    var ga = a.frameGeometry, gb = b.frameGeometry;
    a.frameGeometry = {x: gb.x, y: gb.y, width: gb.width, height: gb.height};
    b.frameGeometry = {x: ga.x, y: ga.y, width: ga.width, height: ga.height};
}
registerShortcut("CFTestFocusA", "cf test focus A", "Meta+F11", function () { workspace.activeWindow = byCaption("cfA"); });
registerShortcut("CFTestFocusB", "cf test focus B", "Meta+F12", function () { workspace.activeWindow = byCaption("cfB"); });
registerShortcut("CFTestFocusC", "cf test focus C", "Meta+F10", function () { workspace.activeWindow = byCaption("cfC"); });
registerShortcut("CFTestPlace", "cf test place", "Meta+F7", place);
registerShortcut("CFTestSwap", "cf test swap A/B", "Meta+F6", swapAB);
registerShortcut("CFTestMinB", "cf test minimize B", "Meta+F9", function () { var b = byCaption("cfB"); b.minimized = !b.minimized; print("CFMIN cfB minimized=" + b.minimized); });
registerShortcut("CFTestFullA", "cf test fullscreen A", "Meta+F8", function () { var a = byCaption("cfA"); a.fullScreen = !a.fullScreen; });
registerShortcut("CFTestOverlap", "cf test overlap A under B", "", function () {
    var a = byCaption("cfA"), b = byCaption("cfB");
    a.frameGeometry = {x: 0, y: 0, width: 600, height: 800};
    workspace.raiseWindow(b);
});
function topOfAB() {
    var order = workspace.stackingOrder, top = "";
    for (var i = 0; i < order.length; i++) if (order[i].caption === "cfA" || order[i].caption === "cfB") top = order[i].caption;
    return top;
}
var lastTop = "";
workspace.windowAdded.connect(function (w) {
    print("CFPOPUP added " + w.caption + " popupWindow=" + w.popupWindow + " transient=" + w.transient);
    if (w.caption === "cfC-panel") {
        // Like a Plasma applet popup: above, off the taskbar.
        w.keepAbove = true; w.skipTaskbar = true;
        w.frameGeometry = {x: 900, y: 450, width: 300, height: 200};
    }
});
workspace.windowRemoved.connect(function (w) { print("CFPOPUP removed " + w.caption); });
place();
var last = "";
var t = new QTimer();
t.interval = 20;
t.timeout.connect(function () {
    var p = workspace.cursorPos, w = workspace.activeWindow;
    var s = Math.round(p.x) + " " + Math.round(p.y) + " " + (w ? w.caption : "none");
    if (s !== last) { last = s; print("CFSTATE " + s); }
    var top = topOfAB();
    if (top !== lastTop) { lastTop = top; print("CFTOP " + top); }
});
t.start();
print("CFSCRIPT ready");
