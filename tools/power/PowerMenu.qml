import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import "nav.js" as Nav

// The power menu card on a dimmed backdrop (same look as the keybind cheat
// sheet). It only *reports* the choice: run(id) or close(). powermenu.qml and
// the ashlar helper do the rest; tst_powermenu.qml tests this offscreen.
FocusScope {
    id: menu
    focus: true

    property var entries: []
    property string confirm: "countdown"   // or "confirm"
    property int seconds: 5
    property bool hints: true
    property bool dryRun: false
    property string keyLabel: ""

    signal run(string id)
    signal close()

    property var navState: Nav.initial(entries)
    property bool done: false              // one action (or close) per open
    readonly property int currentIndex: navState.index
    readonly property string phase: navState.phase
    readonly property int remaining: navState.remaining
    readonly property int rowCount: rows.count
    readonly property alias card: card
    readonly property bool testModeVisible: testBanner.visible
    readonly property var pendingEntry: navState.pending >= 0 ? entries[navState.pending] : null
    readonly property var opts: ({ confirm: confirm, seconds: seconds })

    readonly property var verbs: ({ logout: "Logging out", reboot: "Rebooting", shutdown: "Shutting down",
                                    firmware: "Rebooting to firmware setup" })
    readonly property string statusText: {
        const e = pendingEntry
        if (!e) return ""
        const k = e.key ? e.key.toUpperCase() : ""
        if (phase === "countdown")
            return (verbs[e.id] || e.label) + " in " + remaining + " s  ·  Enter: now  ·  Esc: cancel"
        return e.label + "?  Enter" + (k ? " or " + k : "") + ": yes  ·  Esc: back"
    }

    function hintFor(i) { return Nav.hint(entries, i) }
    function rowItem(i) { return rows.itemAt(i) }

    // Hover selects a row, but only once the pointer has really moved: a mouse
    // that happens to rest over "Reboot" when the menu opens must not make
    // Enter mean reboot.
    property point restingPointer: Qt.point(-1, -1)
    property bool pointerMoved: false
    function hovered(i, p) {
        if (!pointerMoved) {
            if (restingPointer.x < 0) { restingPointer = p; return }
            if (Math.abs(p.x - restingPointer.x) + Math.abs(p.y - restingPointer.y) < 3) return
            pointerMoved = true
        }
        if (phase === "menu" && !done && i !== currentIndex)
            navState = { index: i, phase: "menu", pending: -1, remaining: 0 }
    }

    function apply(r) {
        if (done) return
        navState = r.state
        if (!r.effect) return
        done = true
        if (r.effect.type === "run") run(r.effect.id)
        else close()
    }

    function keyName(event) {
        switch (event.key) {
        case Qt.Key_Up: return "up"
        case Qt.Key_Down: return "down"
        case Qt.Key_Left: return "left"
        case Qt.Key_Right: return "right"
        case Qt.Key_Tab: return "tab"
        case Qt.Key_Backtab: return "backtab"
        case Qt.Key_Return: case Qt.Key_Enter: case Qt.Key_Space: return "enter"
        case Qt.Key_Escape: return "escape"
        }
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)) return ""
        return /^[0-9a-zA-Z]$/.test(event.text) ? event.text : ""
    }

    Keys.onPressed: event => {
        const k = keyName(event)
        if (k === "") return
        event.accepted = true
        apply(Nav.key(navState, k, entries, opts))
    }

    Timer {
        interval: 1000
        repeat: true
        running: menu.phase === "countdown" && !menu.done
        onTriggered: menu.apply(Nav.tick(menu.navState, menu.entries))
    }

    MouseArea { anchors.fill: parent; onClicked: menu.apply({ state: menu.navState, effect: { type: "close" } }) }

    Rectangle {
        id: card
        anchors.centerIn: parent
        width: Math.min(parent.width - Kirigami.Units.gridUnit * 4, Kirigami.Units.gridUnit * 26)
        height: layout.implicitHeight + Kirigami.Units.gridUnit * 2
        radius: Kirigami.Units.cornerRadius * 2
        color: Kirigami.Theme.backgroundColor
        border.color: Kirigami.Theme.highlightColor
        border.width: 2
        MouseArea { anchors.fill: parent }   // clicks on the card don't close it

        ColumnLayout {
            id: layout
            anchors.fill: parent
            anchors.margins: Kirigami.Units.gridUnit
            spacing: Kirigami.Units.largeSpacing

            Kirigami.Heading { text: "Power"; level: 1; Layout.fillWidth: true }

            Kirigami.InlineMessage {
                id: testBanner
                Layout.fillWidth: true
                visible: menu.dryRun
                type: Kirigami.MessageType.Information
                text: "Test mode: nothing will happen, the D-Bus call is only logged."
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing

                Repeater {
                    id: rows
                    model: menu.entries
                    delegate: Rectangle {
                        id: row
                        required property var modelData
                        required property int index
                        readonly property bool selected: index === menu.currentIndex
                        readonly property bool pending: index === menu.navState.pending
                        Layout.fillWidth: true
                        implicitHeight: rowLayout.implicitHeight + Kirigami.Units.largeSpacing * 2
                        radius: Kirigami.Units.cornerRadius
                        color: pending && modelData.destructive ? Kirigami.Theme.negativeBackgroundColor
                             : selected ? Kirigami.Theme.highlightColor : "transparent"
                        readonly property color fg: selected && !pending ? Kirigami.Theme.highlightedTextColor
                                                                         : Kirigami.Theme.textColor

                        RowLayout {
                            id: rowLayout
                            anchors.fill: parent
                            anchors.leftMargin: Kirigami.Units.largeSpacing
                            anchors.rightMargin: Kirigami.Units.largeSpacing
                            spacing: Kirigami.Units.largeSpacing
                            Kirigami.Icon {
                                source: row.modelData.icon
                                fallback: "system-shutdown"
                                implicitWidth: Kirigami.Units.iconSizes.medium
                                implicitHeight: Kirigami.Units.iconSizes.medium
                                color: row.fg
                                isMask: row.selected && !row.pending
                            }
                            QQC2.Label {
                                Layout.fillWidth: true
                                text: row.pending ? menu.statusText : row.modelData.label
                                color: row.fg
                                elide: Text.ElideRight
                                font.weight: row.selected ? Font.DemiBold : Font.Normal
                            }
                            Repeater {
                                model: menu.hints && !row.pending ? menu.hintFor(row.index).split(" ") : []
                                delegate: Rectangle {
                                    required property string modelData
                                    implicitWidth: Math.max(implicitHeight, keyText.implicitWidth + Kirigami.Units.smallSpacing * 3)
                                    implicitHeight: keyText.implicitHeight + Kirigami.Units.smallSpacing
                                    radius: Kirigami.Units.cornerRadius
                                    color: Kirigami.Theme.alternateBackgroundColor
                                    border.color: Qt.alpha(Kirigami.Theme.textColor, 0.25)
                                    QQC2.Label {
                                        id: keyText
                                        anchors.centerIn: parent
                                        text: parent.modelData
                                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                                    }
                                }
                            }
                        }
                        // countdown bar along the bottom of the pending row
                        Rectangle {
                            visible: row.pending && menu.phase === "countdown"
                            anchors.left: parent.left; anchors.bottom: parent.bottom
                            height: 3; radius: 1.5
                            width: parent.width * (menu.seconds > 0 ? menu.remaining / menu.seconds : 0)
                            color: Kirigami.Theme.negativeTextColor
                            Behavior on width { NumberAnimation { duration: 1000 } }
                        }
                        MouseArea {
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onPositionChanged: mouse => menu.hovered(row.index, mapToItem(menu, mouse.x, mouse.y))
                            onClicked: menu.apply(Nav.choose(menu.navState, row.index, menu.entries, menu.opts))
                        }
                    }
                }
            }

            QQC2.Label {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                color: Kirigami.Theme.disabledTextColor
                text: "↑↓ J K Tab: move  ·  Enter or key: choose  ·  Esc" + (menu.keyLabel ? " or " + menu.keyLabel : "") + ": close"
            }
        }
    }
}
