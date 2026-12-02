// Keeps a stack of minimized windows, newest last, and restores the newest one
// on the current desktop. KWin has no built-in action for this.
var minimizedStack = [];

function forget(window) {
    var index = minimizedStack.indexOf(window);
    if (index !== -1) {
        minimizedStack.splice(index, 1);
    }
}

function track(window) {
    if (window.minimized) {
        minimizedStack.push(window);
    }
    window.minimizedChanged.connect(function () {
        forget(window);
        if (window.minimized) {
            minimizedStack.push(window);
        }
    });
}

function isOnCurrentDesktop(window) {
    if (window.onAllDesktops) {
        return true;
    }
    var currentId = workspace.currentDesktop.id;
    return window.desktops.some(function (desktop) {
        return desktop.id === currentId;
    });
}

function restoreLastMinimized() {
    for (var i = minimizedStack.length - 1; i >= 0; i--) {
        var window = minimizedStack[i];
        // skipTaskbar marks a window hidden in the scratchpad, not one the user minimized.
        if (!window.skipTaskbar && isOnCurrentDesktop(window)) {
            window.minimized = false;
            workspace.activeWindow = window;
            return;
        }
    }
}

workspace.windowList().forEach(track);
workspace.windowAdded.connect(track);
workspace.windowRemoved.connect(forget);

registerShortcut(
    "RestoreLastMinimized",
    "Restore Last Minimized Window",
    "Meta+PgUp",
    restoreLastMinimized
);
