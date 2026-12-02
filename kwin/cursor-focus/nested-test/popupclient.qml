// Test client: a normal window that can open real popups on command.
// argv (after --): <title> <command file>
// The command file is polled every 100 ms (needs QML_XHR_ALLOW_FILE_READ=1):
//   menu    open a QtQuick Controls Menu as a real window (xdg_popup)
//   combo   open a ComboBox popup as a real window (xdg_popup)
//   panel   open a separate frameless window that closes when it loses focus,
//           like a Plasma applet popup (the test script flags it keepAbove +
//           skipTaskbar)
//   close*  close everything it opened (close, close2, ...: each new word counts)
// Each state change prints "POPUPCLIENT <title> <state>" to stderr.
import QtQuick
import QtQuick.Controls

Window {
    id: root
    width: 400; height: 300; visible: true
    readonly property var args: Qt.application.arguments
    readonly property string cmdFile: args[args.length - 1]
    title: args[args.length - 2]
    color: "#353"
    property string lastCmd: ""

    function poll() {
        const x = new XMLHttpRequest()
        x.open("GET", "file://" + cmdFile, false)
        try { x.send() } catch (e) { return }
        const cmd = (x.responseText || "").trim()
        if (cmd === lastCmd) return
        lastCmd = cmd
        if (cmd === "menu") menu.popup(20, 20)
        else if (cmd === "combo") combo.popup.open()
        else if (cmd === "panel") panel.show()
        else if (cmd.startsWith("close")) { menu.close(); combo.popup.close(); panel.close() }
    }
    Timer { interval: 100; running: true; repeat: true; onTriggered: root.poll() }
    // A real right click opens the menu (an xdg_popup grab needs an input serial).
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: (point) => menu.popup(point.position.x, point.position.y)
    }

    Menu {
        id: menu
        popupType: Popup.Window
        onOpened: console.warn("POPUPCLIENT " + root.title + " menu-open")
        onClosed: console.warn("POPUPCLIENT " + root.title + " menu-closed")
        MenuItem { text: "First item" }
        MenuItem { text: "Second item" }
        MenuItem { text: "Third item" }
    }
    ComboBox {
        id: combo
        x: 20; y: 200; width: 200
        model: ["one", "two", "three"]
        popup.popupType: Popup.Window
        popup.onOpened: console.warn("POPUPCLIENT " + root.title + " combo-open")
        popup.onClosed: console.warn("POPUPCLIENT " + root.title + " combo-closed")
    }
    Window {
        id: panel
        title: root.title + "-panel"
        width: 300; height: 200; color: "#553"
        flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        onVisibleChanged: console.warn("POPUPCLIENT " + root.title + (visible ? " panel-open" : " panel-closed"))
        // Like PlasmaQuick::Dialog with hideOnWindowDeactivate.
        onActiveChanged: if (!active && visible) close()
    }
}
