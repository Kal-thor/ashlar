import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// The picker's tab row (All 7 · My themes 6 · …) as pills, shared by the List, Carousel and
// Blades styles (the grid keeps its own Flow). A click switches tab (picker.chooseTab).
Row {
    id: row
    required property var picker
    property bool compact: false
    property bool onImage: false        // drawn straight over a preview: give pills a solid base
    spacing: Kirigami.Units.smallSpacing
    Repeater {
        model: row.picker.tabs
        delegate: Rectangle {
            id: tabRoot
            required property var modelData
            required property int index
            readonly property bool active: index === row.picker.currentTab
            objectName: "themeTab_" + modelData.id
            width: tabLabel.implicitWidth + tabNum.implicitWidth + Kirigami.Units.largeSpacing * (row.compact ? 2 : 3)
            height: tabLabel.implicitHeight + (row.compact ? Kirigami.Units.smallSpacing * 2 : Kirigami.Units.largeSpacing)
            radius: height / 2
            color: active ? Kirigami.Theme.highlightColor
                 : row.onImage ? Qt.alpha(Kirigami.Theme.backgroundColor, 0.8)
                 : Qt.alpha(Kirigami.Theme.textColor, 0.08)
            Row {
                anchors.centerIn: parent
                spacing: Kirigami.Units.smallSpacing
                QQC2.Label {
                    id: tabLabel
                    text: tabRoot.modelData.name
                    color: tabRoot.active ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor
                    font.weight: tabRoot.active ? Font.DemiBold : Font.Normal
                    font.pointSize: row.compact ? Kirigami.Theme.smallFont.pointSize : Kirigami.Theme.defaultFont.pointSize
                }
                QQC2.Label {
                    id: tabNum
                    text: String(tabRoot.modelData.themes.length)
                    opacity: 0.7
                    color: tabLabel.color
                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                    anchors.verticalCenter: tabLabel.verticalCenter
                }
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: row.picker.chooseTab(tabRoot.index)
            }
        }
    }
}
