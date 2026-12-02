// New theme from a wallpaper: the ktheme flow as a sheet over the Theme Manager.
// Pick a picture or video -> `wizard-analyze` (accent candidates 1-4, named presets, a suggested name) ->
// choose accent / mode / tint / vivid -> live preview (debounced `wizard-preview`: ktheme derive + lint, read-only;
// older answers are ignored) -> Create (`wizard-create`: ktheme new, lint-gated, + build.py; never applied).
// Talks only to `backend` (like ThemeManagerView), so the qmltestrunner fake drives it too. Nothing here picks
// a colour: every swatch and the preview come from themelib.
import QtCore
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

QQC2.Dialog {
    id: wiz
    objectName: "themeWizard"
    required property var backend
    property var tr: (s, a1, a2) => [a1, a2].reduce((acc, a, i) => a === undefined ? acc : acc.replace("%" + (i + 1), a), s)

    property string wallpaper: ""         // local path of the picture or video
    property var analysis: null           // wizard-analyze answer
    property bool analysing: false
    property string accent: ""            // "1".."4", a preset name ("" until analysed)
    property string mode: "dark"
    property string tint: "normal"
    property string vivid: "normal"
    property string themeName: ""
    property bool nameEdited: false       // typed by hand: a new wallpaper doesn't replace it
    property var preview: null            // wizard-preview answer for `sent`
    property string sent: ""              // spec JSON of the preview in flight / answered last
    property bool waiting: false
    property bool creating: false
    property string error: ""
    readonly property var tints: ["none", "soft", "normal", "strong"]
    readonly property var vivids: ["muted", "normal", "bold"]
    readonly property var lint: preview ? preview.lint : null
    readonly property bool fresh: !!preview && !waiting && !debounce.running && sent === previewSpec()
    readonly property bool canCreate: fresh && !!preview.canCreate && themeName.trim() !== "" && !creating
                                      && !backend.busy
    signal created(string themeId)

    modal: true
    anchors.centerIn: parent
    width: parent ? Math.min(parent.width - Kirigami.Units.gridUnit * 2, Kirigami.Units.gridUnit * 58) : 900
    height: parent ? Math.min(parent.height - Kirigami.Units.gridUnit * 2, Kirigami.Units.gridUnit * 40) : 640
    title: tr("New theme from a wallpaper")
    closePolicy: creating ? QQC2.Popup.NoAutoClose : QQC2.Popup.CloseOnEscape

    function localPath(url) {
        const s = String(url)
        return s.startsWith("file://") ? decodeURIComponent(s.slice(7)) : s
    }
    // Everything the preview depends on (the name isn't: typing it doesn't re-derive).
    function previewSpec() {
        return JSON.stringify({wallpaper: wallpaper, accent: accent || null, mode: mode, tint: tint, vivid: vivid})
    }
    function start() {
        debounce.stop()
        wallpaper = ""; analysis = null; analysing = false; accent = ""; mode = "dark"; tint = "normal"
        vivid = "normal"; themeName = ""; nameEdited = false; preview = null; sent = ""; waiting = false
        creating = false; error = ""
        open()
    }
    function chooseWallpaper(url) {
        const path = localPath(url)
        if (path === "") return
        debounce.stop()
        wallpaper = path; analysis = null; preview = null; accent = ""; waiting = false; sent = ""; error = ""
        analysing = true
        backend.call(["wizard-analyze", path])
    }
    function choose(key, value) {           // accent / mode / tint / vivid
        if (wiz[key] === value) return
        wiz[key] = value
        if (analysis) debounce.restart()
    }
    function requestPreview() {
        if (!analysis) return
        sent = previewSpec()
        waiting = true
        backend.call(["wizard-preview", sent])
    }
    function create() {
        if (!canCreate) return
        creating = true
        error = ""
        backend.call(["wizard-create", JSON.stringify({wallpaper: wallpaper, name: themeName.trim(), accent: accent || null,
                                                      mode: mode, tint: tint, vivid: vivid})])
    }

    Timer { id: debounce; interval: 250; onTriggered: wiz.requestPreview() }
    Connections {
        target: wiz.backend
        function onFinished(args, ok, error, result) {
            if (args[0] === "wizard-analyze") {
                if (args[1] !== wiz.wallpaper) return                 // a wallpaper chosen since
                wiz.analysing = false
                if (!ok) { wiz.error = error; return }
                wiz.analysis = result.analysis
                wiz.accent = result.analysis.suggested || "1"
                if (!wiz.nameEdited) wiz.themeName = result.analysis.name || ""
                wiz.requestPreview()
            } else if (args[0] === "wizard-preview") {
                if (args[1] !== wiz.sent) return                       // an older answer
                wiz.waiting = false
                if (!ok) { wiz.error = error; return }
                wiz.error = ""
                wiz.preview = result.preview
            } else if (args[0] === "wizard-create") {
                wiz.creating = false
                if (!ok) { wiz.error = error; return }
                wiz.close()
                wiz.created(result.theme || "")
            }
        }
    }

    contentItem: RowLayout {
        spacing: Kirigami.Units.largeSpacing
        // ---------------------------------------------------------------- choices
        QQC2.ScrollView {
            id: choices
            Layout.fillHeight: true
            Layout.preferredWidth: Kirigami.Units.gridUnit * 24
            QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff
            ColumnLayout {
                // availableWidth leaves out the vertical scroll bar (it appears when the presets wrap)
                width: choices.availableWidth - Kirigami.Units.smallSpacing
                spacing: Kirigami.Units.smallSpacing
                Kirigami.Heading { level: 5; text: wiz.tr("1. Wallpaper") }
                RowLayout {
                    Layout.fillWidth: true
                    Rectangle {
                        Layout.preferredWidth: Kirigami.Units.gridUnit * 8
                        Layout.preferredHeight: Kirigami.Units.gridUnit * 5
                        color: Kirigami.Theme.alternateBackgroundColor
                        border.width: 1; border.color: Kirigami.Theme.disabledTextColor
                        Image {
                            anchors.fill: parent; anchors.margins: 1
                            source: wiz.analysis ? wiz.analysis.imageUrl : ""
                            sourceSize.width: 320
                            fillMode: Image.PreserveAspectCrop
                            asynchronous: true
                        }
                        Kirigami.Icon {
                            anchors.centerIn: parent
                            visible: !wiz.analysis
                            source: "viewimage"
                            width: Kirigami.Units.iconSizes.medium; height: width
                        }
                        Kirigami.Icon {
                            visible: !!wiz.analysis && !!wiz.analysis.video
                            anchors.right: parent.right; anchors.bottom: parent.bottom
                            width: Kirigami.Units.iconSizes.small; height: width
                            source: "media-playback-start"
                        }
                        QQC2.BusyIndicator { anchors.centerIn: parent; running: wiz.analysing; visible: running }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        QQC2.Button {
                            objectName: "wizChoose"
                            icon.name: "document-open"
                            text: wiz.wallpaper === "" ? wiz.tr("Choose a picture or video…") : wiz.tr("Another one…")
                            enabled: !wiz.creating
                            onClicked: wizFileDialog.open()
                        }
                        QQC2.Label {
                            Layout.fillWidth: true; elide: Text.ElideMiddle
                            text: wiz.wallpaper.split("/").pop()
                            visible: wiz.wallpaper !== ""
                        }
                        QQC2.Label {
                            Layout.fillWidth: true; wrapMode: Text.WordWrap
                            font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                            text: wiz.analysing ? wiz.tr("Looking at its colours…")
                                : wiz.wallpaper === "" ? wiz.tr("Ashlar works the whole theme out from it.")
                                : wiz.analysis && wiz.analysis.video ? wiz.tr("A video: its colours come from a frame 3 s in.") : ""
                        }
                    }
                }
                Kirigami.Heading { level: 5; text: wiz.tr("2. Accent"); Layout.topMargin: Kirigami.Units.smallSpacing }
                QQC2.Label {
                    visible: !wiz.analysis
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                    color: Kirigami.Theme.disabledTextColor
                    text: wiz.tr("Choose a wallpaper first.")
                }
                QQC2.Label {
                    visible: !!wiz.analysis
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                    font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                    text: wiz.tr("From the picture (1 is the one Ashlar would pick):")
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing
                    visible: !!wiz.analysis
                    Repeater {
                        model: wiz.analysis ? wiz.analysis.candidates : []
                        delegate: AccentChip {
                            required property var modelData
                            objectName: "wizCand_" + modelData.spec
                            spec: modelData.spec
                            swatch: modelData.hex
                            label: modelData.spec + (modelData.neutral ? " · " + wiz.tr("neutral") : "")
                        }
                    }
                }
                QQC2.Label {
                    objectName: "wizGreyHint"
                    visible: !!wiz.analysis && !!wiz.analysis.grey
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                    font: Kirigami.Theme.smallFont; color: Kirigami.Theme.neutralTextColor
                    text: wiz.tr("This picture is almost grey, so it has no colour of its own to offer: pick a named accent that suits it.")
                }
                QQC2.Label {
                    visible: !!wiz.analysis
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                    font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                    text: wiz.tr("Named accents:")
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing
                    visible: !!wiz.analysis
                    Repeater {
                        model: wiz.analysis ? wiz.analysis.presets : []
                        delegate: AccentChip {
                            required property var modelData
                            objectName: "wizPreset_" + modelData.spec
                            spec: modelData.spec
                            swatch: modelData.hex
                            label: modelData.spec
                        }
                    }
                }
                Kirigami.Heading { level: 5; text: wiz.tr("3. Look"); Layout.topMargin: Kirigami.Units.smallSpacing }
                GridLayout {
                    columns: 2
                    Layout.fillWidth: true
                    enabled: !!wiz.analysis && !wiz.creating
                    QQC2.Label { text: wiz.tr("Mode:") }
                    QQC2.ComboBox {
                        objectName: "wizMode"
                        Layout.fillWidth: true
                        model: [wiz.tr("Dark"), wiz.tr("Light")]
                        currentIndex: wiz.mode === "light" ? 1 : 0
                        onActivated: (i) => wiz.choose("mode", i === 1 ? "light" : "dark")
                    }
                    QQC2.Label { text: wiz.tr("Tint:") }
                    QQC2.ComboBox {
                        objectName: "wizTint"
                        Layout.fillWidth: true
                        model: [wiz.tr("None (grey)"), wiz.tr("Soft"), wiz.tr("Normal"), wiz.tr("Strong")]
                        currentIndex: Math.max(0, wiz.tints.indexOf(wiz.tint))
                        onActivated: (i) => wiz.choose("tint", wiz.tints[i])
                        QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        QQC2.ToolTip.text: wiz.tr("How much of the wallpaper's colour the surfaces and text carry")
                    }
                    QQC2.Label { text: wiz.tr("Vivid:") }
                    QQC2.ComboBox {
                        objectName: "wizVivid"
                        Layout.fillWidth: true
                        model: [wiz.tr("Muted"), wiz.tr("Normal"), wiz.tr("Bold")]
                        currentIndex: Math.max(0, wiz.vivids.indexOf(wiz.vivid))
                        onActivated: (i) => wiz.choose("vivid", wiz.vivids[i])
                        QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        QQC2.ToolTip.text: wiz.tr("How strong the terminal and status colours are")
                    }
                }
                Kirigami.Heading { level: 5; text: wiz.tr("4. Name"); Layout.topMargin: Kirigami.Units.smallSpacing }
                QQC2.TextField {
                    objectName: "wizName"
                    Layout.fillWidth: true
                    maximumLength: 60
                    enabled: !wiz.creating
                    placeholderText: wiz.tr("Name of the new theme")
                    text: wiz.themeName
                    onTextEdited: { wiz.themeName = text; wiz.nameEdited = true }
                    onAccepted: wiz.create()
                }
                QQC2.Label {
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                    font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                    text: wiz.tr("Create builds it and puts it in My themes, outside the picker until you tick it. It doesn't switch to it.")
                }
                Item { Layout.fillHeight: true }
            }
        }
        Kirigami.Separator { Layout.fillHeight: true }
        // ---------------------------------------------------------------- preview + lint
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Kirigami.Units.smallSpacing
            Kirigami.Heading { level: 5; text: wiz.tr("Preview") }
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: Kirigami.Units.gridUnit * 8
                ThemeMockPreview {
                    id: mock
                    objectName: "wizPreviewMock"
                    p: wiz.preview ? wiz.preview.palette : null
                    busy: wiz.waiting || debounce.running || wiz.analysing
                    // as large as fits, keeping the mock's proportions
                    width: Math.min(parent.width, parent.height / 0.86)
                    height: width * 0.86
                    anchors.horizontalCenter: parent.horizontalCenter
                }
                QQC2.Label {
                    anchors.centerIn: parent
                    visible: !wiz.preview
                    width: parent.width * 0.8
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    color: Kirigami.Theme.disabledTextColor
                    text: wiz.analysing || wiz.waiting ? wiz.tr("Working out the colours…")
                        : wiz.tr("The new theme shows here.")
                }
            }
            RowLayout {
                visible: !!wiz.lint
                Layout.fillWidth: true
                QQC2.Label {
                    objectName: "wizLint"
                    text: wiz.lint ? wiz.lint.level + " · " + wiz.tr("%1/100", wiz.lint.score) : ""
                    font.bold: true
                    color: !wiz.lint ? Kirigami.Theme.textColor
                         : wiz.lint.level === "FAIL" ? Kirigami.Theme.negativeTextColor
                         : wiz.lint.level === "WARN" ? Kirigami.Theme.neutralTextColor : Kirigami.Theme.positiveTextColor
                }
                QQC2.Label {
                    Layout.fillWidth: true; elide: Text.ElideRight
                    font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor
                    text: !wiz.lint ? "" : wiz.lint.level === "PASS" ? wiz.tr("readable everywhere")
                        : wiz.tr("%1 problem(s), %2 warning(s)", wiz.lint.fails, wiz.lint.warns)
                }
            }
            Column {          // plain Column: a Repeater with a JS-array model in a layout can crash
                Layout.fillWidth: true
                spacing: 2
                Repeater {
                    objectName: "wizLintItems"
                    model: wiz.lint ? wiz.lint.items.filter(i => i.level !== "PASS") : []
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
                objectName: "wizBlocked"
                visible: !!wiz.lint && !wiz.lint.ok
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                font: Kirigami.Theme.smallFont; color: Kirigami.Theme.negativeTextColor
                text: wiz.tr("Can't create it until the problems above are fixed: try another accent, or change Tint or Vivid.")
            }
            Kirigami.InlineMessage {
                objectName: "wizError"
                Layout.fillWidth: true
                type: Kirigami.MessageType.Error
                visible: wiz.error !== ""
                text: wiz.error
            }
            Kirigami.InlineMessage {
                objectName: "wizCreating"
                Layout.fillWidth: true
                type: Kirigami.MessageType.Information
                visible: wiz.creating
                text: wiz.tr("Creating “%1”: checking and building the theme…", wiz.themeName.trim())
            }
        }
    }
    footer: QQC2.DialogButtonBox {
        QQC2.Button {
            objectName: "wizCreate"
            text: wiz.tr("Create")
            icon.name: "list-add"
            enabled: wiz.canCreate
            onClicked: wiz.create()
            QQC2.ToolTip.visible: hovered && !enabled; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
            QQC2.ToolTip.text: !wiz.analysis ? wiz.tr("Choose a wallpaper first")
                : wiz.themeName.trim() === "" ? wiz.tr("Give it a name")
                : wiz.lint && !wiz.lint.ok ? wiz.tr("Its colours don't pass the checks yet")
                : wiz.tr("Waiting for the preview")
        }
        QQC2.Button {
            objectName: "wizCancel"
            text: wiz.tr("Cancel")
            icon.name: "dialog-cancel"
            enabled: !wiz.creating
            onClicked: wiz.close()
        }
    }

    // A swatch button for one accent choice; `chosen` = the accent picked now.
    component AccentChip: QQC2.AbstractButton {
        id: chip
        property string spec: ""
        property string swatch: "transparent"
        property string label: ""
        readonly property bool chosen: wiz.accent === spec
        enabled: !wiz.creating
        onClicked: wiz.choose("accent", spec)
        implicitWidth: row.implicitWidth + Kirigami.Units.smallSpacing * 2
        implicitHeight: row.implicitHeight + Kirigami.Units.smallSpacing * 2
        QQC2.ToolTip.visible: hovered; QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
        QQC2.ToolTip.text: chip.swatch
        background: Rectangle {
            radius: Kirigami.Units.cornerRadius
            color: chip.chosen ? Kirigami.Theme.highlightColor : chip.hovered ? Kirigami.Theme.alternateBackgroundColor : "transparent"
            border.width: 1
            border.color: chip.chosen ? Kirigami.Theme.highlightColor : Kirigami.Theme.disabledTextColor
        }
        contentItem: Row {
            id: row
            spacing: Kirigami.Units.smallSpacing
            leftPadding: Kirigami.Units.smallSpacing
            Rectangle {
                width: Kirigami.Units.iconSizes.smallMedium; height: width; radius: width / 2
                anchors.verticalCenter: parent.verticalCenter
                color: chip.swatch
                border.width: 1; border.color: Kirigami.Theme.disabledTextColor
            }
            QQC2.Label {
                anchors.verticalCenter: parent.verticalCenter
                text: chip.label
                color: chip.chosen ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor
            }
        }
    }

    FileDialog {
        id: wizFileDialog
        title: wiz.tr("Wallpaper for the new theme")
        currentFolder: StandardPaths.writableLocation(StandardPaths.PicturesLocation)
        nameFilters: [wiz.tr("Pictures and videos (%1)", "*.jpg *.jpeg *.png *.webp *.bmp *.mp4 *.webm *.mkv *.mov"),
                      wiz.tr("Pictures (%1)", "*.jpg *.jpeg *.png *.webp *.bmp"), wiz.tr("Videos (%1)", "*.mp4 *.webm *.mkv *.mov")]
        onAccepted: wiz.chooseWallpaper(selectedFile)
    }
}
