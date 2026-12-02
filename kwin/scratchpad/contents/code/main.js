// Omarchy-style scratchpad for KWin, with its own tiling.
//   Meta+S      open or close the scratchpad over the current desktop, even if empty
//   Meta+Alt+S  send the active window to the scratchpad, or take it back out
// The focus, move and resize shortcuts below belong to this script. While the
// scratchpad is open they act on its windows, otherwise they are passed on to
// the matching Krohnkite action, so they can be rebound in one place.
// Apps launched while it is open land in it. Moving an open scratchpad window to
// a desktop takes it out and tiles it there. That reacts to the desktop changing
// rather than to a key, so it works with any binding. The Window to Desktop and
// Follow shortcuts live here because leaving the scratchpad has to finish before
// the desktop can change. The ashlar_scratchpad_dim effect darkens the background and fades scratchpad windows in and out.
//
// The scratchpad acts like its own desktop: switching desktops puts it away, and
// nothing in it touches the tiling behind it.
//
// Krohnkite runs with floatSkipPagerWindows, so it floats any window hidden from
// the pager and re-decides as soon as that flag changes. Scratchpad windows carry
// the flag, so marking a window is all it takes to lift it out of the background
// tiling, and clearing it hands the window back. New windows are claimed inside
// windowAdded: if this script hears of them before Krohnkite does, Krohnkite never
// tiles them at all. Which windows Krohnkite floats on its own is worked out here
// too (FloatRules mirrors Krohnkite's floatConfig), so nothing waits on it.
// Krohnkite removes the title bar from tiled windows (noTileBorder), so noBorder
// tells us a window's state before it enters the scratchpad. A re-tiled window
// lands on the keep-below layer, which is how a Toggle Float on a scratchpad
// window is spotted.

// Settings live in System Settings > Window Management > KWin Scripts > Scratchpad.
// They are read where they are used, so a change needs no reload.
function overlayRatio() {
    return readConfig("OverlayPercent", 97) / 100;
}

function tileGap() {
    return readConfig("TileGap", 5);
}

function resizeStep() {
    return readConfig("ResizeStep", 60);
}

// Same format as Krohnkite's floatConfig: class[,class][:title]:params, one per
// line, "#" comments, [title] for a case-insensitive substring match.
function floatRules() {
    return String(readConfig("FloatRules", "")).split("\n").map(function (line) {
        return line.trim();
    }).filter(function (line) {
        return line !== "" && line.charAt(0) !== "#" && line.split(":").length <= 3;
    }).map(function (line) {
        var parts = line.split(":");
        var params = parts.length > 1 ? parts[parts.length - 1] : "";
        var keepsTiling = /(^|,)\s*(f|shouldFloat)\s*=\s*(false|0)\s*(,|$)/i.test(params)
            && !/(^|,)\s*(a|auto)\s*=\s*(true|1)\s*(,|$)/i.test(params);
        return {
            classes: parts[0].split(",").map(function (c) { return c.trim(); })
                .filter(function (c) { return c !== ""; }),
            title: parts.length === 3 ? parts[1] : "",
            floats: !keepsTiling
        };
    });
}

// Krohnkite's DriverWindow.isContain for one word.
function matchesWord(word, text) {
    var lowerText = String(text).toLowerCase();
    var lowerWord = word.toLowerCase();
    if (word.charAt(0) === "[" && word.charAt(word.length - 1) === "]") {
        return lowerText.indexOf(lowerWord.slice(1, -1)) !== -1;
    }
    return lowerText === lowerWord;
}

// Whether Krohnkite floats this window by itself (its shouldFloat, minus the
// skip-pager clause, which is ours).
function krohnkiteFloats(window) {
    if (window.modal || window.transient || !window.resizeable
        || window.dialog || window.splash || window.utility) {
        return true;
    }
    var rules = floatRules();
    for (var i = 0; i < rules.length; i++) {
        var rule = rules[i];
        if (rule.classes.length > 0 && !rule.classes.some(function (c) {
            return matchesWord(c, window.resourceClass) || matchesWord(c, window.resourceName);
        })) {
            continue;
        }
        if (rule.title && !matchesWord(rule.title, window.caption)) {
            continue;
        }
        return rule.floats;
    }
    return false;
}

var MIN_SPLIT_RATIO = 0.15;
var MAX_SPLIT_RATIO = 0.85;
var KROHNKITE_DELAY_MS = 200;
var PLACEMENT_AREA = 0;
var UNCAPTURED_CLASSES = ["krunner", "org.kde.krunner", "spectacle", "org.kde.spectacle",
    "org.kde.polkit-kde-authentication-agent-1",
    "org.qt-project.qml"]; // the keybind cheat sheet overlay (Meta+/)

var entries = []; // { window, wasTiled, recovering, dragStart }, in tile order
var popups = []; // floating windows that belong to the scratchpad, oldest first
var splitRatios = []; // by split position, so sizes stay put when windows swap
var isShown = false;
// Krohnkite's Monocle, inside the pad: every pad window fills the pad area and
// the focus keys cycle through them. Session-only — closing the pad goes back to
// the Layout setting, and it is never written to the config.
var padMonocle = false;
var movingWindows = false; // true while this script changes desktops itself
var focusBeforeOpen = null; // the window to return to after an empty open
var previousActive = null; // the last window that had focus

function indexOfWindow(window) {
    for (var i = 0; i < entries.length; i++) {
        if (entries[i].window === window) {
            return i;
        }
    }
    return -1;
}

function newEntry(window, wasTiled) {
    return { window: window, wasTiled: wasTiled, recovering: false, dragStart: null };
}

function invokeKwinShortcut(name) {
    callDBus(
        "org.kde.kglobalaccel",
        "/component/kwin",
        "org.kde.kglobalaccel.Component",
        "invokeShortcut",
        name
    );
}

function after(delayMs, callback) {
    var timer = new QTimer();
    timer.singleShot = true;
    timer.interval = delayMs;
    timer.timeout.connect(callback);
    timer.start();
}

function setHiddenFromShell(window, hidden) {
    window.skipTaskbar = hidden;
    window.skipSwitcher = hidden;
    window.skipPager = hidden;
}

// A maximized window can't live in the pad: KWin keeps forcing it back to the
// whole work area, so the layout is ignored, and when it leaves Krohnkite calls
// it NativeMaximized and refuses to tile it (it then sits untiled and unfloated).
// So unmaximize on the way in and put the state back on the way out.
// Keyed by internalId, because popups are tracked as bare windows.
var maximizedBefore = {};

function maximizeKey(window) {
    return String(window.internalId);
}

// Maximized *inside* the pad (Meta+Shift+M on a pad window): that is a choice
// about the pad, so it sticks across closing and reopening the pad, and the
// layout leaves the window maximized on top of the other tiles. Dropped when the
// window leaves the pad. Keyed like maximizedBefore.
var padMaximized = {};
// Our own setMaximize calls also fire maximizedAboutToChange (synchronously);
// this tells them apart from the user's.
var settingMaximize = false;

function setMaximizeQuietly(window, vertically, horizontally) {
    settingMaximize = true;
    try {
        window.setMaximize(vertically, horizontally);
    } finally {
        settingMaximize = false;
    }
}

function isPadMaximized(window) {
    return padMaximized[maximizeKey(window)] !== undefined;
}

// Unmaximizes it if it was maximized in the pad. Returns whether it was.
function dropPadMaximized(window) {
    var key = maximizeKey(window);
    if (padMaximized[key] === undefined) {
        return false;
    }
    delete padMaximized[key];
    if (!window.deleted) {
        setMaximizeQuietly(window, false, false);
    }
    return true;
}

// MaximizeMode: 0 none, 1 vertical, 2 horizontal, 3 both.
function rememberMaximized(window) {
    var mode = window.maximizeMode;
    if (mode) {
        maximizedBefore[maximizeKey(window)] = mode;
        setMaximizeQuietly(window, false, false);
    }
}

function restoreMaximized(window) {
    var key = maximizeKey(window);
    var mode = maximizedBefore[key];
    delete maximizedBefore[key];
    if (mode && !window.deleted) {
        setMaximizeQuietly(window, (mode & 1) !== 0, (mode & 2) !== 0);
    }
}

function forgetMaximized(window) {
    delete maximizedBefore[maximizeKey(window)];
    delete padMaximized[maximizeKey(window)];
}

// A client can only act on the unmaximize once it is visible again, so every
// layout pass re-checks. Returns false for a window maximized in the pad: it
// stays maximized and must not be given a tile geometry (KWin would keep it
// flagged maximized with the smaller frame).
function unmaximizeForLayout(window) {
    if (isPadMaximized(window)) {
        return false;
    }
    if (window.maximizeMode) {
        setMaximizeQuietly(window, false, false);
    }
    return true;
}

function toggleKrohnkiteFloat(callback) {
    invokeKwinShortcut("KrohnkiteToggleFloat");
    // The shortcut returns before Krohnkite has finished arranging.
    after(KROHNKITE_DELAY_MS, callback);
}

function moveToCurrentDesktop(window) {
    movingWindows = true;
    window.desktops = [workspace.currentDesktop];
    movingWindows = false;
}

function overlayArea() {
    var area = workspace.clientArea(PLACEMENT_AREA, workspace.activeScreen, workspace.currentDesktop);
    var ratio = overlayRatio();
    var width = Math.round(area.width * ratio);
    var height = Math.round(area.height * ratio);
    return {
        x: Math.round(area.x + (area.width - width) / 2),
        y: Math.round(area.y + (area.height - height) / 2),
        width: width,
        height: height
    };
}

function ratioAt(position) {
    return splitRatios[position] === undefined ? 0.5 : splitRatios[position];
}

// Spiral-style: each window takes a share of what is left, along the longer side.
function computeLayout(area, count) {
    var tiles = [];
    var splits = [];
    var rest = area;
    var gap = tileGap();
    for (var i = 0; i < count - 1; i++) {
        var horizontal = rest.width >= rest.height;
        var size = horizontal ? rest.width : rest.height;
        var first = Math.floor((size - gap) * ratioAt(i));
        splits.push({ axis: horizontal ? "x" : "y", size: size });
        if (horizontal) {
            tiles.push({ x: rest.x, y: rest.y, width: first, height: rest.height });
            rest = {
                x: rest.x + first + gap,
                y: rest.y,
                width: rest.width - first - gap,
                height: rest.height
            };
        } else {
            tiles.push({ x: rest.x, y: rest.y, width: rest.width, height: first });
            rest = {
                x: rest.x,
                y: rest.y + first + gap,
                width: rest.width,
                height: rest.height - first - gap
            };
        }
    }
    tiles.push(rest);
    return { tiles: tiles, splits: splits };
}

// ---- Dwindle ---------------------------------------------------------------
// Ported from Krohnkite's DwindleTree (src/layouts/dwindletree.ts, MIT), so the
// scratchpad tiles like the desktops' Dwindle layout and like Hyprland's:
// a new window splits the window that had focus, every split follows the
// longer edge of its area, and hidden windows keep their slot but take no
// space. Leaves are { window, parent }; splits are { first, second, ratio,
// parent } plus what the last layout pass saw: horizontal, length, active.

function padLayout() {
    return readConfig("Layout", "dwindle");
}

var dwindleRoot = null;
var lastFocusedEntry = null; // the pad window a new one should split

function dwIsLeaf(node) {
    return node.first === undefined;
}

function dwFind(node, window) {
    if (node === null) {
        return null;
    }
    if (dwIsLeaf(node)) {
        return node.window === window ? node : null;
    }
    return dwFind(node.first, window) || dwFind(node.second, window);
}

function dwOrder(node, out) {
    if (node !== null) {
        if (dwIsLeaf(node)) {
            out.push(node.window);
        } else {
            dwOrder(node.first, out);
            dwOrder(node.second, out);
        }
    }
    return out;
}

function dwLink(parent, node, replacement) {
    replacement.parent = parent;
    if (parent === null) {
        dwindleRoot = replacement;
    } else if (parent.first === node) {
        parent.first = replacement;
    } else {
        parent.second = replacement;
    }
}

// The new window takes the second (right or bottom) half of the anchor's slot.
function dwInsert(window, anchorWindow) {
    var leaf = { window: window, parent: null };
    if (dwindleRoot === null) {
        dwindleRoot = leaf;
        return;
    }
    var anchor = anchorWindow ? dwFind(dwindleRoot, anchorWindow) : null;
    if (anchor === null) {
        var order = dwOrder(dwindleRoot, []);
        anchor = dwFind(dwindleRoot, order[order.length - 1]);
    }
    var parent = anchor.parent;
    var split = { first: anchor, second: leaf, ratio: 0.5, parent: null,
        horizontal: true, length: 0, active: false };
    anchor.parent = split;
    leaf.parent = split;
    dwLink(parent, anchor, split);
}

// Its sibling takes over the slot.
function dwRemove(window) {
    var leaf = dwFind(dwindleRoot, window);
    if (leaf === null) {
        return;
    }
    var parent = leaf.parent;
    if (parent === null) {
        dwindleRoot = null;
        return;
    }
    var sibling = parent.first === leaf ? parent.second : parent.first;
    dwLink(parent.parent, parent, sibling);
}

function dwHasPresent(node, present) {
    if (dwIsLeaf(node)) {
        return present.indexOf(node.window) !== -1;
    }
    return dwHasPresent(node.first, present) || dwHasPresent(node.second, present);
}

function dwLayout(node, area, gap, present, placed) {
    if (dwIsLeaf(node)) {
        if (present.indexOf(node.window) !== -1) {
            placed.push({ window: node.window, rect: area });
        }
        return;
    }
    var firstPresent = dwHasPresent(node.first, present);
    var secondPresent = dwHasPresent(node.second, present);
    node.active = firstPresent && secondPresent;
    if (!node.active) {
        // A collapsed split: whichever side has windows gets the whole area.
        if (firstPresent) {
            dwLayout(node.first, area, gap, present, placed);
        } else if (secondPresent) {
            dwLayout(node.second, area, gap, present, placed);
        }
        return;
    }
    node.horizontal = area.width >= area.height;
    node.length = node.horizontal ? area.width : area.height;
    var first = Math.floor((node.length - gap) * node.ratio);
    if (node.horizontal) {
        dwLayout(node.first, { x: area.x, y: area.y, width: first, height: area.height },
            gap, present, placed);
        dwLayout(node.second, { x: area.x + first + gap, y: area.y,
            width: area.width - first - gap, height: area.height }, gap, present, placed);
    } else {
        dwLayout(node.first, { x: area.x, y: area.y, width: area.width, height: first },
            gap, present, placed);
        dwLayout(node.second, { x: area.x, y: area.y + first + gap,
            width: area.width, height: area.height - first - gap }, gap, present, placed);
    }
}

// Bring the tree in line with the scratchpad: drop windows that left, and
// insert new ones next to the window that had focus (chained if several).
function dwSync(present) {
    dwOrder(dwindleRoot, []).forEach(function (window) {
        if (indexOfWindow(window) === -1) {
            dwRemove(window);
        }
    });
    var anchor = lastFocusedEntry;
    if (anchor === null || dwFind(dwindleRoot, anchor) === null || present.indexOf(anchor) === -1) {
        var shownInTree = dwOrder(dwindleRoot, []).filter(function (window) {
            return present.indexOf(window) !== -1;
        });
        anchor = shownInTree.length > 0 ? shownInTree[shownInTree.length - 1] : null;
    }
    entries.forEach(function (entry) {
        if (dwFind(dwindleRoot, entry.window) === null) {
            dwInsert(entry.window, anchor);
            anchor = entry.window;
        }
    });
}

// Grow a window by moving the nearest split above it that runs along the axis.
function dwGrow(window, axis, pixels) {
    var node = dwFind(dwindleRoot, window);
    while (node !== null && node.parent !== null) {
        var split = node.parent;
        if (split.active && (split.horizontal ? "x" : "y") === axis && split.length > 0) {
            var sign = split.first === node ? 1 : -1;
            var ratio = split.ratio + sign * pixels / split.length;
            split.ratio = Math.min(MAX_SPLIT_RATIO, Math.max(MIN_SPLIT_RATIO, ratio));
            return;
        }
        node = split;
    }
}

// Exchange two windows' slots, leaving every tile in place.
function dwSwap(first, second) {
    var a = dwFind(dwindleRoot, first);
    var b = dwFind(dwindleRoot, second);
    if (a !== null && b !== null) {
        a.window = second;
        b.window = first;
    }
}

function shownEntries() {
    return entries.filter(function (entry) {
        return !entry.window.minimized;
    });
}

function applyLayout(list) {
    if (padMonocle) {
        var monocleArea = overlayArea();
        list.forEach(function (entry) {
            if (unmaximizeForLayout(entry.window)) {
                entry.window.noBorder = true;
                entry.window.frameGeometry = monocleArea;
            }
        });
        return;
    }
    if (padLayout() === "dwindle") {
        var present = list.map(function (entry) { return entry.window; });
        dwSync(present);
        var placed = [];
        if (dwindleRoot !== null) {
            dwLayout(dwindleRoot, overlayArea(), tileGap(), present, placed);
        }
        placed.forEach(function (tile) {
            if (unmaximizeForLayout(tile.window)) { // a maximized one keeps its slot
                tile.window.noBorder = true;
                tile.window.frameGeometry = tile.rect;
            }
        });
        return;
    }
    var tiles = computeLayout(overlayArea(), list.length).tiles;
    list.forEach(function (entry, index) {
        if (unmaximizeForLayout(entry.window)) {
            entry.window.noBorder = true;
            entry.window.frameGeometry = tiles[index];
        }
    });
}

function relayout() {
    var shown = shownEntries();
    if (isShown && shown.length > 0) {
        applyLayout(shown);
    }
}

// Grows a window along an axis by moving the split that borders it: its own if
// that runs the right way, otherwise the nearest earlier one, where it is the
// second side and so grows as the ratio falls.
function growEntry(entry, axis, pixels) {
    if (padLayout() === "dwindle") {
        relayout(); // so every split knows its current direction and size
        dwGrow(entry.window, axis, pixels);
        relayout();
        return;
    }
    var shown = shownEntries();
    var position = shown.indexOf(entry);
    var splits = computeLayout(overlayArea(), shown.length).splits;
    var target = -1;
    var sign = 1;
    if (position < splits.length && splits[position].axis === axis) {
        target = position;
    } else {
        sign = -1;
        for (var i = Math.min(position, splits.length) - 1; i >= 0; i--) {
            if (splits[i].axis === axis) {
                target = i;
                break;
            }
        }
    }
    if (target === -1) {
        return;
    }
    var ratio = ratioAt(target) + sign * pixels / splits[target].size;
    splitRatios[target] = Math.min(MAX_SPLIT_RATIO, Math.max(MIN_SPLIT_RATIO, ratio));
    relayout();
}

function swapEntries(first, second) {
    var firstIndex = entries.indexOf(first);
    var secondIndex = entries.indexOf(second);
    entries[firstIndex] = second;
    entries[secondIndex] = first;
    dwSwap(first.window, second.window);
    relayout();
}

function hide(window) {
    window.minimized = true;
    window.keepAbove = false;
}

function show(window) {
    moveToCurrentDesktop(window);
    window.keepBelow = false;
    window.keepAbove = true; // before unminimizing, so the dim effect never sees it unmarked
    window.minimized = false;
}

function setShown(shown) {
    isShown = shown;
    if (!shown) {
        padMonocle = false; // the pad reopens with the Layout setting
    }
    invokeKwinShortcut(shown ? "ScratchpadDimOn" : "ScratchpadDimOff");
    if (!shown) {
        returnFocus();
    }
}

// Plasma's type-to-search only works while the desktop has focus, so an empty
// scratchpad hands focus to it.
function focusDesktop() {
    var desktops = workspace.windowList().filter(function (window) {
        return window.desktopWindow && window.output === workspace.activeScreen;
    });
    if (desktops.length > 0) {
        workspace.activeWindow = desktops[0];
    }
}

function returnFocus() {
    var window = focusBeforeOpen;
    focusBeforeOpen = null;
    if (window && workspace.windowList().indexOf(window) !== -1 && !window.minimized) {
        workspace.activeWindow = window;
    }
}

function focusTopWindow() {
    var shown = shownEntries();
    // A window maximized in the pad covers the rest, so it gets focus back on reopen.
    var maximized = shown.filter(function (entry) {
        return isPadMaximized(entry.window);
    });
    if (isShown && popups.length > 0) {
        workspace.activeWindow = popups[popups.length - 1];
    } else if (isShown && maximized.length > 0) {
        workspace.activeWindow = maximized[maximized.length - 1].window;
    } else if (isShown && shown.length > 0) {
        workspace.activeWindow = shown[shown.length - 1].window;
    }
}

function releasePopup(window) {
    setHiddenFromShell(window, false);
    window.keepAbove = false;
    after(KROHNKITE_DELAY_MS, function () {
        restoreMaximized(window); // once Krohnkite has decided about it again
    });
}

function addPopup(window) {
    popups.push(window);
    rememberMaximized(window);
    setHiddenFromShell(window, true);
    window.keepBelow = false;
    window.keepAbove = true;
    // Krohnkite resets the layer when it commits a floating window, a moment later.
    after(KROHNKITE_DELAY_MS, function () {
        if (popups.indexOf(window) !== -1 && isShown) {
            window.keepBelow = false;
            window.keepAbove = true;
            invokeKwinShortcut("ScratchpadDimOn"); // this window is now exempt from the dim
        }
    });
}

// wasTiled: whether Krohnkite should tile it again when it leaves. Defaults to
// its state right now.
function add(window, wasTiled) {
    var entry = newEntry(window, wasTiled === undefined ? window.noBorder : wasTiled);
    entries.push(entry);
    rememberMaximized(window);
    // Krohnkite floats it on the spot (floatSkipPagerWindows) and closes the gap.
    setHiddenFromShell(window, true);
    if (isShown) {
        show(window);
        relayout();
        workspace.activeWindow = window;
        invokeKwinShortcut("ScratchpadDimOn"); // this window is now exempt from the dim
        // A brand-new Wayland window hasn't taken the tile yet when Krohnkite
        // floats it, so Krohnkite puts it back where it opened. Lay out again
        // once Krohnkite is done, and once more after the client settles.
        after(0, relayout);
        after(KROHNKITE_DELAY_MS, relayout);
    } else {
        hide(window);
    }
}

function closeIfNothingShown() {
    if (isShown && shownEntries().length === 0) {
        popups.splice(0).forEach(releasePopup);
        setShown(false);
    }
}

function remove(index, onDone) {
    var entry = entries[index];
    var window = entry.window;
    entries.splice(index, 1);
    window.keepAbove = false;
    // Its in-pad maximize ends here, before Krohnkite decides about it.
    dropPadMaximized(window);
    // Krohnkite records the title bar state when it tiles, so restore it first.
    window.noBorder = false;
    // Clearing the flag makes Krohnkite decide afresh: it tiles the window
    // unless a rule floats it.
    setHiddenFromShell(window, false);
    relayout();
    closeIfNothingShown();
    if (!entry.wasTiled && window.keepBelow) {
        // It was floating before it came in, and Krohnkite just tiled it.
        workspace.activeWindow = window;
        toggleKrohnkiteFloat(function () {
            window.noBorder = false;
            restoreMaximized(window);
            onDone();
        });
    } else {
        onDone();
        // Only once Krohnkite has tiled it: a maximized window is untileable,
        // so putting the state back any earlier would skip the tile for good.
        after(KROHNKITE_DELAY_MS, function () {
            restoreMaximized(window);
        });
    }
}

function sendOrTakeBack() {
    var window = workspace.activeWindow;
    if (!window || !window.normalWindow || popups.indexOf(window) !== -1 || appPadSlotOf(window)) {
        return;
    }
    var index = indexOfWindow(window);
    if (index === -1) {
        add(window);
    } else {
        remove(index, function () {});
    }
}

function toggleShown() {
    if (!isShown && shownAppPadSlot()) {
        hideAppPad(shownAppPadSlot(), true); // one pad at a time; the dim stays on
    }
    if (!isShown && entries.length === 0) {
        var active = workspace.activeWindow;
        // Never come back to a hidden pad window: focusing it would unhide it.
        focusBeforeOpen = active && !appPadSlotOf(active) && !active.minimized ? active : null;
        focusDesktop();
    }
    setShown(!isShown);
    // Laid out while still hidden, or the Geometry Change effect would slide them.
    if (isShown && entries.length > 0) {
        applyLayout(entries);
    }
    var windows = entries.map(function (entry) {
        return entry.window;
    }).concat(popups);
    windows.forEach(isShown ? show : hide);
    if (isShown && entries.length > 0) {
        focusTopWindow();
    }
}

// ---------------------------------------------------------------------------
// App scratchpads: one key per app (Hyprland special workspaces / pyprland
// scratchpads). The key pops that app up, floating in the middle over the dim,
// on whatever desktop you're on; again hides it. Starts the app if it isn't
// running. Only one pad is up at a time, main or app.
//
// Settings, [Script-ashlar-scratchpad]: AppPad1..AppPad6 = .desktop id ("" = unused),
// AppPad<N>Percent = that pad's size (% of the screen; default AppPadPercent, 80).
// Keys: "Scratchpad: App N".

var APP_PAD_SLOTS = 6;
var APP_PAD_DEFAULTS = {
    1: { app: "org.kde.kcalc", key: "Meta+Alt+C", percent: 40 },
    2: { app: "org.kde.plasma-systemmonitor", key: "Meta+Esc" },
    3: { app: "org.kde.kwrite", key: "Meta+Alt+N" },
    4: { app: "discord", key: "Meta+Alt+D" },
};
var APP_PAD_LAUNCH_WAIT_MS = 30000;
var appPads = {}; // slot -> { window, shown, launchedAt, focusBefore }

function appPadApp(slot) {
    return String(readConfig("AppPad" + slot, APP_PAD_DEFAULTS[slot] ? APP_PAD_DEFAULTS[slot].app : "")).trim();
}

function appPadArea(slot) {
    var area = workspace.clientArea(PLACEMENT_AREA, workspace.activeScreen, workspace.currentDesktop);
    var fallback = APP_PAD_DEFAULTS[slot] && APP_PAD_DEFAULTS[slot].percent
        ? APP_PAD_DEFAULTS[slot].percent : readConfig("AppPadPercent", 80);
    var ratio = Math.min(100, Math.max(20, readConfig("AppPad" + slot + "Percent", fallback))) / 100;
    var width = Math.round(area.width * ratio);
    var height = Math.round(area.height * ratio);
    return {
        x: Math.round(area.x + (area.width - width) / 2),
        y: Math.round(area.y + (area.height - height) / 2),
        width: width,
        height: height
    };
}

// Same matching as launch-or-focus: .desktop id, class, or the id's last part.
function belongsToApp(window, appId) {
    var id = String(appId).toLowerCase().replace(/\.desktop$/, "");
    var tail = id.split(".").pop();
    var cls = String(window.resourceClass || "").toLowerCase();
    return id !== "" && (String(window.desktopFileName || "").toLowerCase() === id || cls === id || cls === tail);
}

function padSlot(slot) {
    if (!appPads[slot]) {
        appPads[slot] = { window: null, shown: false, launchedAt: 0, focusBefore: null };
    }
    return appPads[slot];
}

function appPadSlotOf(window) {
    for (var slot in appPads) {
        if (appPads[slot].window === window) {
            return Number(slot);
        }
    }
    return 0;
}

function shownAppPadSlot() {
    for (var slot in appPads) {
        if (appPads[slot].shown) {
            return Number(slot);
        }
    }
    return 0;
}

function placeAppPad(window) {
    unmaximizeForLayout(window);
    window.frameGeometry = appPadArea(appPadSlotOf(window));
}

function stillThere(window) {
    return !!window && !window.deleted && workspace.windowList().indexOf(window) !== -1;
}

// keepDim: another pad is about to take over the dim. Focus always goes back to
// the window you had before the pad, never stays on the hidden pad window:
// focusing a minimized window later would unhide it (and so reopen the pad).
// Returns that window, for a pad taking over to return to in turn.
function hideAppPad(slot, keepDim) {
    var pad = padSlot(slot);
    if (!pad.shown) {
        return null;
    }
    pad.shown = false;
    var back = pad.focusBefore;
    pad.focusBefore = null;
    // Only on this desktop: focusing a window elsewhere would switch desktops,
    // e.g. pull you back after you switched away with the pad up.
    if (!stillThere(back) || back.minimized
        || (!back.onAllDesktops && back.desktops.indexOf(workspace.currentDesktop) === -1)) {
        back = null;
    }
    if (back) {
        workspace.activeWindow = back;
    }
    if (pad.window && !pad.window.deleted) {
        hide(pad.window);
    }
    if (!keepDim && !isShown) {
        invokeKwinShortcut("ScratchpadDimOff");
    }
    return back;
}

function showAppPad(slot) {
    var pad = padSlot(slot);
    var window = pad.window;
    var other = shownAppPadSlot();
    var back = null;
    if (other && other !== slot) {
        back = hideAppPad(other, true);
    }
    if (isShown) {
        back = focusBeforeOpen;
        focusBeforeOpen = null;
        toggleShown(); // puts the main scratchpad away; the dim comes straight back on
    }
    if (!pad.shown) {
        var active = workspace.activeWindow;
        if (back) {
            pad.focusBefore = back;
        } else if (active && active !== window && appPadSlotOf(active) === 0 && indexOfWindow(active) === -1) {
            pad.focusBefore = active;
        }
    }
    pad.shown = true;
    placeAppPad(window); // while still hidden, so it doesn't slide in from its old spot
    show(window);
    placeAppPad(window);
    workspace.activeWindow = window;
    invokeKwinShortcut("ScratchpadDimOn");
    // Krohnkite's float commit can move a just-floated window back, and resets
    // its layer; settle once it's done.
    after(KROHNKITE_DELAY_MS, function () {
        if (pad.shown && pad.window === window && !window.deleted) {
            window.keepBelow = false;
            window.keepAbove = true;
            placeAppPad(window);
            invokeKwinShortcut("ScratchpadDimOn"); // now exempt from the dim
        }
    });
}

function claimForAppPad(slot, window, showNow) {
    var pad = padSlot(slot);
    pad.window = window;
    pad.launchedAt = 0;
    var index = indexOfWindow(window);
    if (index !== -1) {
        entries.splice(index, 1); // it was in the main scratchpad
    }
    window.noBorder = false;
    // app pads place the window themselves; an in-pad maximize isn't a state
    // from before the pad, so it is dropped rather than remembered
    if (!dropPadMaximized(window)) {
        rememberMaximized(window);
    }
    setHiddenFromShell(window, true); // Krohnkite floats it (floatSkipPagerWindows)
    if (showNow) {
        showAppPad(slot);
    } else {
        pad.shown = false;
        hide(window);
    }
}

function toggleAppPad(slot) {
    var appId = appPadApp(slot);
    if (appId === "") {
        return;
    }
    var pad = padSlot(slot);
    if (pad.window && pad.window.deleted) {
        pad.window = null;
        pad.shown = false;
    }
    if (pad.window) {
        if (pad.shown && pad.window.desktops.indexOf(workspace.currentDesktop) !== -1) {
            hideAppPad(slot, false);
        } else {
            showAppPad(slot);
        }
        return;
    }
    // Already running outside a pad (opened some other way): take that window.
    var running = workspace.windowList().filter(function (w) {
        return w.normalWindow && !w.deleted && !w.transient && appPadSlotOf(w) === 0 && belongsToApp(w, appId);
    });
    if (running.length > 0) {
        claimForAppPad(slot, running[running.length - 1], true);
        return;
    }
    pad.launchedAt = Date.now();
    callDBus("io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper", "Launch", appId);
}

// A window from an app a pad is waiting for goes straight into that pad.
function claimLaunchedForAppPad(window) {
    if (!isLaunchedApp(window)) {
        return false;
    }
    for (var slot = 1; slot <= APP_PAD_SLOTS; slot++) {
        var pad = appPads[slot];
        if (pad && pad.launchedAt && Date.now() - pad.launchedAt < APP_PAD_LAUNCH_WAIT_MS
            && belongsToApp(window, appPadApp(slot))) {
            claimForAppPad(slot, window, true);
            return true;
        }
    }
    return false;
}

// Per-app rules from the settings page ([Script-ashlar-scratchpad] PadRules, written by
// tools/ashlar_rules.py): [{ app, cls, pad: "main" | slot number }].
function padRules() {
    try {
        var rules = JSON.parse(String(readConfig("PadRules", "[]")));
        return Array.isArray(rules) ? rules : [];
    } catch (e) {
        return [];
    }
}

// An app with a rule opens in its pad however it was started. Only its first
// main window: dialogs and further windows stay normal windows.
function claimByRule(window) {
    if (!isLaunchedApp(window)) {
        return false;
    }
    var rules = padRules();
    for (var i = 0; i < rules.length; i++) {
        var rule = rules[i];
        var cls = String(window.resourceClass || "").toLowerCase();
        if (!belongsToApp(window, rule.app) && cls !== String(rule.cls || "").toLowerCase()) {
            continue;
        }
        if (rule.pad === "main") {
            add(window);
            if (!isShown) {
                toggleShown();
            }
            return true;
        }
        var slot = Number(rule.pad);
        if (slot >= 1 && slot <= APP_PAD_SLOTS && !(padSlot(slot).window && !padSlot(slot).window.deleted)) {
            if (shownAppPadSlot() && shownAppPadSlot() !== slot) {
                hideAppPad(shownAppPadSlot(), true);
            }
            claimForAppPad(slot, window, true);
            return true;
        }
        return false;
    }
    return false;
}

// After a reload: pad-flagged windows of a pad app go back to their pad, hidden.
function adoptAppPadFromEarlierRun(window) {
    if (!(window.skipTaskbar && window.skipSwitcher && window.skipPager) || !isLaunchedApp(window)) {
        return false;
    }
    for (var slot = 1; slot <= APP_PAD_SLOTS; slot++) {
        if (!padSlot(slot).window && belongsToApp(window, appPadApp(slot))) {
            claimForAppPad(slot, window, false);
            return true;
        }
    }
    return false;
}

function centerOf(window) {
    var geometry = window.frameGeometry;
    return { x: geometry.x + geometry.width / 2, y: geometry.y + geometry.height / 2 };
}

// The nearest shown scratchpad entry that lies in the given direction.
function neighbor(fromEntry, deltaX, deltaY) {
    var from = centerOf(fromEntry.window);
    var best = null;
    var bestDistance = Infinity;
    shownEntries().forEach(function (entry) {
        var to = centerOf(entry.window);
        var along = (to.x - from.x) * deltaX + (to.y - from.y) * deltaY;
        var across = Math.abs((to.x - from.x) * deltaY) + Math.abs((to.y - from.y) * deltaX);
        if (entry !== fromEntry && along > 0 && along + across < bestDistance) {
            best = entry;
            bestDistance = along + across;
        }
    });
    return best;
}

function activeEntry() {
    var index = indexOfWindow(workspace.activeWindow);
    return index === -1 ? null : entries[index];
}

// In Monocle every window has the same rect, so there is no direction to go in:
// left/up step back through the pad's windows, right/down step forward.
function cycleTarget(fromEntry, delta) {
    var shown = shownEntries();
    var index = shown.indexOf(fromEntry);
    if (index === -1 || shown.length < 2) {
        return null;
    }
    return shown[(index + delta + shown.length) % shown.length];
}

function focusDirection(deltaX, deltaY) {
    return function () {
        var entry = activeEntry();
        if (!entry) {
            focusTopWindow();
            return;
        }
        var target = padMonocle ? cycleTarget(entry, deltaX + deltaY)
            : neighbor(entry, deltaX, deltaY);
        if (target) {
            workspace.activeWindow = target.window;
        }
    };
}

function moveDirection(deltaX, deltaY) {
    return function () {
        var entry = activeEntry();
        var target = entry && (padMonocle ? cycleTarget(entry, deltaX + deltaY)
            : neighbor(entry, deltaX, deltaY));
        if (target) {
            swapEntries(entry, target);
        }
    };
}

function resizeAlong(axis, direction) {
    return function () {
        var entry = activeEntry();
        if (entry && !padMonocle) { // every window fills the pad in Monocle
            growEntry(entry, axis, direction * resizeStep());
        }
    };
}

// Monocle on or off for the pad. Krohnkite's own Monocle key does this for the
// desktop behind it, so the wrapper only comes here while the pad is open.
function togglePadMonocle() {
    padMonocle = !padMonocle;
    relayout();
    var entry = activeEntry();
    if (!entry) {
        focusTopWindow(); // so the focus keys have somewhere to start
    } else {
        workspace.activeWindow = entry.window; // raise it above the stack
    }
}

// Acts on the scratchpad while it is open, otherwise hands over to Krohnkite.
function routed(krohnkiteAction, scratchpadAction) {
    return function () {
        if (isShown && shownEntries().length > 0) {
            scratchpadAction();
        } else {
            invokeKwinShortcut(krohnkiteAction);
        }
    };
}

// KWin's own windows (Krohnkite's layout notice, for one) have no app behind them.
function isInternal(window) {
    return !window.resourceClass || window.pid <= 0 || window.popupWindow;
}

function isLaunchedApp(window) {
    return !isInternal(window)
        && window.normalWindow
        && !window.transient
        && !window.dialog
        && !window.modal
        && UNCAPTURED_CLASSES.indexOf(window.resourceClass) === -1;
}

// Dialogs and the like. Portal file pickers are normal windows that are modal.
function isPopup(window) {
    return (window.normalWindow || window.dialog || window.utility)
        && (window.transient || window.dialog || window.utility || window.modal)
        && UNCAPTURED_CLASSES.indexOf(window.resourceClass) === -1;
}

// Runs inside windowAdded, before anything is painted. If Krohnkite has not seen
// the window yet, the skip-pager flag set here makes it float from the start.
// Picture-in-picture videos are pinned on top of every desktop by the pip
// script; they don't belong to the scratchpad.
function isPictureInPicture(window) {
    var caption = String(window.caption).toLowerCase();
    return caption.indexOf("picture-in-picture") !== -1 || caption.indexOf("picture in picture") !== -1;
}

function captureIfOpen(window) {
    if (!isShown || isInternal(window) || UNCAPTURED_CLASSES.indexOf(window.resourceClass) !== -1
        || isPictureInPicture(window)) {
        return;
    }
    if (!(window.normalWindow || window.dialog || window.utility)) {
        return;
    }
    if (krohnkiteFloats(window)) {
        // Dialogs, and windows a float rule covers (e.g. "Configure — System
        // Settings"): they float on top of the scratchpad rather than tile in it.
        if (shownEntries().length > 0) {
            addPopup(window);
        }
        return;
    }
    if (!isLaunchedApp(window)) {
        return;
    }
    workspace.activeWindow = window;
    add(window, true);
}

// Toggle Float made Krohnkite tile this window in with the background. Float it again.
function recoverFromRetile(entry) {
    var window = entry.window;
    entry.recovering = true;
    workspace.activeWindow = window;
    toggleKrohnkiteFloat(function () {
        entry.recovering = false;
        if (indexOfWindow(window) === -1) {
            return;
        }
        window.keepBelow = false;
        window.keepAbove = true;
        relayout();
        invokeKwinShortcut("ScratchpadDimOn");
    });
}

// Krohnkite's toggle needs the window active, which needs it on this desktop, so
// it is re-tiled here first and only then goes where it was sent.
function takeOutTo(index, desktops, onDelivered) {
    var entry = entries[index];
    var window = entry.window;
    if (entry.wasTiled) {
        // Still floating while it moves, so Krohnkite tiles it straight onto the
        // destination and the desktop behind the scratchpad never shifts.
        movingWindows = true;
        window.desktops = desktops;
        movingWindows = false;
        remove(index, onDelivered);
        return;
    }
    // Re-floating it needs Toggle Float on the active window, so here first.
    moveToCurrentDesktop(window);
    remove(index, function () {
        window.desktops = desktops;
        onDelivered();
    });
}

// A move-to-desktop action took this window out, from any binding.
function sendToWherever(index) {
    // window.desktops is a live view, so it must be copied before the window moves.
    var desktops = entries[index].window.desktops.map(function (desktop) {
        return desktop;
    });
    takeOutTo(index, desktops, focusTopWindow);
}

function followWindow(window, desktop) {
    workspace.currentDesktop = desktop;
    workspace.activeWindow = window;
}

function moveAndFollow(number) {
    return function () {
        var window = workspace.activeWindow;
        var desktop = workspace.desktops[number - 1];
        if (!window || window.specialWindow || !desktop || desktop === workspace.currentDesktop) {
            return;
        }
        var index = indexOfWindow(window);
        if (index === -1) {
            window.desktops = [desktop];
            followWindow(window, desktop);
            return;
        }
        takeOutTo(index, [desktop], function () {
            // The overlay follows desktop changes and would land on top of this window.
            if (isShown) {
                toggleShown();
            }
            followWindow(window, desktop);
        });
    };
}

function finishDrag(entry) {
    var before = entry.dragStart;
    var geometry = entry.window.frameGeometry;
    entry.dragStart = null;
    if (!before || !isShown) {
        return;
    }
    var deltaWidth = geometry.width - before.width;
    var deltaHeight = geometry.height - before.height;
    if (deltaWidth !== 0 || deltaHeight !== 0) {
        if (deltaWidth !== 0) {
            growEntry(entry, "x", deltaWidth);
        }
        if (deltaHeight !== 0) {
            growEntry(entry, "y", deltaHeight);
        }
        relayout();
        return;
    }
    // Dropped on another tile: trade places. Dropped anywhere else: snap back.
    var center = centerOf(entry.window);
    var target = shownEntries().filter(function (other) {
        var area = other.window.frameGeometry;
        return other !== entry
            && center.x >= area.x && center.x <= area.x + area.width
            && center.y >= area.y && center.y <= area.y + area.height;
    })[0];
    if (target) {
        swapEntries(entry, target);
    } else {
        relayout();
    }
}

function watch(window) {
    window.desktopsChanged.connect(function () {
        var index = indexOfWindow(window);
        if (index !== -1 && !movingWindows && !window.minimized) {
            sendToWherever(index);
        }
    });
    window.keepAboveChanged.connect(function () {
        if (window.keepAbove || window.minimized || !isShown) {
            return;
        }
        // Checked once Krohnkite has finished: when it commits a window it can set
        // keepAbove and keepBelow one after the other.
        after(0, function () {
            if (window.keepAbove || window.minimized || !isShown) {
                return;
            }
            var index = indexOfWindow(window);
            if (index !== -1 && !entries[index].recovering) {
                if (window.keepBelow) {
                    recoverFromRetile(entries[index]); // Toggle Float tiled it behind
                } else {
                    window.keepAbove = true; // Krohnkite's one-off float commit reset the layer
                }
            } else if (popups.indexOf(window) !== -1) {
                window.keepBelow = false;
                window.keepAbove = true;
            }
        });
    });
    window.minimizedChanged.connect(function () {
        var padSlotNumber = appPadSlotOf(window);
        if (padSlotNumber) {
            var pad = appPads[padSlotNumber];
            if (window.minimized && pad.shown) {
                hideAppPad(padSlotNumber, false); // Meta+N on it
            } else if (!window.minimized && !pad.shown) {
                showAppPad(padSlotNumber); // unhidden by something else (launch-or-focus)
            }
            return;
        }
        // Unhidden by something else while the scratchpad is closed: open it properly.
        if (indexOfWindow(window) !== -1 && !isShown && !window.minimized) {
            toggleShown();
            workspace.activeWindow = window;
            return;
        }
        // Meta+N inside the scratchpad: without this the dim would outlive the windows.
        if (indexOfWindow(window) !== -1 && isShown) {
            relayout();
            closeIfNothingShown();
        }
    });
    window.keepAboveChanged.connect(function () {
        var padSlotNumber = appPadSlotOf(window);
        if (!padSlotNumber || window.keepAbove || window.minimized || !appPads[padSlotNumber].shown) {
            return;
        }
        after(0, function () { // Krohnkite's float commit reset the layer
            if (appPads[padSlotNumber] && appPads[padSlotNumber].window === window && appPads[padSlotNumber].shown) {
                window.keepBelow = false;
                window.keepAbove = true;
            }
        });
    });
    // Meta+Shift+M (or the app itself) on a pad window: remember it, so the pad
    // keeps it maximized; unmaximizing hands it back to the layout.
    window.maximizedAboutToChange.connect(function (mode) {
        if (settingMaximize || indexOfWindow(window) === -1) {
            return;
        }
        if (mode) {
            padMaximized[maximizeKey(window)] = mode;
        } else if (isPadMaximized(window)) {
            delete padMaximized[maximizeKey(window)];
            after(0, relayout); // back into its tile
        }
    });
    window.interactiveMoveResizeStarted.connect(function () {
        var index = indexOfWindow(window);
        if (index !== -1) {
            var geometry = window.frameGeometry;
            entries[index].dragStart = { width: geometry.width, height: geometry.height };
        }
    });
    window.interactiveMoveResizeFinished.connect(function () {
        var index = indexOfWindow(window);
        if (index !== -1) {
            finishDrag(entries[index]);
        }
    });
}

// Windows left in the scratchpad by an earlier run of this script, hidden or
// open, so a reload strands nothing.
function adoptFromEarlierRun(window) {
    if (adoptAppPadFromEarlierRun(window)) {
        return;
    }
    // KRunner carries the same flags, so the marker alone is not enough.
    if (window.skipTaskbar && window.skipSwitcher && window.skipPager) {
        // Panels and other shell surfaces carry the same flags and aren't resizable,
        // which krohnkiteFloats() alone would read as a floating popup.
        if (!(window.normalWindow || window.dialog || window.utility) || isInternal(window)
            || UNCAPTURED_CLASSES.indexOf(window.resourceClass) !== -1) {
            return;
        }
        if (isLaunchedApp(window) && !krohnkiteFloats(window)) {
            entries.push(newEntry(window, true));
            if (window.maximizeMode) {
                // The pad unmaximizes on the way in, so this was maximized in the pad.
                padMaximized[maximizeKey(window)] = window.maximizeMode;
            }
        } else if (isPopup(window) || krohnkiteFloats(window)) {
            popups.push(window);
        }
    }
}

workspace.windowList().forEach(function (window) {
    watch(window);
    adoptFromEarlierRun(window);
});

if (shownEntries().length > 0) {
    setShown(true);
    relayout();
}

workspace.windowAdded.connect(function (window) {
    watch(window);
    if (claimLaunchedForAppPad(window) || claimByRule(window)) {
        return;
    }
    captureIfOpen(window);
});

workspace.windowRemoved.connect(function (window) {
    forgetMaximized(window);
    var padSlotNumber = appPadSlotOf(window);
    if (padSlotNumber) {
        var wasShown = appPads[padSlotNumber].shown;
        appPads[padSlotNumber].window = null;
        if (wasShown) {
            appPads[padSlotNumber].shown = true; // so hideAppPad undims and returns focus
            hideAppPad(padSlotNumber, false);
        }
        return;
    }
    var popupIndex = popups.indexOf(window);
    if (popupIndex !== -1) {
        popups.splice(popupIndex, 1);
        focusTopWindow();
    }
    var index = indexOfWindow(window);
    if (index !== -1) {
        entries.splice(index, 1);
        relayout();
        closeIfNothingShown();
    }
});

function isKrunner(window) {
    return !!window && window.resourceClass.indexOf("krunner") !== -1;
}

// Closing KRunner hands focus to the last normal window, which sits behind the
// open overlay, so typing would land there.
workspace.windowActivated.connect(function (window) {
    if (window && indexOfWindow(window) !== -1) {
        lastFocusedEntry = window; // dwindle splits this one when a window opens
    }
    var cameFromKrunner = isKrunner(previousActive);
    previousActive = window;
    if (!isShown || !cameFromKrunner || !window || indexOfWindow(window) !== -1 || window.desktopWindow) {
        return;
    }
    // Not from inside this signal: KWin is still finishing the focus change.
    after(1, function () {
        if (!isShown) {
            return;
        }
        if (shownEntries().length > 0) {
            focusTopWindow();
        } else {
            focusDesktop();
        }
    });
});

// Like a desktop of its own: switching desktops puts the scratchpad away. Its
// windows stay hidden until Meta+S brings them to whichever desktop you are on.
workspace.currentDesktopChanged.connect(function () {
    if (shownAppPadSlot()) {
        hideAppPad(shownAppPadSlot(), false);
    }
    if (!isShown) {
        return;
    }
    focusBeforeOpen = null; // it sits on the desktop just left, so don't pull focus back there
    toggleShown();
});

print("SCRATCHPAD: loaded, " + entries.length + " windows, " + popups.length + " popups, shown=" + isShown);

registerShortcut("ScratchpadToggle", "Scratchpad: Open or Close", "Meta+S", toggleShown);
registerShortcut("ScratchpadSend", "Scratchpad: Send or Take Back Window", "Meta+Alt+S", sendOrTakeBack);

for (var padNumber = 1; padNumber <= APP_PAD_SLOTS; padNumber++) {
    (function (slot) {
        registerShortcut("ScratchpadApp" + slot, "Scratchpad: App " + slot,
            APP_PAD_DEFAULTS[slot] ? APP_PAD_DEFAULTS[slot].key : "", function () { toggleAppPad(slot); });
    })(padNumber);
}

// The keys are set in System Settings, because Meta+Shift+1 can reach KWin as
// Meta+! and a default can only name one of the two.
for (var desktopNumber = 1; desktopNumber <= 9; desktopNumber++) {
    registerShortcut("WindowToDesktopFollow" + desktopNumber,
        "Window to Desktop " + desktopNumber + " and Follow", "", moveAndFollow(desktopNumber));
}

registerShortcut("ScratchpadFocusLeft", "Tiling: Focus Left", "Meta+Left",
    routed("KrohnkiteFocusLeft", focusDirection(-1, 0)));
registerShortcut("ScratchpadFocusRight", "Tiling: Focus Right", "Meta+Right",
    routed("KrohnkiteFocusRight", focusDirection(1, 0)));
registerShortcut("ScratchpadFocusUp", "Tiling: Focus Up", "Meta+Up",
    routed("KrohnkiteFocusUp", focusDirection(0, -1)));
registerShortcut("ScratchpadFocusDown", "Tiling: Focus Down", "Meta+Down",
    routed("KrohnkiteFocusDown", focusDirection(0, 1)));

registerShortcut("ScratchpadMoveLeft", "Tiling: Move Window Left", "Meta+Shift+Left",
    routed("KrohnkiteShiftLeft", moveDirection(-1, 0)));
registerShortcut("ScratchpadMoveRight", "Tiling: Move Window Right", "Meta+Shift+Right",
    routed("KrohnkiteShiftRight", moveDirection(1, 0)));
registerShortcut("ScratchpadMoveUp", "Tiling: Move Window Up", "Meta+Shift+Up",
    routed("KrohnkiteShiftUp", moveDirection(0, -1)));
registerShortcut("ScratchpadMoveDown", "Tiling: Move Window Down", "Meta+Shift+Down",
    routed("KrohnkiteShiftDown", moveDirection(0, 1)));

// Meta+M: Monocle for the pad while it is open, Krohnkite's Monocle otherwise.
// The key is taken off Krohnkite by tools/ashlar-pad-monocle-key, so no default here.
registerShortcut("ScratchpadMonocle", "Tiling: Monocle", "",
    routed("KrohnkiteMonocleLayout", togglePadMonocle));

registerShortcut("ScratchpadGrowWidth", "Tiling: Grow Width", "Meta+Ctrl+L",
    routed("KrohnkitegrowWidth", resizeAlong("x", 1)));
registerShortcut("ScratchpadShrinkWidth", "Tiling: Shrink Width", "Meta+Ctrl+H",
    routed("KrohnkiteShrinkWidth", resizeAlong("x", -1)));
registerShortcut("ScratchpadGrowHeight", "Tiling: Grow Height", "Meta+Ctrl+J",
    routed("KrohnkiteGrowHeight", resizeAlong("y", 1)));
registerShortcut("ScratchpadShrinkHeight", "Tiling: Shrink Height", "Meta+Ctrl+K",
    routed("KrohnkiteShrinkHeight", resizeAlong("y", -1)));
