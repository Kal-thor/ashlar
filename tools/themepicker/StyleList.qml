import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// Picker style "list": List + preview. A compact rofi-style list (number,
// accent swatch, name, favourite star, Current tag) on the left and a big preview of
// the selected theme on the right, in a centred floating panel. Keys/hover/test hook:
// PickerBase. Hover selects a row only after real pointer motion (picker.hovered).
PickerBase {
    id: picker
    cols: 1                                 // vertical list: J/K/↑/↓ (and H/L, Tab) move

    Rectangle { objectName: "styleBackdrop"; anchors.fill: parent; visible: picker.drawBackdrop; color: Qt.rgba(0, 0, 0, 0.55) }
    MouseArea { objectName: "backdrop"; anchors.fill: parent; onClicked: picker.closeNow() }

    readonly property real rowH: Kirigami.Units.gridUnit * 2.2
    readonly property real listW: Kirigami.Units.gridUnit * 20
    readonly property real previewW: Math.min(picker.width * 0.5, Kirigami.Units.gridUnit * 52,
                                              (picker.height - Kirigami.Units.gridUnit * 14) / 0.625)
    // list height follows the All tab so the panel keeps its size between tabs (scrolls past the screen)
    readonly property real listH: Math.min(Math.max(picker.themes.length, 6) * rowH + Kirigami.Units.smallSpacing * 2,
                                           picker.height - Kirigami.Units.gridUnit * 10)
    readonly property alias card: panel
    readonly property alias list: list
    function cardItem(i) { return list.itemAtIndex(i) }

    Rectangle {
        id: panel
        anchors.centerIn: parent
        width: body.implicitWidth + Kirigami.Units.gridUnit * 2
        height: body.implicitHeight + Kirigami.Units.gridUnit * 2
        radius: Kirigami.Units.cornerRadius * 2
        color: Kirigami.Theme.backgroundColor
        border.color: Kirigami.Theme.highlightColor
        border.width: 2
        MouseArea { anchors.fill: parent }   // clicks inside the panel don't close it

        ColumnLayout {
            id: body
            anchors.centerIn: parent
            spacing: Kirigami.Units.largeSpacing

            RowLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.largeSpacing
                Kirigami.Heading { text: "Theme"; level: 1 }
                Item { Layout.fillWidth: true }
                TabPills { picker: picker; visible: picker.themes.length > 0 }
            }

            QQC2.Label {
                visible: picker.themes.length === 0
                Layout.preferredWidth: Kirigami.Units.gridUnit * 22
                wrapMode: Text.Wrap
                text: "No themes are marked for the picker. Choose some in System Settings › Ashlar › Theme › Manage themes…"
            }

            RowLayout {
                visible: picker.themes.length > 0
                spacing: Kirigami.Units.gridUnit

                // ---- list
                Rectangle {
                    Layout.preferredWidth: picker.listW
                    Layout.preferredHeight: Math.max(picker.listH, previewCol.implicitHeight)
                    Layout.alignment: Qt.AlignTop
                    color: Kirigami.Theme.alternateBackgroundColor
                    radius: Kirigami.Units.cornerRadius
                    clip: true
                    ListView {
                        id: list
                        anchors.fill: parent
                        anchors.margins: Kirigami.Units.smallSpacing
                        model: picker.tabThemes
                        currentIndex: picker.currentIndex
                        highlightMoveDuration: 0
                        boundsBehavior: Flickable.StopAtBounds
                        delegate: Rectangle {
                            id: row
                            required property var modelData
                            required property int index
                            readonly property bool selected: index === picker.currentIndex
                            readonly property bool isCurrent: modelData.id === picker.current
                            objectName: "themeCard_" + modelData.id
                            width: ListView.view.width
                            height: picker.rowH
                            radius: Kirigami.Units.cornerRadius
                            color: selected ? Kirigami.Theme.highlightColor : "transparent"
                            readonly property color fg: selected ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: Kirigami.Units.largeSpacing
                                anchors.rightMargin: Kirigami.Units.largeSpacing
                                spacing: Kirigami.Units.largeSpacing
                                QQC2.Label {
                                    text: row.index < 9 ? String(row.index + 1) : ""
                                    Layout.preferredWidth: Kirigami.Units.gridUnit * 0.8
                                    color: row.fg; opacity: 0.6
                                    font.family: "monospace"
                                }
                                Rectangle {
                                    Layout.preferredWidth: Kirigami.Units.gridUnit * 0.9
                                    Layout.preferredHeight: Layout.preferredWidth
                                    radius: Kirigami.Units.cornerRadius / 2
                                    color: picker.accentOf(row.modelData)
                                    border.color: Qt.alpha(row.fg, 0.5)
                                }
                                QQC2.Label {
                                    Layout.fillWidth: true
                                    text: row.modelData.name
                                    elide: Text.ElideRight
                                    color: row.fg
                                    font.weight: row.selected || row.isCurrent ? Font.DemiBold : Font.Normal
                                }
                                Rectangle {
                                    visible: row.isCurrent
                                    Layout.preferredWidth: tag.implicitWidth + Kirigami.Units.largeSpacing
                                    Layout.preferredHeight: tag.implicitHeight + Kirigami.Units.smallSpacing
                                    radius: height / 2
                                    color: row.selected ? Kirigami.Theme.backgroundColor : Kirigami.Theme.highlightColor
                                    QQC2.Label {
                                        id: tag; anchors.centerIn: parent; text: "Current"
                                        font.pointSize: Kirigami.Theme.smallFont.pointSize; font.weight: Font.DemiBold
                                        color: row.selected ? Kirigami.Theme.textColor : Kirigami.Theme.highlightedTextColor
                                    }
                                }
                                QQC2.Label {       // favourite star: filled = favourite, faint outline = not
                                    text: row.modelData.favourite ? "★" : "☆"
                                    color: row.fg
                                    opacity: row.modelData.favourite ? 1 : 0.35
                                }
                            }
                            MouseArea {
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onPositionChanged: mouse => picker.hovered(row.index, mapToItem(picker, mouse.x, mouse.y))
                                onClicked: picker.choose(row.index)
                            }
                        }
                    }
                }

                // ---- preview
                ColumnLayout {
                    id: previewCol
                    Layout.alignment: Qt.AlignTop
                    spacing: Kirigami.Units.smallSpacing
                    Rectangle {
                        Layout.preferredWidth: picker.previewW
                        Layout.preferredHeight: picker.previewW * 0.625
                        radius: Kirigami.Units.cornerRadius
                        color: Kirigami.Theme.alternateBackgroundColor
                        border.color: Qt.alpha(Kirigami.Theme.textColor, 0.25)
                        clip: true
                        Image {
                            anchors.fill: parent; anchors.margins: 1
                            source: picker.fullscreenOf(picker.selectedTheme)
                            sourceSize.width: 1600
                            fillMode: Image.PreserveAspectCrop
                            asynchronous: true
                        }
                        Kirigami.Icon {
                            anchors.centerIn: parent
                            visible: !picker.fullscreenOf(picker.selectedTheme)
                            source: "preferences-desktop-theme-global"
                            implicitWidth: Kirigami.Units.iconSizes.huge
                            implicitHeight: Kirigami.Units.iconSizes.huge
                        }
                    }
                    Kirigami.Heading {
                        Layout.topMargin: Kirigami.Units.smallSpacing
                        level: 2
                        text: picker.selectedTheme ? picker.selectedTheme.name : ""
                    }
                    QQC2.Label {
                        Layout.preferredWidth: picker.previewW
                        wrapMode: Text.Wrap
                        maximumLineCount: 3
                        elide: Text.ElideRight
                        color: Kirigami.Theme.disabledTextColor
                        text: picker.selectedTheme ? (picker.selectedTheme.description || "") : ""
                    }
                }
            }

            QQC2.Label {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                color: Kirigami.Theme.disabledTextColor
                text: picker.hintText
            }
        }
    }
}
