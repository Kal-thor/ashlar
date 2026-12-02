import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import "nav.js" as Nav

// Shared behaviour of every picker style: data properties, signals, keys,
// hover and the live-test hook, all over the unchanged nav.js. A style only draws:
// it sets `cols` (1 = vertical list, the tab's length = one horizontal row) and calls
// choose(i) / chooseTab(ti) / select(i) / hovered(i, point) / closeNow().
// themepicker.qml loads one style with a Loader; tst_themepicker.qml drives every style.
FocusScope {
    id: picker
    focus: true

    property var themes: []        // [{ id, name, description, preview, ours, favourite, folders,
                                   //    accent, fullscreen, fullW, fullH, wallpaper, wallW, wallH }]
    property var folders: []       // [{ id, name, picker }] library folders (picker on), library order
    property string lastTab: ""    // tab id to open on ("all", "f:<folder>", "unsorted")
    property string current: ""    // the active Global Theme: highlighted and preselected
    property string keyLabel: ""
    property var testPick: null    // { id, ms } choose id, or { tab, ms } switch tab (live tests only)
    property bool showTestBanner: true   // the grid shows its own banner inside its panel
    // Menu animation: themepicker.qml draws the dim as the window colour and passes its
    // OverlayAnim; a style alone (tests, mockups) draws its own backdrop and has no animation.
    property bool drawBackdrop: true
    property var anim: null
    readonly property bool sweeping: anim !== null && anim.sweeping   // Blades sweep in progress/at rest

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
    readonly property var selectedTheme: tabThemes[currentIndex] || null
    readonly property int tabCount: tabs.length
    property int cols: Nav.columns(themes.length)
    readonly property bool testModeVisible: testPick !== null
    readonly property string testText: !testPick ? ""
        : testPick.tab !== undefined ? "Test mode: switches to tab " + testPick.tab + " by itself."
        : "Test mode: picks " + testPick.id + " by itself."

    // ---- helpers for styles
    function fileUrl(p) { return p ? "file://" + p : "" }
    function fullscreenOf(t) { return t ? fileUrl(t.fullscreen || t.preview) : "" }
    function previewOf(t) { return t ? fileUrl(t.preview) : "" }
    function wallpaperOf(t) { return t ? fileUrl(t.wallpaper || t.preview) : "" }
    function accentOf(t) { return t && t.accent ? t.accent : Kirigami.Theme.highlightColor }
    function pressKey(k) { act(Nav.tabKey(navState, k, tabs, cols, current)) }
    function choose(i) { act(Nav.tabChoose(navState, i, tabs)) }
    function chooseTab(ti) { act(Nav.selectTab(navState, tabs, ti, current)) }
    function select(i) { if (!done && i !== currentIndex && i >= 0 && i < tabThemes.length) navState = { tab: navState.tab, index: i } }
    function closeNow() { act({ state: navState, effect: { type: "close" } }) }
    readonly property string hintText:
        (cols === 1 ? "↑↓ or J K" : "←→ or H L") + ", Tab: move  ·  "
        + (tabCount > 1 ? "Q / E or Ctrl+Tab: tab  ·  " : "")
        + "Enter, click or 1–9: apply  ·  Esc" + (keyLabel ? " or " + keyLabel : "") + ": close"

    // Hover selects only once the pointer has really moved, so a mouse resting over a card when
    // the picker opens doesn't change what Enter does. Events at the same scene position (cards
    // sliding under a still pointer in the carousel/blades) never select either.
    property point restingPointer: Qt.point(-1, -1)
    property bool pointerMoved: false
    function hovered(i, p) {
        if (!pointerMoved) {
            if (restingPointer.x < 0) { restingPointer = p; return }
            if (Math.abs(p.x - restingPointer.x) + Math.abs(p.y - restingPointer.y) < 3) return
            pointerMoved = true
        } else if (Math.abs(p.x - restingPointer.x) + Math.abs(p.y - restingPointer.y) < 1) {
            return
        }
        restingPointer = p
        select(i)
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

    // Test-mode banner for the styles (the grid has its own inside its panel).
    Rectangle {
        z: 1000
        visible: picker.showTestBanner && picker.testModeVisible
        anchors.top: parent.top
        anchors.topMargin: Kirigami.Units.gridUnit
        anchors.horizontalCenter: parent.horizontalCenter
        width: bannerText.implicitWidth + Kirigami.Units.gridUnit * 2
        height: bannerText.implicitHeight + Kirigami.Units.largeSpacing * 2
        radius: Kirigami.Units.cornerRadius
        color: Kirigami.Theme.backgroundColor
        border.color: Kirigami.Theme.highlightColor
        QQC2.Label { id: bannerText; anchors.centerIn: parent; text: picker.testText }
    }
}
