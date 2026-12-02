import QtQuick
import QtCore
import org.kde.kwin

// Desktop memory: puts windows back on the desktop they were on before the
// session ended (logout, or a flat battery).
//
// It keeps a live record of every normal window's desktop in
// ~/.local/state/ashlar/desktop-memory.conf. For the first few minutes
// after login (RestoreMinutes), each window that opens claims the best
// matching record: same app and title, else the oldest unclaimed record for
// that app, and goes back to that desktop. After that, new windows open
// wherever you are, as usual.
//
// Apps that don't come back by themselves (no window from them, and none of
// their records claimed) are listed under "reopen" for the ashlar-reopen
// login helper, which starts them; their windows then claim their records here.
//
// When you log out every window closes at once, so closed windows stay in the
// record for a minute instead of vanishing. Records nobody claimed survive
// until the restore period ends, so a quick second relog loses nothing.
Item {
    id: root

    readonly property double restoreMs: KWin.readConfig("RestoreMinutes", 3) * 60000
    readonly property int closeGraceMs: 60000
    readonly property double startedAt: Date.now()

    property var saved: []   // records from the previous session
    property var live: ({})  // internalId -> record, this session

    Settings {
        id: store
        location: StandardPaths.writableLocation(StandardPaths.GenericStateLocation)
                  + "/ashlar/desktop-memory.conf"
        property string windows: "[]"
        property string reopen: "[]"
        property string openCounts: "{}"
        property double sessionStart: 0
    }

    Timer { id: saveTimer; interval: 1500; onTriggered: root.save() }
    // Drops closed windows once their grace has passed, and the old session's
    // unclaimed records once the restore period is over.
    Timer { id: pruneTimer; interval: root.closeGraceMs + 1000; onTriggered: root.save() }
    Timer { interval: root.restoreMs + 1000; running: true; onTriggered: root.save() }
    // Keeps the reopen list fresh for the login helper while restoring.
    Timer {
        interval: 5000; repeat: true; running: true
        onTriggered: { if (!root.restoring()) stop(); root.save(); }
    }

    function restoring() { return Date.now() - startedAt < restoreMs; }

    function eligible(w) {
        return w && w.normalWindow && !w.transient && !w.specialWindow
            && w.resourceClass !== "" && w.pid > 0;
    }

    function desktopById(id) {
        const all = Workspace.desktops;
        for (let i = 0; i < all.length; i++) {
            if (all[i].id === id) return all[i];
        }
        return null;
    }

    function indexOfDesktop(desktop) {
        const all = Workspace.desktops;
        for (let i = 0; i < all.length; i++) {
            if (all[i] === desktop) return i;
        }
        return -1;
    }

    // Title changes are frequent (terminals, browsers) and only help matching, so
    // they mark the record dirty instead of writing straight away.
    property bool dirty: false
    Timer { interval: 30000; repeat: true; running: true; onTriggered: if (root.dirty) root.save() }

    function record(w, quiet) {
        // In the scratchpad (skip-pager): keep the desktop it had before.
        if (!eligible(w) || w.skipPager) return;
        const desktops = w.desktops;
        live[String(w.internalId)] = {
            cls: w.resourceClass,
            app: w.desktopFileName,
            caption: w.caption,
            all: w.onAllDesktops,
            desktop: desktops.length === 1 ? desktops[0].id : "",
            index: desktops.length === 1 ? indexOfDesktop(desktops[0]) : -1,
            closedAt: 0
        };
        if (quiet) dirty = true;
        else saveTimer.restart();
    }

    function save() {
        dirty = false;
        const now = Date.now();
        const out = [];
        for (const k in live) {
            const e = live[k];
            if (e.closedAt && now - e.closedAt > closeGraceMs) {
                delete live[k];
                continue;
            }
            out.push(e);
        }
        if (restoring()) {
            saved.forEach(s => { if (!s.claimed) out.push(s); });
        }
        store.windows = JSON.stringify(out.map(e => ({
            cls: e.cls, app: e.app, caption: e.caption, all: e.all,
            desktop: e.desktop, index: e.index, closedAt: 0
        })));
        store.reopen = JSON.stringify(reopenList());
        store.openCounts = JSON.stringify(openCounts());
        store.sessionStart = startedAt;
        store.sync();
    }

    // One entry per app that was open last session but has no window back yet.
    function reopenList() {
        if (!restoring()) return [];
        const open = {};
        for (const k in live) {
            if (!live[k].closedAt) open[live[k].cls] = true;
        }
        const claimed = {};
        saved.forEach(s => { if (s.claimed) claimed[s.cls] = true; });
        const out = [];
        const seen = {};
        saved.forEach(s => {
            if (s.claimed || claimed[s.cls] || open[s.cls]) return;
            // "windows": how many it had last session, so the login helper
            // can open that many (apps that allow more than one window).
            if (seen[s.cls]) { seen[s.cls].windows++; return; }
            seen[s.cls] = { cls: s.cls, app: s.app, caption: s.caption, windows: 1 };
            out.push(seen[s.cls]);
        });
        return out;
    }

    // Open windows per app right now, so the helper can tell a launch worked.
    function openCounts() {
        const n = {};
        for (const k in live) {
            if (!live[k].closedAt) n[live[k].cls] = (n[live[k].cls] || 0) + 1;
        }
        return n;
    }

    // The best unclaimed record for this window: same app and title, else the
    // oldest one for the same app.
    function claim(w) {
        let best = -1;
        for (let i = 0; i < saved.length; i++) {
            const s = saved[i];
            if (s.claimed || s.cls !== w.resourceClass) continue;
            if (s.caption === w.caption) { best = i; break; }
            if (best === -1) best = i;
        }
        if (best === -1) return null;
        saved[best].claimed = true;
        return saved[best];
    }

    function restore(w) {
        const s = claim(w);
        if (s === null) return;
        if (s.all) {
            w.onAllDesktops = true;
            console.log("DESKMEM: " + w.resourceClass + " -> all desktops");
            return;
        }
        let target = desktopById(s.desktop) || Workspace.desktops[s.index] || null;
        // Dynamic desktops may have removed it while it was empty: make it again.
        if (target === null && s.index >= 0 && s.index < 20) {
            for (let i = Workspace.desktops.length; i <= s.index; i++) {
                Workspace.createDesktop(i, "Desktop " + (i + 1));
            }
            target = Workspace.desktops[s.index] || null;
        }
        if (target === null) return;
        const now = w.desktops;
        if (now.length === 1 && now[0] === target) return;
        w.desktops = [target];
        console.log("DESKMEM: " + w.resourceClass + " '" + String(w.caption).slice(0, 40)
                    + "' -> " + target.name);
    }

    // These connections outlive the script if it is unloaded (window signals
    // aren't tied to this Item), so each checks the script is still alive.
    function watch(w) {
        w.desktopsChanged.connect(() => { if (root.live) record(w); });
        w.captionChanged.connect(() => { if (root.live && root.live[String(w.internalId)]) record(w, true); });
        w.skipPagerChanged.connect(() => { if (root.live) record(w); });
    }

    Connections {
        target: Workspace
        function onWindowAdded(w) {
            if (!root.eligible(w)) return;
            // Scratchpad windows carry skipSwitcher too; a window with only
            // skipPager here is float-memory's brief marker, so restore it.
            if (root.restoring() && !w.skipSwitcher) root.restore(w);
            root.watch(w);
            root.record(w);
        }
        function onWindowRemoved(w) {
            const e = root.live[String(w.internalId)];
            if (e) {
                e.closedAt = Date.now();
                saveTimer.restart();
                pruneTimer.restart();
            }
        }
    }

    Component.onCompleted: {
        try {
            saved = JSON.parse(store.windows);
        } catch (e) {
            saved = [];
        }
        // Windows already open (a script reload, or an app that beat us at
        // login) are where they are: they claim their record without moving.
        const existing = Workspace.stackingOrder.filter(w => eligible(w));
        existing.forEach(w => { if (!w.skipPager) claim(w); watch(w); record(w); });
        console.log("DESKMEM: loaded, " + saved.length + " saved, " + existing.length
                    + " already open, restoring for " + Math.round(restoreMs / 60000) + " min");
        save();
    }
}
