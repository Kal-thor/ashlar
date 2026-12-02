// Live-test logger (loaded only by live-test.py, unloaded afterwards).
// Prints frame geometry / tiled state of the kmlive-* test windows on change,
// and offers keyless focus actions so the test never guesses at focus.
function tests() {
    return workspace.windowList().filter(function (w) { return /^kmlive-/.test(w.caption || ""); });
}
function byCaption(c) { return tests().filter(function (w) { return w.caption === c; })[0] || null; }
["A", "B", "C"].forEach(function (n) {
    registerShortcut("KMLiveFocus" + n, "km live test: focus " + n, "", function () {
        var w = byCaption("kmlive-" + n);
        if (w) workspace.activeWindow = w;
    });
});
var last = {};
var t = new QTimer();
t.interval = 25;
t.timeout.connect(function () {
    var act = workspace.activeWindow;
    tests().forEach(function (w) {
        var g = w.frameGeometry, a = workspace.clientArea(0, w);
        var s = [Math.round(g.x), Math.round(g.y), Math.round(g.width), Math.round(g.height),
                 w.keepBelow ? 1 : 0, w === act ? 1 : 0,
                 Math.round(a.x), Math.round(a.y), Math.round(a.width), Math.round(a.height)].join(" ");
        if (last[w.caption] !== s) { last[w.caption] = s; print("KMLIVE " + w.caption + " " + s); }
    });
});
t.start();
print("KMLIVE ready");
