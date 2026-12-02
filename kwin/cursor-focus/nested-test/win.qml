import QtQuick
Window {
    width: 400; height: 300; visible: true
    title: Qt.application.arguments[Qt.application.arguments.length - 1]
    color: title === "cfA" ? "#335" : "#533"
}
