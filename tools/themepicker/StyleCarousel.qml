import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// Picker style "carousel". One large centred preview with name/description,
// smaller neighbours fading out left and right (wrapping, like the Tab/H/L keys), tabs
// on top, dots + n/N below. Keys/test hook: PickerBase. A click on a neighbour selects
// it, a click on the centre card applies. Hover never selects here: the cards slide
// under the pointer, so hover-to-select would keep scrolling while the mouse moves.
PickerBase {
    id: picker
    cols: Math.max(1, tabThemes.length)   // one row: H/L/←/→/Tab move, J/K do nothing

    Rectangle { objectName: "styleBackdrop"; anchors.fill: parent; visible: picker.drawBackdrop; color: Qt.rgba(0, 0, 0, 0.8) }
    MouseArea { objectName: "backdrop"; anchors.fill: parent; onClicked: picker.closeNow() }
    function cardItem(i) { return cards.itemAt(i) }

    readonly property real cardW: Math.min(width * 0.42, (height * 0.56) / 0.625)
    readonly property real cardH: cardW * 0.625
    readonly property real stageY: height * 0.17

    Column {
        anchors.top: parent.top
        anchors.topMargin: picker.height * 0.05
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: Kirigami.Units.largeSpacing
        Kirigami.Heading {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Theme"; level: 2
            color: Kirigami.Theme.textColor
        }
        TabPills { picker: picker; anchors.horizontalCenter: parent.horizontalCenter }
    }

    Item {
        id: stage
        anchors.left: parent.left; anchors.right: parent.right
        y: picker.stageY
        height: picker.cardH

        Repeater {
            id: cards
            model: picker.tabThemes
            delegate: Item {
                id: card
                required property var modelData
                required property int index
                readonly property int n: picker.tabThemes.length
                readonly property int d: {
                    let x = ((index - picker.currentIndex) % n + n) % n
                    if (x > n / 2) x -= n
                    return x
                }
                readonly property int ad: Math.abs(d)
                readonly property real s: ad === 0 ? 1 : ad === 1 ? 0.6 : 0.42
                readonly property bool selected: d === 0
                readonly property bool isCurrent: modelData.id === picker.current
                objectName: "themeCard_" + modelData.id
                width: picker.cardW; height: picker.cardH
                scale: s
                z: 10 - ad
                opacity: ad <= 1 ? 1 : ad === 2 ? 0.55 : 0
                visible: opacity > 0
                readonly property real off1: picker.cardW * 0.5 + picker.cardW * 0.6 * 0.5 + Kirigami.Units.gridUnit * 2
                readonly property real off2: off1 + picker.cardW * 0.6 * 0.5 + picker.cardW * 0.42 * 0.5 + Kirigami.Units.gridUnit
                x: stage.width / 2 - width / 2 + (d === 0 ? 0 : (d > 0 ? 1 : -1) * (ad === 1 ? off1 : off2))
                Behavior on x { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                Behavior on scale { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                Behavior on opacity { NumberAnimation { duration: 180 } }

                Rectangle {
                    id: frame
                    anchors.fill: parent
                    radius: Kirigami.Units.cornerRadius * 2
                    color: Kirigami.Theme.alternateBackgroundColor
                    border.width: card.selected ? 4 : 1
                    border.color: card.selected ? Kirigami.Theme.highlightColor : Qt.alpha(Kirigami.Theme.textColor, 0.25)
                    clip: true
                    Image {
                        anchors.fill: parent; anchors.margins: frame.border.width
                        // centre and next-door cards share one image, so selecting doesn't reload it
                        source: card.ad <= 1 ? picker.fullscreenOf(card.modelData) : picker.previewOf(card.modelData)
                        sourceSize.width: card.ad <= 1 ? 1600 : 800
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                    }
                    Rectangle {          // neighbours fade into the backdrop
                        anchors.fill: parent
                        color: "black"
                        opacity: card.ad === 0 ? 0 : card.ad === 1 ? 0.45 : 0.7
                        Behavior on opacity { NumberAnimation { duration: 180 } }
                    }
                    Rectangle {
                        visible: card.isCurrent
                        anchors.top: parent.top; anchors.right: parent.right
                        anchors.margins: Kirigami.Units.largeSpacing
                        width: tag.implicitWidth + Kirigami.Units.largeSpacing * 2
                        height: tag.implicitHeight + Kirigami.Units.smallSpacing * 2
                        radius: height / 2
                        color: Kirigami.Theme.highlightColor
                        QQC2.Label {
                            id: tag; anchors.centerIn: parent; text: "Current"
                            color: Kirigami.Theme.highlightedTextColor; font.weight: Font.DemiBold
                        }
                    }
                    Rectangle {
                        visible: card.index < 9
                        anchors.top: parent.top; anchors.left: parent.left
                        anchors.margins: Kirigami.Units.largeSpacing
                        width: Math.max(height, num.implicitWidth + Kirigami.Units.smallSpacing * 3)
                        height: num.implicitHeight + Kirigami.Units.smallSpacing * 2
                        radius: Kirigami.Units.cornerRadius
                        color: Qt.alpha(Kirigami.Theme.backgroundColor, 0.85)
                        QQC2.Label { id: num; anchors.centerIn: parent; text: String(card.index + 1); font.weight: Font.DemiBold }
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: card.visible
                    cursorShape: Qt.PointingHandCursor
                    onClicked: card.selected ? picker.choose(card.index) : picker.select(card.index)
                }
            }
        }
    }

    Column {
        anchors.top: stage.bottom
        anchors.topMargin: Kirigami.Units.gridUnit * 1.5
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: Kirigami.Units.smallSpacing
        width: picker.cardW

        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: Kirigami.Units.smallSpacing
            Rectangle {
                width: Kirigami.Units.gridUnit * 0.8; height: width; radius: width / 2
                anchors.verticalCenter: title.verticalCenter
                color: picker.accentOf(picker.selectedTheme)
                border.color: Qt.alpha(Kirigami.Theme.textColor, 0.4)
            }
            Kirigami.Heading {
                id: title
                level: 1
                text: picker.selectedTheme ? picker.selectedTheme.name : ""
                color: Kirigami.Theme.textColor
            }
        }
        QQC2.Label {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            color: Kirigami.Theme.disabledTextColor
            text: picker.selectedTheme ? (picker.selectedTheme.description || "") : ""
        }
        Item { width: 1; height: Kirigami.Units.largeSpacing }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: Kirigami.Units.largeSpacing
            Row {
                anchors.verticalCenter: parent.verticalCenter
                spacing: Kirigami.Units.smallSpacing * 1.5
                Repeater {
                    model: picker.tabThemes.length
                    delegate: Rectangle {
                        required property int index
                        anchors.verticalCenter: parent.verticalCenter
                        width: index === picker.currentIndex ? Kirigami.Units.gridUnit * 1.4 : Kirigami.Units.smallSpacing * 2
                        height: Kirigami.Units.smallSpacing * 2
                        radius: height / 2
                        color: index === picker.currentIndex ? Kirigami.Theme.highlightColor : Qt.alpha(Kirigami.Theme.textColor, 0.35)
                    }
                }
            }
            QQC2.Label {
                anchors.verticalCenter: parent.verticalCenter
                text: (picker.currentIndex + 1) + " / " + picker.tabThemes.length
                color: Kirigami.Theme.disabledTextColor
            }
        }
    }

    QQC2.Label {
        visible: picker.themes.length === 0
        anchors.centerIn: parent
        width: Kirigami.Units.gridUnit * 22
        wrapMode: Text.Wrap
        horizontalAlignment: Text.AlignHCenter
        color: Kirigami.Theme.textColor
        text: "No themes are marked for the picker. Choose some in System Settings › Ashlar › Theme › Manage themes…"
    }

    QQC2.Label {
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Kirigami.Units.gridUnit * 2
        anchors.horizontalCenter: parent.horizontalCenter
        color: Kirigami.Theme.disabledTextColor
        text: picker.hintText
    }
}
