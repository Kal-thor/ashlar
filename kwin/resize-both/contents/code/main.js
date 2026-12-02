// Krohnkite 0.9.11 negates the step when falling back to west/north,
// although RectDelta is outward-positive on every edge. Match that boundary
// choice for ordinary Below-layer tiles. This is a setup-specific heuristic:
// manually kept-below floats and Krohnkite docks are not supported by it.
// Guarded by krohnkite-deps.json; remove when the upstream bug is fixed.
function ordinaryTile(w) {
    return w.normalWindow && w.keepBelow && !w.keepAbove && !w.skipPager
        && !w.minimized && !w.fullScreen && !w.specialWindow;
}
function resizeAction(w, axis, grow) {
    if (ordinaryTile(w)) {
        var g = w.frameGeometry;
        var edge = axis === "Width" ? g.x + g.width : g.y + g.height;
        var beyond = workspace.windowList().some(function (other) {
            if (other === w || !ordinaryTile(other) || other.output !== w.output) return false;
            if (!other.onAllDesktops && other.desktops.indexOf(workspace.currentDesktop) === -1) return false;
            if (other.activities.length && other.activities.indexOf(workspace.currentActivity) === -1) return false;
            return (axis === "Width" ? other.frameGeometry.x : other.frameGeometry.y) >= edge;
        });
        if (!beyond) grow = !grow;
    }
    return "Scratchpad" + (grow ? "Grow" : "Shrink") + axis;
}

// Route through the existing scratchpad-aware actions; stock Krohnkite remains untouched.
function resizeBoth(grow) {
    var window = workspace.activeWindow;
    if (!window || !window.normalWindow || !window.resizeable) return;
    callDBus("org.kde.kglobalaccel", "/component/kwin",
        "org.kde.kglobalaccel.Component", "invokeShortcut", resizeAction(window, "Width", grow), function () {
            if (workspace.activeWindow !== window) return;
            // The wrappers themselves issue another asynchronous D-Bus call.
            // A reply here does not mean the Wayland width configure is applied.
            var timer = new QTimer();
            timer.singleShot = true;
            timer.interval = 150;
            timer.timeout.connect(function () {
                if (workspace.activeWindow !== window) return;
                callDBus("org.kde.kglobalaccel", "/component/kwin",
                    "org.kde.kglobalaccel.Component", "invokeShortcut", resizeAction(window, "Height", grow));
            });
            timer.start();
        });
}
// One axis, one step: used by the keyboard resize mode (float-tools) for tiles and pads.
function resizeAxis(axis, grow) {
    var window = workspace.activeWindow;
    if (!window || !window.normalWindow || !window.resizeable) return;
    callDBus("org.kde.kglobalaccel", "/component/kwin",
        "org.kde.kglobalaccel.Component", "invokeShortcut", resizeAction(window, axis, grow));
}
registerShortcut("ResizeWidthGrow", "Tiling: Grow Window Width (edge-aware)", "", function () { resizeAxis("Width", true); });
registerShortcut("ResizeWidthShrink", "Tiling: Shrink Window Width (edge-aware)", "", function () { resizeAxis("Width", false); });
registerShortcut("ResizeHeightGrow", "Tiling: Grow Window Height (edge-aware)", "", function () { resizeAxis("Height", true); });
registerShortcut("ResizeHeightShrink", "Tiling: Shrink Window Height (edge-aware)", "", function () { resizeAxis("Height", false); });
registerShortcut("ResizeBothGrow", "Tiling: Grow Window", "", function () { resizeBoth(true); });
registerShortcut("ResizeBothShrink", "Tiling: Shrink Window", "", function () { resizeBoth(false); });
