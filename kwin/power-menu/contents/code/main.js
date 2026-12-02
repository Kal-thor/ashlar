// Power menu: Meta+X opens (or closes) a keyboard-driven menu to lock, log out,
// suspend, reboot or shut down. The menu window is a small QML program the
// ashlar helper starts (tools/power/); this script owns the key and gives
// the window keyboard focus (it's started from the background, so KWin
// wouldn't focus it by itself). Settings: kwinrc [Script-ashlar-power-menu].

var TITLE = "Power menu";

function isMenu(window) {
    return window && String(window.caption) === TITLE;
}

workspace.windowAdded.connect(function (window) {
    if (isMenu(window)) {
        window.keepAbove = true;
        workspace.activeWindow = window;
    }
});

registerShortcut("PowerMenu", "Power Menu (lock, log out, reboot, shut down)", "Meta+X", function () {
    callDBus("io.github.kal_thor.Ashlar.Helper", "/", "io.github.kal_thor.Ashlar.Helper", "TogglePowerMenu");
});
print("POWERMENU: loaded");
