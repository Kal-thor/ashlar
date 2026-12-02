import QtQuick
import QtCore
import org.kde.kwin
import "logic.js" as Logic

// Float memory: apps you last had floating open floating again, at the size and
// place you left them; apps you last had tiled open tiled. Per app, not per
// window. The logic (and why it can float a window before Krohnkite tiles it)
// is in logic.js; this file only connects it to KWin.
//
// Handler order matters: our windowAdded must run before Krohnkite's. KWin
// starts Krohnkite first at login, so ashlar-login-order reloads Krohnkite's
// config once this script (and the scratchpad) are up.
//
// State: ~/.local/state/ashlar/float-memory.conf (QtCore Settings, JSON).
// Settings: kwinrc [Script-ashlar-float-memory] RememberGeometry, FloatRules and
// RuledClasses (copies written by the settings page / ashlar-rules),
// Forget ({app: ms}) and ForgetAllBefore (ms) written by the settings page.
Item {
    id: root
    property bool live: true
    property var ctl: null
    property var queue: []   // [{at, fn}]

    Settings {
        id: store
        location: StandardPaths.writableLocation(StandardPaths.GenericStateLocation)
                  + "/ashlar/float-memory.conf"
        property string apps: "{}"
    }

    Timer { id: lazySave; interval: 5000; onTriggered: root.saveNow() }
    Timer {
        id: tick
        repeat: false
        onTriggered: root.runDue()
    }

    function saveNow() {
        lazySave.stop();
        if (ctl) ctl.save();
    }

    function later(fn, ms) {
        if (!ms) {
            Qt.callLater(function () { if (root.live) fn(); });
            return;
        }
        queue.push({ at: Date.now() + ms, fn: fn });
        arm();
    }
    function arm() {
        if (queue.length === 0) return;
        let next = queue[0].at;
        queue.forEach(q => { if (q.at < next) next = q.at; });
        tick.interval = Math.max(1, next - Date.now());
        tick.restart();
    }
    function runDue() {
        const now = Date.now();
        const due = queue.filter(q => q.at <= now + 1);
        queue = queue.filter(q => q.at > now + 1);
        due.forEach(q => { if (root.live) q.fn(); });
        arm();
    }

    function onCurrentDesktop(w) {
        if (w.onAllDesktops) return true;
        const cur = Workspace.currentDesktop;
        const ds = w.desktops;
        for (let i = 0; i < ds.length; i++) if (ds[i] === cur || ds[i].id === cur.id) return true;
        return false;
    }

    // The scratchpad (main or app pad) is up on this desktop: it claims new windows.
    function padShown() {
        const all = Workspace.stackingOrder;
        for (let i = 0; i < all.length; i++) {
            const w = all[i];
            if (w.skipSwitcher && w.skipPager && w.skipTaskbar && w.keepAbove && !w.minimized
                && w.normalWindow && !w.specialWindow && w.pid > 0 && w.resourceClass !== ""
                && String(w.resourceClass).indexOf("krunner") === -1 && onCurrentDesktop(w))
                return true;
        }
        return false;
    }

    readonly property var env: ({
        now: () => Date.now(),
        rect: (x, y, w, h) => Qt.rect(x, y, w, h),
        readConfig: (k, d) => KWin.readConfig(k, d),
        later: (fn, ms) => root.later(fn, ms),
        log: m => console.log(m),
        area: w => Workspace.clientArea(0 /* PlacementArea */, w),
        onCurrentDesktop: w => root.onCurrentDesktop(w),
        padShown: () => root.padShown(),
        requestSave: urgent => {
            if (urgent) Qt.callLater(root.saveNow);
            else if (!lazySave.running) lazySave.start();
        },
        load: () => store.apps,
        store: text => { store.apps = text; store.sync(); }
    })

    Connections {
        target: Workspace
        function onWindowAdded(w) { if (root.live && root.ctl) root.ctl.windowAdded(w); }
        function onWindowRemoved(w) { if (root.live && root.ctl) root.ctl.windowRemoved(w); }
    }
    Connections {
        target: Options
        function onConfigChanged() { if (root.live && root.ctl) root.ctl.configChanged(); }
    }

    Component.onCompleted: {
        ctl = Logic.createController(env);
        ctl.start(Workspace.stackingOrder);
    }
    Component.onDestruction: {
        if (ctl) {
            if (lazySave.running) ctl.save();
            ctl.stop();
        }
        live = false;
    }
}
