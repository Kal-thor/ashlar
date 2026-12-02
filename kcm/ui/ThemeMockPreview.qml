// A mock desktop drawn from a derived theme palette (ktheme derive / themelib colour-preview and
// wizard-preview): a window with a title bar, a sidebar with a selected row, text/inactive/link/visited,
// status dots, a button and a default button, a terminal with the ANSI colours, a panel, and the
// focus-border gradient. Nothing here picks a colour: every one comes from `p`.
import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

Rectangle {
    id: mock
    property var p: null              // the palette: window, view, button, header, fg, ..., term[16], border{a1,a2}
    property bool busy: false
    function tr(s) { return typeof i18n === "function" ? i18n(s) : s }
    visible: !!p
    implicitWidth: Kirigami.Units.gridUnit * 16
    implicitHeight: width * 0.86
    radius: 6
    color: "black"
    Rectangle {          // the focus border
        anchors.fill: parent
        radius: 6
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: mock.p && mock.p.border ? mock.p.border.a1 : "grey" }
            GradientStop { position: 1; color: mock.p && mock.p.border ? mock.p.border.a2 : "grey" }
        }
    }
    Rectangle {
        id: mwin
        anchors.fill: parent; anchors.margins: 2
        radius: 5; clip: true
        color: mock.p ? mock.p.window : "transparent"
        readonly property real fs: Math.max(7, width / 26)
        Column {
            anchors.fill: parent
            Rectangle {          // title bar
                width: parent.width; height: mwin.fs * 2
                color: mock.p ? mock.p.header : "transparent"
                Text { anchors.verticalCenter: parent.verticalCenter; x: mwin.fs
                       text: mock.tr("Files"); font.pixelSize: mwin.fs; font.bold: true
                       color: mock.p ? mock.p.fg : "black" }
                Row {
                    anchors.right: parent.right; anchors.rightMargin: mwin.fs * 0.6
                    anchors.verticalCenter: parent.verticalCenter; spacing: mwin.fs * 0.4
                    Repeater { model: 3; Rectangle { width: mwin.fs * 0.7; height: width; radius: width / 2
                        color: mock.p ? mock.p.fg_inactive : "grey" } }
                }
            }
            Row {
                width: parent.width; height: mwin.height * 0.46
                Rectangle {      // sidebar (view colour) with a selected row
                    width: parent.width * 0.36; height: parent.height
                    color: mock.p ? mock.p.view : "transparent"
                    Column {
                        y: mwin.fs * 0.5; width: parent.width; spacing: mwin.fs * 0.3
                        Repeater {
                            model: [mock.tr("Home"), mock.tr("Pictures"), mock.tr("Music")]
                            Rectangle {
                                required property var modelData
                                required property int index
                                width: parent.width; height: mwin.fs * 1.6
                                color: index === 1 && mock.p ? mock.p.accent : "transparent"
                                Text { x: mwin.fs * 0.6; anchors.verticalCenter: parent.verticalCenter
                                       text: parent.modelData; font.pixelSize: mwin.fs
                                       color: !mock.p ? "black" : parent.index === 1 ? mock.p.accent_fg
                                                                 : parent.index === 2 ? mock.p.fg_inactive : mock.p.fg }
                            }
                        }
                    }
                }
                Column {         // content (window colour)
                    width: parent.width * 0.64; height: parent.height
                    padding: mwin.fs * 0.6; spacing: mwin.fs * 0.35
                    Text { text: mock.tr("Text on the window"); font.pixelSize: mwin.fs; color: mock.p ? mock.p.fg : "black" }
                    Text { text: mock.tr("Inactive text"); font.pixelSize: mwin.fs; color: mock.p ? mock.p.fg_inactive : "grey" }
                    Row {
                        spacing: mwin.fs * 0.6
                        Text { text: mock.tr("Link"); font.pixelSize: mwin.fs; font.underline: true; color: mock.p ? mock.p.link : "blue" }
                        Text { text: mock.tr("Visited"); font.pixelSize: mwin.fs; font.underline: true; color: mock.p ? mock.p.visited : "purple" }
                    }
                    Row {
                        spacing: mwin.fs * 0.4
                        Repeater {
                            model: ["negative", "neutral", "positive"]
                            Rectangle { required property var modelData
                                        width: mwin.fs * 0.9; height: width; radius: width / 2
                                        color: mock.p ? mock.p[modelData] : "grey" }
                        }
                    }
                    Row {
                        spacing: mwin.fs * 0.5
                        Rectangle {
                            width: mwin.fs * 4.6; height: mwin.fs * 1.7; radius: 3
                            color: mock.p ? mock.p.button : "grey"
                            Text { anchors.centerIn: parent; text: mock.tr("Button"); font.pixelSize: mwin.fs
                                   color: mock.p ? mock.p.fg : "black" }
                        }
                        Rectangle {
                            width: mwin.fs * 4.6; height: mwin.fs * 1.7; radius: 3
                            color: mock.p ? mock.p.accent : "grey"
                            border.width: 1; border.color: mock.p ? mock.p.hover : "grey"
                            Text { anchors.centerIn: parent; text: mock.tr("Default"); font.pixelSize: mwin.fs
                                   color: mock.p ? mock.p.accent_fg : "white" }
                        }
                    }
                }
            }
            Rectangle {          // terminal
                width: parent.width; height: mwin.height - mwin.fs * 2 - mwin.height * 0.46 - mwin.fs * 2
                color: mock.p ? mock.p.term_bg : "black"
                Column {
                    x: mwin.fs * 0.6; y: mwin.fs * 0.4; spacing: mwin.fs * 0.25
                    Text { font.family: "monospace"; font.pixelSize: mwin.fs
                           textFormat: Text.StyledText
                           text: !mock.p ? "" : "<font color='" + mock.p.term[2] + "'>user@ashlar</font> "
                                 + "<font color='" + mock.p.term[4] + "'>~/themes</font> "
                                 + "<font color='" + mock.p.term_fg + "'>$ ls</font>" }
                    Text { font.family: "monospace"; font.pixelSize: mwin.fs
                           textFormat: Text.StyledText
                           text: !mock.p ? "" : ["red", "green", "yellow", "blue", "magenta", "cyan"].map(
                                     (w, i) => "<font color='" + mock.p.term[i + 1] + "'>" + w + "</font>").join(" ") }
                    Row {
                        spacing: 1
                        Repeater {
                            model: mock.p ? mock.p.term : []
                            Rectangle { required property var modelData
                                        width: mwin.fs * 0.95; height: width; color: modelData }
                        }
                    }
                }
            }
            Rectangle {          // panel
                width: parent.width; height: mwin.fs * 2
                color: mock.p ? mock.p.header : "transparent"
                Rectangle { width: parent.width; height: 1; color: mock.p ? mock.p.button : "grey" }
                Row {
                    anchors.centerIn: parent; spacing: mwin.fs * 0.6
                    Repeater {
                        model: 4
                        Rectangle {
                            required property int index
                            width: mwin.fs * 1.3; height: width; radius: 3
                            color: mock.p ? (index === 1 ? mock.p.button : mock.p.view) : "grey"
                            Rectangle { visible: parent.index === 1; anchors.bottom: parent.bottom
                                        width: parent.width; height: 2; color: mock.p ? mock.p.accent : "grey" }
                        }
                    }
                }
            }
        }
    }
    QQC2.BusyIndicator {
        anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 4
        width: Kirigami.Units.iconSizes.small; height: width
        running: mock.busy
        visible: running
    }
}
