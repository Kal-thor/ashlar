import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import "nav.js" as Nav

// Grid of Global Theme preview cards on a dimmed backdrop (same look as the
// power menu), with tabs: a fixed "All" tab, then one per folder of the theme
// library (Theme Manager Phase 2; which tabs exist is Nav.tabs()). It only
// *reports*: apply(id), close() and tabUsed(id) (so the helper can reopen on
// that tab). themepicker.qml and the ashlar helper do the rest;
// tst_themepicker.qml tests this offscreen.
FocusScope {
    id: picker
    focus: true

    property var themes: []        // [{ id, name, description, preview (path or ""), ours, folders }]
    property var folders: []       // [{ id, name, picker }] library folders (picker on), library order
    property string lastTab: ""    // tab id to open on ("all", "f:<folder>", "unsorted")
    property string current: ""    // the active Global Theme: highlighted and preselected
    property string keyLabel: ""
    property var testPick: null    // { id, ms } choose id, or { tab, ms } switch tab (live tests only)
    property bool drawBackdrop: true   // the window colour is the dim either way (unused here)
    property var anim: null            // themepicker.qml's OverlayAnim (the grid only pops/slides as a whole)

    signal apply(string id)
    signal close()
    signal tabUsed(string id)

    readonly property var tabs: Nav.tabs(themes, folders)
    property var navState: Nav.openState(tabs, lastTab, current)
    property bool done: false      // one choice (or close) per open
    readonly property int currentTab: navState.tab
    readonly property string currentTabId: tabs[currentTab] ? tabs[currentTab].id : "all"
    readonly property var tabThemes: tabs[currentTab] ? tabs[currentTab].themes : []
    readonly property int currentIndex: navState.index
    // Card size and columns follow the All tab, so the panel keeps its size when switching tabs.
    readonly property int cols: Nav.columns(themes.length)
    readonly property int cardCount: cards.count
    readonly property int tabCount: tabs.length
    readonly property alias card: panel
    readonly property bool testModeVisible: testBanner.visible

    function cardItem(i) { return cards.itemAt(i) }
    function tabItem(i) { return tabButtons.itemAt(i) }

    // Hover selects a card only once the pointer has really moved, so a mouse
    // resting over a card when the picker opens doesn't change what Enter does.
    property point restingPointer: Qt.point(-1, -1)
    property bool pointerMoved: false
    function hovered(i, p) {
        if (!pointerMoved) {
            if (restingPointer.x < 0) { restingPointer = p; return }
            if (Math.abs(p.x - restingPointer.x) + Math.abs(p.y - restingPointer.y) < 3) return
            pointerMoved = true
        }
        if (!done && i !== currentIndex) navState = { tab: navState.tab, index: i }
    }

    function act(r) {
        if (done) return
        const before = navState.tab
        navState = r.state
        if (navState.tab !== before && tabs[navState.tab]) tabUsed(tabs[navState.tab].id)
        if (!r.effect) return
        done = true
        if (r.effect.type === "apply") apply(r.effect.id)
        else close()
    }

    function keyName(event) {
        const ctrl = event.modifiers & Qt.ControlModifier
        switch (event.key) {
        case Qt.Key_Up: return "up"
        case Qt.Key_Down: return "down"
        case Qt.Key_Left: return "left"
        case Qt.Key_Right: return "right"
        case Qt.Key_Tab: return ctrl ? ((event.modifiers & Qt.ShiftModifier) ? "prevtab" : "nexttab") : "tab"
        case Qt.Key_Backtab: return ctrl ? "prevtab" : "backtab"
        case Qt.Key_Home: return "home"
        case Qt.Key_End: return "end"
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
        act(Nav.tabKey(navState, k, tabs, cols, current))
    }

    // Live-test hook (one-shot file read by the helper): pick a theme or switch tab by itself.
    Timer {
        interval: picker.testPick ? Math.max(0, Number(picker.testPick.ms) || 0) : 0
        running: picker.testPick !== null && !picker.done
        onTriggered: {
            if (picker.testPick.tab !== undefined) {
                const ti = Nav.tabIndex(picker.tabs, String(picker.testPick.tab))
                if (ti >= 0) picker.act(Nav.selectTab(picker.navState, picker.tabs, ti, picker.current))
            } else {
                picker.act(Nav.testPick(picker.navState, picker.tabs, String(picker.testPick.id)))
            }
        }
    }

    MouseArea { anchors.fill: parent; onClicked: picker.act({ state: picker.navState, effect: { type: "close" } }) }

    // Card size: as large as fits (max 16 grid units wide), previews are 16:10.
    readonly property real gap: Kirigami.Units.largeSpacing
    readonly property int rows: Math.max(1, Math.ceil(themes.length / cols))
    readonly property real labelHeight: Kirigami.Units.gridUnit * 1.6
    readonly property real cardWidth: Math.max(Kirigami.Units.gridUnit * 6, Math.min(
        Kirigami.Units.gridUnit * 16,
        (width - Kirigami.Units.gridUnit * 6 - gap * (cols - 1)) / cols,
        ((height - Kirigami.Units.gridUnit * 12) / rows - labelHeight - gap) / 0.625))
    readonly property real cardHeight: cardWidth * 0.625 + labelHeight

    Rectangle {
        id: panel
        anchors.centerIn: parent
        width: layout.implicitWidth + Kirigami.Units.gridUnit * 2
        height: layout.implicitHeight + Kirigami.Units.gridUnit * 2
        radius: Kirigami.Units.cornerRadius * 2
        color: Kirigami.Theme.backgroundColor
        border.color: Kirigami.Theme.highlightColor
        border.width: 2
        MouseArea { anchors.fill: parent }   // clicks between cards don't close it

        ColumnLayout {
            id: layout
            anchors.centerIn: parent
            spacing: Kirigami.Units.largeSpacing

            Kirigami.Heading { text: "Theme"; level: 1; Layout.fillWidth: true }

            Kirigami.InlineMessage {
                id: testBanner
                Layout.fillWidth: true
                visible: picker.testPick !== null
                type: Kirigami.MessageType.Information
                text: !picker.testPick ? ""
                      : picker.testPick.tab !== undefined ? "Test mode: switches to tab " + picker.testPick.tab + " by itself."
                      : "Test mode: picks " + picker.testPick.id + " by itself."
            }

            QQC2.Label {
                visible: picker.themes.length === 0
                Layout.preferredWidth: Kirigami.Units.gridUnit * 22
                wrapMode: Text.Wrap
                text: "No themes are marked for the picker. Choose some in System Settings › Ashlar › Theme › Manage themes…"
            }

            // Tabs: All, then one per folder (Q/E or Ctrl+Tab, or click).
            Flow {
                id: tabRow
                visible: picker.themes.length > 0
                Layout.fillWidth: true
                Layout.maximumWidth: gridArea.width
                spacing: Kirigami.Units.smallSpacing
                Repeater {
                    id: tabButtons
                    model: picker.tabs
                    delegate: Rectangle {
                        id: tabRoot
                        required property var modelData
                        required property int index
                        readonly property bool active: index === picker.currentTab
                        objectName: "themeTab_" + modelData.id
                        width: tabLabel.implicitWidth + tabNum.implicitWidth + Kirigami.Units.largeSpacing * 3
                        height: tabLabel.implicitHeight + Kirigami.Units.largeSpacing
                        radius: height / 2
                        color: active ? Kirigami.Theme.highlightColor
                             : tabMouse.containsMouse ? Qt.alpha(Kirigami.Theme.highlightColor, 0.2)
                             : Qt.alpha(Kirigami.Theme.textColor, 0.08)
                        Row {
                            anchors.centerIn: parent
                            spacing: Kirigami.Units.smallSpacing
                            QQC2.Label {
                                id: tabLabel
                                text: tabRoot.modelData.name
                                color: tabRoot.active ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor
                                font.weight: tabRoot.active ? Font.DemiBold : Font.Normal
                            }
                            QQC2.Label {
                                id: tabNum
                                text: String(tabRoot.modelData.themes.length)
                                opacity: 0.7
                                color: tabRoot.active ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor
                                font.pointSize: Kirigami.Theme.smallFont.pointSize
                                anchors.verticalCenter: tabLabel.verticalCenter
                            }
                        }
                        MouseArea {
                            id: tabMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: picker.act(Nav.selectTab(picker.navState, picker.tabs, tabRoot.index, picker.current))
                        }
                    }
                }
            }

            // Fixed-size area (rows of the All tab) so switching tabs doesn't resize the panel.
            Item {
                id: gridArea
                visible: picker.themes.length > 0
                implicitWidth: picker.cols * picker.cardWidth + picker.gap * (picker.cols - 1)
                implicitHeight: picker.rows * picker.cardHeight + picker.gap * (picker.rows - 1)
                Layout.alignment: Qt.AlignHCenter

                Grid {
                    id: grid
                    columns: picker.cols
                    spacing: picker.gap
                    anchors.top: parent.top
                    anchors.horizontalCenter: parent.horizontalCenter

                    Repeater {
                        id: cards
                        model: picker.tabThemes
                        delegate: Item {
                            id: cardRoot
                            required property var modelData
                            required property int index
                            readonly property bool selected: index === picker.currentIndex
                            readonly property bool isCurrent: modelData.id === picker.current
                            objectName: "themeCard_" + modelData.id
                            width: picker.cardWidth
                            height: picker.cardHeight

                            Rectangle {
                                id: frame
                                width: parent.width
                                height: picker.cardWidth * 0.625
                                radius: Kirigami.Units.cornerRadius
                                color: Kirigami.Theme.alternateBackgroundColor
                                border.width: cardRoot.selected ? 4 : 1
                                border.color: cardRoot.selected ? Kirigami.Theme.highlightColor
                                                                : Qt.alpha(Kirigami.Theme.textColor, 0.25)
                                clip: true
                                Image {
                                    anchors.fill: parent
                                    anchors.margins: frame.border.width
                                    visible: cardRoot.modelData.preview !== ""
                                    source: cardRoot.modelData.preview ? "file://" + cardRoot.modelData.preview : ""
                                    sourceSize.width: 640
                                    fillMode: Image.PreserveAspectCrop
                                    asynchronous: true
                                }
                                Kirigami.Icon {
                                    anchors.centerIn: parent
                                    visible: cardRoot.modelData.preview === ""
                                    source: "preferences-desktop-theme-global"
                                    implicitWidth: Kirigami.Units.iconSizes.huge
                                    implicitHeight: Kirigami.Units.iconSizes.huge
                                }
                                Rectangle {      // "Current" tag on the active theme
                                    visible: cardRoot.isCurrent
                                    anchors.top: parent.top; anchors.right: parent.right
                                    anchors.margins: Kirigami.Units.smallSpacing + frame.border.width
                                    width: tag.implicitWidth + Kirigami.Units.largeSpacing
                                    height: tag.implicitHeight + Kirigami.Units.smallSpacing
                                    radius: height / 2
                                    color: Kirigami.Theme.highlightColor
                                    QQC2.Label {
                                        id: tag
                                        anchors.centerIn: parent
                                        text: "Current"
                                        color: Kirigami.Theme.highlightedTextColor
                                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                                        font.weight: Font.DemiBold
                                    }
                                }
                                Rectangle {      // number key hint (1-9 within the current tab)
                                    visible: cardRoot.index < 9
                                    anchors.top: parent.top; anchors.left: parent.left
                                    anchors.margins: Kirigami.Units.smallSpacing + frame.border.width
                                    width: Math.max(height, num.implicitWidth + Kirigami.Units.smallSpacing * 3)
                                    height: num.implicitHeight + Kirigami.Units.smallSpacing
                                    radius: Kirigami.Units.cornerRadius
                                    color: Qt.alpha(Kirigami.Theme.backgroundColor, 0.85)
                                    QQC2.Label {
                                        id: num
                                        anchors.centerIn: parent
                                        text: String(cardRoot.index + 1)
                                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                                    }
                                }
                            }
                            QQC2.Label {
                                anchors.top: frame.bottom
                                anchors.left: parent.left; anchors.right: parent.right
                                height: picker.labelHeight
                                verticalAlignment: Text.AlignVCenter
                                horizontalAlignment: Text.AlignHCenter
                                elide: Text.ElideRight
                                text: cardRoot.modelData.name
                                color: cardRoot.selected ? Kirigami.Theme.highlightColor : Kirigami.Theme.textColor
                                font.weight: cardRoot.selected || cardRoot.isCurrent ? Font.DemiBold : Font.Normal
                            }
                            MouseArea {
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onPositionChanged: mouse => picker.hovered(cardRoot.index, mapToItem(picker, mouse.x, mouse.y))
                                onClicked: picker.act(Nav.tabChoose(picker.navState, cardRoot.index, picker.tabs))
                            }
                        }
                    }
                }
            }

            QQC2.Label {
                Layout.fillWidth: true
                Layout.maximumWidth: Math.max(gridArea.width, Kirigami.Units.gridUnit * 22)
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                color: Kirigami.Theme.disabledTextColor
                text: "Arrows or H J K L, Tab: move  ·  "
                      + (picker.tabCount > 1 ? "Q / E or Ctrl+Tab: switch tab  ·  " : "")
                      + "Enter, click or 1–9: apply  ·  Esc"
                      + (picker.keyLabel ? " or " + picker.keyLabel : "") + ": close"
            }
        }
    }
}
