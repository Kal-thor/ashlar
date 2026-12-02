// Theme Manager: folder sidebar | theme grid | edit panel.
// Talks only to `backend` ({library, busy, call(args), signal finished(args, ok, error, result)}),
// which in the settings page wraps kcm.themeLib() and in tests is a fake.
// Every change is written at once by tools/ashlar_themelib.py (not staged until Apply).
// Phase 5: New theme… (ThemeWizard.qml), Open Aether, Export…/Import… of one .ashlartheme file.
import QtCore
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Item {
    id: view
    required property var backend

    readonly property var lib: backend.library || ({})
    readonly property var themes: lib.themes || []
    readonly property var folders: lib.folders || []
    readonly property var trash: lib.trash || []
    // all | favourites | picker | folder:<id> | unsorted | hidden | trash
    property string currentView: "all"
    property string selectedId: ""
    property string search: ""
    property string lastError: ""
    property string lastInfo: ""          // a done message (export saved, import, Aether started)
    property string busyText: ""
    property real lastRefresh: 0          // Date.now() of the last refreshIfIdle() state call
    readonly property bool aetherAvailable: !!lib.aetherAvailable
    property var openDialog: (d) => d.open()   // tests swap this: a real file dialog would take the focus
    property string renamingFolder: ""     // folder id being renamed inline ("" = none)
    property bool addingFolder: false
    readonly property bool trashView: currentView === "trash"
    readonly property var shown: themesFor(currentView, search)
    readonly property var selected: trashView ? (trash.find(x => x.trashId === selectedId) || null)
                                              : (themes.find(x => x.id === selectedId) || null)
    readonly property bool canReorder: search === "" && !trashView && currentView !== "hidden"
    readonly property string pickerKey: backend.pickerKey || ""

    function t(s, a1, a2) {     // i18n in the settings page; plain %N substitution in tests
        if (typeof i18n === "function") {
            if (a2 !== undefined) return i18n(s, a1, a2)
            if (a1 !== undefined) return i18n(s, a1)
            return i18n(s)
        }
        return [a1, a2].reduce((acc, a, i) => a === undefined ? acc : acc.replace("%" + (i + 1), a), s)
    }
    function folderName(id) { const f = folders.find(x => x.id === id); return f ? f.name : id }
    function matches(x, q) {
        if (q === "") return true
        q = q.toLowerCase()
        return [x.name, x.kdeName || "", x.origin || "", x.id].some(s => String(s).toLowerCase().indexOf(q) >= 0)
    }
    function themesFor(v, q) {
        if (v === "trash") return trash.filter(x => matches(x, q))
        return themes.filter(x => {
            if (v === "hidden") { if (!x.hidden) return false }
            else if (x.hidden) return false
            else if (v === "favourites" && !x.favourite) return false
            else if (v === "picker" && !x.inPicker) return false
            else if (v === "unsorted" && x.folders.length > 0) return false
            else if (v.startsWith("folder:") && x.folders.indexOf(v.slice(7)) < 0) return false
            return matches(x, q)
        })
    }
    function viewTitle(v) {
        if (v === "all") return t("All themes")
        if (v === "favourites") return t("Favourites")
        if (v === "picker") return t("In the theme picker")
        if (v === "unsorted") return t("Unsorted")
        if (v === "hidden") return t("Hidden")
        if (v === "trash") return t("Recently deleted")
        return folderName(v.slice(7))
    }
    function call(args, busy) {
        lastError = ""
        lastInfo = ""
        if (busy) busyText = busy
        backend.call(args)
    }
    // ---------------------------------------------------------------- Phase 5
    // Re-read the library when the window is activated again (Aether, ktheme or System Settings may have
    // added themes meanwhile). Cheap: one `state` call at most every 3 s, never while something runs; the
    // KCM only re-renders when the answer differs.
    function refreshIfIdle() {
        if (backend.busy || wizard.visible || Date.now() - lastRefresh < 3000) return false
        lastRefresh = Date.now()
        backend.call(["state"])
        return true
    }
    function openWizard() { wizard.start() }
    function openAether() { call(["aether-open"]) }
    function showTheme(id) {               // after a create/import: its folder, selected
        const th = themes.find(x => x.id === id)
        if (!th) return
        const v = th.folders.length > 0 ? "folder:" + th.folders[0] : "all"
        if (!themesFor(v, "").some(x => x.id === id)) currentView = "all"
        else currentView = v
        search = ""; searchField.text = ""
        selectedId = id
    }
    function fileName(p) { return String(p).split("/").pop() }
    function humanSize(n) {
        return n >= 1073741824 ? (n / 1073741824).toFixed(1) + " GB" : n >= 1048576 ? (n / 1048576).toFixed(1) + " MB"
             : Math.max(1, Math.round(n / 1024)) + " KB"
    }
    // target = a theme id or "folder:<id>"; label = what the busy text names
    function askExport(target, label) {
        exportDialog.target = target
        exportDialog.label = label
        exportDialog.selectedFile = exportDialog.currentFolder + "/" + (label.replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "").toLowerCase() || "theme") + ".ashlartheme"
        openDialog(exportDialog)
    }
    function exportTo(target, url, label) {
        const path = localPath(url)
        if (path === "") return
        call(["export", target, path], t("Exporting “%1”… big videos take a while.", label || target))
    }
    function importFrom(url) {
        const path = localPath(url)
        if (path === "") return
        call(["import", path], t("Importing %1… big videos take a while.", fileName(path)))
    }
    // Reorder: put `id` where `target` is in the shown list.
    function moveTo(id, target) {
        if (id === target || !canReorder) return
        const all = themes.map(x => x.id)
        const from = all.indexOf(id), to = all.indexOf(target)
        if (from < 0 || to < 0) return
        const before = from < to ? (all[to + 1] || "") : target
        call(["move", id, before])
    }
    function step(id, delta) {           // Move earlier/later within what's shown
        const ids = shown.map(x => x.id), i = ids.indexOf(id), j = i + delta
        if (i < 0 || j < 0 || j >= ids.length) return
        moveTo(id, ids[j])
    }
    function dropOnView(v, id) {
        const th = themes.find(x => x.id === id)
        if (!th) return
        if (v === "favourites") call(["set", id, "favourite", "1"])
        else if (v === "picker") call(["set", id, "picker", "1"])
        else if (v === "hidden") call(["set", id, "hidden", "1"])
        else if (v === "all" && th.hidden) call(["set", id, "hidden", "0"])
        else if (v === "unsorted") th.folders.forEach(f => call(["tag", id, f, "0"]))
        else if (v.startsWith("folder:")) call(["tag", id, v.slice(7), "1"])
    }
    function focusSearch() { searchField.forceActiveFocus() }
    function askDelete(th) {
        deleteDialog.theme = th
        deleteDialog.links = null
        if (th.family === "aether") call(["aether-links", th.id])
        deleteDialog.open()
    }

    Connections {
        target: view.backend
        function onFinished(args, ok, error, result) {
            view.busyText = ""
            if (String(args[0]).startsWith("wizard-")) return       // the wizard shows its own answers
            if (args[0] === "export") {
                if (!ok) { view.lastError = error; return }
                const ex = result.export
                view.lastInfo = view.t("Saved %1 (%2).", view.fileName(ex.path), view.humanSize(ex.size))
                    + (ex.skipped && ex.skipped.length ? " " + view.t("Left out because they're missing: %1.", ex.skipped.join(", ")) : "")
                return
            }
            if (args[0] === "import") {
                if (!ok) { view.lastError = error; return }
                const im = result.imported
                if (im.folder) { view.currentView = "folder:" + im.folder; view.selectedId = im.themes[0] || "" }
                else view.showTheme(im.themes[0])
                view.lastInfo = view.t("Imported %1 theme(s). They start outside the picker.", im.themes.length)
                    + (im.renamed && im.renamed.length ? " " + view.t("Already here, so renamed: %1.", im.renamed.map(r => r.name).join(", ")) : "")
                return
            }
            if (args[0] === "aether-open") {
                if (!ok) { view.lastError = error; return }
                view.lastInfo = view.t("Aether is starting. Themes you apply there show up in the Aether folder.")
                return
            }
            if (args[0] === "colour-preview") {
                if (args[1] !== view.colourId || args[2] !== view.colourSent) return     // an older answer
                view.colourWaiting = false
                if (!ok) { view.lastError = error; return }
                view.colourPreview = result.preview
                if (args[2] === "{}") view.colourKeys = view.stripKeys(result.preview.keys)   // opened: seed
                return
            }
            if (!ok) { view.lastError = error; return }
            if ((args[0] === "colour-save" || args[0] === "colour-revert") && args[1] === view.colourId && result.preview) {
                colourTimer.stop()
                view.colourPreview = result.preview
                view.colourKeys = view.stripKeys(result.preview.keys)
                view.colourSent = JSON.stringify(view.colourKeys)
            }
            if (args[0] === "colour-copy" && result.theme) {
                if (!view.shown.some(x => x.id === result.theme)) view.currentView = "all"
                view.selectedId = result.theme
                const nt = view.themes.find(x => x.id === result.theme)
                if (nt) view.openColours(nt, false)
            }
            if (args[0] === "duplicate" && result.theme) view.selectedId = result.theme
            if (args[0] === "folder-add" && result.folder) view.currentView = "folder:" + result.folder
            if (args[0] === "aether-links" && deleteDialog.theme && args[1] === deleteDialog.theme.id)
                deleteDialog.links = result.links
            if (args[0] === "restore") view.currentView = "all"
        }
    }
    onCurrentViewChanged: { selectedId = ""; renamingFolder = "" }
    onLastErrorChanged: if (lastError !== "") lastInfo = ""      // one message at a time
    function syncGrid() { grid.currentIndex = shown.findIndex(x => (x.trashId || x.id) === selectedId) }
    onSelectedIdChanged: {
        syncGrid(); wpIndex = 0
        if (colourId !== "" && selectedId !== colourId) closeColours()    // another theme: edits are dropped
    }

    // ---------------------------------------------------------------- wallpapers (Phase 3)
    // Like every other edit here, a wallpaper change is saved at once: the whole list goes to
    // `wallpapers-set` (themelib validates it, makes video stills and auto accents, and refreshes
    // the desktop when it's the theme in use). Controls wait while a save runs.
    property int wpIndex: 0
    readonly property var timerPresets: [0, 5, 15, 30, 60]
    readonly property string wpKeys: backend.wallpaperKeys || "Meta+Ctrl+Shift+W / Meta+Ctrl+Alt+Shift+W"
    function wpList(th) {
        return (th && th.wallpapers ? th.wallpapers : []).map(w => {
            const x = w.own ? {own: true} : {path: w.path}
            if (w.main) x.main = true
            if (w.accent) x.accent = w.accent
            if (w.accent === "auto" && w.autoAccent) x.autoAccent = w.autoAccent
            return x
        })
    }
    function wpSave(th, items, opts) {
        const o = Object.assign({recolour: !!th.recolour, timer: th.wallpaperTimer || 0, lockImage: th.lockImage || ""},
                                opts || {})
        const spec = {wallpapers: items, recolour: o.recolour, timer: o.timer, lockImage: o.lockImage}
        call(["wallpapers-set", th.id, JSON.stringify(spec)], t("Saving wallpapers…"))
    }
    function localPath(url) {
        const s = String(url)
        return s.startsWith("file://") ? decodeURIComponent(s.slice(7)) : s
    }
    function addWallpaper(th, url) {
        const path = localPath(url)
        if (path === "") return
        const items = wpList(th)
        const at = (th.wallpapers || []).findIndex(w => w.path === path)
        if (at >= 0) { wpIndex = at; lastError = t("%1 is already in the list.", path.split("/").pop()); return }
        items.push({path: path})
        if (items.length === 1) items[0].main = true
        wpIndex = items.length - 1
        wpSave(th, items)
    }
    function removeWallpaper(th, i) {
        const items = wpList(th)
        if (i < 0 || i >= items.length) return
        const wasMain = !!items[i].main
        items.splice(i, 1)
        if (wasMain && items.length > 0) items[0].main = true
        wpIndex = Math.max(0, Math.min(i, items.length - 1))
        wpSave(th, items)
    }
    function moveWallpaper(th, i, delta) {
        const items = wpList(th), j = i + delta
        if (i < 0 || j < 0 || j >= items.length) return
        const x = items[i]; items[i] = items[j]; items[j] = x
        wpIndex = j
        wpSave(th, items)
    }
    function markMain(th, i) {
        const items = wpList(th)
        if (i < 0 || i >= items.length) return
        items.forEach((w, k) => { if (k === i) w.main = true; else delete w.main })
        wpSave(th, items)
    }
    // mode: "none" (the theme's accent) | "auto" (from the picture) | "custom" (hex)
    function setAccent(th, i, mode, hex) {
        const items = wpList(th)
        if (i < 0 || i >= items.length) return
        const w = items[i]
        delete w.autoAccent
        if (mode === "none") delete w.accent
        else if (mode === "auto") w.accent = "auto"
        else {
            const h = String(hex || "").trim().toLowerCase()
            if (!/^#[0-9a-f]{6}$/.test(h)) { lastError = t("Use a colour like #3fa7c4."); return }
            w.accent = h
        }
        wpSave(th, items)
    }
    function accentMode(w) { return !w || !w.accent ? "none" : w.accent === "auto" ? "auto" : "custom" }
    function setRecolour(th, on) { wpSave(th, wpList(th), {recolour: on}) }
    function setTimer(th, minutes) { wpSave(th, wpList(th), {timer: Math.max(0, Math.min(1440, Math.round(minutes)))}) }
    function setLockImage(th, url) { wpSave(th, wpList(th), {lockImage: url ? localPath(url) : ""}) }

    // ---------------------------------------------------------------- colours (Phase 4)
    // Key colours only (background, text, accent, second accent, tint, vivid); themelib derives and
    // lint-checks the rest through ktheme. The editor is a session for one theme: edits are previewed
    // (debounced `colour-preview`, read-only) and written only by Save (`colour-save`).
    // Hand-tuned themes: "Edit a copy" (colour-copy) or "Edit in place" (--in-place, snapshot first;
    // "Revert to original" = colour-revert). Third-party themes: only a copy.
    readonly property var colourKeyNames: ["bg", "fg", "accent", "secondary", "tint", "vivid"]
    readonly property var tints: ["none", "soft", "normal", "strong"]
    readonly property var vivids: ["muted", "normal", "bold"]
    property string colourId: ""          // theme being edited ("" = closed)
    property bool colourInPlace: false    // hand-tuned theme edited in place
    property var colourKeys: ({})         // what the controls show (no "mode": it follows the background)
    property var colourPreview: null      // last colour-preview answer for colourKeys
    property string colourSent: ""        // keys JSON of the preview call in flight / answered last
    property bool colourWaiting: false
    readonly property bool colourEditing: colourId !== "" && !!selected && !trashView && selected.id === colourId
    readonly property bool colourDirty: !!colourPreview && !keysEqual(colourKeys, colourPreview.baseKeys)
    readonly property bool colourFresh: !!colourPreview && !colourWaiting && !colourTimer.running
                                         && keysEqual(colourKeys, colourPreview.keys)
    readonly property bool colourCanSave: colourEditing && colourFresh && !!colourPreview.canSave && !backend.busy
    function keysEqual(a, b) {
        if (!a || !b) return false
        return colourKeyNames.every(k => (a[k] === undefined ? null : a[k]) === (b[k] === undefined ? null : b[k]))
    }
    function stripKeys(k) {
        const o = {}
        colourKeyNames.forEach(n => o[n] = (k && k[n] !== undefined) ? k[n] : null)
        return o
    }
    function requestColourPreview(seed) {
        if (colourId === "") return
        colourSent = seed ? "{}" : JSON.stringify(stripKeys(colourKeys))
        colourWaiting = true
        call(["colour-preview", colourId, colourSent])
    }
    function openColours(th, inPlace) {
        colourTimer.stop()
        colourId = th.id
        colourInPlace = !!inPlace
        colourPreview = null
        colourKeys = ({})
        requestColourPreview(true)
    }
    // Edit button: hand-tuned themes ask first (unless already edited in place), third-party only copy.
    function editColours(th) {
        if (!th || th.colourKind === "third") return
        if (th.colourKind === "handTuned" && !th.snapshot) { colourChoice.theme = th; colourChoice.open(); return }
        openColours(th, th.colourKind === "handTuned")
    }
    // for the opt-in live screenshot test (backend_test liveThemeManager)
    function editColoursById(id, inPlace) { const th = themes.find(x => x.id === id); if (th) openColours(th, !!inPlace) }
    function applyColourKeys(json) { colourKeys = Object.assign({}, colourKeys, JSON.parse(json)); colourTimer.restart() }
    function closeColours() { colourTimer.stop(); colourId = ""; colourPreview = null; colourKeys = ({}); colourWaiting = false }
    function setColourKey(k, v) {
        const x = Object.assign({}, colourKeys)
        x[k] = v
        colourKeys = x
        colourTimer.restart()
    }
    function discardColours() {           // Revert/Cancel: back to what's saved
        if (!colourPreview) return
        colourKeys = stripKeys(colourPreview.baseKeys)
        colourTimer.restart()
    }
    function coloursFromWallpaper() {     // rerun the analysis: every key from the wallpaper again
        colourKeys = {bg: null, fg: null, accent: null, secondary: null, tint: "normal", vivid: "normal"}
        colourTimer.restart()
    }
    function saveColours() {
        if (!colourCanSave) return
        call(["colour-save", colourId, JSON.stringify(stripKeys(colourKeys))].concat(colourInPlace ? ["--in-place"] : []),
             t("Saving colours (rebuilding the theme)…"))
    }
    function hexOf(c) { const s = String(c); return s.length === 9 ? "#" + s.slice(3) : s.slice(0, 7) }
    function colourShown(k) {             // the colour the theme ends up with for a key
        const p = colourPreview
        return p && p.effective && p.effective[k] ? p.effective[k] : "transparent"
    }
    Timer { id: colourTimer; interval: 250; onTriggered: view.requestColourPreview(false) }
    onShownChanged: {
        if (selectedId !== "" && !shown.some(x => (x.trashId || x.id) === selectedId)) selectedId = ""
        if (selectedId === "" && shown.length > 0) selectedId = shown[0].trashId || shown[0].id
        syncGrid()
    }

    // Sidebar rows for the fixed views (All, Favourites, ... Recently deleted).
    Component {
        id: viewRowDelegate
        QQC2.ItemDelegate {
            id: row
            required property var modelData
            objectName: "view_" + modelData.viewId
            width: parent ? parent.width : implicitWidth
            highlighted: view.currentView === modelData.viewId
            onClicked: view.currentView = modelData.viewId
            contentItem: RowLayout {
                Kirigami.Icon { source: row.modelData.iconName; Layout.preferredWidth: Kirigami.Units.iconSizes.small; Layout.preferredHeight: Layout.preferredWidth }
                QQC2.Label { text: row.modelData.label; Layout.fillWidth: true; elide: Text.ElideRight }
                QQC2.Label { text: row.modelData.count; color: Kirigami.Theme.disabledTextColor }
            }
            DropArea {
                anchors.fill: parent
                keys: ["ashlar-theme"]
                enabled: row.modelData.viewId !== "trash"
                onDropped: if (dragProxy.theme) view.dropOnView(row.modelData.viewId, dragProxy.theme.id)
                Rectangle { anchors.fill: parent; visible: parent.containsDrag; color: "transparent"
                            border.width: 2; border.color: Kirigami.Theme.highlightColor; radius: 3 }
            }
        }
    }

    Kirigami.Theme.colorSet: Kirigami.Theme.View
    Rectangle { anchors.fill: parent; color: Kirigami.Theme.backgroundColor }

    // The thing that moves under the pointer while a card is dragged.
    Rectangle {
        id: dragProxy
        objectName: "dragProxy"
        property var theme: null
        width: Kirigami.Units.gridUnit * 8; height: Kirigami.Units.gridUnit * 5
        z: 100
        visible: Drag.active
        radius: Kirigami.Units.cornerRadius
        color: Kirigami.Theme.highlightColor
        opacity: 0.85
        Drag.keys: ["ashlar-theme"]
        Drag.hotSpot.x: width / 2
        Drag.hotSpot.y: height / 2
        Image {
            anchors.fill: parent; anchors.margins: 3
            source: dragProxy.theme ? dragProxy.theme.previewUrl : ""
            fillMode: Image.PreserveAspectCrop
        }
        QQC2.Label {
            anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter
            text: dragProxy.theme ? dragProxy.theme.name : ""
            color: Kirigami.Theme.highlightedTextColor
            elide: Text.ElideRight; width: parent.width - 8; horizontalAlignment: Text.AlignHCenter
        }
    }
    function startDrag(theme) { dragProxy.theme = theme }
    function moveDrag(scenePos) {
        const p = view.mapFromItem(null, scenePos.x, scenePos.y)
        dragProxy.x = p.x - dragProxy.width / 2
        dragProxy.y = p.y - dragProxy.height / 2
        if (!dragProxy.Drag.active) dragProxy.Drag.active = true
    }
    function endDrag() {
        if (dragProxy.Drag.active) dragProxy.Drag.drop()
        dragProxy.Drag.active = false
        dragProxy.theme = null
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ============================ sidebar ============================
        QQC2.ScrollView {
            Layout.preferredWidth: Kirigami.Units.gridUnit * 13
            Layout.fillHeight: true
            QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff
            ColumnLayout {
                width: Kirigami.Units.gridUnit * 13 - Kirigami.Units.largeSpacing   // room for the scroll bar
                spacing: 0
                Column {
                    Layout.fillWidth: true
                        Repeater {
                        model: [{viewId: "all", label: view.t("All themes"), iconName: "preferences-desktop-theme-global",
                                 count: view.themes.filter(x => !x.hidden).length},
                                {viewId: "favourites", label: view.t("Favourites"), iconName: "starred-symbolic",
                                 count: view.themes.filter(x => x.favourite && !x.hidden).length},
                                {viewId: "picker", label: view.t("In the theme picker"), iconName: "view-grid-symbolic",
                                 count: view.lib.pickerCount || 0}]
                        delegate: viewRowDelegate
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: Kirigami.Units.largeSpacing
                    Kirigami.Heading { level: 5; text: view.t("Folders"); Layout.fillWidth: true; Layout.leftMargin: Kirigami.Units.smallSpacing }
                    QQC2.ToolButton {
                        objectName: "newFolder"
                        icon.name: "folder-new"
                        display: QQC2.AbstractButton.IconOnly
                        text: view.t("New folder")
                        QQC2.ToolTip.visible: hovered; QQC2.ToolTip.text: text
                        onClicked: { view.addingFolder = true; newFolderField.text = ""; newFolderField.forceActiveFocus() }
                    }
                }
                QQC2.Label {
                    Layout.fillWidth: true; Layout.leftMargin: Kirigami.Units.smallSpacing
                    wrapMode: Text.WordWrap; font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                    text: view.t("Tick a folder to show its themes in the picker. Drag a theme onto a folder to add it.")
                }
                Column {
                    Layout.fillWidth: true
                        Repeater {
                        model: view.folders
                        delegate: QQC2.ItemDelegate {
                            id: frow
                            required property var modelData
                            objectName: "folder_" + modelData.id
                            width: parent ? parent.width : implicitWidth
                            highlighted: view.currentView === "folder:" + modelData.id
                            onClicked: view.currentView = "folder:" + modelData.id
                            onDoubleClicked: view.renamingFolder = modelData.id
                            contentItem: RowLayout {
                                QQC2.CheckBox {
                                    objectName: "folderPicker_" + frow.modelData.id
                                    checked: frow.modelData.picker
                                    onToggled: view.call(["folder-picker", frow.modelData.id, checked ? "1" : "0"])
                                    QQC2.ToolTip.visible: hovered
                                    QQC2.ToolTip.text: view.t("Show this folder's themes in the theme picker")
                                    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                                }
                                Kirigami.Icon { source: "folder"
                                                Layout.preferredWidth: Kirigami.Units.iconSizes.small; Layout.preferredHeight: Layout.preferredWidth }
                                QQC2.Label {
                                    visible: view.renamingFolder !== frow.modelData.id
                                    text: frow.modelData.name; Layout.fillWidth: true; elide: Text.ElideRight
                                }
                                QQC2.TextField {
                                    id: folderField
                                    objectName: "folderRename_" + frow.modelData.id
                                    visible: view.renamingFolder === frow.modelData.id
                                    Layout.fillWidth: true
                                    onVisibleChanged: if (visible) { text = frow.modelData.name; forceActiveFocus(); selectAll() }
                                    onAccepted: {
                                        if (text.trim() !== "" && text.trim() !== frow.modelData.name)
                                            view.call(["folder-rename", frow.modelData.id, text.trim()])
                                        view.renamingFolder = ""
                                    }
                                    Keys.onEscapePressed: view.renamingFolder = ""
                                }
                                QQC2.Label { text: frow.modelData.count; color: Kirigami.Theme.disabledTextColor }
                                QQC2.ToolButton {
                                    icon.name: "overflow-menu"
                                    display: QQC2.AbstractButton.IconOnly
                                    text: view.t("Folder actions")
                                    onClicked: folderMenu.popup()
                                    QQC2.Menu {
                                        id: folderMenu
                                        QQC2.MenuItem { text: view.t("Rename…"); icon.name: "edit-rename"; onTriggered: view.renamingFolder = frow.modelData.id }
                                        QQC2.MenuItem {
                                            text: view.t("Move up"); icon.name: "go-up"
                                            enabled: frow.modelData.id !== view.folders[0].id
                                            onTriggered: {
                                                const i = view.folders.findIndex(f => f.id === frow.modelData.id)
                                                view.call(["folder-move", frow.modelData.id, view.folders[i - 1].id])
                                            }
                                        }
                                        QQC2.MenuItem {
                                            text: view.t("Move down"); icon.name: "go-down"
                                            enabled: frow.modelData.id !== view.folders[view.folders.length - 1].id
                                            onTriggered: {
                                                const i = view.folders.findIndex(f => f.id === frow.modelData.id)
                                                view.call(["folder-move", frow.modelData.id, (view.folders[i + 2] || {id: ""}).id])
                                            }
                                        }
                                        QQC2.MenuItem {
                                            objectName: "folderExport"
                                            text: view.t("Export…"); icon.name: "document-export"
                                            enabled: frow.modelData.count > 0 && !view.backend.busy
                                            onTriggered: view.askExport("folder:" + frow.modelData.id, frow.modelData.name)
                                        }
                                        QQC2.MenuSeparator {}
                                        QQC2.MenuItem {
                                            text: view.t("Delete folder…"); icon.name: "edit-delete"
                                            onTriggered: { folderDeleteDialog.folder = frow.modelData; folderDeleteDialog.open() }
                                        }
                                    }
                                }
                            }
                            DropArea {
                                anchors.fill: parent
                                keys: ["ashlar-theme"]
                                onDropped: if (dragProxy.theme) view.dropOnView("folder:" + frow.modelData.id, dragProxy.theme.id)
                                Rectangle { anchors.fill: parent; visible: parent.containsDrag; color: "transparent"
                                            border.width: 2; border.color: Kirigami.Theme.highlightColor; radius: 3 }
                            }
                        }
                    }
                }
                QQC2.TextField {
                    id: newFolderField
                    objectName: "newFolderField"
                    visible: view.addingFolder
                    Layout.fillWidth: true
                    Layout.margins: Kirigami.Units.smallSpacing
                    placeholderText: view.t("Folder name, then Enter")
                    onAccepted: {
                        if (text.trim() !== "") view.call(["folder-add", text.trim()])
                        view.addingFolder = false
                    }
                    Keys.onEscapePressed: view.addingFolder = false
                }
                Column {
                    Layout.fillWidth: true
                        Repeater {
                        model: [{viewId: "unsorted", label: view.t("Unsorted"), iconName: "folder-open", count: view.lib.unsorted || 0}]
                        delegate: viewRowDelegate
                    }
                }
                Kirigami.Separator { Layout.fillWidth: true; Layout.topMargin: Kirigami.Units.smallSpacing }
                Column {
                    Layout.fillWidth: true
                        Repeater {
                        model: [{viewId: "hidden", label: view.t("Hidden"), iconName: "view-hidden",
                                 count: view.themes.filter(x => x.hidden).length},
                                {viewId: "trash", label: view.t("Recently deleted"), iconName: "user-trash", count: view.trash.length}]
                        delegate: viewRowDelegate
                    }
                }
                Item { Layout.fillHeight: true }
            }
        }
        Kirigami.Separator { Layout.fillHeight: true }

        // ============================ grid ============================
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0
            RowLayout {
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                Kirigami.Heading { level: 3; text: view.viewTitle(view.currentView); elide: Text.ElideRight; Layout.fillWidth: true }
                QQC2.BusyIndicator { running: view.backend.busy; visible: running; Layout.preferredHeight: Kirigami.Units.iconSizes.medium }
                QQC2.Label { visible: view.busyText !== "" && view.backend.busy; text: view.busyText }
                Kirigami.SearchField {
                    id: searchField
                    objectName: "searchField"
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 12
                    onTextChanged: view.search = text.trim()
                }
            }
            RowLayout {                     // Phase 5: make and bring in themes
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.smallSpacing
                Layout.rightMargin: Kirigami.Units.smallSpacing
                QQC2.ToolButton {
                    objectName: "newThemeButton"
                    icon.name: "list-add"
                    text: view.t("New theme…")
                    display: QQC2.AbstractButton.TextBesideIcon
                    enabled: !view.backend.busy
                    onClicked: view.openWizard()
                    QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                    QQC2.ToolTip.text: view.t("Make a theme from a picture or video")
                }
                QQC2.ToolButton {
                    objectName: "openAether"
                    icon.name: "applications-graphics"
                    text: view.t("Open Aether")
                    display: QQC2.AbstractButton.TextBesideIcon
                    enabled: view.aetherAvailable
                    onClicked: view.openAether()
                    QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                    QQC2.ToolTip.text: view.aetherAvailable
                        ? view.t("Themes you apply in Aether land in the Aether folder")
                        : view.t("Aether isn't installed")
                }
                QQC2.ToolButton {
                    objectName: "importButton"
                    icon.name: "document-import"
                    text: view.t("Import…")
                    display: QQC2.AbstractButton.TextBesideIcon
                    enabled: !view.backend.busy
                    onClicked: view.openDialog(importDialog)
                    QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                    QQC2.ToolTip.text: view.t("Add themes from an .ashlartheme file")
                }
                Item { Layout.fillWidth: true }
            }
            Kirigami.InlineMessage {
                objectName: "errorMessage"
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                type: Kirigami.MessageType.Error
                visible: view.lastError !== ""
                text: view.lastError
                showCloseButton: true
                onVisibleChanged: if (!visible) view.lastError = ""
            }
            Kirigami.InlineMessage {
                objectName: "infoMessage"
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                type: Kirigami.MessageType.Positive
                visible: view.lastInfo !== ""
                text: view.lastInfo
                showCloseButton: true
                onVisibleChanged: if (!visible) view.lastInfo = ""
            }
            Kirigami.InlineMessage {
                objectName: "busyMessage"
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                type: Kirigami.MessageType.Information
                visible: view.backend.busy && view.busyText !== ""
                text: view.busyText
            }
            QQC2.Label {
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.largeSpacing
                visible: view.shown.length === 0
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
                color: Kirigami.Theme.disabledTextColor
                text: view.search !== "" ? view.t("No theme matches “%1”.", view.search)
                    : view.trashView ? view.t("Nothing deleted. Deleted themes wait here until you delete them for good.")
                    : view.currentView === "picker" ? view.t("The theme picker is empty. Tick “Picker” on a theme, and its folder in the sidebar.")
                    : view.currentView.startsWith("folder:") ? view.t("This folder is empty. Drag themes onto it in the sidebar, or tick it in a theme's panel.")
                    : view.t("Nothing here.")
            }
            GridView {
                id: grid
                objectName: "themeGrid"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                focus: true
                cellWidth: Kirigami.Units.gridUnit * 12
                cellHeight: Kirigami.Units.gridUnit * 10.5
                model: view.shown
                keyNavigationEnabled: true
                onCurrentIndexChanged: if (currentIndex >= 0 && view.shown[currentIndex])
                    view.selectedId = view.shown[currentIndex].trashId || view.shown[currentIndex].id
                QQC2.ScrollBar.vertical: QQC2.ScrollBar {}
                Keys.onPressed: (event) => {
                    const th = view.selected
                    if (!th || view.trashView) return
                    if (event.key === Qt.Key_F2) { nameField.forceActiveFocus(); nameField.selectAll(); event.accepted = true }
                    else if (event.key === Qt.Key_Delete && th.canDelete) { view.askDelete(th); event.accepted = true }
                    else if (event.key === Qt.Key_D && (event.modifiers & Qt.ControlModifier)) {
                        view.call(["duplicate", th.id], view.t("Duplicating…")); event.accepted = true }
                    else if (event.key === Qt.Key_Left && (event.modifiers & Qt.ControlModifier)) { view.step(th.id, -1); event.accepted = true }
                    else if (event.key === Qt.Key_Right && (event.modifiers & Qt.ControlModifier)) { view.step(th.id, 1); event.accepted = true }
                }
                delegate: Item {
                    id: cell
                    required property var modelData
                    required property int index
                    readonly property string key: modelData.trashId || modelData.id
                    readonly property bool chosen: view.selectedId === key
                    objectName: "card_" + key
                    width: grid.cellWidth
                    height: grid.cellHeight
                    QQC2.ItemDelegate {
                        id: card
                        anchors.fill: parent
                        anchors.margins: Kirigami.Units.smallSpacing
                        highlighted: cell.chosen
                        onClicked: { view.selectedId = cell.key; grid.forceActiveFocus() }
                        TapHandler {
                            acceptedButtons: Qt.RightButton
                            onTapped: { view.selectedId = cell.key; if (!view.trashView) cardMenu.popup() }
                        }
                        DragHandler {
                            id: dragger
                            target: null
                            enabled: !view.trashView
                            onActiveChanged: active ? view.startDrag(cell.modelData) : view.endDrag()
                            onCentroidChanged: if (active) view.moveDrag(centroid.scenePosition)
                        }
                        DropArea {
                            anchors.fill: parent
                            keys: ["ashlar-theme"]
                            enabled: view.canReorder
                            onDropped: if (dragProxy.theme) view.moveTo(dragProxy.theme.id, cell.key)
                            Rectangle { anchors.left: parent.left; width: 3; height: parent.height; visible: parent.containsDrag
                                        color: Kirigami.Theme.highlightColor }
                        }
                        contentItem: ColumnLayout {
                            spacing: 2
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                radius: Kirigami.Units.cornerRadius
                                color: Kirigami.Theme.alternateBackgroundColor
                                border.width: cell.modelData.current ? 2 : 1
                                border.color: cell.modelData.current ? Kirigami.Theme.positiveTextColor : Kirigami.Theme.disabledTextColor
                                opacity: cell.modelData.hidden ? 0.5 : 1
                                Image {
                                    anchors.fill: parent; anchors.margins: 2
                                    visible: cell.modelData.previewUrl !== ""
                                    source: cell.modelData.previewUrl
                                    sourceSize.width: 360
                                    fillMode: Image.PreserveAspectCrop
                                    asynchronous: true
                                }
                                Kirigami.Icon { anchors.centerIn: parent; visible: cell.modelData.previewUrl === ""
                                                source: "preferences-desktop-theme-global" }
                                QQC2.Label {
                                    visible: !!cell.modelData.current
                                    anchors.left: parent.left; anchors.top: parent.top; anchors.margins: 4
                                    text: view.t("In use")
                                    font: Kirigami.Theme.smallFont
                                    color: "white"
                                    background: Rectangle { color: Kirigami.Theme.positiveTextColor; radius: 3 }
                                    leftPadding: 4; rightPadding: 4
                                }
                                QQC2.ToolButton {
                                    objectName: "fav_" + cell.key
                                    visible: !view.trashView
                                    anchors.right: parent.right; anchors.top: parent.top
                                    icon.name: cell.modelData.favourite ? "starred-symbolic" : "non-starred-symbolic"
                                    icon.color: cell.modelData.favourite ? Kirigami.Theme.neutralTextColor : "white"
                                    text: cell.modelData.favourite ? view.t("Unpin from the top") : view.t("Favourite: pin to the top")
                                    display: QQC2.AbstractButton.IconOnly
                                    QQC2.ToolTip.visible: hovered; QQC2.ToolTip.text: text
                                    onClicked: view.call(["set", cell.key, "favourite", cell.modelData.favourite ? "0" : "1"])
                                }
                            }
                            QQC2.Label {
                                Layout.fillWidth: true
                                horizontalAlignment: Text.AlignHCenter
                                elide: Text.ElideRight
                                text: cell.modelData.name
                                font.bold: !!cell.modelData.current
                            }
                            QQC2.CheckBox {
                                objectName: "pick_" + cell.key
                                visible: !view.trashView
                                Layout.alignment: Qt.AlignHCenter
                                font: Kirigami.Theme.smallFont
                                text: cell.modelData.picker && !cell.modelData.inPicker ? view.t("Picker (folder off)") : view.t("Picker")
                                checked: !!cell.modelData.picker
                                onToggled: view.call(["set", cell.key, "picker", checked ? "1" : "0"])
                                QQC2.ToolTip.visible: hovered
                                QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                                QQC2.ToolTip.text: cell.modelData.picker && !cell.modelData.inPicker
                                    ? view.t("On, but all of its folders are switched off in the picker (or it's hidden).")
                                    : view.t("Show this theme in the theme picker")
                            }
                            QQC2.Label {
                                visible: view.trashView
                                Layout.alignment: Qt.AlignHCenter
                                font: Kirigami.Theme.smallFont
                                color: Kirigami.Theme.disabledTextColor
                                text: view.trashView ? view.t("Deleted %1", cell.modelData.time || "?") : ""
                            }
                        }
                        QQC2.Menu {
                            id: cardMenu
                            QQC2.MenuItem { text: view.t("Use this theme"); icon.name: "dialog-ok-apply"
                                            enabled: !cell.modelData.current
                                            onTriggered: view.call(["apply", cell.key], view.t("Switching…")) }
                            QQC2.MenuItem { text: view.t("Rename…"); icon.name: "edit-rename"
                                            onTriggered: { nameField.forceActiveFocus(); nameField.selectAll() } }
                            QQC2.MenuItem { text: cell.modelData.favourite ? view.t("Unfavourite") : view.t("Favourite"); icon.name: "starred-symbolic"
                                            onTriggered: view.call(["set", cell.key, "favourite", cell.modelData.favourite ? "0" : "1"]) }
                            QQC2.Menu {
                                title: view.t("Folders")
                                Repeater {
                                    model: view.folders
                                    delegate: QQC2.MenuItem {
                                        required property var modelData
                                        text: modelData.name
                                        checkable: true
                                        checked: !!cell.modelData.folders && cell.modelData.folders.indexOf(modelData.id) >= 0
                                        onTriggered: view.call(["tag", cell.key, modelData.id, checked ? "1" : "0"])
                                    }
                                }
                            }
                            QQC2.MenuItem { text: view.t("Move earlier"); icon.name: "go-previous"; enabled: view.canReorder && cell.index > 0
                                            onTriggered: view.step(cell.key, -1) }
                            QQC2.MenuItem { text: view.t("Move later"); icon.name: "go-next"; enabled: view.canReorder && cell.index < view.shown.length - 1
                                            onTriggered: view.step(cell.key, 1) }
                            QQC2.MenuSeparator {}
                            QQC2.MenuItem { text: view.t("Duplicate"); icon.name: "edit-copy"
                                            onTriggered: view.call(["duplicate", cell.key], view.t("Duplicating…")) }
                            QQC2.MenuItem { objectName: "cardExport"; text: view.t("Export…"); icon.name: "document-export"
                                            enabled: !view.backend.busy
                                            onTriggered: view.askExport(cell.key, cell.modelData.name) }
                            QQC2.MenuItem { text: cell.modelData.hidden ? view.t("Unhide") : view.t("Hide"); icon.name: "view-hidden"
                                            onTriggered: view.call(["set", cell.key, "hidden", cell.modelData.hidden ? "0" : "1"]) }
                            QQC2.MenuItem { text: view.t("Delete…"); icon.name: "edit-delete"; enabled: !!cell.modelData.canDelete
                                            onTriggered: view.askDelete(cell.modelData) }
                        }
                    }
                }
            }
            QQC2.Label {
                objectName: "footer"
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                color: Kirigami.Theme.disabledTextColor
                font: Kirigami.Theme.smallFont
                elide: Text.ElideRight
                text: view.t("In the picker: %1%2. Changes are saved at once. Drag cards to reorder (favourites stay first) or onto a folder to add them.",
                             view.lib.pickerCount || 0, view.pickerKey ? " (" + view.pickerKey + ")" : "")
            }
        }
        Kirigami.Separator { Layout.fillHeight: true }

        // ============================ edit panel ============================
        QQC2.ScrollView {
            id: editScroll
            objectName: "editScroll"
            Layout.preferredWidth: Kirigami.Units.gridUnit * 17
            Layout.fillHeight: true
            QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff
            ColumnLayout {
                id: panel
                objectName: "panel"
                // availableWidth leaves out the vertical scroll bar (the Wallpapers section makes the panel scroll)
                width: Math.min(Kirigami.Units.gridUnit * 17, editScroll.availableWidth) - Kirigami.Units.largeSpacing
                x: Kirigami.Units.smallSpacing
                spacing: Kirigami.Units.smallSpacing
                readonly property var th: view.selected
                QQC2.Label {
                    visible: !panel.th
                    Layout.fillWidth: true; Layout.topMargin: Kirigami.Units.gridUnit
                    wrapMode: Text.WordWrap; color: Kirigami.Theme.disabledTextColor
                    text: view.t("Select a theme to edit it.")
                }
                Image {
                    visible: !!panel.th && panel.th.previewUrl !== ""
                    Layout.fillWidth: true
                    Layout.topMargin: Kirigami.Units.smallSpacing
                    Layout.preferredHeight: width * 10 / 16
                    source: panel.th ? panel.th.previewUrl : ""
                    sourceSize.width: 640
                    fillMode: Image.PreserveAspectFit
                    asynchronous: true
                }
                // ---- deleted theme
                ColumnLayout {
                    visible: !!panel.th && view.trashView
                    Layout.fillWidth: true
                    Kirigami.Heading { level: 3; text: panel.th ? panel.th.name : ""; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    QQC2.Label { text: panel.th && view.trashView ? view.t("Deleted %1", panel.th.time || "?") : ""; color: Kirigami.Theme.disabledTextColor }
                    QQC2.Label { visible: !!panel.th && !!panel.th.aether; Layout.fillWidth: true; wrapMode: Text.WordWrap
                                 text: view.t("Aether's copy was deleted with it and comes back on restore.") }
                    RowLayout {
                        QQC2.Button { objectName: "restoreButton"; text: view.t("Restore"); icon.name: "edit-undo"
                                      onClicked: view.call(["restore", panel.th.trashId]) }
                        QQC2.Button { text: view.t("Delete for good…"); icon.name: "edit-delete-shred"
                                      onClicked: purgeDialog.open() }
                    }
                }
                // ---- installed theme
                ColumnLayout {
                    visible: !!panel.th && !view.trashView
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing
                    QQC2.TextField {
                        id: nameField
                        objectName: "nameField"
                        Layout.fillWidth: true
                        font.bold: true
                        readonly property string current: panel.th && !view.trashView ? panel.th.name : ""
                        text: current
                        onCurrentChanged: text = current
                        placeholderText: panel.th && !view.trashView && !panel.th.ashlar ? (panel.th.kdeName || "") : ""
                        maximumLength: 60
                        function commit() {
                            if (!panel.th || view.trashView) return
                            const v = text.trim()
                            if (v === panel.th.name) return
                            if (v === "" && panel.th.ashlar) { text = panel.th.name; return }
                            view.call(["rename", panel.th.id, v])
                        }
                        onEditingFinished: commit()
                        Keys.onEscapePressed: { text = current; grid.forceActiveFocus() }
                    }
                    QQC2.Label {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        font: Kirigami.Theme.smallFont
                        color: Kirigami.Theme.disabledTextColor
                        text: !panel.th || view.trashView ? "" :
                              panel.th.ashlar ? view.t("Renaming changes it everywhere, KDE's System Settings too.")
                              : panel.th.alias ? view.t("KDE calls it “%1”; this name is only used by Ashlar. Clear the field to go back.", panel.th.kdeName)
                              : view.t("A third-party theme: a new name is only used by Ashlar (picker and settings).")
                    }
                    QQC2.Label {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: !panel.th || view.trashView ? "" :
                              panel.th.origin + (panel.th.handTuned ? view.t(" · hand-tuned") : "")
                              + (panel.th.system ? view.t(" · installed with the system") : "")
                              + (panel.th.current ? view.t(" · in use") : "")
                    }
                    QQC2.Label {
                        visible: !!panel.th && !view.trashView && panel.th.description !== ""
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        color: Kirigami.Theme.disabledTextColor
                        text: panel.th ? (panel.th.description || "") : ""
                    }
                    QQC2.Button {
                        objectName: "useButton"
                        Layout.fillWidth: true
                        icon.name: "dialog-ok-apply"
                        text: panel.th && panel.th.current ? view.t("This theme is in use") : view.t("Use this theme")
                        enabled: !!panel.th && !panel.th.current && !view.backend.busy
                        onClicked: view.call(["apply", panel.th.id], view.t("Switching…"))
                    }
                    Kirigami.Separator { Layout.fillWidth: true }
                    QQC2.Switch {
                        objectName: "pickerSwitch"
                        text: view.t("Show in the theme picker")
                        checked: !!panel.th && !!panel.th.picker
                        onToggled: view.call(["set", panel.th.id, "picker", checked ? "1" : "0"])
                    }
                    QQC2.Label {
                        visible: !!panel.th && !view.trashView && panel.th.picker && !panel.th.inPicker
                        Layout.fillWidth: true; wrapMode: Text.WordWrap
                        font: Kirigami.Theme.smallFont; color: Kirigami.Theme.neutralTextColor
                        text: panel.th && panel.th.hidden ? view.t("Hidden themes never show in the picker.")
                                                          : view.t("Not shown right now: all of its folders are switched off in the picker.")
                    }
                    QQC2.Switch {
                        objectName: "favouriteSwitch"
                        text: view.t("Favourite (pinned to the top)")
                        checked: !!panel.th && !!panel.th.favourite
                        onToggled: view.call(["set", panel.th.id, "favourite", checked ? "1" : "0"])
                    }
                    QQC2.Switch {
                        objectName: "hiddenSwitch"
                        text: view.t("Hidden")
                        checked: !!panel.th && !!panel.th.hidden
                        onToggled: view.call(["set", panel.th.id, "hidden", checked ? "1" : "0"])
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        QQC2.ToolTip.text: view.t("Hidden themes leave the picker and Ashlar's settings page. KDE's System Settings still lists them.")
                    }
                    Kirigami.Heading { level: 5; text: view.t("Folders"); Layout.topMargin: Kirigami.Units.smallSpacing }
                    Column {
                        Layout.fillWidth: true
                            Repeater {
                            model: view.folders
                            delegate: QQC2.CheckBox {
                                required property var modelData
                                objectName: "tag_" + modelData.id
                                text: modelData.name + (modelData.picker ? "" : view.t(" (off in the picker)"))
                                checked: !!panel.th && !view.trashView && panel.th.folders.indexOf(modelData.id) >= 0
                                onToggled: view.call(["tag", panel.th.id, modelData.id, checked ? "1" : "0"])
                            }
                        }
                    }
                    QQC2.Label {
                        visible: !!panel.th && !view.trashView && panel.th.folders.length === 0
                        font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                        Layout.fillWidth: true; wrapMode: Text.WordWrap
                        text: view.t("In no folder: it's under Unsorted, which always counts as on.")
                    }
                    // ---- colours (Phase 4)
                    Kirigami.Separator { Layout.fillWidth: true; Layout.topMargin: Kirigami.Units.smallSpacing }
                    Kirigami.Heading { level: 5; text: view.t("Colours") }
                    ColumnLayout {
                        id: colourPanel
                        objectName: "colourSection"
                        Layout.fillWidth: true
                        spacing: Kirigami.Units.smallSpacing
                        readonly property var th: panel.th && !view.trashView ? panel.th : null
                        readonly property bool editing: view.colourEditing
                        readonly property var pv: view.colourPreview
                        readonly property var pal: pv ? pv.palette : null
                        readonly property var lint: pv ? pv.lint : null
                        QQC2.Label {
                            objectName: "colourIntro"
                            Layout.fillWidth: true; wrapMode: Text.WordWrap
                            font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                            text: !colourPanel.th ? "" :
                                  colourPanel.th.colourKind === "third"
                                    ? view.t("A third-party theme: its colours can only be edited as a copy, a new Ashlar theme made from its wallpaper and colours.")
                                  : colourPanel.th.colourKind === "handTuned" && !colourPanel.editing
                                    ? (colourPanel.th.snapshot ? view.t("Hand-tuned, edited in place: the original is kept, so “Revert to original” brings it back.")
                                                               : view.t("Hand-tuned: you can edit a copy, or edit it in place (the original is kept for “Revert to original”)."))
                                  : !colourPanel.editing ? view.t("Pick the key colours; Ashlar works out the rest and checks it's readable.") : ""
                        }
                        QQC2.Label {
                            objectName: "aetherNote"
                            visible: !!colourPanel.th && colourPanel.th.family === "aether"
                            Layout.fillWidth: true; wrapMode: Text.WordWrap
                            font: Kirigami.Theme.smallFont; color: Kirigami.Theme.neutralTextColor
                            text: view.t("Made with Aether: applying a theme in Aether again rebuilds this one and replaces edits made here.")
                        }
                        RowLayout {
                            visible: !!colourPanel.th && !colourPanel.editing
                            Layout.fillWidth: true
                            QQC2.Button {
                                objectName: "editColours"
                                visible: !!colourPanel.th && colourPanel.th.colourKind !== "third"
                                icon.name: "color-management"; text: view.t("Edit colours…")
                                enabled: !view.backend.busy
                                onClicked: view.editColours(colourPanel.th)
                            }
                            QQC2.Button {
                                objectName: "colourCopy"
                                visible: !!colourPanel.th && colourPanel.th.colourKind === "third"
                                icon.name: "edit-copy"; text: view.t("Edit a copy")
                                enabled: !view.backend.busy
                                onClicked: view.call(["colour-copy", colourPanel.th.id], view.t("Making an Ashlar copy…"))
                            }
                            QQC2.Button {
                                objectName: "colourRevertOriginal"
                                visible: !!colourPanel.th && !!colourPanel.th.snapshot
                                icon.name: "edit-undo"; text: view.t("Revert to original…")
                                enabled: !view.backend.busy
                                onClicked: revertOriginalDialog.open()
                            }
                        }
                        // ---- the editor
                        ColumnLayout {
                            visible: colourPanel.editing
                            Layout.fillWidth: true
                            spacing: Kirigami.Units.smallSpacing
                            QQC2.Label {
                                visible: !colourPanel.pv
                                text: view.t("Working out the colours…")
                                color: Kirigami.Theme.disabledTextColor
                            }
                            QQC2.Label {
                                visible: view.colourInPlace
                                Layout.fillWidth: true; wrapMode: Text.WordWrap
                                font: Kirigami.Theme.smallFont; color: Kirigami.Theme.neutralTextColor
                                text: view.t("Editing the hand-tuned original in place. Colours you don't change keep their tuning.")
                            }
                            Grid {           // a positioner, not a layout: Repeater with a JS-array model
                                id: swatchGrid
                                columns: 2
                                Layout.fillWidth: true
                                columnSpacing: Kirigami.Units.smallSpacing
                                rowSpacing: 2
                                Repeater {
                                    model: [{k: "bg", label: view.t("Background")}, {k: "fg", label: view.t("Text")},
                                            {k: "accent", label: view.t("Accent")}, {k: "secondary", label: view.t("Second accent")}]
                                    delegate: QQC2.Button {
                                        id: swatch
                                        required property var modelData
                                        objectName: "colourSwatch_" + modelData.k
                                        width: (swatchGrid.width - swatchGrid.columnSpacing) / 2
                                        enabled: !!colourPanel.pv
                                        readonly property var key: view.colourKeys[modelData.k]
                                        contentItem: RowLayout {
                                            Rectangle {
                                                Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                                                Layout.preferredHeight: Layout.preferredWidth
                                                radius: 3
                                                color: view.colourShown(swatch.modelData.k)
                                                border.width: 1; border.color: Kirigami.Theme.disabledTextColor
                                            }
                                            ColumnLayout {
                                                spacing: 0
                                                Layout.fillWidth: true
                                                QQC2.Label { text: swatch.modelData.label; elide: Text.ElideRight; Layout.fillWidth: true }
                                                QQC2.Label {
                                                    Layout.fillWidth: true; elide: Text.ElideRight
                                                    font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                                                    text: swatch.key === null || swatch.key === undefined ? view.t("from the wallpaper")
                                                        : String(swatch.key).startsWith("#") ? String(swatch.key) : view.t("“%1”", swatch.key)
                                                }
                                            }
                                        }
                                        onClicked: {
                                            colourDialog.key = modelData.k
                                            colourDialog.selectedColor = view.colourShown(modelData.k)
                                            colourDialog.open()
                                        }
                                    }
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                QQC2.Label { text: view.t("Tint:") }
                                QQC2.ComboBox {
                                    objectName: "colourTint"
                                    Layout.fillWidth: true
                                    model: [view.t("None (grey)"), view.t("Soft"), view.t("Normal"), view.t("Strong")]
                                    currentIndex: Math.max(0, view.tints.indexOf(view.colourKeys.tint || "normal"))
                                    onActivated: (i) => view.setColourKey("tint", view.tints[i])
                                    QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                                    QQC2.ToolTip.text: view.t("How much of the background's colour the surfaces and text carry")
                                }
                                QQC2.Label { text: view.t("Vivid:") }
                                QQC2.ComboBox {
                                    objectName: "colourVivid"
                                    Layout.fillWidth: true
                                    model: [view.t("Muted"), view.t("Normal"), view.t("Bold")]
                                    currentIndex: Math.max(0, view.vivids.indexOf(view.colourKeys.vivid || "normal"))
                                    onActivated: (i) => view.setColourKey("vivid", view.vivids[i])
                                    QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                                    QQC2.ToolTip.text: view.t("How strong the terminal and status colours are")
                                }
                            }
                            // ---- live preview: a window with a sidebar, a terminal and a panel, from the derived palette
                            ThemeMockPreview {
                                id: mock
                                objectName: "colourPreviewMock"
                                p: colourPanel.pal
                                busy: view.colourWaiting || colourTimer.running
                                Layout.fillWidth: true
                                Layout.preferredHeight: width * 0.86
                            }
                            // ---- lint
                            RowLayout {
                                visible: !!colourPanel.lint
                                Layout.fillWidth: true
                                QQC2.Label {
                                    objectName: "colourLint"
                                    text: colourPanel.lint ? colourPanel.lint.level + " · " + view.t("%1/100", colourPanel.lint.score) : ""
                                    font.bold: true
                                    color: !colourPanel.lint ? Kirigami.Theme.textColor
                                         : colourPanel.lint.level === "FAIL" ? Kirigami.Theme.negativeTextColor
                                         : colourPanel.lint.level === "WARN" ? Kirigami.Theme.neutralTextColor : Kirigami.Theme.positiveTextColor
                                }
                                QQC2.Label {
                                    Layout.fillWidth: true; elide: Text.ElideRight
                                    font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                                    text: !colourPanel.lint ? "" : colourPanel.lint.level === "PASS" ? view.t("readable everywhere")
                                        : view.t("%1 problem(s), %2 warning(s)", colourPanel.lint.fails, colourPanel.lint.warns)
                                }
                            }
                            Column {          // plain Column: a Repeater with a JS-array model in a layout can crash
                                Layout.fillWidth: true
                                spacing: 2
                                Repeater {
                                    objectName: "colourLintItems"
                                    model: colourPanel.lint ? colourPanel.lint.items.filter(i => i.level !== "PASS") : []
                                    delegate: QQC2.Label {
                                        required property var modelData
                                        width: parent ? parent.width : implicitWidth
                                        wrapMode: Text.WordWrap
                                        font: Kirigami.Theme.smallFont
                                        color: modelData.level === "FAIL" ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.neutralTextColor
                                        text: modelData.level + ": " + modelData.message + (modelData.fix ? " → " + modelData.fix : "")
                                    }
                                }
                            }
                            QQC2.Label {
                                objectName: "colourSaveBlocked"
                                visible: !!colourPanel.lint && !colourPanel.lint.ok
                                Layout.fillWidth: true; wrapMode: Text.WordWrap
                                font: Kirigami.Theme.smallFont; color: Kirigami.Theme.negativeTextColor
                                text: view.t("Can't save until the problems above are fixed.")
                            }
                            Flow {
                                Layout.fillWidth: true
                                spacing: Kirigami.Units.smallSpacing
                                QQC2.Button {
                                    objectName: "colourSave"
                                    icon.name: "document-save"; text: view.t("Save")
                                    enabled: view.colourCanSave
                                    onClicked: view.saveColours()
                                    QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                                    QQC2.ToolTip.text: colourPanel.th && colourPanel.th.current
                                        ? view.t("Rebuilds the theme and applies it again (the wallpaper stays)") : view.t("Rebuilds the theme")
                                }
                                QQC2.Button {
                                    objectName: "colourDiscard"
                                    icon.name: "edit-undo"; text: view.t("Revert")
                                    enabled: view.colourDirty && !view.backend.busy
                                    onClicked: view.discardColours()
                                    QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                                    QQC2.ToolTip.text: view.t("Throw away the changes since the last save")
                                }
                                QQC2.Button {
                                    objectName: "colourFromWallpaper"
                                    icon.name: "color-picker"; text: view.t("From the wallpaper")
                                    enabled: !!colourPanel.pv && !view.backend.busy
                                    onClicked: view.coloursFromWallpaper()
                                    QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                                    QQC2.ToolTip.text: view.t("Work every colour out from the theme's wallpaper again")
                                }
                                QQC2.Button {
                                    objectName: "colourRevertOriginalEditing"
                                    visible: !!colourPanel.th && !!colourPanel.th.snapshot
                                    icon.name: "edit-undo-history"; text: view.t("Revert to original…")
                                    enabled: !view.backend.busy
                                    onClicked: revertOriginalDialog.open()
                                }
                                QQC2.Button {
                                    objectName: "colourClose"
                                    icon.name: "dialog-close"; text: view.colourDirty ? view.t("Cancel") : view.t("Close")
                                    enabled: !view.backend.busy
                                    onClicked: view.closeColours()
                                }
                            }
                        }
                    }
                    // ---- wallpapers
                    Kirigami.Separator { Layout.fillWidth: true; Layout.topMargin: Kirigami.Units.smallSpacing }
                    Kirigami.Heading { level: 5; text: view.t("Wallpapers") }
                    QQC2.Label {
                        objectName: "wpEmpty"
                        visible: wpPanel.items.length === 0
                        Layout.fillWidth: true; wrapMode: Text.WordWrap
                        font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                        text: view.t("None: using this theme leaves the desktop wallpaper as it is. Add a picture or video.")
                    }
                    ColumnLayout {
                        id: wpPanel
                        objectName: "wallpaperPanel"
                        Layout.fillWidth: true
                        spacing: Kirigami.Units.smallSpacing
                        readonly property var th: panel.th && !view.trashView ? panel.th : null
                        readonly property var items: th && th.wallpapers ? th.wallpapers : []
                        readonly property int sel: Math.min(view.wpIndex, items.length - 1)
                        readonly property var w: sel >= 0 ? items[sel] : null
                        readonly property bool idle: !view.backend.busy
                        Column {          // plain Column: a Repeater with a JS-array model in a layout can crash
                            Layout.fillWidth: true
                            spacing: 2
                            Repeater {
                                objectName: "wallpaperRepeater"
                                model: wpPanel.items
                                delegate: QQC2.ItemDelegate {
                                    id: wrow
                                    required property var modelData
                                    required property int index
                                    objectName: "wallpaper_" + index
                                    width: parent ? parent.width : implicitWidth
                                    highlighted: wpPanel.sel === index
                                    onClicked: view.wpIndex = index
                                    contentItem: RowLayout {
                                        Rectangle {
                                            Layout.preferredWidth: Kirigami.Units.gridUnit * 4
                                            Layout.preferredHeight: Kirigami.Units.gridUnit * 2.25
                                            color: Kirigami.Theme.alternateBackgroundColor
                                            border.width: wrow.modelData.main ? 2 : 0
                                            border.color: Kirigami.Theme.highlightColor
                                            Image {
                                                anchors.fill: parent; anchors.margins: 1
                                                source: wrow.modelData.thumbUrl || ""
                                                sourceSize.width: 160
                                                fillMode: Image.PreserveAspectCrop
                                                asynchronous: true
                                            }
                                            Kirigami.Icon {
                                                visible: !!wrow.modelData.video
                                                anchors.right: parent.right; anchors.bottom: parent.bottom
                                                width: Kirigami.Units.iconSizes.small; height: width
                                                source: "media-playback-start"
                                            }
                                            Kirigami.Icon {
                                                visible: !wrow.modelData.exists
                                                anchors.centerIn: parent
                                                width: Kirigami.Units.iconSizes.small; height: width
                                                source: "dialog-warning"
                                            }
                                        }
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: 0
                                            QQC2.Label {
                                                Layout.fillWidth: true; elide: Text.ElideMiddle
                                                text: wrow.modelData.name
                                                font.bold: wrow.modelData.main
                                            }
                                            QQC2.Label {
                                                Layout.fillWidth: true; elide: Text.ElideRight
                                                font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                                                text: [wrow.modelData.main ? view.t("main") : "",
                                                       wrow.modelData.own ? view.t("the theme's own") : "",
                                                       wrow.modelData.video ? view.t("video") : "",
                                                       !wrow.modelData.exists ? view.t("file missing") : "",
                                                       wpPanel.th && wpPanel.th.current && wpPanel.th.wallpaperIndex === wrow.index
                                                           ? view.t("showing now") : ""].filter(x => x).join(" · ")
                                            }
                                        }
                                        Rectangle {
                                            visible: wrow.modelData.effectiveAccent !== ""
                                            Layout.preferredWidth: Kirigami.Units.iconSizes.small
                                            Layout.preferredHeight: Layout.preferredWidth
                                            radius: width / 2
                                            color: wrow.modelData.effectiveAccent || "transparent"
                                            border.width: 1; border.color: Kirigami.Theme.disabledTextColor
                                        }
                                    }
                                }
                            }
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: Kirigami.Units.smallSpacing
                            QQC2.Button {
                                objectName: "wpAdd"
                                icon.name: "list-add"; text: view.t("Add…")
                                enabled: wpPanel.idle && !!wpPanel.th
                                onClicked: wpFileDialog.open()
                            }
                            QQC2.Button {
                                objectName: "wpRemove"
                                icon.name: "list-remove"; text: view.t("Remove")
                                display: QQC2.AbstractButton.IconOnly
                                QQC2.ToolTip.visible: hovered; QQC2.ToolTip.text: text
                                enabled: wpPanel.idle && !!wpPanel.w
                                onClicked: view.removeWallpaper(wpPanel.th, wpPanel.sel)
                            }
                            QQC2.Button {
                                objectName: "wpUp"
                                icon.name: "go-up"; text: view.t("Move up")
                                display: QQC2.AbstractButton.IconOnly
                                QQC2.ToolTip.visible: hovered; QQC2.ToolTip.text: text
                                enabled: wpPanel.idle && wpPanel.sel > 0
                                onClicked: view.moveWallpaper(wpPanel.th, wpPanel.sel, -1)
                            }
                            QQC2.Button {
                                objectName: "wpDown"
                                icon.name: "go-down"; text: view.t("Move down")
                                display: QQC2.AbstractButton.IconOnly
                                QQC2.ToolTip.visible: hovered; QQC2.ToolTip.text: text
                                enabled: wpPanel.idle && wpPanel.sel >= 0 && wpPanel.sel < wpPanel.items.length - 1
                                onClicked: view.moveWallpaper(wpPanel.th, wpPanel.sel, 1)
                            }
                            QQC2.Button {
                                objectName: "wpMain"
                                icon.name: "starred-symbolic"; text: view.t("Main")
                                QQC2.ToolTip.visible: hovered
                                QQC2.ToolTip.text: view.t("Using the theme starts with its main wallpaper")
                                enabled: wpPanel.idle && !!wpPanel.w && !wpPanel.w.main
                                onClicked: view.markMain(wpPanel.th, wpPanel.sel)
                            }
                        }
                        RowLayout {
                            visible: !!wpPanel.w
                            Layout.fillWidth: true
                            QQC2.Label { text: view.t("Accent:") }
                            QQC2.ComboBox {
                                id: accentBox
                                objectName: "wpAccent"
                                Layout.fillWidth: true
                                enabled: wpPanel.idle
                                textRole: "text"
                                readonly property var modes: ["none", "auto", "custom"]
                                readonly property string saved: view.accentMode(wpPanel.w)
                                property bool customPicked: false      // Custom chosen, colour not typed yet
                                onSavedChanged: customPicked = false
                                model: [{text: view.t("Theme's accent")}, {text: view.t("From the picture")}, {text: view.t("Custom")}]
                                currentIndex: customPicked ? 2 : modes.indexOf(saved)
                                onActivated: (i) => {
                                    if (i === 2) {
                                        customPicked = true
                                        customAccent.text = wpPanel.w.effectiveAccent || "#"
                                        customAccent.forceActiveFocus()
                                    } else {
                                        customPicked = false
                                        view.setAccent(wpPanel.th, wpPanel.sel, modes[i])
                                    }
                                    currentIndex = Qt.binding(() => customPicked ? 2 : modes.indexOf(saved))
                                }
                            }
                        }
                        RowLayout {
                            visible: !!wpPanel.w && accentBox.currentIndex === 2
                            Layout.fillWidth: true
                            QQC2.TextField {
                                id: customAccent
                                objectName: "wpCustomAccent"
                                Layout.fillWidth: true
                                placeholderText: "#rrggbb"
                                maximumLength: 7
                                readonly property string saved: wpPanel.w && view.accentMode(wpPanel.w) === "custom" ? wpPanel.w.accent : ""
                                text: saved
                                onSavedChanged: text = saved
                                onAccepted: view.setAccent(wpPanel.th, wpPanel.sel, "custom", text)
                            }
                            Rectangle {
                                Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                                Layout.preferredHeight: customAccent.implicitHeight
                                radius: 3
                                color: /^#[0-9a-fA-F]{6}$/.test(customAccent.text) ? customAccent.text : "transparent"
                                border.width: 1; border.color: Kirigami.Theme.disabledTextColor
                            }
                        }
                        QQC2.Label {
                            visible: !!wpPanel.w && accentBox.currentIndex === 1
                            Layout.fillWidth: true; wrapMode: Text.WordWrap
                            font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                            text: wpPanel.w && wpPanel.w.effectiveAccent ? view.t("Picked from the picture: %1", wpPanel.w.effectiveAccent)
                                                                         : view.t("The picture has no clear colour: the theme's accent is used.")
                        }
                        QQC2.Switch {
                            objectName: "wpRecolour"
                            text: view.t("Recolour with wallpaper")
                            enabled: wpPanel.idle && !!wpPanel.th
                            checked: !!wpPanel.th && !!wpPanel.th.recolour
                            onToggled: view.setRecolour(wpPanel.th, checked)
                        }
                        QQC2.Label {
                            Layout.fillWidth: true; wrapMode: Text.WordWrap
                            font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                            text: wpPanel.th && wpPanel.th.recolour
                                ? view.t("Changing wallpaper swaps in its accent and focus border; one without its own accent uses the theme's.")
                                : view.t("Off: changing wallpaper only changes the picture.")
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            QQC2.Label { text: view.t("Change every:") }
                            QQC2.ComboBox {
                                id: timerBox
                                objectName: "wpTimer"
                                Layout.fillWidth: true
                                enabled: wpPanel.idle && !!wpPanel.th
                                readonly property int minutes: wpPanel.th ? (wpPanel.th.wallpaperTimer || 0) : 0
                                property bool customPicked: false
                                model: view.timerPresets.map(m => m === 0 ? view.t("Off") : view.t("%1 min", m)).concat([view.t("Custom")])
                                currentIndex: customPicked ? view.timerPresets.length
                                    : (view.timerPresets.indexOf(minutes) >= 0 ? view.timerPresets.indexOf(minutes) : view.timerPresets.length)
                                onMinutesChanged: customPicked = false
                                function bound() {
                                    return customPicked ? view.timerPresets.length
                                        : (view.timerPresets.indexOf(minutes) >= 0 ? view.timerPresets.indexOf(minutes) : view.timerPresets.length)
                                }
                                onActivated: (i) => {
                                    if (i < view.timerPresets.length) { customPicked = false; view.setTimer(wpPanel.th, view.timerPresets[i]) }
                                    else { customPicked = true; timerSpin.value = minutes || 10; timerSpin.forceActiveFocus() }
                                    currentIndex = Qt.binding(bound)
                                }
                            }
                        }
                        RowLayout {
                            visible: timerBox.currentIndex === view.timerPresets.length
                            Layout.fillWidth: true
                            QQC2.SpinBox {
                                id: timerSpin
                                objectName: "wpTimerCustom"
                                from: 1; to: 1440
                                editable: true
                                value: timerBox.minutes || 10
                            }
                            QQC2.Label { text: view.t("minutes") }
                            QQC2.Button {
                                objectName: "wpTimerSet"
                                text: view.t("Set")
                                enabled: wpPanel.idle && timerSpin.value !== timerBox.minutes
                                onClicked: view.setTimer(wpPanel.th, timerSpin.value)
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            QQC2.Label { text: view.t("Lock screen:") }
                            QQC2.ComboBox {
                                id: lockBox
                                objectName: "wpLock"
                                Layout.fillWidth: true
                                enabled: wpPanel.idle && !!wpPanel.th
                                model: [view.t("Follows the wallpaper"), view.t("A picture of its own")]
                                property bool choosing: false          // file dialog open for "A picture of its own"
                                function bound() { return (wpPanel.th && wpPanel.th.lockImage) || choosing ? 1 : 0 }
                                currentIndex: bound()
                                onActivated: (i) => {
                                    if (i === 0) view.setLockImage(wpPanel.th, "")
                                    else { choosing = true; lockFileDialog.open() }
                                    currentIndex = Qt.binding(bound)
                                }
                            }
                        }
                        RowLayout {
                            visible: !!wpPanel.th && !!wpPanel.th.lockImage
                            Layout.fillWidth: true
                            Image {
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 4
                                Layout.preferredHeight: Kirigami.Units.gridUnit * 2.25
                                source: wpPanel.th ? (wpPanel.th.lockImageUrl || "") : ""
                                sourceSize.width: 160
                                fillMode: Image.PreserveAspectCrop
                                asynchronous: true
                            }
                            QQC2.Label {
                                Layout.fillWidth: true; elide: Text.ElideMiddle
                                text: wpPanel.th && wpPanel.th.lockImage ? wpPanel.th.lockImage.split("/").pop() : ""
                            }
                            QQC2.Button { text: view.t("Change…"); enabled: wpPanel.idle; onClicked: lockFileDialog.open() }
                        }
                        QQC2.Label {
                            Layout.fillWidth: true; wrapMode: Text.WordWrap
                            font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                            text: view.t("%1 cycle the wallpapers of the theme in use, in this order. A video's lock screen shows a still of it. Using the theme again starts at the main one.", view.wpKeys)
                        }
                    }
                    Kirigami.Separator { Layout.fillWidth: true; Layout.topMargin: Kirigami.Units.smallSpacing }
                    Flow {
                        Layout.fillWidth: true
                        spacing: Kirigami.Units.smallSpacing
                        QQC2.Button {
                            objectName: "duplicateButton"
                            icon.name: "edit-copy"; text: view.t("Duplicate")
                            enabled: !view.backend.busy
                            onClicked: view.call(["duplicate", panel.th.id], view.t("Duplicating…"))
                            QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                            QQC2.ToolTip.text: view.t("Makes an editable copy that starts outside the picker (Ctrl+D)")
                        }
                        QQC2.Button {
                            objectName: "exportButton"
                            icon.name: "document-export"; text: view.t("Export…")
                            enabled: !!panel.th && !view.trashView && !view.backend.busy
                            onClicked: view.askExport(panel.th.id, panel.th.name)
                            QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                            QQC2.ToolTip.text: view.t("Save it with its wallpapers as one .ashlartheme file")
                        }
                        QQC2.Button {
                            objectName: "deleteButton"
                            icon.name: "edit-delete"; text: view.t("Delete…")
                            enabled: !!panel.th && !view.trashView && panel.th.canDelete
                            onClicked: view.askDelete(panel.th)
                        }
                    }
                    QQC2.Label {
                        visible: !!panel.th && !view.trashView && !panel.th.canDelete
                        Layout.fillWidth: true; wrapMode: Text.WordWrap
                        font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                        text: panel.th ? (panel.th.deleteBlock || "") : ""
                    }
                }
                Item { Layout.fillHeight: true }
            }
        }
    }

    // ============================ dialogs ============================
    ThemeWizard {
        id: wizard
        backend: view.backend
        tr: (s, a1, a2) => view.t(s, a1, a2)
        onCreated: (id) => {
            view.showTheme(id)
            const th = view.themes.find(x => x.id === id)
            view.lastInfo = view.t("Created “%1”. It's outside the picker until you tick it.", th ? th.name : id)
        }
    }
    FileDialog {
        id: exportDialog
        objectName: "exportDialog"
        property string target: ""
        property string label: ""
        title: view.t("Export “%1”", label)
        fileMode: FileDialog.SaveFile
        defaultSuffix: "ashlartheme"
        currentFolder: StandardPaths.writableLocation(StandardPaths.DocumentsLocation)
        nameFilters: [view.t("Ashlar themes (%1)", "*.ashlartheme")]
        onAccepted: view.exportTo(target, selectedFile, label)
    }
    FileDialog {
        id: importDialog
        objectName: "importDialog"
        title: view.t("Import themes")
        fileMode: FileDialog.OpenFile
        currentFolder: StandardPaths.writableLocation(StandardPaths.DocumentsLocation)
        nameFilters: [view.t("Ashlar themes (%1)", "*.ashlartheme")]
        onAccepted: view.importFrom(selectedFile)
    }
    FileDialog {
        id: wpFileDialog
        title: view.t("Add a wallpaper")
        currentFolder: StandardPaths.writableLocation(StandardPaths.PicturesLocation)
        nameFilters: [view.t("Pictures and videos (%1)", "*.jpg *.jpeg *.png *.webp *.bmp *.mp4 *.webm *.mkv *.mov"),
                      view.t("Pictures (%1)", "*.jpg *.jpeg *.png *.webp *.bmp"), view.t("Videos (%1)", "*.mp4 *.webm *.mkv *.mov")]
        onAccepted: if (view.selected) view.addWallpaper(view.selected, selectedFile)
    }
    FileDialog {
        id: lockFileDialog
        title: view.t("Lock screen picture")
        currentFolder: StandardPaths.writableLocation(StandardPaths.PicturesLocation)
        nameFilters: [view.t("Pictures (%1)", "*.jpg *.jpeg *.png *.webp *.bmp")]
        onAccepted: { lockBox.choosing = false; if (view.selected) view.setLockImage(view.selected, selectedFile) }
        onRejected: lockBox.choosing = false
    }
    QQC2.Dialog {
        id: deleteDialog
        objectName: "deleteDialog"
        property var theme: null
        property var links: null       // aether-links result for Aether themes
        readonly property bool aether: !!theme && theme.family === "aether"
        readonly property bool hasLinks: !!links && (links.blueprints.length + links.folders.length) > 0
        anchors.centerIn: parent
        modal: true
        title: theme ? view.t("Delete “%1”?", theme.name) : ""
        width: Kirigami.Units.gridUnit * 24
        contentItem: ColumnLayout {
            QQC2.Label {
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                text: view.t("It goes to Recently deleted, where you can restore it.")
            }
            QQC2.Label {
                visible: !!deleteDialog.theme && deleteDialog.theme.handTuned
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                color: Kirigami.Theme.neutralTextColor
                text: view.t("This is one of your hand-tuned themes.")
            }
            QQC2.Label {
                visible: deleteDialog.aether
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                text: !deleteDialog.links ? view.t("Looking for Aether's copy…")
                    : deleteDialog.hasLinks ? view.t("Aether has its own copy: %1. Delete that too?",
                          deleteDialog.links.blueprints.map(b => view.t("saved theme “%1”", b.name))
                              .concat(deleteDialog.links.folders.map(f => view.t("folder %1", f.name))).join(", "))
                    : view.t("Aether has no saved copy of it.")
            }
        }
        footer: QQC2.DialogButtonBox {
            QQC2.Button {
                objectName: "deleteThemeOnly"
                text: deleteDialog.hasLinks ? view.t("Delete theme only") : view.t("Delete")
                icon.name: "edit-delete"
                enabled: !deleteDialog.aether || !!deleteDialog.links
                onClicked: { view.call(["delete", deleteDialog.theme.id]); view.selectedId = ""; deleteDialog.close() }
            }
            QQC2.Button {
                objectName: "deleteWithAether"
                visible: deleteDialog.hasLinks
                text: view.t("Delete theme and Aether's copy")
                icon.name: "edit-delete"
                onClicked: { view.call(["delete", deleteDialog.theme.id, "--aether"]); view.selectedId = ""; deleteDialog.close() }
            }
            QQC2.Button { text: view.t("Cancel"); onClicked: deleteDialog.close() }
        }
    }
    ColorDialog {
        id: colourDialog
        objectName: "colourDialog"
        property string key: ""
        title: key === "bg" ? view.t("Background colour") : key === "fg" ? view.t("Text colour")
             : key === "accent" ? view.t("Accent colour") : view.t("Second accent colour")
        onAccepted: if (key !== "") view.setColourKey(key, view.hexOf(selectedColor))
    }
    QQC2.Dialog {
        id: colourChoice
        objectName: "colourChoiceDialog"
        property var theme: null
        anchors.centerIn: parent
        modal: true
        title: theme ? view.t("Edit “%1”", theme.name) : ""
        width: Kirigami.Units.gridUnit * 26
        contentItem: QQC2.Label {
            wrapMode: Text.WordWrap
            text: view.t("This is one of your hand-tuned themes. Edit a copy and keep it as it is, or edit it in place: Ashlar keeps the original, and “Revert to original” puts it back exactly.")
        }
        footer: QQC2.DialogButtonBox {
            QQC2.Button {
                objectName: "colourCopyChoice"
                text: view.t("Edit a copy"); icon.name: "edit-copy"
                onClicked: { view.call(["colour-copy", colourChoice.theme.id], view.t("Making a copy…")); colourChoice.close() }
            }
            QQC2.Button {
                objectName: "colourInPlaceChoice"
                text: view.t("Edit in place"); icon.name: "document-edit"
                onClicked: { view.openColours(colourChoice.theme, true); colourChoice.close() }
            }
            QQC2.Button { text: view.t("Cancel"); onClicked: colourChoice.close() }
        }
    }
    QQC2.Dialog {
        id: revertOriginalDialog
        objectName: "revertOriginalDialog"
        anchors.centerIn: parent
        modal: true
        title: view.selected && !view.trashView ? view.t("Put “%1” back as it was?", view.selected.name) : ""
        width: Kirigami.Units.gridUnit * 24
        contentItem: QQC2.Label { wrapMode: Text.WordWrap
            text: view.t("Its colours and files go back exactly to how they were before the first edit here. Edits since then are lost.") }
        standardButtons: QQC2.Dialog.Ok | QQC2.Dialog.Cancel
        onAccepted: view.call(["colour-revert", view.selected.id], view.t("Putting the original back…"))
    }
    QQC2.Dialog {
        id: folderDeleteDialog
        property var folder: null
        anchors.centerIn: parent
        modal: true
        title: folder ? view.t("Delete the folder “%1”?", folder.name) : ""
        width: Kirigami.Units.gridUnit * 22
        contentItem: QQC2.Label { wrapMode: Text.WordWrap
            text: view.t("Its themes stay installed; they just leave this folder.") }
        standardButtons: QQC2.Dialog.Ok | QQC2.Dialog.Cancel
        onAccepted: {
            if (view.currentView === "folder:" + folder.id) view.currentView = "all"
            view.call(["folder-delete", folder.id])
        }
    }
    QQC2.Dialog {
        id: purgeDialog
        anchors.centerIn: parent
        modal: true
        title: view.selected ? view.t("Delete “%1” for good?", view.selected.name) : ""
        width: Kirigami.Units.gridUnit * 22
        contentItem: QQC2.Label { wrapMode: Text.WordWrap; text: view.t("This can't be undone.") }
        standardButtons: QQC2.Dialog.Ok | QQC2.Dialog.Cancel
        onAccepted: { view.call(["purge", view.selected.trashId]); view.selectedId = "" }
    }
}
