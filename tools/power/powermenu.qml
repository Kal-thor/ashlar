import QtQuick
import QtQuick.Window
import "../overlay"

// Power menu (Meta+X, kwin/power-menu). Started by the ashlar helper with
// the menu data as a JSON file (last argument). Picking an entry prints
// "HYPRPOWER run <id>" on stderr; the helper makes the D-Bus call at once
// (tools/ashlar_power.py) while the window plays its closing animation and quits.
// Esc, a click outside the card, switching away or Meta+X again closes it without doing anything.
// Menu animation: ../overlay/OverlayAnim.qml with the data's "anim"; the window colour
// is the dim (faded by the KWin effect), the PowerMenu item is the card layer.
Window {
    id: win
    title: "Power menu"
    visibility: Window.FullScreen
    flags: Qt.FramelessWindowHint
    color: Qt.rgba(0, 0, 0, 0.55 * anim.dim)
    visible: true

    // never name this "data" (a read-only Window property: the window silently fails)
    readonly property var menuData: {
        const args = Qt.application.arguments
        const xhr = new XMLHttpRequest()
        xhr.open("GET", "file://" + args[args.length - 1], false)
        xhr.send()
        try { return JSON.parse(xhr.responseText) } catch (e) { return { entries: [] } }
    }
    property bool wasActive: false

    onActiveChanged: {
        if (active) wasActive = true
        else if (wasActive) anim.close()   // losing focus closes (and cancels a countdown)
    }

    OverlayAnim {
        id: anim
        name: "power"
        window: win
        config: win.menuData.anim || ({})
        onClosed: Qt.quit()
    }

    PowerMenu {
        anchors.fill: parent
        scale: anim.cardScale
        opacity: anim.cardOpacity
        transform: Translate { x: anim.cardDx; y: anim.cardDy }
        entries: win.menuData.entries || []
        confirm: win.menuData.confirm || "countdown"
        seconds: win.menuData.seconds || 5
        hints: win.menuData.hints !== false
        dryRun: win.menuData.dryRun === true
        keyLabel: win.menuData.keyLabel || ""
        // the action goes out first; the animation only hides the window
        onRun: id => { console.info("HYPRPOWER run " + id); anim.close() }
        onClose: anim.close()
    }
}
