import QtQuick
Window {
    id: win
    width: 400; height: 300; visible: true
    title: Qt.application.arguments[Qt.application.arguments.length - 1]
    color: title === "kmA" ? "#335" : "#533"
    Item {
        anchors.fill: parent
        focus: true
        Keys.onPressed: event => console.log("KEYLOG " + win.title + " " + event.key)
    }
}
