// Isolated-test helper (nested KWin only): focus shortcuts and a geometry/focus log.
function byCaption(c) {
    var ws = workspace.windowList();
    for (var i = 0; i < ws.length; i++) if (ws[i].caption === c) return ws[i];
    return null;
}
function place() {
    var a = byCaption("kmA"), b = byCaption("kmB");
    if (a) a.frameGeometry = {x: 100, y: 100, width: 600, height: 400};
    if (b) b.frameGeometry = {x: 900, y: 100, width: 300, height: 300};
    workspace.activeWindow = a;
}
registerShortcut("KMTestFocusA", "km test focus A", "Meta+F11", function () { workspace.activeWindow = byCaption("kmA"); });
registerShortcut("KMTestFocusB", "km test focus B", "Meta+F12", function () { workspace.activeWindow = byCaption("kmB"); });
registerShortcut("KMTestPlace", "km test place", "Meta+F7", place);
var last = "";
var t = new QTimer();
t.interval = 20;
t.timeout.connect(function () {
    var a = byCaption("kmA"), w = workspace.activeWindow;
    if (!a) return;
    var g = a.frameGeometry;
    var s = Math.round(g.x) + " " + Math.round(g.y) + " " + Math.round(g.width) + " " + Math.round(g.height) + " " + (w ? w.caption : "none");
    if (s !== last) { last = s; print("KMSTATE " + s); }
});
t.start();
print("KMSCRIPT ready");
