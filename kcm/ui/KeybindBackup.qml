// "Your keys" row on the Desktops & keys tab: export every global shortcut to a file, or import
// one (from this or another machine) with a choice between everything in the file and only
// Ashlar's window-manager keys. Talks only to `backend` ({busy, run(args) -> bool,
// signal finished(args, ok, error, result)}), which on the settings page wraps
// kcm.keybinds() (tools/ashlar_keybinds.py) and in tests is a fake.
// Changes are made at once by the tool; they are not staged until Apply.
import QtCore
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

ColumnLayout {
    id: box
    required property var backend
    property string importFile: ""
    property var preview: null          // dry-run answer for importFile + the chosen scope
    property string status: ""
    property int statusType: Kirigami.MessageType.Information
    spacing: Kirigami.Units.smallSpacing

    function t(s, ...args) {   // i18n() is only in the page's context; keep strings readable here
        let out = s
        args.forEach((a, i) => out = out.replace("%" + (i + 1), a))
        return out
    }
    function localPath(url) {
        const s = String(url)
        return s.startsWith("file://") ? decodeURIComponent(s.slice(7)) : s
    }
    function onlyAshlar() { return scopeAshlar.checked }
    function scopeArgs() { return onlyAshlar() ? ["--only-ashlar"] : [] }
    function exportTo(url) {
        const path = localPath(url)
        if (path === "") return
        status = ""
        backend.run(["export", path])
    }
    function chooseImport(url) {
        importFile = localPath(url)
        if (importFile === "") return
        preview = null
        status = ""
        importDialog.open()
        refreshPreview()
    }
    function refreshPreview() {
        preview = null
        if (importFile !== "") backend.run(["import", importFile, "--dry-run"].concat(scopeArgs()))
    }
    function summary(p) {
        if (!p) return ""
        const parts = [t(p.changes.length === 1 ? "1 shortcut changes" : "%1 shortcuts change", p.changes.length)]
        if (p.freed.length) parts.push(t(p.freed.length === 1 ? "1 other action gives up a key"
                                                               : "%1 other actions give up a key", p.freed.length))
        if (p.skipped.length) parts.push(t("%1 skipped (apps not installed here)", p.skipped.length))
        if (p.desktopFiles.length) parts.push(t("%1 custom command(s) recreated", p.desktopFiles.length))
        return parts.join(", ") + "."
    }
    function previewRows(p) {
        if (!p) return []
        return p.changes.map(c => ({text: c.name, detail: c.old + "  →  " + c.new}))
            .concat(p.freed.map(f => ({text: f.name, detail: t("gives up %1 (to %2)", f.lost, f.takenBy.join(", "))})))
            .concat(p.skipped.map(s => ({text: s.name, detail: t("skipped: %1", s.why)})))
    }

    Connections {
        target: box.backend
        function onFinished(args, ok, error, result) {
            const cmd = args[0]
            if (cmd === "export") {
                box.statusType = ok ? Kirigami.MessageType.Positive : Kirigami.MessageType.Error
                box.status = ok ? box.t("Saved %1 shortcuts to %2", result.shortcuts, result.file)
                                  + (result.desktopFiles ? box.t(" (with %1 custom command(s))", result.desktopFiles) : "")
                                : box.t("Export failed: %1", error)
            } else if (cmd === "import" && args.indexOf("--dry-run") >= 0) {
                if (args[1] !== box.importFile || (args.indexOf("--only-ashlar") >= 0) !== box.onlyAshlar()) return
                if (ok) {
                    box.preview = result.plan
                } else {
                    importDialog.close()
                    box.statusType = Kirigami.MessageType.Error
                    box.status = box.t("Can't import %1: %2", box.importFile, error)
                }
            } else if (cmd === "import") {
                importDialog.close()
                const p = result && result.plan
                box.statusType = ok ? Kirigami.MessageType.Positive : Kirigami.MessageType.Warning
                box.status = (ok ? box.t("Imported. %1", box.summary(p)) : box.t("Imported with problems: %1", error))
                    + (result && result.backup ? box.t(" Your previous keys are in %1; import that file to undo.", result.backup) : "")
            }
        }
    }

    RowLayout {
        QQC2.Button {
            objectName: "keybindsExport"
            icon.name: "document-export"
            text: box.t("Export…")
            enabled: !box.backend.busy
            onClicked: exportDialog.open()
            QQC2.ToolTip.visible: hovered
            QQC2.ToolTip.text: box.t("Save every global shortcut (KDE, apps and Ashlar) to a file you can import here or on another machine.")
        }
        QQC2.Button {
            objectName: "keybindsImport"
            icon.name: "document-import"
            text: box.t("Import…")
            enabled: !box.backend.busy
            onClicked: openDialog.open()
            QQC2.ToolTip.visible: hovered
            QQC2.ToolTip.text: box.t("Load a keybinds file. You choose everything in it or only Ashlar's keys, and see what changes first.")
        }
        QQC2.BusyIndicator { running: box.backend.busy; visible: running; implicitHeight: Kirigami.Units.iconSizes.medium }
    }
    Kirigami.InlineMessage {
        objectName: "keybindsStatus"
        Layout.fillWidth: true
        Layout.maximumWidth: Kirigami.Units.gridUnit * 30
        visible: box.status !== ""
        text: box.status
        type: box.statusType
        showCloseButton: true
        onVisibleChanged: if (!visible) box.status = ""
    }

    FileDialog {
        id: exportDialog
        title: box.t("Export keybinds")
        fileMode: FileDialog.SaveFile
        defaultSuffix: "json"
        currentFolder: StandardPaths.writableLocation(StandardPaths.DocumentsLocation)
        selectedFile: currentFolder + "/ashlar-keybinds.json"
        nameFilters: [box.t("Keybinds (%1)", "*.json")]
        onAccepted: box.exportTo(selectedFile)
    }
    FileDialog {
        id: openDialog
        title: box.t("Import keybinds")
        fileMode: FileDialog.OpenFile
        currentFolder: StandardPaths.writableLocation(StandardPaths.DocumentsLocation)
        nameFilters: [box.t("Keybinds (%1)", "*.json")]
        onAccepted: box.chooseImport(selectedFile)
    }

    QQC2.Dialog {
        id: importDialog
        objectName: "keybindsImportDialog"
        // A Popup inside a form row would be laid out (and centred) in that row: hang it on the window.
        parent: QQC2.Overlay.overlay
        anchors.centerIn: parent
        modal: true
        title: box.t("Import keybinds")
        width: Math.min(Kirigami.Units.gridUnit * 34, parent ? parent.width - Kirigami.Units.gridUnit * 2 : 600)
        footer: QQC2.DialogButtonBox {
            QQC2.Button {
                objectName: "keybindsDoImport"
                text: box.t("Import")
                icon.name: "document-import"
                enabled: box.preview !== null && !box.backend.busy
                         && (box.preview.changes.length > 0 || box.preview.freed.length > 0)
                onClicked: box.backend.run(["import", box.importFile].concat(box.scopeArgs()))
            }
            QQC2.Button {
                objectName: "keybindsCancelImport"
                text: box.t("Cancel")
                icon.name: "dialog-cancel"
                onClicked: importDialog.close()
            }
        }
        contentItem: ColumnLayout {
            spacing: Kirigami.Units.smallSpacing
            QQC2.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: box.importFile
                font: Kirigami.Theme.smallFont
                opacity: 0.8
            }
            QQC2.RadioButton {
                id: scopeAll
                objectName: "keybindsScopeAll"
                checked: true
                text: box.t("Everything in the file: your list replaces the keys here")
                onToggled: if (checked) box.refreshPreview()
            }
            QQC2.RadioButton {
                id: scopeAshlar
                objectName: "keybindsScopeAshlar"
                text: box.t("Only Ashlar's keys (tiling, windows, desktops); KDE's and apps' shortcuts stay")
                onToggled: if (checked) box.refreshPreview()
            }
            QQC2.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: box.preview === null ? box.t("Checking what would change…")
                      : (box.preview.changes.length || box.preview.freed.length) ? box.summary(box.preview)
                      : box.t("Nothing to change: these keys are already set.")
            }
            QQC2.ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(contentHeight, Kirigami.Units.gridUnit * 12)
                visible: box.preview !== null && rows.count > 0
                ListView {
                    id: rows
                    objectName: "keybindsPreviewList"
                    model: box.previewRows(box.preview)
                    delegate: RowLayout {
                        required property var modelData
                        width: ListView.view.width
                        QQC2.Label { text: modelData.text; Layout.fillWidth: true; elide: Text.ElideRight }
                        QQC2.Label { text: modelData.detail; opacity: 0.75 }
                    }
                }
            }
            QQC2.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
                opacity: 0.8
                text: box.t("Your current keys are saved first, so you can undo by importing that backup.")
            }
        }
    }
}
