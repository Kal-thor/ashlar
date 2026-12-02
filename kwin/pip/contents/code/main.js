// Picture-in-picture pinning: a video popped out of the browser goes to a
// corner, stays on top of everything and shows on every desktop.
//
// Settings, [Script-ashlar-pip]:
//   Titles       comma-separated title snippets that mark a PiP window
//   Corner       top-left | top-right | bottom-left | bottom-right
//   SizePercent  width as % of the screen (height follows the video's shape)
//   Margin       gap to the screen edge, px
//
// Krohnkite already floats these windows (float rules on the settings page).
// Once you move or resize one yourself it stays where you put it.

var DEFAULT_TITLES = "Picture-in-Picture,Picture in picture";
var KROHNKITE_DELAY_MS = 250; // Krohnkite's float commit can move it back and reset the layer

function setting(key, fallback) {
    return readConfig(key, fallback);
}

function titles() {
    return String(setting("Titles", DEFAULT_TITLES)).toLowerCase().split(",")
        .map(function (s) { return s.trim(); }).filter(function (s) { return s !== ""; });
}

function isPip(window) {
    if (!window || window.deleted || !(window.normalWindow || window.utility || window.dialog)) {
        return false;
    }
    var caption = String(window.caption).toLowerCase();
    return titles().some(function (t) { return caption.indexOf(t) !== -1; });
}

function after(delayMs, callback) {
    var timer = new QTimer();
    timer.singleShot = true;
    timer.interval = delayMs;
    timer.timeout.connect(callback);
    timer.start();
}

function cornerRect(window) {
    var area = workspace.clientArea(0, window.output || workspace.activeScreen, workspace.currentDesktop);
    var g = window.frameGeometry;
    var ratio = g.width > 0 && g.height > 0 ? g.height / g.width : 9 / 16;
    var width = Math.round(area.width * Math.min(60, Math.max(10, setting("SizePercent", 25))) / 100);
    var height = Math.round(width * ratio);
    var margin = setting("Margin", 16);
    var corner = String(setting("Corner", "bottom-right"));
    var left = corner.indexOf("left") !== -1;
    var top = corner.indexOf("top") !== -1;
    return {
        x: left ? area.x + margin : area.x + area.width - width - margin,
        y: top ? area.y + margin : area.y + area.height - height - margin,
        width: width,
        height: height
    };
}

var pinned = []; // { window, placed, movedByUser }

function entryOf(window) {
    for (var i = 0; i < pinned.length; i++) {
        if (pinned[i].window === window) {
            return pinned[i];
        }
    }
    return null;
}

function pin(window) {
    if (entryOf(window)) {
        return;
    }
    var entry = { window: window, movedByUser: false };
    pinned.push(entry);
    window.onAllDesktops = true;
    window.keepAbove = true;
    window.frameGeometry = cornerRect(window);
    after(KROHNKITE_DELAY_MS, function () {
        if (window.deleted || entry.movedByUser) {
            return;
        }
        window.keepAbove = true;
        window.frameGeometry = cornerRect(window);
    });
    window.keepAboveChanged.connect(function () {
        if (!window.keepAbove && !window.minimized && !window.deleted && entryOf(window)) {
            after(0, function () {
                if (!window.deleted && entryOf(window)) {
                    window.keepAbove = true;
                }
            });
        }
    });
    window.interactiveMoveResizeFinished.connect(function () {
        entry.movedByUser = true;
    });
    print("PIP: pinned " + window.resourceClass + " '" + window.caption + "'");
}

workspace.windowAdded.connect(function (window) {
    if (isPip(window)) {
        pin(window);
        return;
    }
    // Some browsers set the title a moment after the window appears.
    if (window.normalWindow || window.utility) {
        window.captionChanged.connect(function () {
            if (!entryOf(window) && isPip(window)) {
                pin(window);
            }
        });
    }
});

if (workspace.windowRemoved) {
    workspace.windowRemoved.connect(function (window) {
        pinned = pinned.filter(function (e) { return e.window !== window; });
    });
}

workspace.windowList().forEach(function (window) {
    if (isPip(window)) {
        pin(window);
    }
});
print("PIP: loaded, titles " + titles().join(","));
