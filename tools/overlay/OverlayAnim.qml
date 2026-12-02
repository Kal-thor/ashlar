import QtQuick
import "overlayanim.js" as A

// Menu animation of one overlay menu's card (docs/OVERLAY-FADE.md › Menu animations).
// The window's dim stays with the KWin effect ashlar_overlay_fade (whole-window opacity, so
// nothing full-screen ever scales); this only moves the card inside the window.
//
// Use:  OverlayAnim { id: anim; window: win; config: data.anim; onClosed: Qt.quit() }
//       card:   scale: anim.cardScale; opacity: anim.cardOpacity; (y offset) anim.cardDy
//       window: color: Qt.rgba(0, 0, 0, 0.55 * anim.dim)
//       close:  print the action first, then anim.close(); quit in onClosed. The action never
//               waits for the animation.
// It starts by itself on the window's first frame (so the first frame shows the start state).
// Static cards (Fade, None, the old default) start at the end state and close at once: the
// effect's fade does everything, exactly as before menu animations.
Item {
    id: anim
    visible: false

    property var config: ({})          // the helper's JSON "anim" (see overlayanim.js)
    property bool sweepStyle: false    // theme picker in the Blades style: Blades sweep moves the blades
    property var window: null          // starts on its first frame (afterAnimating); null = call start() yourself
    property real screenHeight: window ? window.height : 1080
    property real screenWidth: window ? window.width : 1920
    property string name: ""           // debug log label
    readonly property bool debug: !!(config && config.debug === true)

    readonly property var plan: A.plan(config || ({}), { sweep: sweepStyle })
    property real progress: plan.animated ? 0 : 1   // 0 = start state, 1 = in place
    property real dim: 1                             // the QML-faded dim on an animated close
    property bool started: false
    property bool closing: false
    property bool isClosed: false
    property string phase: ""         // "open" | "close" while the wall-clock driver runs
    readonly property bool running: phase !== ""

    readonly property real cardOpacity: A.cardOpacity(plan, progress)
    readonly property real cardScale: A.cardScale(plan, progress)
    readonly property real cardDy: A.cardDy(plan, progress, screenHeight)
    readonly property real cardDx: A.cardDx(plan, progress, screenWidth)
    readonly property bool sweeping: plan.card === "sweep"

    signal closed()

    function easing(n) {
        switch (n) {
        case "OutBack": return Easing.OutBack
        case "InBack": return Easing.InBack
        case "OutQuint": return Easing.OutQuint
        case "InQuint": return Easing.InQuint
        case "InCubic": return Easing.InCubic
        case "Linear": return Easing.Linear
        }
        return Easing.OutCubic
    }
    // Blades sweep: state of blade k of n for a width (dx, opacity), see overlayanim.js
    function blade(k, n, width) { return A.bladeState(progress, k, n, width) }

    property double t0: 0
    function log(phase) {
        if (!debug) return
        console.info("MENUANIM " + name + " " + phase + " t=" + (Date.now() - t0)
                     + " p=" + progress.toFixed(4) + " scale=" + cardScale.toFixed(4)
                     + " dx=" + cardDx.toFixed(2) + " dy=" + cardDy.toFixed(2) + " op=" + cardOpacity.toFixed(4) + " dim=" + dim.toFixed(4))
    }

    function start() {
        if (started || closing) return
        started = true
        t0 = Date.now()
        if (debug) console.info("MENUANIM " + name + " plan " + JSON.stringify(plan))
        if (plan.animated) { progress = 0; phase = "open" }
        else progress = 1
        log("open-start")
    }
    // Plays the reverse, then emits closed(). Instant (closed() right away) for static cards.
    function close() {
        if (closing) return
        closing = true
        phase = ""
        t0 = Date.now()
        log("close-start")
        if (!plan.closeAnimated) { finish(); return }
        closeFrom = progress; dimFrom = dim
        phase = "close"
    }
    function finish() {
        if (isClosed) return
        isClosed = true
        log("closed")
        closed()
    }

    // Wall-clock driver: progress follows real elapsed time from the first frame, so a
    // new window's slow first frames make it skip ahead instead of starting late.
    property real closeFrom: 1
    property real dimFrom: 1
    function tick() {
        const el = Date.now() - t0
        if (phase === "open") {
            const d = plan.cardIn
            if (d <= 0 || el >= d) { progress = 1; phase = ""; log("open-end"); return }
            progress = A.ease(plan.easing, el / d)
        } else if (phase === "close") {
            const dc = plan.cardOut, dd = plan.closeDim
            progress = dc > 0 ? closeFrom * (1 - A.ease(plan.closeEasing, el / dc)) : 0
            dim = dd > 0 ? dimFrom * (1 - A.ease("InCubic", el / dd)) : 0
            if (el >= Math.max(dc, dd)) { progress = 0; dim = 0; phase = ""; finish() }
        }
    }
    FrameAnimation { running: anim.phase !== ""; onTriggered: anim.tick() }

    // afterAnimating: GUI thread, once per frame before the scene graph syncs (frameSwapped
    // comes from the render thread, so no JS there).
    Connections {
        target: anim.window
        ignoreUnknownSignals: true
        function onAfterAnimating() {
            if (!anim.started) anim.start()          // frame 1 (no wait, the driver is time-based)
            else if (anim.debug && (anim.running || anim.closing)) anim.log(anim.closing ? "close" : "open")
        }
    }
    // Never stuck at the start state if the window renders without frameSwapped (offscreen).
    Timer { interval: 250; running: anim.window !== null && !anim.started; onTriggered: anim.start() }
}
