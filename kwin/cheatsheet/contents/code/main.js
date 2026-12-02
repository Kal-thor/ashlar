// Keybind cheat sheet: Meta+/ opens (or closes) an overlay listing every Meta
// shortcut, read live from KDE's shortcut settings. The overlay itself is a
// small QML window the ashlar helper starts; this script owns the key and
// gives the overlay keyboard focus (it's started from the background, so KWin
// wouldn't focus it by itself).

var TITLE = "Keyboard shortcuts — cheat sheet";

function isSheet(window) {
    return window && String(window.caption) === TITLE;
}

workspace.windowAdded.connect(function (window) {
    if (isSheet(window)) {
        window.keepAbove = true;
        workspace.activeWindow = window;
    }
});

registerShortcut("ShowCheatSheet", "Keyboard Shortcuts Cheat Sheet", "Meta+/", function () {
    callDBus("io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper", "ToggleCheatSheet");
});
print("CHEATSHEET: loaded");
