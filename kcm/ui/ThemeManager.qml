// The Theme Manager window, opened by "Manage themes…" on the settings page.
// A thin bridge from kcm.themeLib()/themeLibrary to ThemeManagerView.
import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

QQC2.ApplicationWindow {
    id: win
    objectName: "themeManagerWindow"
    title: i18n("Manage themes")
    // A dialog over the settings page: Krohnkite floats it and KWin centres it on its parent,
    // instead of tiling it next to System Settings.
    flags: Qt.Dialog
    width: Kirigami.Units.gridUnit * 70
    height: Kirigami.Units.gridUnit * 44
    minimumWidth: Kirigami.Units.gridUnit * 50
    minimumHeight: Kirigami.Units.gridUnit * 28

    QtObject {
        id: bridge
        property var library: kcm.themeLibrary
        property bool busy: kcm.themeLibraryBusy
        property string pickerKey: { kcm.revision; return kcm.shortcutText("kwin", "ThemePicker") }
        property string wallpaperKeys: {
            kcm.revision
            const keys = [kcm.shortcutText("kwin", "WallpaperNext"), kcm.shortcutText("kwin", "WallpaperPrevious")]
            return keys.filter(k => k).join(" / ")
        }
        signal finished(var args, bool ok, string error, var result)
        function call(args) { kcm.themeLib(args) }
    }
    Connections {
        target: kcm
        function onThemeLibFinished(args, ok, error, result) { bridge.finished(args, ok, error, result) }
    }
    ThemeManagerView {
        id: manager
        objectName: "themeManagerView"
        anchors.fill: parent
        backend: bridge
    }
    Shortcut { sequences: [StandardKey.Close]; onActivated: win.close() }
    Shortcut { sequences: [StandardKey.Find]; onActivated: manager.focusSearch() }
    onVisibleChanged: if (visible) kcm.themeLib(["state"])     // pick up themes installed meanwhile
    // Back from Aether (or anything else that adds themes): re-read the library, at most every 3 s.
    onActiveChanged: if (active && visible) manager.refreshIfIdle()
}
