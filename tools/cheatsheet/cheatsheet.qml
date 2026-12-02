import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import "../overlay"

// Keybind cheat sheet (Meta+/). Started by the ashlar helper, which writes
// the live shortcut list to a JSON file and passes its path as the last
// argument. Esc, Meta+/ again, a click outside the card or switching away
// closes it. Typing filters.
// Menu animation: ../overlay/OverlayAnim.qml with the data's "anim"; the window colour
// is the dim (faded by the KWin effect), the card pops/slides inside the window.
Window {
    id: win
    title: "Keyboard shortcuts — cheat sheet"
    visibility: Window.FullScreen
    flags: Qt.FramelessWindowHint
    color: Qt.rgba(0, 0, 0, 0.55 * anim.dim)
    visible: true

    readonly property var sheet: {
        const args = Qt.application.arguments
        const xhr = new XMLHttpRequest()
        xhr.open("GET", "file://" + args[args.length - 1], false)
        xhr.send()
        try { return JSON.parse(xhr.responseText) } catch (e) { return { groups: [], conflicts: [] } }
    }
    property string filter: ""
    property bool wasActive: false

    onActiveChanged: {
        if (active) wasActive = true
        else if (wasActive) anim.close()
    }

    OverlayAnim {
        id: anim
        name: "cheatsheet"
        window: win
        config: win.sheet.anim || ({})
        onClosed: Qt.quit()
    }

    // Groups that still have rows after filtering, spread over three columns so
    // the columns come out about equally tall (each group goes to the shortest).
    readonly property var columns: {
        const cols = [[], [], []], heights = [0, 0, 0]
        for (const g of sheet.groups) {
            const rows = g.rows.filter(r => matches(r, g.title))
            if (rows.length === 0) continue
            const i = heights.indexOf(Math.min(...heights))
            cols[i].push({ title: g.title, rows: rows })
            heights[i] += rows.length + 2
        }
        return cols
    }

    function matches(row, groupTitle) {
        if (filter === "") return true
        const f = filter.toLowerCase()
        return row.label.toLowerCase().includes(f) || groupTitle.toLowerCase().includes(f)
            || row.keys.join(" ").toLowerCase().includes(f)
    }

    MouseArea { anchors.fill: parent; onClicked: anim.close() }   // outside the card
    Shortcut { sequence: "Esc"; onActivated: anim.close() }

    Rectangle {
        id: card
        anchors.centerIn: parent
        anchors.verticalCenterOffset: anim.cardDy
        anchors.horizontalCenterOffset: anim.cardDx
        scale: anim.cardScale
        opacity: anim.cardOpacity
        width: Math.min(parent.width - Kirigami.Units.gridUnit * 4, Kirigami.Units.gridUnit * 78)
        height: Math.min(parent.height - Kirigami.Units.gridUnit * 4, layout.implicitHeight + Kirigami.Units.gridUnit * 2)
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

            RowLayout {
                Layout.fillWidth: true
                Kirigami.Heading { text: "Keyboard shortcuts"; level: 1; Layout.fillWidth: true }
                Kirigami.SearchField {
                    id: search
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 16
                    placeholderText: "Type to filter…"
                    focus: true
                    onTextChanged: win.filter = text
                    Keys.onEscapePressed: anim.close()
                }
            }

            Kirigami.InlineMessage {
                Layout.fillWidth: true
                visible: win.sheet.conflicts.length > 0
                type: Kirigami.MessageType.Warning
                text: "Clash: " + win.sheet.conflicts.map(c => c.key + " does " + c.labels.join(" and ")).join("; ")
                    + ". Only one of them runs. Fix it with Meta+K."
            }

            QQC2.ScrollView {
                id: scroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredHeight: flow.implicitHeight
                contentWidth: availableWidth
                QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff

                RowLayout {
                    id: flow
                    width: scroll.availableWidth
                    spacing: Kirigami.Units.gridUnit * 1.5
                    readonly property real columnWidth: (width - spacing * 2) / 3

                  Repeater {
                    model: win.columns
                    delegate: ColumnLayout {
                      required property var modelData
                      Layout.alignment: Qt.AlignTop
                      Layout.preferredWidth: flow.columnWidth
                      Layout.maximumWidth: flow.columnWidth
                      spacing: Kirigami.Units.gridUnit

                    Repeater {
                        model: parent.modelData
                        delegate: ColumnLayout {
                            id: group
                            required property var modelData
                            readonly property var rows: modelData.rows
                            Layout.fillWidth: true
                            spacing: Kirigami.Units.smallSpacing

                            Kirigami.Heading {
                                text: group.modelData.title
                                level: 3
                                color: Kirigami.Theme.highlightColor
                            }
                            Repeater {
                                model: group.rows
                                delegate: RowLayout {
                                    id: row
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: Kirigami.Units.largeSpacing
                                    Item {
                                      // fixed width, so the labels line up
                                      readonly property real keyColumn: flow.columnWidth * 0.35
                                      Layout.preferredWidth: keyColumn
                                      Layout.minimumWidth: keyColumn
                                      Layout.maximumWidth: keyColumn
                                      Layout.alignment: Qt.AlignTop
                                      implicitHeight: chips.implicitHeight
                                      Flow {
                                        id: chips
                                        width: parent.width
                                        spacing: Kirigami.Units.smallSpacing
                                        Repeater {
                                            model: row.modelData.keys
                                            delegate: Rectangle {
                                                required property string modelData
                                                width: keyText.implicitWidth + Kirigami.Units.smallSpacing * 3
                                                height: keyText.implicitHeight + Kirigami.Units.smallSpacing
                                                radius: Kirigami.Units.cornerRadius
                                                color: Kirigami.Theme.alternateBackgroundColor
                                                border.color: Qt.alpha(Kirigami.Theme.textColor, 0.25)
                                                QQC2.Label {
                                                    id: keyText
                                                    anchors.centerIn: parent
                                                    text: parent.modelData
                                                    font.family: "monospace"
                                                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                                                }
                                            }
                                        }
                                      }
                                    }
                                    QQC2.Label {
                                        Layout.fillWidth: true
                                        Layout.alignment: Qt.AlignTop
                                        text: row.modelData.label
                                        wrapMode: Text.Wrap
                                    }
                                }
                            }
                        }
                    }
                    }
                  }
                }
            }

            QQC2.Label {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                color: Kirigami.Theme.disabledTextColor
                text: "Esc or Meta+/ to close  ·  Meta+K to change shortcuts  ·  settings: Ashlar page (System Settings)"
            }
        }
    }
}
