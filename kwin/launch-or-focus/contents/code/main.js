// Launch or focus: one key per app (Omarchy-style).
//
//   App not running        -> start it (through the ashlar helper)
//   Running, not focused   -> jump to its most recent window: switches desktop,
//                             restores it if minimized, opens the scratchpad if
//                             it's in there
//   Already focused        -> next window of the same app (cycles)
//   With Shift             -> always a new window, on this desktop
//
// Eight slots. The app for each is [Script-ashlar-launch-or-focus] App1..App8 (a
// .desktop file id, set on the Ashlar settings page); keys are set in
// System Settings > Shortcuts > KWin ("Launch or Focus: App N", and
// "Launch New Window: App N" for the Shift variant).

var SLOTS = 8;
var DEFAULTS = {
    1: { app: "org.kde.konsole", key: "Meta+Return", newKey: "Meta+Shift+Return" },
    2: { app: "chromium", key: "Meta+B", newKey: "Meta+Shift+B" },
    3: { app: "org.kde.dolphin", key: "Meta+E", newKey: "Meta+Shift+E" },
    4: { app: "firefox", key: "Meta+Alt+B", newKey: "Meta+Alt+Shift+B" },
};

function appFor(slot) {
    return String(readConfig("App" + slot, DEFAULTS[slot] ? DEFAULTS[slot].app : "")).trim();
}

function lower(s) {
    return String(s || "").toLowerCase();
}

// A window belongs to an app if its .desktop id or class matches the id, or
// the class matches the id's last part (org.kde.kate -> kate).
function belongsTo(window, appId) {
    var id = lower(appId).replace(/\.desktop$/, "");
    var tail = id.split(".").pop();
    var cls = lower(window.resourceClass);
    return lower(window.desktopFileName) === id || cls === id || cls === tail;
}

function windowsOf(appId) {
    return workspace.windowList().filter(function (w) {
        return w.normalWindow && !w.deleted && belongsTo(w, appId);
    });
}

function inScratchpad(window) {
    return window.skipPager && !window.onAllDesktops;
}

function focus(window) {
    // Scratchpad windows (main or app pad): unhiding one makes the scratchpad
    // open that pad on this desktop, so no desktop switch for them.
    if (!inScratchpad(window) && !window.onAllDesktops && window.desktops.length > 0
        && window.desktops.indexOf(workspace.currentDesktop) === -1) {
        workspace.currentDesktop = window.desktops[0];
    }
    if (window.minimized) {
        window.minimized = false;
    }
    workspace.activeWindow = window;
}

function launch(appId) {
    callDBus("io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper", "Launch", appId);
}

function launchNew(slot) {
    var appId = appFor(slot);
    if (appId !== "") {
        launch(appId);
    }
}

function launchOrFocus(slot) {
    var appId = appFor(slot);
    if (appId === "") {
        return;
    }
    var mine = windowsOf(appId);
    if (mine.length === 0) {
        launch(appId);
        return;
    }
    var active = workspace.activeWindow;
    var at = mine.indexOf(active);
    if (at !== -1) {
        if (mine.length > 1) {
            focus(mine[(at + 1) % mine.length]);
        }
        return;
    }
    // Most recently used = highest in the stacking order.
    var order = workspace.stackingOrder;
    var best = mine[0];
    mine.forEach(function (w) {
        if (order.indexOf(w) > order.indexOf(best)) {
            best = w;
        }
    });
    focus(best);
}

for (var slot = 1; slot <= SLOTS; slot++) {
    (function (n) {
        registerShortcut("LaunchOrFocus" + n, "Launch or Focus: App " + n,
            DEFAULTS[n] ? DEFAULTS[n].key : "", function () { launchOrFocus(n); });
        registerShortcut("LaunchNew" + n, "Launch New Window: App " + n,
            DEFAULTS[n] ? DEFAULTS[n].newKey : "", function () { launchNew(n); });
    })(slot);
}
print("LAUNCHFOCUS: loaded, apps " + [1, 2, 3, 4, 5, 6, 7, 8].map(appFor).join(","));
