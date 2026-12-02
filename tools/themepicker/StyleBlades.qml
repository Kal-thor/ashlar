import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// Picker style "blades", after Omarchy 4's theme switcher (select-by-image.qml,
// in Omarchy's source). The selected theme is one wide slanted card (its
// full-screen preview); the others are narrow slanted blades of each theme's wallpaper
// (the helper's cached ~700 px copy, fields wallpaper/wallW/wallH), overlapping on each
// side and dimmed. Keys/test hook: PickerBase. A click on a blade selects it, a click on
// the wide card applies. Hover never selects: the blades slide under the pointer.
//
// Each slanted shape is a Canvas (path + clip + drawImage with a cover rect from the known
// pixel size; Canvas can't report image size). A shear transform on a clipped Item left
// black wedges on the software renderer, and MultiEffect masks need RHI; the Canvas looks
// the same on both. It repaints on every width/height step of the slide animation.
PickerBase {
    id: picker
    cols: Math.max(1, tabThemes.length)   // one row: H/L/←/→/Tab move, J/K do nothing

    Rectangle { objectName: "styleBackdrop"; anchors.fill: parent; visible: picker.drawBackdrop; color: Qt.rgba(0, 0, 0, 0.8) }
    MouseArea { objectName: "backdrop"; anchors.fill: parent; onClicked: picker.closeNow() }
    function cardItem(i) { return blades.itemAt(i) }

    // Omarchy's numbers (768x475, slices 108x432, spacing -30, skew 28) x1.25 at 1920x1080,
    // scaled down for smaller screens
    readonly property real u: Math.min(1, width / 1920, height / 1080)
    readonly property real expandedW: 960 * u
    readonly property real expandedH: 594 * u
    readonly property real sliceW: 135 * u
    readonly property real sliceH: 540 * u
    readonly property real spacing: -38 * u
    readonly property real skew: 35 * u
    readonly property real step: sliceW + spacing
    readonly property int slideMs: 170
    // Blades sweep (menu animation): the visible blades, left to right, slide in from the
    // right one after another (OverlayAnim.blade(): offset + opacity from the open progress)
    readonly property int firstVisible: Math.max(0, currentIndex - 9)
    readonly property int visibleCount: Math.max(1, Math.min(tabThemes.length - 1, currentIndex + 9) - firstVisible + 1)

    TabPills {
        picker: picker
        visible: picker.themes.length > 0
        onImage: true
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: stage.top
        anchors.bottomMargin: Kirigami.Units.gridUnit * 2
    }

    Item {
        id: stage
        width: picker.expandedW
        height: picker.expandedH
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -Kirigami.Units.gridUnit

        Repeater {
            id: blades
            model: picker.tabThemes
            delegate: Item {
                id: blade
                required property var modelData
                required property int index
                readonly property int rel: index - picker.currentIndex
                readonly property bool selected: rel === 0
                readonly property bool isCurrent: modelData.id === picker.current
                objectName: "themeCard_" + modelData.id
                x: selected ? 0 : rel < 0 ? rel * picker.step
                                          : picker.expandedW + picker.spacing + (rel - 1) * picker.step
                y: selected ? 0 : (picker.expandedH - picker.sliceH) / 2
                width: selected ? picker.expandedW : picker.sliceW
                height: selected ? picker.expandedH : picker.sliceH
                z: selected ? 100 : 50 - Math.abs(rel)
                visible: Math.abs(rel) <= 9
                readonly property var sweep: picker.sweeping ? picker.anim.blade(index - picker.firstVisible, picker.visibleCount, picker.width) : null
                opacity: sweep ? sweep.opacity : 1
                transform: Translate { x: blade.sweep ? blade.sweep.dx : 0 }
                Behavior on x { NumberAnimation { duration: picker.slideMs; easing.type: Easing.OutCubic } }
                Behavior on width { NumberAnimation { duration: picker.slideMs; easing.type: Easing.OutCubic } }
                Behavior on height { NumberAnimation { duration: picker.slideMs; easing.type: Easing.OutCubic } }
                Behavior on y { NumberAnimation { duration: picker.slideMs; easing.type: Easing.OutCubic } }

                // both pictures are loaded up front, so selecting a blade never flashes empty
                readonly property string fullSrc: picker.fullscreenOf(modelData)
                readonly property string wallSrc: picker.wallpaperOf(modelData)
                readonly property string src: selected ? fullSrc : wallSrc
                readonly property int paints: canvas.paintCount   // tests: the slide repaints
                onSrcChanged: canvas.requestPaint()
                onWidthChanged: canvas.requestPaint()      // every animation step: the slant follows the size
                onHeightChanged: canvas.requestPaint()
                onSelectedChanged: canvas.requestPaint()

                Canvas {
                    id: canvas
                    anchors.fill: parent
                    antialiasing: true
                    property int paintCount: 0
                    Component.onCompleted: {
                        if (blade.fullSrc) loadImage(blade.fullSrc)
                        if (blade.wallSrc && blade.wallSrc !== blade.fullSrc) loadImage(blade.wallSrc)
                    }
                    onImageLoaded: requestPaint()
                    function outline(ctx, w, h, k) {
                        ctx.beginPath()
                        ctx.moveTo(k, 0); ctx.lineTo(w, 0); ctx.lineTo(w - k, h); ctx.lineTo(0, h); ctx.closePath()
                    }
                    onPaint: {
                        const ctx = getContext("2d"), w = width, h = height, k = picker.skew
                        ctx.reset()
                        ctx.save()
                        outline(ctx, w, h, k)
                        ctx.clip()
                        // the wanted picture, else the other one while it loads, else a plain fill
                        const s = isImageLoaded(blade.src) ? blade.src
                                : isImageLoaded(blade.fullSrc) ? blade.fullSrc
                                : isImageLoaded(blade.wallSrc) ? blade.wallSrc : ""
                        if (s) {
                            const full = s === blade.fullSrc, d = blade.modelData
                            const iw = (full ? d.fullW : d.wallW) || (full ? 1600 : 800)
                            const ih = (full ? d.fullH : d.wallH) || (full ? 1000 : 500)
                            const sc = Math.max(w / iw, h / ih), dw = iw * sc, dh = ih * sc
                            ctx.drawImage(s, (w - dw) / 2, (h - dh) / 2, dw, dh)
                        } else {
                            ctx.fillStyle = Kirigami.Theme.alternateBackgroundColor; ctx.fillRect(0, 0, w, h)
                        }
                        if (!blade.selected) {
                            ctx.globalAlpha = 0.42; ctx.fillStyle = Kirigami.Theme.backgroundColor; ctx.fillRect(0, 0, w, h)
                            ctx.globalAlpha = 1
                        }
                        ctx.restore()
                        // the antialiased outline also hides the clip's hard edge
                        outline(ctx, w, h, k)
                        ctx.lineJoin = "round"
                        ctx.lineWidth = blade.selected ? 3 : 1.5
                        ctx.strokeStyle = blade.selected ? picker.accentOf(blade.modelData)
                                                         : Qt.alpha(Kirigami.Theme.textColor, 0.28)
                        ctx.stroke()
                        paintCount++
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: blade.visible
                    cursorShape: Qt.PointingHandCursor
                    onClicked: blade.selected ? picker.choose(blade.index) : picker.select(blade.index)
                }
            }
        }
    }

    Column {
        anchors.top: stage.bottom
        anchors.topMargin: Kirigami.Units.gridUnit * 1.2
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: Kirigami.Units.smallSpacing
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: Kirigami.Units.smallSpacing * 2
            Rectangle {
                width: Kirigami.Units.gridUnit * 0.8; height: width; radius: width / 2
                anchors.verticalCenter: title.verticalCenter
                visible: picker.selectedTheme !== null
                color: picker.accentOf(picker.selectedTheme)
            }
            Text {
                id: title
                text: picker.selectedTheme ? picker.selectedTheme.name : ""
                color: Kirigami.Theme.textColor
                style: Text.Outline
                styleColor: Qt.alpha(Kirigami.Theme.backgroundColor, 0.7)
                font.pixelSize: 30
                font.weight: Font.DemiBold
            }
            Rectangle {
                visible: picker.selectedTheme !== null && picker.selectedTheme.id === picker.current
                anchors.verticalCenter: title.verticalCenter
                width: tag.implicitWidth + Kirigami.Units.largeSpacing * 2
                height: tag.implicitHeight + Kirigami.Units.smallSpacing * 2
                radius: height / 2
                color: Kirigami.Theme.highlightColor
                QQC2.Label { id: tag; anchors.centerIn: parent; text: "Current"; color: Kirigami.Theme.highlightedTextColor; font.weight: Font.DemiBold }
            }
        }
        QQC2.Label {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: picker.themes.length > 0
            color: Kirigami.Theme.disabledTextColor
            text: (picker.currentIndex + 1) + " / " + picker.tabThemes.length + "     " + picker.hintText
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
}
