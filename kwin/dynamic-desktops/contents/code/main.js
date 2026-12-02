// Dynamic desktops (Hyprland-style workspaces, in Plasma's terms).
//
// - Desktops are made when you go to them: Meta+7 with three desktops creates
//   4-7 and switches; Meta+Shift+7 / Meta+Ctrl+Shift+7 create it and move there.
// - There's always one empty desktop after the last one in use, and empty ones
//   at the end go away. Empty desktops in the middle stay, so a desktop's
//   number never changes under you (Plasma numbers desktops by position).
// - The desktop you're looking at is never removed.
//
// Settings, [Script-ashlar-dynamic-desktops]:
//   Dynamic=true      add/remove automatically (the keys work either way)
//   MinDesktops=1     always keep at least this many
//
// Windows in the scratchpad or on all desktops don't keep a desktop alive.

var KEYS = 9;
var SETTLE_MS = 300; // let a burst of window changes finish before tidying up

function dynamicOn() {
    return String(readConfig("Dynamic", true)) !== "false";
}

function minDesktops() {
    return Math.max(1, Number(readConfig("MinDesktops", 1)) || 1);
}

function indexOf(desktop) {
    return workspace.desktops.indexOf(desktop);
}

function after(delayMs, callback) {
    var timer = new QTimer();
    timer.singleShot = true;
    timer.interval = delayMs;
    timer.timeout.connect(callback);
    timer.start();
    return timer;
}

// Highest desktop index that holds a window that should keep it, or -1.
function lastUsed() {
    var last = -1;
    workspace.windowList().forEach(function (w) {
        if (!w.normalWindow || w.deleted || w.skipPager || w.onAllDesktops) {
            return;
        }
        w.desktops.forEach(function (d) {
            last = Math.max(last, indexOf(d));
        });
    });
    return last;
}

// Make sure desktops 1..count exist.
function ensure(count) {
    for (var i = workspace.desktops.length; i < count; i++) {
        workspace.createDesktop(i, "Desktop " + (i + 1));
    }
}

function tidy() {
    pending = null;
    if (!dynamicOn()) {
        return;
    }
    var current = indexOf(workspace.currentDesktop);
    // used ones + one spare; at least the one you're on and the minimum
    var target = Math.max(minDesktops(), lastUsed() + 2, current + 1);
    ensure(target);
    while (workspace.desktops.length > target) {
        var last = workspace.desktops[workspace.desktops.length - 1];
        if (last === workspace.currentDesktop) {
            break;
        }
        workspace.removeDesktop(last);
    }
}

var pending = null;
function scheduleTidy() {
    if (pending === null) {
        pending = after(SETTLE_MS, tidy);
    }
}

function watch(w) {
    if (w.desktopsChanged) {
        w.desktopsChanged.connect(scheduleTidy);
    }
}

function invokeKwin(name) {
    callDBus("org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component", "invokeShortcut", name);
}

function switchTo(n) {
    ensure(n);
    workspace.currentDesktop = workspace.desktops[n - 1];
}

// The usual move actions do the rest (the scratchpad's handles its own windows).
function moveFollow(n) {
    ensure(n);
    invokeKwin("WindowToDesktopFollow" + n);
}

function move(n) {
    ensure(n);
    invokeKwin("Window to Desktop " + n);
}

workspace.windowList().forEach(watch);
workspace.windowAdded.connect(function (w) {
    watch(w);
    scheduleTidy();
});
workspace.windowRemoved.connect(scheduleTidy);
workspace.currentDesktopChanged.connect(scheduleTidy);

for (var key = 1; key <= KEYS; key++) {
    (function (n) {
        registerShortcut("DynamicDesktop" + n, "Desktops: Switch to Desktop " + n, "Meta+" + n,
            function () { switchTo(n); });
        registerShortcut("DynamicMoveFollow" + n, "Desktops: Move Window to Desktop " + n + " and Follow",
            "Meta+Shift+" + n, function () { moveFollow(n); });
        registerShortcut("DynamicMove" + n, "Desktops: Move Window to Desktop " + n,
            "Meta+Ctrl+Shift+" + n, function () { move(n); });
    })(key);
}

scheduleTidy();
print("DYNDESK: loaded, dynamic=" + dynamicOn() + ", " + workspace.desktops.length + " desktops");
