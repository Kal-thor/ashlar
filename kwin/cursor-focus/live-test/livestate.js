// Live-test state reporter: pointer position + active window, on change.
var last = "";
var t = new QTimer();
t.interval = 20;
t.timeout.connect(function () {
    var p = workspace.cursorPos, w = workspace.activeWindow;
    var s = Math.round(p.x) + " " + Math.round(p.y) + " " + (w ? w.resourceClass + " " + (w.appletPopup ? "appletPopup" : "-") + " " + w.caption : "none - -");
    if (s !== last) { last = s; print("HVSTATE " + s); }
});
t.start();
workspace.windowList().forEach(function (w) {
    if (String(w.caption).indexOf("hovtest-") === 0 || String(w.caption).indexOf("hovtest-") > 0)
        print("HVWIN " + w.caption + " " + Math.round(w.x) + " " + Math.round(w.y) + " " + Math.round(w.width) + " " + Math.round(w.height));
});
workspace.windowAdded.connect(function (w) {
    print("HVADDED " + w.resourceClass + " appletPopup=" + w.appletPopup + " popupWindow=" + w.popupWindow + " " + w.caption);
});
workspace.windowRemoved.connect(function (w) {
    print("HVREMOVED " + w.resourceClass + " " + w.caption);
});
print("HVSTATE-READY");
