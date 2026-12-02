// Isolated-test helper script (loaded only into the nested test KWin).
function byCaption(c) {
    var ws = workspace.windowList();
    for (var i = 0; i < ws.length; i++) if (ws[i].caption === c) return ws[i];
    return null;
}
function place() {
    var a = byCaption("cfA"), b = byCaption("cfB");
    if (a) a.frameGeometry = {x: 0, y: 0, width: 600, height: 800};
    if (b) b.frameGeometry = {x: 680, y: 0, width: 600, height: 800};
}
registerShortcut("CFTestFocusA", "cf test focus A", "Meta+F11", function () { workspace.activeWindow = byCaption("cfA"); });
registerShortcut("CFTestFocusB", "cf test focus B", "Meta+F12", function () { workspace.activeWindow = byCaption("cfB"); });
registerShortcut("CFTestFullA", "cf test fullscreen A", "Meta+F8", function () { var a = byCaption("cfA"); a.fullScreen = !a.fullScreen; });
registerShortcut("CFTestPlace", "cf test place", "Meta+F7", place);
place();
var last = "";
var t = new QTimer();
t.interval = 20;
t.timeout.connect(function () {
    var p = workspace.cursorPos, w = workspace.activeWindow;
    var s = Math.round(p.x) + " " + Math.round(p.y) + " " + (w ? w.caption : "none");
    if (s !== last) { last = s; print("CFSTATE " + s); }
});
t.start();
print("CFSCRIPT ready");
