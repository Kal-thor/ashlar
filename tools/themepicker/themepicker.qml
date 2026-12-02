import QtQuick
import QtQuick.Window
import "nav.js" as Nav
import "../overlay"

// Global Theme picker (Meta+Ctrl+Shift+Space, kwin/theme-picker). Started by the
// ashlar helper with its data as a JSON file (last argument). Choosing a
// theme prints "HYPRTHEME apply <id>" on stderr; the helper switches themes at once
// (tools/ashlar_themepicker.py) while the window plays its closing animation and quits.
// Switching tabs prints "HYPRTHEME tab <tab id>", which the helper saves so the next
// open starts there. Esc, a click outside the cards, switching away or the key again
// closes it without changing anything.
// The look is the data's "style" (kwinrc [Script-ashlar-theme-picker] Style): grid
// (ThemePicker.qml, the default), list, carousel or blades; Nav.styleFile() maps it.
// Menu animation (../overlay/OverlayAnim.qml, data "anim"): the window colour is every
// style's dim (Nav.backdropAlpha), so the KWin effect fades it and nothing full-screen scales;
// the loaded style is the card layer that pops/slides; Blades sweep moves the blades.
Window {
    id: win
    title: "Theme picker"
    visibility: Window.FullScreen
    flags: Qt.FramelessWindowHint
    color: Qt.rgba(0, 0, 0, Nav.backdropAlpha(styleFile) * anim.dim)
    visible: true

    // never name this "data" (a read-only Window property: the window silently fails)
    readonly property var pickerData: {
        const args = Qt.application.arguments
        const xhr = new XMLHttpRequest()
        xhr.open("GET", "file://" + args[args.length - 1], false)
        xhr.send()
        try { return JSON.parse(xhr.responseText) } catch (e) { return { themes: [] } }
    }
    readonly property string styleFile: Nav.styleFile(pickerData.style)
    property bool wasActive: false

    onActiveChanged: {
        if (active) wasActive = true
        else if (wasActive) anim.close()   // losing focus closes
    }

    OverlayAnim {
        id: anim
        name: "themepicker"
        window: win
        config: win.pickerData.anim || ({})
        sweepStyle: win.styleFile === "StyleBlades.qml"
        onClosed: Qt.quit()
    }

    Loader {
        id: loader
        anchors.fill: parent
        focus: true
        // the card layer (panel, cards or blades with their titles); the dim is the window colour
        scale: anim.cardScale
        opacity: anim.cardOpacity
        transform: Translate { x: anim.cardDx; y: anim.cardDy }
        Component.onCompleted: setSource(Qt.resolvedUrl(win.styleFile), {
            themes: win.pickerData.themes || [],
            folders: win.pickerData.folders || [],
            lastTab: win.pickerData.lastTab || "",
            current: win.pickerData.current || "",
            keyLabel: win.pickerData.keyLabel || "",
            testPick: win.pickerData.testPick || null,
            drawBackdrop: false,
            anim: anim
        })
        onLoaded: item.forceActiveFocus()
    }
    Connections {
        target: loader.item
        // the action goes out first; the animation only hides the window
        function onApply(id) { console.info("HYPRTHEME apply " + id); anim.close() }
        function onClose() { anim.close() }
        function onTabUsed(id) { console.info("HYPRTHEME tab " + id) }   // the helper remembers it for next time
    }
}
