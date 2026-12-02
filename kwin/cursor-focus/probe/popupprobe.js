// Live, read-only popup classification probe (no plugin needed).
// Logs every window's flags when it maps, activates and closes, so the hover
// focus popup classifier can be checked against real Plasma/Qt popups.
//   id=$(qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.loadScript <this file> popupprobe)
//   qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.start
//   ... open popups ...
//   while [ "$(qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.unloadScript popupprobe)" = true ]; do :; done
//   journalctl --user _PID=$(pgrep -x kwin_wayland) -g POPUPPROBE
function info(w) {
    if (!w) return "none";
    var t = w.transientFor;
    return JSON.stringify({
        cls: w.resourceClass, name: w.resourceName, cap: String(w.caption).slice(0, 40), pid: w.pid,
        type: w.windowType, normal: w.normalWindow, dialog: w.dialog, utility: w.utility,
        dock: w.dock, desktop: w.desktopWindow, popupMenu: w.popupMenu, dropdownMenu: w.dropdownMenu,
        comboBox: w.comboBox, tooltip: w.tooltip, notification: w.notification,
        criticalNotification: w.criticalNotification, osd: w.onScreenDisplay, appletPopup: w.appletPopup,
        splash: w.splash, popupWindow: w.popupWindow, transient: w.transient,
        transientFor: t ? t.resourceClass + ":" + String(t.caption).slice(0, 20) : "",
        modal: w.modal, keepAbove: w.keepAbove, skipTaskbar: w.skipTaskbar, skipSwitcher: w.skipSwitcher,
        skipPager: w.skipPager, special: w.specialWindow, managed: w.managed, wantsInput: w.wantsInput,
        fullScreen: w.fullScreen, minimized: w.minimized, layer: w.layer,
        geo: [Math.round(w.x), Math.round(w.y), Math.round(w.width), Math.round(w.height)]
    });
}
workspace.windowAdded.connect(function (w) { print("POPUPPROBE added " + info(w)); });
workspace.windowRemoved.connect(function (w) { print("POPUPPROBE removed " + w.resourceClass + " " + String(w.caption).slice(0, 40)); });
workspace.windowActivated.connect(function (w) { print("POPUPPROBE active " + info(w)); });
print("POPUPPROBE loaded; active " + info(workspace.activeWindow));
