"use strict";
// The Geometry Change effect animates a scripted shrink from the old size; with the
// rounded-corners effect the area the old frame covered is not always damaged, so a
// strip of the old window stays on screen (and flickers while the animated border
// keeps repainting). Repaint the whole screen across and just after the animation.
print("RESIZEREPAINT: loaded");
// Scripted effects have no QTimer: run a no-op Generic animation that lasts as long
// as the geometry animation, and repaint when it ends.
effect.animationEnded.connect(function () { effects.addRepaintFull(); });
function burst(window) {
    effects.addRepaintFull();
    animate({
        window: window,
        duration: animationTime(250) + 80,
        animations: [{ type: Effect.Generic, from: 0, to: 1 }]
    });
}
function manage(w) {
    w.windowFrameGeometryChanged.connect(function (window, old) {
        if (window.move || window.resize) return;      // interactive: KWin handles it
        var g = window.geometry;
        if (g.width >= old.width && g.height >= old.height) return;  // only shrinks leave stale area
        burst(window);
    });
}
effects.windowAdded.connect(manage);
effects.stackingOrder.forEach(manage);
