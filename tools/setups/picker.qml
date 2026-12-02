import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import "../overlay"

// Saved-setup picker (Meta+O). Started by the ashlar helper with a JSON file
// of setups as the last argument; the choice goes back on stderr as
// "HYPRPICK load N" or "HYPRPICK save NAME" and the helper acts on it.
// Type to filter, Up/Down + Enter to load, or type a new name and press Enter
// (or Save) to save what's open now. Esc, a click outside or switching away closes.
// The JSON is {setups: [...], anim: {...}} (a bare list from before menu animations still works).
// Menu animation: ../overlay/OverlayAnim.qml; the choice is printed first, then the
// card animates out, so the helper never waits for the animation.
Window {
    id: win
    title: "Saved setups"
    visibility: Window.FullScreen
    flags: Qt.FramelessWindowHint
    color: Qt.rgba(0, 0, 0, 0.55 * anim.dim)
    visible: true

    readonly property var pickData: {
        const args = Qt.application.arguments
        const xhr = new XMLHttpRequest()
        xhr.open("GET", "file://" + args[args.length - 1], false)
        xhr.send()
        try { return JSON.parse(xhr.responseText) } catch (e) { return [] }
    }
    readonly property var setups: Array.isArray(pickData) ? pickData : (pickData.setups || [])
    property string filter: ""
    property bool wasActive: false
    readonly property var shown: setups.map((s, i) => Object.assign({ number: i + 1 }, s))
        .filter(s => filter === "" || s.name.toLowerCase().includes(filter.toLowerCase()))
    readonly property bool exactName: setups.some(s => s.name.toLowerCase() === filter.trim().toLowerCase())

    onActiveChanged: {
        if (active) wasActive = true
        else if (wasActive) anim.close()
    }

    OverlayAnim {
        id: anim
        name: "setups"
        window: win
        config: (Array.isArray(win.pickData) ? null : win.pickData.anim) || ({})
        onClosed: Qt.quit()
    }

    property bool picked: false
    function pick(line) {
        if (picked) return
        picked = true
        console.info("HYPRPICK " + line)   // first: the helper acts on it at once
        anim.close()
    }
    function accept() {
        if (list.currentIndex >= 0 && list.currentIndex < shown.length) pick("load " + shown[list.currentIndex].number)
        else if (filter.trim() !== "") pick("save " + filter.trim())
    }

    MouseArea { anchors.fill: parent; onClicked: anim.close() }
    Shortcut { sequence: "Esc"; onActivated: anim.close() }

    Rectangle {
        anchors.centerIn: parent
        anchors.verticalCenterOffset: anim.cardDy
        anchors.horizontalCenterOffset: anim.cardDx
        scale: anim.cardScale
        opacity: anim.cardOpacity
        width: Kirigami.Units.gridUnit * 34
        height: Math.min(parent.height - Kirigami.Units.gridUnit * 4, layout.implicitHeight + Kirigami.Units.gridUnit * 2)
        radius: Kirigami.Units.cornerRadius * 2
        color: Kirigami.Theme.backgroundColor
        border.color: Kirigami.Theme.highlightColor
        border.width: 2
        MouseArea { anchors.fill: parent }

        ColumnLayout {
            id: layout
            anchors.fill: parent
            anchors.margins: Kirigami.Units.gridUnit
            spacing: Kirigami.Units.largeSpacing

            Kirigami.Heading { text: "Saved setups"; level: 1 }
            Kirigami.SearchField {
                id: search
                Layout.fillWidth: true
                placeholderText: win.setups.length ? "Type to filter, or a new name to save what's open…"
                                                   : "Name this setup to save what's open now…"
                focus: true
                onTextChanged: { win.filter = text; list.currentIndex = win.shown.length ? 0 : -1 }
                Keys.onEscapePressed: anim.close()
                Keys.onReturnPressed: win.accept()
                Keys.onEnterPressed: win.accept()
                Keys.onDownPressed: list.currentIndex = Math.min(list.currentIndex + 1, win.shown.length - 1)
                Keys.onUpPressed: list.currentIndex = Math.max(list.currentIndex - 1, win.shown.length ? 0 : -1)
            }

            ListView {
                id: list
                Layout.fillWidth: true
                Layout.preferredHeight: contentHeight
                Layout.maximumHeight: Kirigami.Units.gridUnit * 24
                clip: true
                model: win.shown
                currentIndex: win.shown.length ? 0 : -1
                delegate: QQC2.ItemDelegate {
                    id: row
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    highlighted: ListView.isCurrentItem
                    onClicked: win.pick("load " + modelData.number)
                    contentItem: ColumnLayout {
                        spacing: 0
                        QQC2.Label { text: row.modelData.name; font.bold: true }
                        QQC2.Label {
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            color: Kirigami.Theme.disabledTextColor
                            text: (row.modelData.apps || []).map(a => (a.label || a.app)
                                + (a.count > 1 ? " ×" + a.count : "") + " → " + a.desktop).join("   ")
                        }
                    }
                }
            }

            QQC2.Button {
                Layout.fillWidth: true
                visible: win.filter.trim() !== ""
                icon.name: "document-save"
                text: (win.exactName ? "Replace “" : "Save what's open now as “") + win.filter.trim() + "”"
                onClicked: win.pick("save " + win.filter.trim())
            }

            QQC2.Label {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                color: Kirigami.Theme.disabledTextColor
                text: "Enter loads  ·  windows already open move, missing apps start, others stay  ·  Esc closes"
                wrapMode: Text.Wrap
            }
        }
    }
}
