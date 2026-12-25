import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM
import org.kde.kquickcontrols as KQC

KCM.SimpleKCM {
    id: root

    // ---- Where everything lives -------------------------------------------
    readonly property string rc: "Round-Corners"         // kwinrc, rounded-corners effect
    readonly property string tiler: "Script-krohnkite"   // kwinrc, read only at login
    readonly property string pad: "Script-ashlar-scratchpad"    // kwinrc, scratchpad script
    readonly property string dim: "Effect-ashlar_scratchpad_dim"
    readonly property string own: "ashlarrc"         // this page's own state
    readonly property string lof: "Script-ashlar-launch-or-focus"
    readonly property string swallow: "Script-ashlar-swallow"

    readonly property var smartGapPresets: [
        {name: i18n("Normal gaps"), gaps: false, borders: false},
        {name: i18n("Smart gaps (recommended)"), gaps: true, borders: false},
        {name: i18n("Smart gaps + no title bar"), gaps: true, borders: true}
    ]
    function applySmartGaps(index) {
        if (index >= smartGapPresets.length) return
        const preset = smartGapPresets[index]
        s(tiler, "soleWindowNoGaps", preset.gaps)
        s(tiler, "soleWindowNoBorders", preset.borders)
    }

    // Defaults mirror the scripts' own (kwin/launch-or-focus, scratchpad app pads).
    readonly property var lofDefaults: ["org.kde.konsole", "chromium", "org.kde.dolphin", "firefox", "", "", "", ""]
    readonly property var appPadDefaults: ["org.kde.kcalc", "org.kde.plasma-systemmonitor", "org.kde.kwrite", "discord", "", ""]
    readonly property var appPadSizeDefaults: [40, 80, 80, 80, 80, 80]
    readonly property string defaultTerminals: "org.kde.konsole,konsole,org.kde.yakuake,alacritty,kitty,foot,footclient,"
        + "org.wezfurlong.wezterm,com.mitchellh.ghostty,xterm,org.gnome.console"
    // Installed apps (KApplicationTrader), only once a tab with an app picker or the
    // float-memory list is built: not needed to show the page.
    readonly property bool appsWanted: tabBuilt(1) || tabBuilt(3)
    readonly property var appList: appsWanted ? kcm.apps() : []

    // ---- Tabs -----------------------------------------------------------------
    // Each tab is its own FormLayout (Component below), built by a Loader the first time
    // it's shown and kept afterwards, so opening the page builds one tab. Every setting
    // lives in C++ (kcm.get/set, staged there), so Apply, Defaults and the changed state
    // cover tabs that were never opened. The last tab is UI state (kcm.uiState), not a
    // setting: it's written at once and never staged.
    readonly property var tabKeys: ["tiling", "windows", "look", "apps", "desktops", "system"]
    readonly property int tabCount: tabKeys.length
    property int currentTab: Math.max(0, Math.min(tabKeys.length - 1, Number(kcm.uiState("LastTab", 0)) || 0))
    property int builtTabs: 0          // bit per tab whose Loader has been activated
    function tabBuilt(i) { return currentTab === i || (builtTabs & (1 << i)) !== 0 }
    function showTab(key) { const i = tabKeys.indexOf(key); if (i >= 0) currentTab = i; return i }
    function tabOpened() {
        builtTabs |= 1 << currentTab
        if (currentTab === 2) askThemeLibrary()   // Look: theme name, picker count
        if (currentTab === 5) askHealth()         // System: health check
    }
    onCurrentTabChanged: {
        if (tabBar.currentIndex !== currentTab) tabBar.setCurrentIndex(currentTab)
        tabOpened()
        if (flickable) flickable.contentY = 0
        kcm.setUiState("LastTab", currentTab)
    }
    header: QQC2.TabBar {
        id: tabBar
        objectName: "tabBar"
        // Explicit widths: buttons keep their text instead of sharing the bar equally.
        QQC2.TabButton { width: implicitWidth; text: i18n("Tiling"); icon.name: "view-grid" }
        QQC2.TabButton { width: implicitWidth; text: i18n("Windows"); icon.name: "window" }
        QQC2.TabButton { width: implicitWidth; text: i18n("Look"); icon.name: "preferences-desktop-theme-global" }
        QQC2.TabButton { width: implicitWidth; text: i18n("Scratchpads && apps"); icon.name: "view-list-icons" }
        QQC2.TabButton { width: implicitWidth; text: i18n("Desktops && keys"); icon.name: "preferences-desktop-keyboard-shortcut" }
        QQC2.TabButton {
            objectName: "systemTabButton"
            width: implicitWidth
            // Badge from the deferred health check (after first paint, or when this tab opens).
            text: root.healthProblems > 0 ? i18n("System (%1)", root.healthProblems) : i18n("System")
            icon.name: (root.health.counts && root.health.counts.fail) || root.health.status === "error" ? "dialog-error"
                     : root.healthProblems > 0 ? "dialog-warning" : "preferences-system"
        }
        Component.onCompleted: setCurrentIndex(root.currentTab)
        onCurrentIndexChanged: if (currentIndex >= 0) root.currentTab = currentIndex
    }
    component TabPage: Loader {
        property int tab
        Layout.fillWidth: true
        active: root.tabBuilt(tab)
        visible: root.currentTab === tab
    }

    readonly property string appRulesGroup: "Script-ashlar-app-rules"
    property string listError: ""
    property string editorError: ""
    readonly property var appRules: readList("RuleList")
    readonly property var savedSetups: readList("Setups")
    property int editingRule: -2
    property var ruleDraft: blankRule()
    property int rulePreset: 0
    function readList(key) {
        kcm.revision
        try {
            const value = JSON.parse(g(appRulesGroup, key, "[]"))
            if (!Array.isArray(value)) throw new Error("Expected a list")
            return value
        } catch (e) {
            listError = i18n("Cannot read %1: %2. Fix the stored JSON before editing.", key, String(e))
            return []
        }
    }
    function blankRule() {
        return {name: "", app: "", cls: "", enabled: true, desktop: 0, tiling: "default",
            open: "default", sizePercent: 60, pad: "none", above: false,
            noTitleBar: false, noFocusBorder: false, opacityActive: 100, opacityInactive: 100}
    }
    function editRule(index) {
        editingRule = index
        ruleDraft = Object.assign(blankRule(), index >= 0 ? appRules[index] : {})
        rulePreset = index >= 0 ? 3 : 0
        if (index < 0) ruleDraft.tiling = "float"
        editorError = ""
    }
    function draftSet(key, value) {
        const copy = Object.assign({}, ruleDraft)
        copy[key] = value
        ruleDraft = copy
    }
    function chooseRulePreset(index) {
        rulePreset = index
        if (index === 3) return
        const next = Object.assign(blankRule(), {name: ruleDraft.name, app: ruleDraft.app, cls: ruleDraft.cls, enabled: ruleDraft.enabled})
        if (index === 0) next.tiling = "float"
        if (index === 1) next.desktop = 1
        if (index === 2) next.pad = "main"
        ruleDraft = next
    }
    function stageRule() {
        if (listError !== "") return
        const next = Object.assign(blankRule(), ruleDraft)
        next.cls = next.cls.trim(); next.name = next.name.trim() || next.cls
        if (!next.cls || /[\n\r:,]/.test(next.cls)) {
            editorError = i18n("Enter one exact window class (no commas, colons or line breaks).")
            return
        }
        if (next.pad === "own" && !next.app) {
            editorError = i18n("Choose an installed app for its own scratchpad.")
            return
        }
        const rules = appRules.slice()
        if (editingRule >= 0) rules[editingRule] = next; else rules.push(next)
        s(appRulesGroup, "RuleList", JSON.stringify(rules))
        editingRule = -2
        editorError = ""
    }
    function removeRule(index) {
        const rules = appRules.slice(); rules.splice(index, 1)
        s(appRulesGroup, "RuleList", JSON.stringify(rules)); editingRule = -2
    }
    function removeSetup(index) {
        const setups = savedSetups.slice(); setups.splice(index, 1)
        s(appRulesGroup, "Setups", JSON.stringify(setups))
    }

    // "Meta+Return:" from the live binding, or "App 4 (no key):"
    function keyLabel(action, n) {
        kcm.revision
        const k = kcm.shortcutText("kwin", action)
        return (k !== "" ? k : i18n("App %1 (no key)", n)) + ":"
    }

    // Windows that always float. Krohnkite and the scratchpad each read their own
    // copy, so the box writes both.
    readonly property string defaultRules: [
        "# Ashlar float rules. The scratchpad keeps a copy (Script-ashlar-scratchpad FloatRules);",
        "# edit them on the Ashlar settings page so both stay in step.",
        "org.freedesktop.impl.portal.desktop.kde,xdg-desktop-portal-kde:",
        ":[Picture-in-Picture]:",
        ":[Picture in picture]:",
        "firefox,librewolf:[Extension]:",
        "systemsettings:Configure — System Settings:"
    ].join("\n")
    function setRules(text) {
        kcm.set("kwinrc", tiler, "floatConfig", text)
        kcm.set("kwinrc", pad, "FloatRules", text)
        kcm.set("kwinrc", "Script-ashlar-float-memory", "FloatRules", text)   // explicit rules win there too
    }

    // ---- Float memory (kwin/float-memory) ------------------------------------
    // The script keeps the list in ~/.local/state/ashlar/float-memory.conf; Forget
    // stages {app: ms} (and Forget all a time) in kwinrc, and the script drops every
    // entry recorded before that on Apply. Hidden here as soon as it's staged.
    function floatForgets() {
        try { const f = JSON.parse(String(g("Script-ashlar-float-memory", "Forget", "{}")) || "{}"); return f && typeof f === "object" ? f : {} }
        catch (e) { return {} }
    }
    readonly property var floatMemoryShown: {
        kcm.revision
        const forget = floatForgets()
        const all = Number(g("Script-ashlar-float-memory", "ForgetAllBefore", 0)) || 0
        return kcm.floatMemoryApps().filter(e => !(e.t < all) && !(forget[e.key] !== undefined && e.t < Number(forget[e.key])))
    }
    function floatAppName(e) {
        const a = appList.find(x => String(x.id).toLowerCase() === e.key)
        return a ? a.name : (e.app || e.cls || e.key)
    }
    function floatAppIcon(e) {
        const a = appList.find(x => String(x.id).toLowerCase() === e.key)
        return a ? a.icon : "window"
    }
    function forgetFloatApp(key) {
        const f = floatForgets()
        f[key] = Date.now()
        s("Script-ashlar-float-memory", "Forget", JSON.stringify(f))
    }
    function forgetAllFloatApps() { s("Script-ashlar-float-memory", "ForgetAllBefore", String(Date.now())) }

    // ---- Tiling layouts ---------------------------------------------------
    // Krohnkite 0.9.11+: <key>LayoutEnabled switches a layout on or off, and
    // <key>LayoutOrder (1-12) sorts the enabled ones: lowest is the default, the
    // rest are what Meta+\ cycles through. def is Krohnkite's own default order.
    readonly property var layouts: [
        { key: "spiral",      def: 4,  name: i18n("Spiral"),       hint: i18n("Fixed spiral: each new window takes half of the last one, turning 90° each time") },
        { key: "tile",        def: 1,  name: i18n("Tile"),         hint: i18n("One main window, the rest stacked beside it, like Hyprland's master") },
        { key: "binaryTree",  def: 11, name: i18n("Dwindle (BTree)"), hint: i18n("Like Hyprland's dwindle: a new window splits the focused one along its longer side") },
        { key: "monocle",     def: 2,  name: i18n("Monocle"),      hint: i18n("One window at a time, full size") },
        { key: "threeColumn", def: 3,  name: i18n("Three Column"), hint: i18n("Main window in the middle, others either side") },
        { key: "columns",     def: 7,  name: i18n("Columns"),      hint: i18n("Side-by-side columns") },
        { key: "quarter",     def: 5,  name: i18n("Quarter"),      hint: i18n("Up to four windows in quarters") },
        { key: "stacked",     def: 6,  name: i18n("Stacked"),      hint: i18n("Main window plus a stack you flip through") },
        { key: "spread",      def: 8,  name: i18n("Spread"),       hint: i18n("Overlapping, spread across the screen") },
        { key: "stair",       def: 10, name: i18n("Stair"),        hint: i18n("Overlapping steps") },
        { key: "cascade",     def: 12, name: i18n("Cascade"),      hint: i18n("Overlapping cascade") },
        { key: "floating",    def: 9,  name: i18n("Floating"),     hint: i18n("No tiling at all") }
    ]
    // Everything below works on layout keys (strings): a Repeater may hand out
    // copies of the objects, so identity comparisons aren't safe.
    function layoutByKey(key) { return layouts.find(l => l.key === key) }
    function layoutOrder(key) { const l = layoutByKey(key); return g(tiler, key + "LayoutOrder", l.def) }
    function layoutEnabled(key) { return !!g(tiler, key + "LayoutEnabled", true) && layoutOrder(key) > 0 }
    // Keys of the enabled layouts, default first, in Krohnkite's order.
    readonly property var enabledKeys: {
        kcm.revision
        const keys = layouts.map(l => l.key)
        return keys.filter(k => layoutEnabled(k))
                   .sort((a, b) => layoutOrder(a) - layoutOrder(b) || keys.indexOf(a) - keys.indexOf(b))
    }
    readonly property string defaultKey: enabledKeys.length > 0 ? enabledKeys[0] : "tile"
    // Enabled layouts get 1..n in the given order; the rest keep valid orders after them.
    function writeLayoutOrder(keys) {
        const off = layouts.map(l => l.key).filter(k => keys.indexOf(k) === -1)
                           .sort((a, b) => layoutByKey(a).def - layoutByKey(b).def)
        keys.concat(off).forEach((k, i) => {
            s(tiler, k + "LayoutOrder", i + 1)
            s(tiler, k + "LayoutEnabled", keys.indexOf(k) !== -1)
        })
    }
    function setDefaultLayout(key) {
        writeLayoutOrder([key].concat(enabledKeys.filter(k => k !== key)))
    }
    function setLayoutEnabled(key, on) {
        const rest = enabledKeys.filter(k => k !== key)
        if (on) {
            // Slot it back in by Krohnkite's own ordering, after the default.
            const tail = rest.slice(1).concat([key]).sort((a, b) => layoutByKey(a).def - layoutByKey(b).def)
            writeLayoutOrder([rest[0]].concat(tail))
        } else {
            writeLayoutOrder(rest)
        }
    }

    // Stock Krohnkite matches desktop names, not numbers/UUIDs. Keep native
    // output/activity-specific rules intact; this editor owns only :name:layout.
    property string desktopLayoutError: ""
    readonly property var desktopLayoutPresets: [
        {name: i18n("Keep current assignments"), entries: []},
        {name: i18n("Dwindle on 1, Monocle on 3"), entries: [{n: 1, key: "binaryTree"}, {n: 3, key: "monocle"}]},
        {name: i18n("Custom"), entries: []}
    ]
    function desktopName(n) { return g("Desktops", "Name_" + n, "Desktop " + n) }
    function assignDesktopLayout(name, key) {
        desktopLayoutError = ""
        if (!name || name !== name.trim() || /[:,\n\r]/.test(name)) {
            desktopLayoutError = i18n("Use a non-empty desktop name without commas, colons or surrounding spaces.")
            return false
        }
        let matches = 0
        for (let n = 1; n <= g("Desktops", "Number", 1); ++n) if (desktopName(n) === name) ++matches
        if (matches > 1) { desktopLayoutError = i18n("Rename duplicate desktops first: Krohnkite matches names."); return false }
        if (key && !layoutByKey(key)) return false
        const entries = String(g(tiler, "screenDefaultLayout", "")).split(",").filter(e => {
            const fields = e.trim().split(":")
            return e.trim() && !(fields.length === 3 && fields[0] === "" && fields[1] === name)
        })
        if (key) {
            entries.unshift(":" + name + ":" + key)
            if (!layoutEnabled(key)) setLayoutEnabled(key, true)
            s(tiler, "layoutPerDesktop", true)
        }
        s(tiler, "screenDefaultLayout", entries.join(","))
        return true
    }
    function applyDesktopLayoutPreset(index) {
        desktopLayoutPresets[index].entries.forEach(e => assignDesktopLayout(desktopName(e.n), e.key))
    }

    // Reads re-run whenever kcm.revision changes (staged edit, apply, reset).
    function g(group, key, fallback) { kcm.revision; return kcm.get("kwinrc", group, key, fallback) }

    // ---- Health check (ashlar-doctor) ---------------------------------
    readonly property var health: kcm.health
    property bool healthShowAll: false
    readonly property var healthRows: (health.results || []).filter(r => healthShowAll || r.status !== "ok")
    readonly property int healthProblems: health.counts ? (health.counts.warn || 0) + (health.counts.fail || 0) : 0
    // The doctor (~0.5 s in its own process) runs once per page open: when the System tab
    // is shown, or a moment after the first paint for the tab badge. Never at load.
    property bool healthAsked: false
    function askHealth() { if (!healthAsked) { healthAsked = true; kcm.runHealthCheck() } }
    Timer { id: deferredHealth; interval: 2500; running: true; onTriggered: root.askHealth() }
    readonly property string healthSummary: {
        if (kcm.healthRunning && !health.status) return i18n("Checking…")
        if (health.status === "error") return health.error || i18n("The check couldn't run")
        if (!health.counts) return ""
        const c = health.counts, problems = (c.warn || 0) + (c.fail || 0)
        if (problems === 0) return i18n("All %1 checks passed", c.ok)
        return [c.fail ? i18np("1 failure", "%1 failures", c.fail) : "", c.warn ? i18np("1 warning", "%1 warnings", c.warn) : "",
                i18n("%1 OK", c.ok)].filter(s => s).join(", ")
    }
    function healthIcon(status) {
        return ({ ok: "emblem-ok-symbolic", warn: "dialog-warning", fail: "dialog-error", error: "dialog-error" })[status] || "unknown"
    }
    Component.onCompleted: tabOpened()
    // Focus and pointer: one plugin (ashlar_cursorfocus) serves both the
    // cursor warp (CursorFollowsFocus) and popup-aware hover (HoverFocus). Its
    // [Plugins] key is derived: on while either needs it.
    readonly property string cf: "Effect-ashlar_cursorfocus"
    readonly property string defaultHoverSkip: "krunner,org.kde.krunner,org.qt-project.qml"
    readonly property bool hoverOn: g("Windows", "FocusPolicy", "ClickToFocus") !== "ClickToFocus"
    readonly property bool popupAware: g(cf, "HoverFocus", false)
    // A missing CursorFollowsFocus key means on: before popup-aware hover the
    // enabled plugin only did the warp.
    readonly property bool cursorFollows: g("Plugins", "ashlar_cursorfocusEnabled", false) && g(cf, "CursorFollowsFocus", true)
    function syncFocusPlugin(cursor, hover, aware) {
        s(cf, "CursorFollowsFocus", cursor)
        s("Plugins", "ashlar_cursorfocusEnabled", cursor || (hover && aware))
    }
    function setHoverFocus(enabled) {
        const wasCursor = cursorFollows
        // kwinrc keeps KDE's own FocusFollowsMouse: it is the fallback whenever
        // the plugin isn't running (the plugin switches KWin to click-to-focus
        // at runtime only while popup-aware hover is active).
        s("Windows", "FocusPolicy", enabled ? "FocusFollowsMouse" : "ClickToFocus")
        // Hover does not imply raising. The separate checkbox can opt in.
        if (enabled) s("Windows", "AutoRaise", false)
        // Popup-aware is the default; an explicit "off" is kept.
        if (enabled && g(cf, "HoverFocus", "unset") === "unset") s(cf, "HoverFocus", true)
        syncFocusPlugin(wasCursor, enabled, g(cf, "HoverFocus", false))
    }
    function setPopupAware(enabled) {
        const wasCursor = cursorFollows
        s(cf, "HoverFocus", enabled)
        syncFocusPlugin(wasCursor, hoverOn, enabled)
    }
    function setCursorFollows(enabled) {
        syncFocusPlugin(enabled, hoverOn, popupAware)
    }
    // Cursor-follows-focus destinations (kwin/cursor-focus). Last entry = Custom.
    readonly property var cursorPresets: [
        {name: i18n("Centre, only if the pointer is outside (default)"), x: 50, y: 50, outside: true},
        {name: i18n("Centre, always"), x: 50, y: 50, outside: false},
        {name: i18n("Upper centre, only if outside"), x: 50, y: 30, outside: true},
        {name: i18n("Custom")}
    ]
    readonly property int cursorPresetIndex: {
        const c = "Effect-ashlar_cursorfocus"
        const x = g(c, "XPercent", 50), y = g(c, "YPercent", 50), o = g(c, "OnlyOutside", true)
        for (let i = 0; i < cursorPresets.length - 1; ++i) {
            const p = cursorPresets[i]
            if (p.x === x && p.y === y && p.outside === o) return i
        }
        return cursorPresets.length - 1
    }
    function setCursorPreset(index) {
        const p = cursorPresets[index]
        if (p.x === undefined) return // Custom: keep the current values
        const c = "Effect-ashlar_cursorfocus"
        s(c, "XPercent", p.x); s(c, "YPercent", p.y); s(c, "OnlyOutside", p.outside)
    }
    function s(group, key, value) { kcm.set("kwinrc", group, key, value) }

    // ---- Power menu (kwin/power-menu + tools/ashlar_power.py) ----------
    readonly property string pm: "Script-ashlar-power-menu"
    // In menu order; "maybe" entries only show when logind says the machine can.
    readonly property var powerActions: [
        {id: "lock", name: i18n("Lock")}, {id: "suspend", name: i18n("Suspend")},
        {id: "hibernate", name: i18n("Hibernate"), maybe: true}, {id: "logout", name: i18n("Log out")},
        {id: "reboot", name: i18n("Reboot")}, {id: "firmware", name: i18n("Reboot to firmware setup (UEFI)"), maybe: true},
        {id: "shutdown", name: i18n("Shut down")}
    ]
    readonly property string powerDefaultEntries: powerActions.map(a => a.id).join(",")
    readonly property var powerEntries: String(g(pm, "Entries", powerDefaultEntries)).split(",").map(e => e.trim())
    function setPowerEntry(id, on) {
        const keep = powerActions.map(a => a.id).filter(a => a === id ? on : powerEntries.indexOf(a) >= 0)
        s(pm, "Entries", keep.join(","))
    }
    // Destructive entries (log out, reboot, shut down) always confirm or count
    // down. Add a preset here; the last one is always the custom countdown.
    readonly property var powerConfirmPresets: [
        {name: i18n("Countdown, 5 seconds"), confirm: "countdown", seconds: 5},
        {name: i18n("Countdown, 3 seconds"), confirm: "countdown", seconds: 3},
        {name: i18n("Countdown, 10 seconds"), confirm: "countdown", seconds: 10},
        {name: i18n("Ask to confirm (Enter again)"), confirm: "confirm", seconds: 0},
        {name: i18n("Custom countdown"), confirm: "countdown", seconds: -1}
    ]

    // ---- Inactive transparency (effect ashlar_inactive_opacity) ----------
    readonly property string io: "Effect-ashlar_inactive_opacity"
    readonly property string ioDefaultExclude: "mpv,vlc,org.kde.haruna,celluloid,io.github.celluloid_player.celluloid,smplayer,totem,org.gnome.totem"
    // Opacity of unfocused windows, in percent. Add a preset here.
    readonly property var transparencyPresets: [
        {name: i18n("Subtle (95%)"), value: 95},
        {name: i18n("Hyprland (90%)"), value: 90},
        {name: i18n("Strong (80%)"), value: 80}
    ]
    readonly property bool transparencyOn: g("Plugins", "ashlar_inactive_opacityEnabled", false)
    // 0 = Off, 1..n = presets, n+1 = Custom
    readonly property int transparencyPresetIndex: {
        if (!transparencyOn) return 0
        const v = g(io, "Opacity", 90)
        const i = transparencyPresets.findIndex(p => p.value === v)
        return i >= 0 ? i + 1 : transparencyPresets.length + 1
    }
    readonly property bool transparencyInstead: g(io, "Mode", "alongside") === "instead"
    function setTransparencyPreset(index) {
        const instead = transparencyInstead
        if (index === 0) {
            s("Plugins", "ashlar_inactive_opacityEnabled", false)
            if (instead) s("Plugins", "diminactiveEnabled", true)   // it replaced dimming: give dimming back
            return
        }
        s("Plugins", "ashlar_inactive_opacityEnabled", true)
        if (index <= transparencyPresets.length) s(io, "Opacity", transparencyPresets[index - 1].value)
        else s(io, "Opacity", g(io, "Opacity", 90))                  // Custom: keep the current value
        if (instead) s("Plugins", "diminactiveEnabled", false)
    }
    function setTransparencyMode(instead) {
        s(io, "Mode", instead ? "instead" : "alongside")
        if (transparencyOn) s("Plugins", "diminactiveEnabled", !instead)
    }

    // ---- Menu animation (effect ashlar_overlay_fade + tools/overlay/) ------
    // One source of truth: kwinrc [Effect-ashlar_overlay_fade]. The effect fades the dim with
    // it (reconfigured on Apply); the helper hands the same keys to each overlay on every open.
    // MenuAnimation absent = Fade at the old 100 ms (the as-built look); Defaults deletes the keys.
    readonly property string ma: "Effect-ashlar_overlay_fade"
    readonly property var menuAnimPresets: [
        {key: "fade", name: i18n("Fade"), hint: i18n("The dim and the menu fade in together (the look so far).")},
        {key: "pop", name: i18n("Pop"), hint: i18n("The dim fades; the menu grows in with a small overshoot.")},
        {key: "slide", name: i18n("Slide up"), hint: i18n("The dim fades; the menu rises in from below.")},
        {key: "drop", name: i18n("Drop"), hint: i18n("The dim fades; the menu comes down from above with a slight bounce.")},
        {key: "blades", name: i18n("Blades sweep"), hint: i18n("Menus slide in from the side; in the Blades picker the blades fly in one after another.")},
        {key: "none", name: i18n("None"), hint: i18n("Everything appears and disappears at once.")},
        {key: "custom", name: i18n("Custom"), hint: i18n("Pick the dim fade, the menu's motion, its time and its curve.")}
    ]
    readonly property var menuAnimSpeeds: [
        {key: "fast", name: i18n("Fast (160 ms)")}, {key: "normal", name: i18n("Normal (260 ms)")},
        {key: "relaxed", name: i18n("Relaxed (400 ms)")}
    ]
    readonly property var menuCardStyles: [
        {key: "fade", name: i18n("Fade")}, {key: "pop", name: i18n("Pop")},
        {key: "slide", name: i18n("Slide up")}, {key: "drop", name: i18n("Drop")},
        {key: "side", name: i18n("Slide from the side")}
    ]
    readonly property var menuEasings: [
        {key: "OutCubic", name: i18n("Smooth (OutCubic)")}, {key: "OutBack", name: i18n("Overshoot (OutBack)")},
        {key: "OutQuint", name: i18n("Snappy (OutQuint)")}, {key: "Linear", name: i18n("Linear")}
    ]
    readonly property var menuAnimKeys: ["MenuAnimation", "MenuSpeed", "CustomDimDuration", "CustomCardStyle",
                                         "CustomCardDuration", "CustomEasing"]
    function keyIndex(list, value, fallback) {
        const v = String(value).trim().toLowerCase()
        const i = list.findIndex(x => x.key.toLowerCase() === v)
        return i >= 0 ? i : fallback
    }
    readonly property bool menuAnimSet: { kcm.revision; return String(g(ma, "MenuAnimation", "")) !== "" }
    readonly property int menuAnimIndex: keyIndex(menuAnimPresets, g(ma, "MenuAnimation", "fade"), 0)
    readonly property bool menuAnimCustom: menuAnimPresets[menuAnimIndex].key === "custom"
    readonly property int menuSpeedIndex: keyIndex(menuAnimSpeeds, g(ma, "MenuSpeed", "normal"), 1)
    function setMenuAnimation(index) {
        s(ma, "MenuAnimation", menuAnimPresets[index].key)
        if (!menuAnimSet || String(g(ma, "MenuSpeed", "")) === "") s(ma, "MenuSpeed", menuAnimSpeeds[menuSpeedIndex].key)
    }
    function setMenuSpeed(index) {
        if (!menuAnimSet) s(ma, "MenuAnimation", "fade")
        s(ma, "MenuSpeed", menuAnimSpeeds[index].key)
    }
    function resetMenuAnimation() { for (const k of menuAnimKeys) kcm.unset("kwinrc", ma, k) }
    Connections {
        target: kcm
        function onDefaultsRequested() { root.resetMenuAnimation() }
    }

    function opaque(c) { return Qt.rgba(c.r, c.g, c.b, 1) }
    function withAlpha(c, a) { return Qt.rgba(c.r, c.g, c.b, a / 255) }

    // ---- Theme switcher (Global Themes + extras) ----------------------------
    // The pick is staged as file "lookandfeel"; Apply runs plasma-apply-lookandfeel,
    // then themes/theme-extras.py (border, Konsole, Kate, wallpaper of Ashlar-built themes).
    // Theme library (tools/ashlar_themelib.py via kcm.themeLib, edited in the Theme Manager
    // window): names (aliases), order with favourites first, hidden themes, picker toggles.
    // Until its first answer arrives the grid falls back to KDE's plain list.
    readonly property var themeLibrary: kcm.themeLibrary
    readonly property bool themeLibraryReady: (themeLibrary.themes || []).length > 0
    // Asked for when the Look tab is first shown (the Theme Manager window refreshes it itself).
    property bool themeLibraryAsked: false
    function askThemeLibrary() { if (!themeLibraryAsked) { themeLibraryAsked = true; kcm.themeLib(["state"]) } }
    readonly property var globalThemes: themeLibraryReady
        ? themeLibrary.themes.map(t => ({ id: t.id, name: t.name, description: t.description, preview: t.previewUrl,
                                          ours: t.ours, ashlar: t.ashlar, hidden: t.hidden, inPicker: t.inPicker }))
        : tabBuilt(2) ? kcm.globalThemes() : []
    readonly property var gridThemes: globalThemes.filter(t => !t.hidden)
    readonly property string themeId: { kcm.revision; return String(kcm.get("lookandfeel", "", "package", "")) }
    readonly property var themeEntry: globalThemes.find(t => t.id === themeId) || ({ id: themeId, name: themeId, ours: false })
    property var themeManagerWindow: null
    function openThemeManager() {
        if (!themeManagerWindow) {
            const c = Qt.createComponent("ThemeManager.qml")
            if (c.status !== Component.Ready) { console.warn("Theme Manager:", c.errorString()); return }
            themeManagerWindow = c.createObject(root)
            kcm.makeDialogOfFocusedWindow(themeManagerWindow)
        }
        themeManagerWindow.show()
        themeManagerWindow.raise()
        themeManagerWindow.requestActivate()
    }
    // What switching themes does to the focus border. Ids match BORDER_MODES in
    // themes/theme-extras.py; add a mode there and here.
    readonly property var themeBorderModes: [
        { id: "tuned",   name: i18n("Follow theme"),
          hint: i18n("Themes built with Ashlar get their tuned gradient; any other theme gets its own accent colours.") },
        { id: "palette", name: i18n("Theme colours"),
          hint: i18n("Every theme uses its accent colours, as set under Focus border › Theme colours.") },
        { id: "accent",  name: i18n("Accent only"), hint: i18n("A solid border in the theme's accent colour.") },
        { id: "keep",    name: i18n("Keep my border"), hint: i18n("Switching themes leaves the focus border alone.") },
        { id: "custom",  name: i18n("Custom for each theme"), custom: true,
          hint: i18n("Pick colours for the selected theme; themes without their own use Follow theme.") }
    ]
    // Theme picker (Meta+Ctrl+Shift+Space, kwin/theme-picker): which themes it offers is the
    // theme library's business (per-theme + per-folder toggles in the Theme Manager window).
    readonly property int pickerCount: themeLibraryReady ? (themeLibrary.pickerCount || 0) : -1
    readonly property string themeBorderMode: { kcm.revision; return String(kcm.get(own, "Theme", "BorderMode", "tuned")) }
    readonly property string themeBorderGroup: "ThemeBorder-" + themeId
    function themeColor(key, fallback) {
        kcm.revision
        const v = String(kcm.get(own, themeBorderGroup, key, ""))
        if (v === "") return fallback
        if (v.charAt(0) === "#") return Qt.color(v) // a staged QColor, before KConfig writes r,g,b,a
        const p = v.split(",").map(Number)
        return Qt.rgba(p[0] / 255, p[1] / 255, p[2] / 255, p.length > 3 ? p[3] / 255 : 1)
    }

    // ---- Border presets ---------------------------------------------------
    // Add a preset by adding an entry. a2 makes it a gradient; omit it for solid.
    readonly property var presets: [
        { id: "theme",      name: i18n("Follow theme"), theme: true },
        { id: "hyprland",   name: i18n("Hyprland"),         a1: "#33ccff", a2: "#00ff99", angle: 45, alpha: 238, i: "#595959", ialpha: 170 },
        { id: "catppuccin", name: i18n("Catppuccin Mocha"), a1: "#cba6f7", a2: "#89b4fa", angle: 45, alpha: 255, i: "#45475a", ialpha: 200 },
        { id: "tokyonight", name: i18n("Tokyo Night"),      a1: "#7aa2f7", a2: "#bb9af7", angle: 45, alpha: 255, i: "#414868", ialpha: 200 },
        { id: "nord",       name: i18n("Nord"),             a1: "#88c0d0", a2: "#81a1c1", angle: 45, alpha: 255, i: "#4c566a", ialpha: 200 },
        { id: "gruvbox",    name: i18n("Gruvbox"),          a1: "#fabd2f", a2: "#fe8019", angle: 45, alpha: 255, i: "#504945", ialpha: 200 },
        { id: "rosepine",   name: i18n("Rosé Pine"),        a1: "#ebbcba", a2: "#c4a7e7", angle: 45, alpha: 255, i: "#403d52", ialpha: 200 },
        { id: "dracula",    name: i18n("Dracula"),          a1: "#bd93f9", a2: "#ff79c6", angle: 45, alpha: 255, i: "#44475a", ialpha: 200 },
        { id: "custom",     name: i18n("Custom"), custom: true }
    ]

    readonly property string presetId: {
        kcm.revision
        const saved = kcm.get(own, "General", "BorderPreset", "")
        if (saved !== "") return saved
        return g(rc, "ActiveOutlineUsePalette", false) ? "theme" : "custom"
    }
    readonly property bool isCustom: presetId === "custom"

    function applyPreset(p) {
        kcm.set(own, "General", "BorderPreset", p.id)
        if (p.custom) {
            // Carry the current palette endpoint into the custom colour editor.
            if (g(rc, "ActiveOutlineColor2UsePalette", false)) s(rc, "OutlineColor2", root.activeC2)
            s(rc, "ActiveOutlineColor2UsePalette", false)
            return
        }
        s(rc, "ActiveOutlineColor2UsePalette", !!p.theme)
        s(rc, "ActiveOutlineUsePalette", !!p.theme)
        s(rc, "ActiveOutlineUseCustom", !p.theme)
        s(rc, "InactiveOutlineUsePalette", !!p.theme)
        s(rc, "InactiveOutlineUseCustom", !p.theme)
        s(rc, "InactiveOutlineIsGradient", false)
        if (p.theme) {
            s(rc, "ActiveOutlinePalette", 12)   // Highlight
            s(rc, "InactiveOutlinePalette", 5)  // Mid
            s(rc, "OutlineIsGradient", !!kcm.get(own, "General", "ThemeBorderGradient", false))
            s(rc, "ActiveOutlineAlpha", 238)
            s(rc, "InactiveOutlineAlpha", 170)
            return
        }
        s(rc, "OutlineColor", Qt.color(p.a1))
        s(rc, "ActiveOutlineAlpha", p.alpha)
        s(rc, "OutlineIsGradient", !!p.a2)
        if (p.a2) {
            s(rc, "OutlineColor2", withAlpha(Qt.color(p.a2), p.alpha))
            s(rc, "OutlineGradientAngle", p.angle)
        }
        s(rc, "InactiveOutlineColor", Qt.color(p.i))
        s(rc, "InactiveOutlineAlpha", p.ialpha)
    }

    // The setup as built: theme-following border, 10px corners, current gaps.
    Connections {
        target: kcm
        function onDefaultsRequested() {
            s("Plugins", "ashlar_cursorfocusEnabled", false)
            setHoverFocus(false); s("Windows", "AutoRaise", false); s("Windows", "DelayFocusInterval", 300)
            s("Effect-ashlar_cursorfocus", "XPercent", 50); s("Effect-ashlar_cursorfocus", "YPercent", 50)
            s("Effect-ashlar_cursorfocus", "OnlyOutside", true)
            s(root.cf, "HoverSkipClasses", root.defaultHoverSkip)
            root.applyPreset(root.presets[0])
            kcm.set(own, "Theme", "BorderMode", "tuned"); kcm.set(own, "Theme", "Konsole", true)
            kcm.set(own, "Theme", "Editor", true); kcm.set(own, "Theme", "Wallpaper", true)
            kcm.set(own, "Theme", "Btop", true)
            s("Plugins", "ashlar-theme-pickerEnabled", true)
            s("Script-ashlar-theme-picker", "Style", "grid")
            s(rc, "OutlineThickness", 2); s(rc, "InactiveOutlineThickness", 2)
            s(rc, "AnimationDuration", 0)
            s(rc, "Size", 10); s(rc, "InactiveCornerRadius", 10)
            s(rc, "UseSquircleShape", false)
            s(rc, "DisableRoundTile", false); s(rc, "DisableOutlineTile", false)
            s(rc, "DisableRoundMaximize", true); s(rc, "DisableOutlineMaximize", true)
            s(tiler, "screenGapTop", 16); s(tiler, "screenGapBottom", 16)
            s(tiler, "screenGapLeft", 29); s(tiler, "screenGapRight", 29)
            s(tiler, "screenGapBetween", 5)
            root.applySmartGaps(1)
            s("Plugins", "ashlar-pin-windowEnabled", true); s("Script-ashlar-pin-window", "SizePercent", 60)
            s("Plugins", "ashlar-float-toolsEnabled", true); s("Script-ashlar-float-tools", "Sizes", "40,60,80")
            s("Plugins", "ashlar-zenEnabled", true); s("Script-ashlar-zen", "Scope", "session")
            s("Script-ashlar-zen", "Gaps", true); s("Script-ashlar-zen", "Gap", 0)
            s("Script-ashlar-zen", "Borders", true); s("Script-ashlar-zen", "Osd", false)
            s(tiler, "notificationDuration", 0)
            root.writeLayoutOrder(["spiral"].concat(root.layouts.map(l => l.key).filter(k => k !== "spiral")
                                                    .sort((a, b) => root.layoutByKey(a).def - root.layoutByKey(b).def)))
            s(pad, "OverlayPercent", 97); s(pad, "TileGap", 5); s(pad, "ResizeStep", 60); s(pad, "Layout", "dwindle")
            s("Plugins", "ashlar-desktop-memoryEnabled", true); s("Script-ashlar-desktop-memory", "RestoreMinutes", 3)
            s(dim, "BackgroundBrightness", 45); s(dim, "FadeDuration", 100)
            root.setRules(root.defaultRules)
            s("Plugins", "ashlar-launch-or-focusEnabled", true)
            root.lofDefaults.forEach((app, i) => s(lof, "App" + (i + 1), app))
            root.appPadDefaults.forEach((app, i) => {
                s(pad, "AppPad" + (i + 1), app); s(pad, "AppPad" + (i + 1) + "Percent", root.appPadSizeDefaults[i]) })
            s("Plugins", "ashlar-swallowEnabled", true); s(swallow, "Exceptions", ""); s(swallow, "Terminals", root.defaultTerminals)
            s("Plugins", "diminactiveEnabled", true); s("Effect-diminactive", "Strength", 20)
            s("Effect-diminactive", "DimByGroup", false); s("Effect-diminactive", "DimKeepAbove", false)
            s("Plugins", "ashlar-cheatsheetEnabled", true)
            s("Plugins", "ashlar-power-menuEnabled", true); s(root.pm, "Entries", root.powerDefaultEntries)
            s(root.pm, "Confirm", "countdown"); s(root.pm, "CountdownSeconds", 5); s(root.pm, "ShowHints", true)
            s("Script-ashlar-dynamic-desktops", "Dynamic", true); s("Script-ashlar-dynamic-desktops", "MinDesktops", 1)
            s(rc, "OutlineGradientSpeed", 0)
            s("Plugins", "ashlar-pipEnabled", true); s("Script-ashlar-pip", "Corner", "bottom-right")
            s("Script-ashlar-pip", "SizePercent", 25); s("Script-ashlar-pip", "Margin", 16)
            kcm.set("systemd", "", "ashlar-battery-saver.service", true)
            s("BatterySaver", "Animations", true); s("BatterySaver", "Blur", true)
            s("BatterySaver", "DimInactive", true); s("BatterySaver", "Corners", false); s("BatterySaver", "Notify", true)
            s("BatterySaver", "InactiveOpacity", true)
            s("Plugins", "ashlar_inactive_opacityEnabled", true); s(root.io, "Opacity", 90); s(root.io, "Mode", "alongside")
            s(root.io, "FadeDuration", 150); s(root.io, "KeepAboveOpaque", true); s(root.io, "ExcludeClasses", root.ioDefaultExclude)
        }
    }

    // ---- Effective colours, for the preview -------------------------------
    SystemPalette { id: sys; colorGroup: SystemPalette.Active }
    readonly property color activeC1: g(rc, "ActiveOutlineUsePalette", false)
        ? withAlpha(Kirigami.Theme.highlightColor, g(rc, "ActiveOutlineAlpha", 255))
        : withAlpha(g(rc, "OutlineColor", Qt.color("#33ccff")), g(rc, "ActiveOutlineAlpha", 255))
    readonly property color themeSecond: g(rc, "ActiveOutlinePalette2", 0) === 14 ? Kirigami.Theme.linkColor
        : g(rc, "ActiveOutlinePalette2", 0) === 10 ? sys.window : sys.windowText
    readonly property color activeC2: !g(rc, "OutlineIsGradient", false) ? activeC1
        : g(rc, "ActiveOutlineColor2UsePalette", false)
            ? withAlpha(themeSecond, g(rc, "ActiveOutlineAlpha", 255))
            : g(rc, "OutlineColor2", Qt.color("#00ff99"))
    readonly property color inactiveC: g(rc, "InactiveOutlineUsePalette", false)
        ? withAlpha(sys.mid, g(rc, "InactiveOutlineAlpha", 255))
        : withAlpha(g(rc, "InactiveOutlineColor", Qt.color("#595959")), g(rc, "InactiveOutlineAlpha", 255))

    // ---- Reusable rows ----------------------------------------------------
    component Spin: QQC2.SpinBox {
        property string file: "kwinrc"
        property string group
        property string key
        property int fallback
        property string unit: ""
        editable: true
        to: 999
        value: { kcm.revision; return kcm.get(file, group, key, fallback) }
        onValueModified: kcm.set(file, group, key, value)
        textFromValue: (v) => unit ? v + " " + unit : String(v)
        valueFromText: (t) => parseInt(t)
    }
    // Pick an installed app; stores its .desktop id. "(none)" stores "".
    component AppPicker: QQC2.ComboBox {
        id: picker
        property string group
        property string key
        property string fallback: ""
        readonly property string current: { kcm.revision; return String(kcm.get("kwinrc", group, key, fallback)) }
        Layout.preferredWidth: Kirigami.Units.gridUnit * 16
        textRole: "name"
        valueRole: "id"
        model: {
            const m = [{ id: "", name: i18n("(none)"), icon: "" }].concat(root.appList)
            if (current !== "" && !root.appList.some(a => a.id === current))
                m.push({ id: current, name: current, icon: "application-x-executable" })  // not installed
            return m
        }
        delegate: QQC2.ItemDelegate {
            required property var modelData
            required property int index
            width: ListView.view ? ListView.view.width : implicitWidth
            text: modelData.name
            icon.name: modelData.icon
            highlighted: picker.highlightedIndex === index
        }
        function sync() { currentIndex = Math.max(0, indexOfValue(current)) }
        onCurrentChanged: sync()
        onModelChanged: sync()
        Component.onCompleted: sync()
        onActivated: kcm.set("kwinrc", group, key, currentValue)
    }
    component Check: QQC2.CheckBox {
        property string group
        property string key
        property bool fallback
        property bool invert: false   // for the effect's "Disable…" keys
        checked: { kcm.revision; const v = !!kcm.get("kwinrc", group, key, fallback); return invert ? !v : v }
        onToggled: kcm.set("kwinrc", group, key, invert ? !checked : checked)
    }

    // ---- Tabs: one FormLayout each, built the first time it's shown ------
    ColumnLayout {
        spacing: 0
            Kirigami.InlineMessage {
                objectName: "backendError"
                Layout.fillWidth: true
                type: Kirigami.MessageType.Error
                visible: text !== ""
                text: kcm.errorText || root.listError
            }
        TabPage { tab: 0; objectName: "tab_tiling"; sourceComponent: tilingTab }
        TabPage { tab: 1; objectName: "tab_windows"; sourceComponent: windowsTab }
        TabPage { tab: 2; objectName: "tab_look"; sourceComponent: lookTab }
        TabPage { tab: 3; objectName: "tab_apps"; sourceComponent: appsTab }
        TabPage { tab: 4; objectName: "tab_desktops"; sourceComponent: desktopsTab }
        TabPage { tab: 5; objectName: "tab_system"; sourceComponent: systemTab }
    }

    // ================================ tab: tiling ================================
    Component {
        id: tilingTab
        Kirigami.FormLayout {
            // ================= Tiler =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Tiler") }

            QQC2.ComboBox {
                id: defaultLayoutBox
                Kirigami.FormData.label: i18n("Default layout:")
                model: root.layouts.map(l => l.name)
                currentIndex: root.layouts.findIndex(l => l.key === root.defaultKey)
                onActivated: (index) => root.setDefaultLayout(root.layouts[index].key)
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                text: root.layoutByKey(root.defaultKey).hint + ". " + i18n("Tiler changes reset desktops to this layout unless a per-desktop assignment overrides it.")
            }
            ColumnLayout {
                Kirigami.FormData.label: i18n("Cycle with Meta+\\:")
                Kirigami.FormData.labelAlignment: Qt.AlignTop
                spacing: 0
                Repeater {
                    model: root.layouts
                    QQC2.CheckBox {
                        required property var modelData
                        text: modelData.name
                        // The default can't be switched off; pick another default first.
                        enabled: modelData.key !== root.defaultKey
                        checked: root.enabledKeys.indexOf(modelData.key) !== -1
                        onToggled: root.setLayoutEnabled(modelData.key, checked)
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.text: modelData.hint
                    }
                }
            }

            QQC2.CheckBox {
                Kirigami.FormData.label: i18n("Notices:")
                text: i18n("Show the layout name when switching layouts")
                // Krohnkite has no on/off switch: a duration of 0 turns its notices off.
                checked: g(tiler, "notificationDuration", 1000) > 0
                onToggled: s(tiler, "notificationDuration", checked ? 1000 : 0)
            }

            // ================= Gaps =================
            Kirigami.Separator { objectName: "gapsSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Gaps") }

            Spin { Kirigami.FormData.label: i18n("Between windows:"); group: tiler; key: "screenGapBetween"; fallback: 0; to: 100; unit: "px" }
            RowLayout {
                Kirigami.FormData.label: i18n("Screen edges:")
                Spin { group: tiler; key: "screenGapLeft"; fallback: 0; to: 200; unit: "px" }
                QQC2.Label { text: i18n("left/right") }
                QQC2.ToolButton {
                    icon.name: "link"; checkable: true; checked: true; id: linkLR
                    QQC2.ToolTip.visible: hovered; QQC2.ToolTip.text: i18n("Keep left and right equal")
                }
            }
            Spin { visible: !linkLR.checked; Kirigami.FormData.label: i18n("Right edge:")
                   group: tiler; key: "screenGapRight"; fallback: 0; to: 200; unit: "px" }
            RowLayout {
                Spin { group: tiler; key: "screenGapTop"; fallback: 0; to: 200; unit: "px" }
                QQC2.Label { text: i18n("top/bottom") }
            }
            Connections {
                // Linked edges: mirror left→right and top→bottom.
                target: kcm
                function onRevisionChanged() {
                    if (linkLR.checked) {
                        const l = g(tiler, "screenGapLeft", 0)
                        if (g(tiler, "screenGapRight", 0) !== l) s(tiler, "screenGapRight", l)
                    }
                    const t = g(tiler, "screenGapTop", 0)
                    if (g(tiler, "screenGapBottom", 0) !== t) s(tiler, "screenGapBottom", t)
                }
            }

            Check {
                objectName: "smartGapsShortcut"
                Kirigami.FormData.label: i18n("Smart gaps shortcut:")
                text: { kcm.revision; return i18n("Enable toggle (%1)", kcm.shortcutText("kwin", "SmartGapsToggle") || "Meta+Shift+Z") }
                group: "Plugins"; key: "ashlar-smart-gapsEnabled"; fallback: false
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24; wrapMode: Text.Wrap
                color: Kirigami.Theme.disabledTextColor
                text: i18n("Toggles sole-window gaps only, without changing decoration. During Zen, the choice is saved for when Zen ends. Output gap overrides take precedence. Reload this page to refresh externally changed settings.")
            }
            QQC2.ComboBox {
                id: smartGaps; objectName: "smartGapsPreset"
                Kirigami.FormData.label: i18n("One tiled window:")
                property bool custom: false
                model: root.smartGapPresets.map(p => p.name).concat([i18n("Custom")])
                currentIndex: {
                    if (custom) return root.smartGapPresets.length
                    const n = root.smartGapPresets.findIndex(p => p.gaps === g(tiler, "soleWindowNoGaps", false)
                        && p.borders === g(tiler, "soleWindowNoBorders", false))
                    return n < 0 ? root.smartGapPresets.length : n
                }
                onActivated: index => { custom = index === root.smartGapPresets.length; root.applySmartGaps(index) }
            }
            Check { visible: smartGaps.currentIndex === root.smartGapPresets.length
                text: i18n("Remove outer gaps for the sole tiled window")
                group: tiler; key: "soleWindowNoGaps"; fallback: false }
            Check { visible: smartGaps.currentIndex === root.smartGapPresets.length
                text: i18n("Remove its window decoration")
                group: tiler; key: "soleWindowNoBorders"; fallback: false }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                text: i18n("Stock Krohnkite counts tiles per output and desktop. Normal gaps return with a second tile. The panel and rounded-corners focus outline are unchanged. Output-specific sole-window overrides still take precedence.")
                color: Kirigami.Theme.disabledTextColor
            }

            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Zen mode") }
            Check {
                objectName: "ashlar-zenEnabled"
                text: { kcm.revision; return i18n("Enable Zen mode (%1)", kcm.shortcutText("kwin", "ZenToggle") || "Meta+Z") }
                group: "Plugins"; key: "ashlar-zenEnabled"; fallback: true
            }
            QQC2.ComboBox {
                objectName: "zenScope"
                Layout.preferredWidth: Kirigami.Units.gridUnit * 20
                Kirigami.FormData.label: i18n("Scope:")
                model: [i18n("Whole session (default)"), i18n("Only the current desktop")]
                currentIndex: g("Script-ashlar-zen", "Scope", "session") === "desktop" ? 1 : 0
                onActivated: index => s("Script-ashlar-zen", "Scope", index === 1 ? "desktop" : "session")
            }
            QQC2.ComboBox {
                id: zenPreset; objectName: "zenPreset"
                Layout.preferredWidth: Kirigami.Units.gridUnit * 20
                Kirigami.FormData.label: i18n("When Zen is on:")
                property bool custom: false
                readonly property var presets: [
                    {name: i18n("No gaps or borders (default)"), gaps: true, borders: true},
                    {name: i18n("No gaps, keep borders"), gaps: true, borders: false},
                    {name: i18n("No borders, keep gaps"), gaps: false, borders: true}]
                model: presets.map(p => p.name).concat([i18n("Custom")])
                currentIndex: {
                    if (custom || g("Script-ashlar-zen", "Gap", 0) !== 0) return presets.length
                    const n = presets.findIndex(p => p.gaps === g("Script-ashlar-zen", "Gaps", true)
                        && p.borders === g("Script-ashlar-zen", "Borders", true))
                    return n < 0 ? presets.length : n
                }
                onActivated: index => {
                    custom = index === presets.length
                    if (!custom) {
                        s("Script-ashlar-zen", "Gaps", presets[index].gaps)
                        s("Script-ashlar-zen", "Borders", presets[index].borders)
                        s("Script-ashlar-zen", "Gap", 0)
                    }
                }
            }
            Check { visible: zenPreset.currentIndex === zenPreset.presets.length
                text: i18n("Override gaps while Zen is on")
                group: "Script-ashlar-zen"; key: "Gaps"; fallback: true }
            Spin { visible: zenPreset.currentIndex === zenPreset.presets.length && g("Script-ashlar-zen", "Gaps", true)
                Kirigami.FormData.label: i18n("Zen gap size:")
                group: "Script-ashlar-zen"; key: "Gap"; fallback: 0; to: 200; unit: "px" }
            Check { visible: zenPreset.currentIndex === zenPreset.presets.length
                text: i18n("Hide focus outline and rounded corners")
                group: "Script-ashlar-zen"; key: "Borders"; fallback: true }
            Check { text: i18n("Show an on-screen notice when toggled")
                group: "Script-ashlar-zen"; key: "Osd"; fallback: false }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                text: i18n("The same key restores prior values. The panel and dimming are unchanged. Zen resets at login; changing scope turns it off. Krohnkite gap changes reset layouts and manual float choices to their configured defaults. Per-desktop borders need the newly built effect loaded at your next login. Desktop names containing commas or colons cannot have per-desktop gap overrides.")
                color: Kirigami.Theme.disabledTextColor
            }

            Kirigami.Separator { objectName: "desktopLayoutsSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Default layout per desktop") }
            QQC2.ComboBox {
                objectName: "desktopLayoutPreset"
                Layout.preferredWidth: Kirigami.Units.gridUnit * 20
                Kirigami.FormData.label: i18n("Preset:")
                model: root.desktopLayoutPresets.map(p => p.name)
                onActivated: index => root.applyDesktopLayoutPreset(index)
            }
            RowLayout {
                Kirigami.FormData.label: i18n("Desktop:")
                QQC2.SpinBox { id: layoutDesktopNumber; from: 1; to: 20; value: 1 }
                QQC2.TextField {
                    id: layoutDesktopName; objectName: "layoutDesktopName"
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 15
                    text: root.desktopName(layoutDesktopNumber.value)
                    placeholderText: i18n("Exact desktop name")
                }
            }
            RowLayout {
                Kirigami.FormData.label: i18n("Assignment:")
                QQC2.ComboBox {
                    id: desktopLayoutChoice
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 20
                    model: [i18n("Inherit (remove this assignment)")].concat(root.layouts.map(l => l.name))
                }
                QQC2.Button {
                    text: i18n("Stage")
                    onClicked: root.assignDesktopLayout(layoutDesktopName.text, desktopLayoutChoice.currentIndex ? root.layouts[desktopLayoutChoice.currentIndex - 1].key : "")
                }
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24; wrapMode: Text.Wrap
                visible: root.desktopLayoutError !== ""; color: Kirigami.Theme.negativeTextColor
                text: root.desktopLayoutError
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24; wrapMode: Text.Wrap
                text: String(g(tiler, "screenDefaultLayout", "")).split(",").filter(e => e.trim()).join("\n") || i18n("No assignments — use the global default.")
                font.family: "monospace"
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24; wrapMode: Text.Wrap
                color: Kirigami.Theme.disabledTextColor
                text: i18n("Nothing changes until you stage an assignment and Apply. Future dynamic desktops use Desktop N; assignments survive their removal/recreation with the same name. Stock Krohnkite matches names, not IDs: rename an assignment if its desktop is renamed. Duplicate names and names containing commas/colons are unsupported. Defaults apply at creation/login/reconfigure, not on every visit. Manual layout switching still works. Applying tiler settings resets transient layouts/floating choices; enabled layouts are required. Existing output/activity rules are preserved, below these all-output assignments.")
            }

            Kirigami.Separator { objectName: "fullscreenSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Fullscreen and splits") }
            Check {
                objectName: "fullscreenFillEnabled"
                Kirigami.FormData.label: i18n("Fullscreen:")
                text: { kcm.revision; return i18n("Fullscreen (%1) and fill the screen, keeping gaps and panel (%2)",
                    kcm.shortcutText("kwin", "FullscreenToggle") || i18n("no key"),
                    kcm.shortcutText("kwin", "FillToggle") || i18n("no key")) }
                group: "Plugins"; key: "ashlar-fullscreen-fillEnabled"; fallback: false
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                text: i18n("Fill keeps the window in its tile slot and sizes it to the whole work area without gaps (the panel stays); pressing it again puts it back in the exact tile. Both stay on across desktop switches. Scratchpad windows are left alone.")
                color: Kirigami.Theme.disabledTextColor
            }
            Check {
                id: splitsOn
                objectName: "dwindleSplitsEnabled"
                Kirigami.FormData.label: i18n("Dwindle splits:")
                text: { kcm.revision; return i18n("Choose where the next window opens (%1 / J / K / L: left, below, above, right)",
                    kcm.shortcutText("kwin", "PreselectLeft") || i18n("no key")) }
                group: "Plugins"; key: "ashlar-dwindle-splitsEnabled"; fallback: false
            }
            Check {
                objectName: "preselectOsd"
                enabled: splitsOn.checked
                text: i18n("Show the chosen side on screen")
                group: "Script-ashlar-dwindle-splits"; key: "PreselectOsd"; fallback: true
            }
            QQC2.Label {
                objectName: "toggleSplitKey"
                Kirigami.FormData.label: i18n("Toggle split:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                text: { kcm.revision; return i18n("%1 flips the focused window's split between side by side and stacked (Krohnkite's own Rotate Part). Both work in the BTree (dwindle) layout. A chosen side applies to the next window only.",
                    kcm.shortcutText("kwin", "KrohnkiteRotatePart") || i18n("No key")) }
                color: Kirigami.Theme.disabledTextColor
            }
        }
    }

    // ================================ tab: windows ================================
    Component {
        id: windowsTab
        Kirigami.FormLayout {
            // ================= Floating windows (kwin/float-tools) =================
            Kirigami.Separator { objectName: "floatingSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Floating windows") }
            Check {
                id: floatToolsOn
                objectName: "floatToolsEnabled"
                Kirigami.FormData.label: i18n("Keys:")
                text: { kcm.revision; return i18n("Centre (%1) and cycle sizes (%2, back %3)",
                    kcm.shortcutText("kwin", "FloatCenter") || i18n("no key"),
                    kcm.shortcutText("kwin", "FloatCycleSize") || i18n("no key"),
                    kcm.shortcutText("kwin", "FloatCycleSizeBack") || i18n("no key")) }
                group: "Plugins"; key: "ashlar-float-toolsEnabled"; fallback: true
            }
            RowLayout {
                Kirigami.FormData.label: i18n("Size presets:")
                enabled: floatToolsOn.checked
                QQC2.ComboBox {
                    id: floatSizes
                    objectName: "floatSizes"
                    property bool custom: false
                    // Add a preset by adding an entry; the last one is always Custom.
                    readonly property var presets: [
                        { name: i18n("Small / Medium / Large (40, 60, 80%)"), sizes: "40,60,80" },
                        { name: i18n("Two sizes (50, 80%)"), sizes: "50,80" },
                        { name: i18n("Fine steps (30–90%)"), sizes: "30,45,60,75,90" },
                        { name: i18n("Custom"), sizes: "" }
                    ]
                    readonly property string current: String(g("Script-ashlar-float-tools", "Sizes", "40,60,80")).replace(/\s+/g, "")
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 16
                    model: presets.map(p => p.name)
                    currentIndex: { const i = presets.findIndex(p => p.sizes === current); return custom || i < 0 ? presets.length - 1 : i }
                    onActivated: index => { custom = index === presets.length - 1; if (!custom) s("Script-ashlar-float-tools", "Sizes", presets[index].sizes) }
                }
                QQC2.TextField {
                    visible: floatSizes.currentIndex === floatSizes.presets.length - 1
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 10
                    placeholderText: i18n("e.g. 35,55,75,95")
                    text: g("Script-ashlar-float-tools", "Sizes", "40,60,80")
                    validator: RegularExpressionValidator { regularExpression: /[0-9, ]*/ }
                    onTextEdited: s("Script-ashlar-float-tools", "Sizes", text)
                    QQC2.ToolTip.visible: hovered
                    QQC2.ToolTip.text: i18n("Percent of the screen's work area, comma-separated, 10–100.")
                }
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                text: i18n("Centre moves the focused floating window to the middle of its screen without resizing it. Cycling resizes it to the next size, centred; it is not pinned. Tiled windows, scratchpads, video PiP, fullscreen and maximized windows are left alone (Meta+T floats a tile first).")
                color: Kirigami.Theme.disabledTextColor
            }
            // ---- Keyboard move/snap + resize mode (kwin/float-tools + effect ashlar_keymode) ----
            QQC2.Label {
                objectName: "keyboardMoveKeys"
                Kirigami.FormData.label: i18n("Move by keyboard:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                enabled: floatToolsOn.checked
                text: { kcm.revision; return i18n("Nudge with %1 (Shift: 4× step). Snap to halves with %2 / J / K / L and to corners with U / I / N / M.",
                    kcm.shortcutText("kwin", "FloatMoveLeft") ? i18n("Meta+Ctrl+Alt+arrows") : i18n("no key"),
                    kcm.shortcutText("kwin", "FloatSnapLeft") || i18n("no key")) }
            }
            RowLayout {
                Kirigami.FormData.label: i18n("Move step:")
                enabled: floatToolsOn.checked
                QQC2.ComboBox {
                    id: moveStep
                    objectName: "moveStep"
                    property bool custom: false
                    // Add a preset by adding an entry; the last one is always Custom.
                    readonly property var presets: [
                        { name: i18n("Fine (20 px)"), value: 20 }, { name: i18n("Normal (40 px)"), value: 40 },
                        { name: i18n("Coarse (80 px)"), value: 80 }, { name: i18n("Custom"), value: 0 }
                    ]
                    readonly property int current: Number(g("Script-ashlar-float-tools", "MoveStep", 40))
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 10
                    model: presets.map(p => p.name)
                    currentIndex: { const i = presets.findIndex(p => p.value === current); return custom || i < 0 ? presets.length - 1 : i }
                    onActivated: index => { custom = index === presets.length - 1; if (!custom) s("Script-ashlar-float-tools", "MoveStep", presets[index].value) }
                }
                Spin { visible: moveStep.currentIndex === moveStep.presets.length - 1; group: "Script-ashlar-float-tools"; key: "MoveStep"; fallback: 40; from: 1; to: 1000; unit: "px" }
            }
            Check {
                id: resizeModeOn
                objectName: "resizeModeEnabled"
                Kirigami.FormData.label: i18n("Resize mode:")
                enabled: floatToolsOn.checked
                text: { kcm.revision; return i18n("%1 enters it: arrows or H/J/K/L resize (Shift bigger, Alt moves); Esc, Enter or %1 again ends it",
                    kcm.shortcutText("kwin", "ResizeMode") || i18n("no key")) }
                group: "Plugins"; key: "ashlar_keymodeEnabled"; fallback: true
            }
            RowLayout {
                Kirigami.FormData.label: i18n("Resize step:")
                enabled: floatToolsOn.checked && resizeModeOn.checked
                QQC2.ComboBox {
                    id: resizeStep
                    objectName: "resizeStep"
                    property bool custom: false
                    readonly property var presets: [
                        { name: i18n("Fine (20 px)"), value: 20 }, { name: i18n("Normal (40 px)"), value: 40 },
                        { name: i18n("Coarse (80 px)"), value: 80 }, { name: i18n("Custom"), value: 0 }
                    ]
                    readonly property int current: Number(g("Script-ashlar-float-tools", "ResizeStep", 40))
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 10
                    model: presets.map(p => p.name)
                    currentIndex: { const i = presets.findIndex(p => p.value === current); return custom || i < 0 ? presets.length - 1 : i }
                    onActivated: index => { custom = index === presets.length - 1; if (!custom) s("Script-ashlar-float-tools", "ResizeStep", presets[index].value) }
                }
                Spin { visible: resizeStep.currentIndex === resizeStep.presets.length - 1; group: "Script-ashlar-float-tools"; key: "ResizeStep"; fallback: 40; from: 1; to: 1000; unit: "px" }
            }
            RowLayout {
                Kirigami.FormData.label: i18n("Ends after idle:")
                enabled: floatToolsOn.checked && resizeModeOn.checked
                QQC2.ComboBox {
                    id: resizeModeTimeout
                    objectName: "resizeModeTimeout"
                    property bool custom: false
                    readonly property var presets: [
                        { name: i18n("3 seconds"), value: 3 }, { name: i18n("5 seconds"), value: 5 },
                        { name: i18n("10 seconds"), value: 10 }, { name: i18n("Custom"), value: 0 }
                    ]
                    readonly property int current: Number(g("Script-ashlar-float-tools", "ResizeModeTimeout", 5))
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 10
                    model: presets.map(p => p.name)
                    currentIndex: { const i = presets.findIndex(p => p.value === current); return custom || i < 0 ? presets.length - 1 : i }
                    onActivated: index => { custom = index === presets.length - 1; if (!custom) s("Script-ashlar-float-tools", "ResizeModeTimeout", presets[index].value) }
                }
                Spin { visible: resizeModeTimeout.currentIndex === resizeModeTimeout.presets.length - 1; group: "Script-ashlar-float-tools"; key: "ResizeModeTimeout"; fallback: 5; from: 1; to: 60; unit: "s" }
            }
            Check {
                objectName: "resizeModeIndicator"
                enabled: floatToolsOn.checked && resizeModeOn.checked
                text: i18n("Show a small hint at the bottom of the screen while it is on")
                group: "Script-ashlar-float-tools"; key: "ResizeModeIndicator"; fallback: true
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                text: i18n("Floating windows are resized and moved directly and stay inside the screen's work area. Tiles resize through the tiler with its own step (Shift = 4 tiler steps); move and snap leave tiles alone (Meta+Shift+arrows swaps them). The mode also ends when focus or the desktop changes. Any other key ends it and is not typed.")
                color: Kirigami.Theme.disabledTextColor
            }

            // ================= Float memory (kwin/float-memory) =================
            Kirigami.Separator { objectName: "floatMemorySection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Float memory") }
            Check {
                id: floatMemOn
                objectName: "floatMemoryEnabled"
                Kirigami.FormData.label: i18n("Remember:")
                text: i18n("Open apps floating or tiled, the way you last had them")
                group: "Plugins"; key: "ashlar-float-memoryEnabled"; fallback: true
            }
            Check {
                objectName: "floatMemoryGeometry"
                enabled: floatMemOn.checked
                text: i18n("Also reopen floating apps at their last size and position")
                group: "Script-ashlar-float-memory"; key: "RememberGeometry"; fallback: true
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                font: Kirigami.Theme.smallFont
                text: { kcm.revision; return i18n("Per app. Only your own %1 or dragging counts. Per-app rules and float rules always win; dialogs, the scratchpad, pinned, picture-in-picture and fullscreen windows are never remembered.",
                    kcm.shortcutText("kwin", "KrohnkiteToggleFloat") || i18n("Toggle Float")) }
            }
            ColumnLayout {
                Kirigami.FormData.label: i18n("Floating apps:")
                enabled: floatMemOn.checked
                QQC2.Label {
                    visible: floatMemList.count === 0
                    text: i18n("None yet")
                }
                // A plain Column, not a Layout: Layouts crashed when the Repeater replaced
                // its delegates while shown (forget, Apply).
                Column {
                    spacing: Kirigami.Units.smallSpacing
                Repeater {
                    id: floatMemList
                    objectName: "floatMemoryList"
                    model: root.floatMemoryShown
                    delegate: RowLayout {
                        Kirigami.Icon { source: root.floatAppIcon(modelData); implicitWidth: Kirigami.Units.iconSizes.small; implicitHeight: implicitWidth }
                        QQC2.Label {
                            Layout.preferredWidth: Kirigami.Units.gridUnit * 16
                            elide: Text.ElideRight
                            text: i18n("%1 (%2×%3 at %4, %5)", root.floatAppName(modelData), modelData.w, modelData.h, modelData.x, modelData.y)
                        }
                        QQC2.Button {
                            text: i18n("Forget")
                            icon.name: "edit-delete-remove"
                            onClicked: root.forgetFloatApp(modelData.key)
                            QQC2.ToolTip.visible: hovered
                            QQC2.ToolTip.text: i18n("Opens tiled again from now on (after Apply)")
                        }
                    }
                }
                }
                QQC2.Button {
                    objectName: "floatMemoryForgetAll"
                    visible: floatMemList.count > 1
                    text: i18n("Forget all")
                    icon.name: "edit-clear-history"
                    onClicked: root.forgetAllFloatApps()
                }
            }

            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Pin any window") }
            Check {
                objectName: "pinWindowEnabled"
                text: { kcm.revision; return i18n("Enable pin / unpin (%1)", kcm.shortcutText("kwin", "PinWindow") || i18n("no shortcut assigned")) }
                group: "Plugins"; key: "ashlar-pin-windowEnabled"; fallback: true
            }
            RowLayout {
                Kirigami.FormData.label: i18n("Pinned tile size:")
                QQC2.ComboBox {
                    id: pinSize
                    property bool custom: false
                    readonly property var sizes: [40, 60, 80]
                    model: [i18n("Small"), i18n("Balanced"), i18n("Large"), i18n("Custom")]
                    currentIndex: custom ? 3 : (sizes.indexOf(g("Script-ashlar-pin-window", "SizePercent", 60)) < 0 ? 3 : sizes.indexOf(g("Script-ashlar-pin-window", "SizePercent", 60)))
                    onActivated: index => { custom = index === 3; if (!custom) s("Script-ashlar-pin-window", "SizePercent", sizes[index]) }
                }
                Spin { visible: pinSize.currentIndex === 3; group: "Script-ashlar-pin-window"; key: "SizePercent"; fallback: 60; from: 20; to: 100; unit: "%" }
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                text: i18n("Pins stay on top and on every desktop, visible in the taskbar. Unpin restores original desktops and flags; existing floating windows keep their size. Scratchpads and video PiP are left alone. Unpin before sending a window to a scratchpad.")
                color: Kirigami.Theme.disabledTextColor
            }

            // ================= Picture-in-picture =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Picture-in-picture") }
            Check {
                id: pipOn
                Kirigami.FormData.label: i18n("Video pop-outs:")
                text: i18n("Pin to a corner, on top, on every desktop")
                group: "Plugins"; key: "ashlar-pipEnabled"; fallback: true
            }
            QQC2.ComboBox {
                enabled: pipOn.checked
                Kirigami.FormData.label: i18n("Corner:")
                readonly property var keys: ["bottom-right", "bottom-left", "top-right", "top-left"]
                model: [i18n("Bottom right"), i18n("Bottom left"), i18n("Top right"), i18n("Top left")]
                currentIndex: Math.max(0, keys.indexOf(g("Script-ashlar-pip", "Corner", "bottom-right")))
                onActivated: (index) => s("Script-ashlar-pip", "Corner", keys[index])
            }
            Spin {
                enabled: pipOn.checked
                Kirigami.FormData.label: i18n("Size:")
                group: "Script-ashlar-pip"; key: "SizePercent"; fallback: 25; from: 10; to: 60; stepSize: 5; unit: i18n("% of screen width")
            }
            Spin {
                enabled: pipOn.checked
                Kirigami.FormData.label: i18n("Gap to the edge:")
                group: "Script-ashlar-pip"; key: "Margin"; fallback: 16; to: 200; unit: "px"
            }

            // ================= Focus and pointer =================
            Kirigami.Separator { objectName: "focusSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Focus and pointer") }
            QQC2.CheckBox {
                objectName: "cursorFocusEnabled"
                text: i18n("Cursor follows keyboard focus")
                checked: root.cursorFollows
                onToggled: root.setCursorFollows(checked)
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24; wrapMode: Text.Wrap
                text: i18n("When a keyboard shortcut (Meta+arrows, Meta+Tab, Alt+Tab, launch-or-focus…) moves focus, the pointer jumps into the new window. Mouse, click and hover focus never move it; neither does focus during a drag/resize, onto fullscreen windows, or while the screen is locked. Mouse input cancels a pending jump. Applies immediately.")
            }
            QQC2.ComboBox {
                id: cursorPreset
                objectName: "cursorPreset"
                Kirigami.FormData.label: i18n("Cursor destination:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                enabled: root.cursorFollows
                model: root.cursorPresets.map(p => p.name)
                currentIndex: root.cursorPresetIndex
                onActivated: (index) => root.setCursorPreset(index)
            }
            RowLayout {
                Kirigami.FormData.label: i18n("Position X / Y:")
                enabled: root.cursorFollows // editing = Custom
                Spin { group: "Effect-ashlar_cursorfocus"; key: "XPercent"; fallback: 50; from: 10; to: 90; unit: "%" }
                Spin { group: "Effect-ashlar_cursorfocus"; key: "YPercent"; fallback: 50; from: 10; to: 90; unit: "%" }
                Check {
                    text: i18n("Only if outside")
                    group: "Effect-ashlar_cursorfocus"; key: "OnlyOutside"; fallback: true
                }
            }
            QQC2.CheckBox {
                objectName: "hoverFocusEnabled"
                text: i18n("Focus follows mouse hover")
                checked: root.hoverOn
                onToggled: root.setHoverFocus(checked)
            }
            QQC2.CheckBox {
                objectName: "popupAwareHover"
                text: i18n("Keep popups open (popup-aware hover)")
                checked: root.popupAware
                enabled: root.hoverOn
                onToggled: root.setPopupAware(checked)
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24; wrapMode: Text.Wrap
                text: root.popupAware
                    ? i18n("Hovering a window focuses it after the delay, but only when the pointer really moves into it: windows that retile, open or move under a still pointer and cursor jumps never take focus. While a menu or dropdown is open, or the start menu, a panel popup, KRunner, the clipboard popup, a dialog of the focused app or one of the apps below has focus, hover focus waits so the popup stays open; the first pointer movement after it closes focuses the window under the pointer. Never focuses the desktop, the panel, notifications or hidden scratchpads; hover stays inside an open scratchpad, and a fullscreen window keeps focus. Without the plugin (e.g. right after a KWin update, before the next login) KDE's own focus follows mouse takes over. Current native policy: %1", g("Windows", "FocusPolicy", "ClickToFocus"))
                    : i18n("Uses KDE's native Focus Follows Mouse policy, independently of cursor movement. Popups such as the start menu, panel popups and menus close when the pointer crosses another window. Enabling starts with hover raising off; click-to-raise is unchanged. Current native policy: %1", g("Windows", "FocusPolicy", "ClickToFocus"))
            }
            QQC2.TextField {
                objectName: "hoverSkipClasses"
                Kirigami.FormData.label: i18n("Popup apps:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                Layout.maximumWidth: Kirigami.Units.gridUnit * 24
                enabled: root.hoverOn && root.popupAware
                text: g(root.cf, "HoverSkipClasses", root.defaultHoverSkip)
                placeholderText: i18n("Window classes, comma separated")
                onTextEdited: s(root.cf, "HoverSkipClasses", text)
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: i18n("Window class or resource name, comma separated, case-insensitive. Default: %1 (KRunner, and the cheat sheet, power menu and setup picker). Menus, Plasma popups and dialogs are recognised without being listed.", root.defaultHoverSkip)
            }
            QQC2.Button {
                Kirigami.FormData.label: " "
                text: i18n("Reset app list")
                icon.name: "edit-undo"
                enabled: root.hoverOn && root.popupAware && g(root.cf, "HoverSkipClasses", root.defaultHoverSkip) !== root.defaultHoverSkip
                onClicked: s(root.cf, "HoverSkipClasses", root.defaultHoverSkip)
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24; wrapMode: Text.Wrap
                enabled: root.hoverOn && root.popupAware
                text: i18n("Hover focus also waits while one of these apps has focus (window class or name, comma separated). Menus, Plasma popups and dialogs are recognised without being listed.")
            }
            Spin {
                Kirigami.FormData.label: i18n("Hover focus delay:")
                group: "Windows"; key: "DelayFocusInterval"; fallback: 300; from: 0; to: 2000; stepSize: 50; unit: "ms"
                enabled: root.hoverOn
            }
            Check {
                text: i18n("Also raise windows on hover (separate opt-in)")
                group: "Windows"; key: "AutoRaise"; fallback: false
                enabled: root.hoverOn
            }
            Spin {
                Kirigami.FormData.label: i18n("Hover raise delay:")
                group: "Windows"; key: "AutoRaiseInterval"; fallback: 750; from: 0; to: 3000; stepSize: 50; unit: "ms"
                enabled: g("Windows", "AutoRaise", false) && root.hoverOn
            }

            // ================= Per-app rules =================
            Kirigami.Separator { id: appRulesSection; objectName: "appRulesSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Per-app rules") }
            ColumnLayout {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 28
                Column {   // plain Column: the list is replaced while shown (see Float memory)
                    Layout.fillWidth: true
                    Repeater {
                        model: root.appRules
                        RowLayout {
                            required property var modelData
                            required property int index
                            width: parent ? parent.width : 0
                            QQC2.Label { Layout.fillWidth: true; text: modelData.name || modelData.cls; elide: Text.ElideRight }
                            QQC2.Button { text: i18n("Edit"); onClicked: root.editRule(index) }
                            QQC2.Button { text: i18n("Remove"); onClicked: root.removeRule(index) }
                        }
                    }
                }
                QQC2.Button { objectName: "addAppRule"; text: i18n("Add app rule…"); enabled: root.listError === ""; onClicked: root.editRule(-1) }
                QQC2.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; text: i18n("Rules apply to newly opened main windows. Add or update a rule below, then press Apply."); color: Kirigami.Theme.disabledTextColor }
            }
            ColumnLayout {
                objectName: "appRuleEditor"
                visible: root.editingRule !== -2
                Layout.preferredWidth: Kirigami.Units.gridUnit * 28
                QQC2.ComboBox {
                    Layout.fillWidth: true
                    model: [{name: i18n("Custom window class"), id: "", cls: ""}].concat(root.appList)
                    textRole: "name"
                    currentIndex: Math.max(0, model.findIndex(a => a.id === root.ruleDraft.app))
                    onActivated: {
                        const app = model[currentIndex]
                        root.draftSet("app", app.id)
                        if (app.id) { root.draftSet("cls", app.cls || app.id); root.draftSet("name", app.name) }
                    }
                }
                QQC2.TextField { Layout.fillWidth: true; placeholderText: i18n("Rule name"); text: root.ruleDraft.name; onTextEdited: root.draftSet("name", text) }
                QQC2.TextField { objectName: "ruleClass"; Layout.fillWidth: true; placeholderText: i18n("Exact window class (editable)"); text: root.ruleDraft.cls; onTextEdited: root.draftSet("cls", text) }
                QQC2.ComboBox { Layout.fillWidth: true; model: [i18n("Always float"), i18n("On a desktop"), i18n("In a scratchpad"), i18n("Custom")]; currentIndex: root.rulePreset; onActivated: root.chooseRulePreset(currentIndex) }
                QQC2.CheckBox { text: i18n("Rule enabled"); checked: root.ruleDraft.enabled; onToggled: root.draftSet("enabled", checked) }
                RowLayout {
                    QQC2.Label { text: i18n("Desktop:") }
                    QQC2.ComboBox { enabled: root.ruleDraft.pad === "none"; model: [i18n("Every desktop"), i18n("Current desktop"), "1", "2", "3", "4", "5", "6", "7", "8", "9"]; currentIndex: root.ruleDraft.desktop + 1; onActivated: root.draftSet("desktop", currentIndex - 1) }
                    QQC2.Label { text: i18n("Tiling:") }
                    QQC2.ComboBox { enabled: root.ruleDraft.pad === "none"; model: [i18n("Default"), i18n("Float"), i18n("Tile")]; currentIndex: ["default", "float", "tile"].indexOf(root.ruleDraft.tiling); onActivated: root.draftSet("tiling", ["default", "float", "tile"][currentIndex]) }
                }
                RowLayout {
                    QQC2.Label { text: i18n("Open:") }
                    QQC2.ComboBox { enabled: root.ruleDraft.pad === "none"; model: [i18n("Normally"), i18n("Centered"), i18n("Maximized")]; currentIndex: ["default", "centered", "maximized"].indexOf(root.ruleDraft.open); onActivated: root.draftSet("open", ["default", "centered", "maximized"][currentIndex]) }
                    QQC2.SpinBox { enabled: root.ruleDraft.open === "centered" && root.ruleDraft.pad === "none"; from: 20; to: 100; stepSize: 5; value: root.ruleDraft.sizePercent; onValueModified: root.draftSet("sizePercent", value) }
                    QQC2.Label { text: i18n("% of screen") }
                }
                RowLayout {
                    QQC2.Label { text: i18n("Scratchpad:") }
                    QQC2.ComboBox { model: [i18n("None"), i18n("Main pad"), i18n("App's own pad")]; currentIndex: ["none", "main", "own"].indexOf(root.ruleDraft.pad); onActivated: root.draftSet("pad", ["none", "main", "own"][currentIndex]) }
                }
                QQC2.CheckBox { text: i18n("Always on top (also floats)"); checked: root.ruleDraft.above; onToggled: root.draftSet("above", checked) }
                QQC2.CheckBox { text: i18n("Hide title bar"); checked: root.ruleDraft.noTitleBar; onToggled: root.draftSet("noTitleBar", checked) }
                QQC2.CheckBox { text: i18n("Exclude from rounded corners and focus border"); checked: root.ruleDraft.noFocusBorder; onToggled: root.draftSet("noFocusBorder", checked) }
                RowLayout {
                    QQC2.Label { text: i18n("Opacity: focused") }
                    QQC2.SpinBox { from: 10; to: 100; value: root.ruleDraft.opacityActive; onValueModified: root.draftSet("opacityActive", value) }
                    QQC2.Label { text: i18n("other") }
                    QQC2.SpinBox { from: 10; to: 100; value: root.ruleDraft.opacityInactive; onValueModified: root.draftSet("opacityInactive", value) }
                    QQC2.Label { text: "%" }
                }
                Kirigami.InlineMessage { Layout.fillWidth: true; visible: root.editorError !== ""; text: root.editorError; type: Kirigami.MessageType.Error }
                RowLayout {
                    QQC2.Button { text: root.editingRule >= 0 ? i18n("Update rule") : i18n("Add rule"); onClicked: root.stageRule() }
                    QQC2.Button { text: i18n("Cancel edit"); onClicked: root.editingRule = -2 }
                }
            }

            // ================= Window rules =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Window rules") }

            QQC2.ScrollView {
                Kirigami.FormData.label: i18n("Always float:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                Layout.preferredHeight: Kirigami.Units.gridUnit * 8
                QQC2.TextArea {
                    id: rulesBox
                    font.family: "monospace"
                    wrapMode: TextEdit.NoWrap
                    // Not a binding: re-reading on every keystroke would move the cursor.
                    Component.onCompleted: text = kcm.get("kwinrc", root.tiler, "floatConfig", root.defaultRules)
                    Connections {
                        target: kcm
                        function onRevisionChanged() {
                            if (!rulesBox.activeFocus)
                                rulesBox.text = kcm.get("kwinrc", root.tiler, "floatConfig", root.defaultRules)
                        }
                    }
                    onTextChanged: if (activeFocus) root.setRules(text)
                }
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                text: i18n("One rule per line: <b>class:title:</b> — leave either part empty to match anything. "
                    + "Put the title in [brackets] to match part of it. Lines starting with # are notes. "
                    + "Floated windows also float on top of the scratchpad instead of tiling in it.")
            }
        }
    }

    // ================================ tab: look ================================
    Component {
        id: lookTab
        Kirigami.FormLayout {
            // ================= Theme =================
            Kirigami.Separator { objectName: "themeSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Theme") }

            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                text: i18n("KDE Global Themes. Picking one in Manage themes…, in System Settings or in the theme picker also themes the focus border, Konsole, btop and Kate/KWrite.")
            }
            RowLayout {
                objectName: "themeManageRow"
                Kirigami.FormData.label: i18n("Global Theme:")
                QQC2.Button {
                    objectName: "manageThemes"
                    icon.name: "preferences-desktop-theme-global"
                    text: i18n("Manage themes…")
                    onClicked: root.openThemeManager()
                }
                QQC2.Label {
                    objectName: "currentThemeName"
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 18
                    wrapMode: Text.WordWrap
                    text: i18n("In use: <b>%1</b>", root.themeEntry.name)
                }
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                text: i18n("Choose and apply themes, edit colours and wallpapers, folders, names, order, favourites, and which themes the picker shows. Saved at once, no Apply needed.")
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                color: Kirigami.Theme.disabledTextColor
                text: root.themeEntry.ours || root.themeEntry.ashlar
                    ? i18n("%1: tuned border, Konsole and Kate colours, and its wallpaper.", root.themeEntry.name)
                    : i18n("%1: border from its accent colours; Konsole and Kate use a matching or generated scheme. The wallpaper stays as it is.", root.themeEntry.name)
            }
            QQC2.ComboBox {
                id: themeBorder
                Kirigami.FormData.label: i18n("Border with the theme:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 14
                model: root.themeBorderModes
                textRole: "name"
                currentIndex: Math.max(0, root.themeBorderModes.findIndex(m => m.id === root.themeBorderMode))
                onActivated: (index) => kcm.set(own, "Theme", "BorderMode", root.themeBorderModes[index].id)
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                color: Kirigami.Theme.disabledTextColor
                text: root.themeBorderModes[Math.max(0, themeBorder.currentIndex)].hint
            }
            RowLayout {
                visible: root.themeBorderMode === "custom"
                Kirigami.FormData.label: i18n("Colours for %1:", root.themeEntry.name)
                KQC.ColorButton {
                    showAlphaChannel: true
                    color: root.themeColor("Active", root.activeC1)
                    onAccepted: (c) => kcm.set(own, root.themeBorderGroup, "Active", c)
                }
                QQC2.Label { visible: themeGradient.checked; text: "→" }
                KQC.ColorButton {
                    visible: themeGradient.checked
                    showAlphaChannel: true
                    color: root.themeColor("Active2", root.activeC2)
                    onAccepted: (c) => kcm.set(own, root.themeBorderGroup, "Active2", c)
                }
                QQC2.CheckBox {
                    id: themeGradient
                    text: i18n("Gradient")
                    checked: { kcm.revision; return String(kcm.get(own, root.themeBorderGroup, "Active2", "")) !== "" }
                    onToggled: kcm.set(own, root.themeBorderGroup, "Active2", checked ? root.activeC2 : "")
                }
                QQC2.Label { text: i18n("others:") }
                KQC.ColorButton {
                    showAlphaChannel: true
                    color: root.themeColor("Inactive", root.inactiveC)
                    onAccepted: (c) => kcm.set(own, root.themeBorderGroup, "Inactive", c)
                }
            }
            RowLayout {
                Kirigami.FormData.label: i18n("Also theme:")
                Repeater {
                    objectName: "themeExtras"
                    model: [{ key: "Konsole", name: i18n("Konsole") }, { key: "Btop", name: i18n("btop") },
                            { key: "Editor", name: i18n("Kate/KWrite") },
                            { key: "Wallpaper", name: i18n("Wallpaper (Ashlar-built themes)") }]
                    delegate: QQC2.CheckBox {
                        required property var modelData
                        objectName: "themeExtra_" + modelData.key
                        text: modelData.name
                        QQC2.ToolTip.visible: hovered && modelData.key === "Btop"
                        QQC2.ToolTip.text: i18n("Open btop windows switch colours at once; btop reads its theme from ~/.config/btop/btop.conf")
                        checked: { kcm.revision; return !!kcm.get(own, "Theme", modelData.key, true) }
                        onToggled: kcm.set(own, "Theme", modelData.key, checked)
                    }
                }
            }
            QQC2.CheckBox {
                Kirigami.FormData.label: i18n("Theme changes elsewhere:")
                text: i18n("Apply these extras when the Global Theme changes in System Settings")
                checked: { kcm.revision; return !!kcm.get("systemd", "", "ashlar-theme-extras.path", true) }
                onToggled: {
                    kcm.set("systemd", "", "ashlar-theme-extras.path", checked)
                    kcm.set("systemd", "", "ashlar-theme-extras.service", checked)
                }
            }
            // Theme picker (kwin/theme-picker): the key, and which themes it shows.
            RowLayout {
                objectName: "themePickerSection"
                Kirigami.FormData.label: i18n("Theme picker:")
                Check {
                    id: themePickerOn
                    objectName: "themePickerEnabled"
                    text: { kcm.revision; return i18n("Open a preview grid with %1", kcm.shortcutText("kwin", "ThemePicker") || i18n("(no key assigned)")) }
                    group: "Plugins"; key: "ashlar-theme-pickerEnabled"; fallback: true
                }
                QQC2.Button {
                    icon.name: "preferences-desktop-keyboard-shortcut"
                    text: i18n("Change Key…")
                    onClicked: kcm.openShortcuts()
                    QQC2.ToolTip.visible: hovered
                    QQC2.ToolTip.text: i18n("Search for \"Theme Picker\" in the shortcuts page")
                }
            }
            // Picker style: kwinrc [Script-ashlar-theme-picker] Style, read by the helper on every
            // open (no reload). Absent = grid. Staged until Apply like everything else.
            QQC2.ComboBox {
                id: pickerStyle
                objectName: "themePickerStyle"
                Kirigami.FormData.label: i18n("Picker style:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 11
                enabled: themePickerOn.checked
                readonly property var styles: ["grid", "list", "carousel", "blades"]
                model: [i18n("Grid"), i18n("List + preview"), i18n("Carousel"), i18n("Blades")]
                currentIndex: Math.max(0, styles.indexOf(String(g("Script-ashlar-theme-picker", "Style", "grid")).trim().toLowerCase()))
                onActivated: index => s("Script-ashlar-theme-picker", "Style", styles[index])
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: i18n("How the picker looks the next time it opens. The keys are the same in every style.")
            }
            QQC2.Label {
                objectName: "themePickerSummary"
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                color: root.pickerCount === 0 && themePickerOn.checked ? Kirigami.Theme.negativeTextColor
                                                                        : Kirigami.Theme.disabledTextColor
                text: root.pickerCount < 0 ? ""
                    : root.pickerCount === 0
                    ? i18n("The picker has no themes: switch some on in Manage themes….")
                    : i18np("Shows %1 theme; choose which in Manage themes…. Arrows or H J K L move, Enter or a click applies (with border, Konsole, btop and wallpaper), Esc closes.",
                            "Shows %1 themes; choose which in Manage themes…. Arrows or H J K L move, Enter or a click applies (with border, Konsole, btop and wallpaper), Esc closes.",
                            root.pickerCount)
            }

            // ================= Menu animation =================
            // kwinrc [Effect-ashlar_overlay_fade] (root.ma), staged until Apply; Apply reconfigures the effect.
            Kirigami.Separator { objectName: "menuAnimSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Menus") }
            QQC2.ComboBox {
                objectName: "menuAnimPreset"
                Kirigami.FormData.label: i18n("Menu animation:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 11
                model: root.menuAnimPresets.map(p => p.name)
                currentIndex: root.menuAnimIndex
                onActivated: index => root.setMenuAnimation(index)
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: i18n("How the theme picker, power menu, cheat sheet and setup picker open and close.")
            }
            QQC2.ComboBox {
                objectName: "menuAnimSpeed"
                Kirigami.FormData.label: i18n("Speed:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 11
                visible: !root.menuAnimCustom
                enabled: root.menuAnimPresets[root.menuAnimIndex].key !== "none"
                model: root.menuAnimSpeeds.map(p => p.name)
                currentIndex: root.menuSpeedIndex
                onActivated: index => root.setMenuSpeed(index)
            }
            Spin {
                objectName: "menuAnimDim"
                visible: root.menuAnimCustom
                Kirigami.FormData.label: i18n("Dim fade:")
                group: root.ma; key: "CustomDimDuration"; fallback: 150; to: 1000; stepSize: 10; unit: "ms"
            }
            QQC2.ComboBox {
                objectName: "menuAnimCardStyle"
                visible: root.menuAnimCustom
                Kirigami.FormData.label: i18n("Menu card:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 11
                model: root.menuCardStyles.map(p => p.name)
                currentIndex: { kcm.revision; return root.keyIndex(root.menuCardStyles, g(root.ma, "CustomCardStyle", "pop"), 1) }
                onActivated: index => s(root.ma, "CustomCardStyle", root.menuCardStyles[index].key)
            }
            Spin {
                objectName: "menuAnimCardDuration"
                visible: root.menuAnimCustom
                Kirigami.FormData.label: i18n("Card time:")
                group: root.ma; key: "CustomCardDuration"; fallback: 150; to: 1000; stepSize: 10; unit: "ms"
            }
            QQC2.ComboBox {
                objectName: "menuAnimEasing"
                visible: root.menuAnimCustom
                Kirigami.FormData.label: i18n("Curve:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 11
                model: root.menuEasings.map(p => p.name)
                currentIndex: { kcm.revision; const v = String(g(root.ma, "CustomEasing", "OutCubic")).trim()
                                const i = root.menuEasings.findIndex(e => e.key === v); return i >= 0 ? i : 0 }
                onActivated: index => s(root.ma, "CustomEasing", root.menuEasings[index].key)
            }
            RowLayout {
                QQC2.Button {
                    objectName: "menuAnimTry"
                    icon.name: "media-playback-start"
                    text: i18n("Try it")
                    enabled: !kcm.needsSave
                    onClicked: kcm.tryMenuAnimation()
                    QQC2.ToolTip.visible: hovered
                    QQC2.ToolTip.text: kcm.needsSave ? i18n("Apply first: the preview uses the applied settings")
                                                     : i18n("Opens the cheat sheet (Meta+/); Esc closes it")
                }
                QQC2.Label {
                    visible: kcm.needsSave
                    color: Kirigami.Theme.disabledTextColor
                    text: i18n("Apply first to try it")
                }
            }
            QQC2.Label {
                objectName: "menuAnimHint"
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                text: root.menuAnimPresets[root.menuAnimIndex].hint + " "
                    + (root.menuAnimSet ? "" : i18n("Timing as before (100 ms) until you change something here. "))
                    + i18n("Closing plays it backwards a little faster and never delays the chosen action. "
                         + "Plasma's animation speed and the battery saver (no animations) apply too.")
            }

            // ================= Focus border =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Focus border") }

            Canvas {
                id: preview
                Kirigami.FormData.label: i18n("Preview:")
                implicitWidth: Kirigami.Units.gridUnit * 18
                implicitHeight: Kirigami.Units.gridUnit * 7
                // FormLayout sizes items by their Layout hints, not implicit size.
                Layout.preferredWidth: implicitWidth
                Layout.preferredHeight: implicitHeight
                readonly property var deps: [root.activeC1, root.activeC2, root.inactiveC,
                    g(rc, "Size", 20), g(rc, "InactiveCornerRadius", 20),
                    g(rc, "OutlineThickness", 1), g(rc, "InactiveOutlineThickness", 1),
                    g(rc, "OutlineGradientAngle", 45)]
                onDepsChanged: requestPaint()

                function win(ctx, x, y, w, h, r, lw, stroke) {
                    r = Math.min(r, h / 2)
                    ctx.beginPath()
                    ctx.roundedRect(x + lw / 2, y + lw / 2, w - lw, h - lw, r, r)
                    ctx.fillStyle = Kirigami.Theme.backgroundColor
                    ctx.fill()
                    ctx.lineWidth = lw
                    ctx.strokeStyle = stroke
                    ctx.stroke()
                }
                onPaint: {
                    const ctx = getContext("2d")
                    ctx.reset()
                    const gap = 10, w = (width - gap) / 2, h = height
                    // inactive window on the right
                    win(ctx, w + gap, 0, w, h, g(rc, "InactiveCornerRadius", 20),
                        Math.max(1, g(rc, "InactiveOutlineThickness", 1)), root.inactiveC)
                    // focused window on the left, gradient along the angle
                    const a = g(rc, "OutlineGradientAngle", 45) * Math.PI / 180
                    const cx = w / 2, cy = h / 2, len = Math.max(w, h) / 2
                    const grad = ctx.createLinearGradient(cx - Math.cos(a) * len, cy + Math.sin(a) * len,
                                                          cx + Math.cos(a) * len, cy - Math.sin(a) * len)
                    grad.addColorStop(0, root.activeC1)
                    grad.addColorStop(1, root.activeC2)
                    win(ctx, 0, 0, w, h, g(rc, "Size", 20), Math.max(1, g(rc, "OutlineThickness", 1)), grad)
                }
            }

            QQC2.ComboBox {
                Kirigami.FormData.label: i18n("Style:")
                model: root.presets
                textRole: "name"
                currentIndex: Math.max(0, root.presets.findIndex(p => p.id === root.presetId))
                onActivated: (index) => root.applyPreset(root.presets[index])
            }

            QQC2.ComboBox {
                visible: root.presetId === "theme"
                Kirigami.FormData.label: i18n("Theme colours:")
                model: [i18n("One colour — accent"), i18n("Two colours — gradient")]
                currentIndex: g(rc, "OutlineIsGradient", false) ? 1 : 0
                onActivated: (index) => {
                    kcm.set(own, "General", "ThemeBorderGradient", index === 1)
                    s(rc, "OutlineIsGradient", index === 1)
                    s(rc, "ActiveOutlineColor2UsePalette", true)
                }
            }
            QQC2.ComboBox {
                visible: root.presetId === "theme" && g(rc, "OutlineIsGradient", false)
                Kirigami.FormData.label: i18n("Second theme colour:")
                readonly property var roles: [0, 14, 10]
                model: [i18n("Text"), i18n("Link"), i18n("Window background")]
                currentIndex: Math.max(0, roles.indexOf(g(rc, "ActiveOutlinePalette2", 0)))
                onActivated: (index) => s(rc, "ActiveOutlinePalette2", roles[index])
            }

            // ---- custom colour editors ----
            RowLayout {
                visible: root.isCustom
                Kirigami.FormData.label: i18n("Focused window:")
                KQC.ColorButton {
                    enabled: !g(rc, "ActiveOutlineUsePalette", false)
                    color: withAlpha(g(rc, "OutlineColor", Qt.color("#33ccff")), g(rc, "ActiveOutlineAlpha", 255))
                    onAccepted: (c) => { s(rc, "OutlineColor", opaque(c)); s(rc, "ActiveOutlineAlpha", Math.round(c.a * 255)) }
                }
                QQC2.Label { visible: g(rc, "OutlineIsGradient", false); text: "→" }
                KQC.ColorButton {
                    visible: g(rc, "OutlineIsGradient", false)
                    color: g(rc, "OutlineColor2", Qt.color("#00ff99"))
                    onAccepted: (c) => s(rc, "OutlineColor2", c)
                }
            }
            QQC2.CheckBox {
                visible: root.isCustom
                text: i18n("Start from the theme accent colour")
                checked: g(rc, "ActiveOutlineUsePalette", false)
                onToggled: {
                    s(rc, "ActiveOutlineUsePalette", checked); s(rc, "ActiveOutlineUseCustom", !checked)
                    if (checked) s(rc, "ActiveOutlinePalette", 12)
                }
            }
            RowLayout {
                visible: root.isCustom
                QQC2.CheckBox {
                    text: i18n("Gradient, angle:")
                    checked: g(rc, "OutlineIsGradient", false)
                    onToggled: s(rc, "OutlineIsGradient", checked)
                }
                Spin { group: rc; key: "OutlineGradientAngle"; fallback: 45; to: 359; unit: "°"
                       enabled: g(rc, "OutlineIsGradient", false) }
            }
            RowLayout {
                // Hyprland's animated border: the gradient turns around the focused window.
                Kirigami.FormData.label: i18n("Animate:")
                enabled: g(rc, "OutlineIsGradient", false)
                QQC2.ComboBox {
                    id: turnSpeed
                    readonly property var speeds: [0, 30, 90, 180]   // degrees per second; add a preset here
                    readonly property int current: g(rc, "OutlineGradientSpeed", 0)
                    model: [i18n("Off"), i18n("Slow turn"), i18n("Turn"), i18n("Fast turn"), i18n("Custom")]
                    currentIndex: speeds.indexOf(current) >= 0 ? speeds.indexOf(current) : speeds.length
                    onActivated: (index) => s(rc, "OutlineGradientSpeed", index < speeds.length ? speeds[index] : 60)
                }
                Spin {
                    visible: turnSpeed.currentIndex === turnSpeed.speeds.length
                    group: rc; key: "OutlineGradientSpeed"; fallback: 0; from: 1; to: 720; unit: i18n("°/s")
                }
                QQC2.Label {
                    visible: !g(rc, "OutlineIsGradient", false)
                    text: i18n("(needs a two-colour border)")
                    color: Kirigami.Theme.disabledTextColor
                }
            }
            RowLayout {
                visible: root.isCustom
                Kirigami.FormData.label: i18n("Other windows:")
                KQC.ColorButton {
                    enabled: !g(rc, "InactiveOutlineUsePalette", false)
                    color: withAlpha(g(rc, "InactiveOutlineColor", Qt.color("#595959")), g(rc, "InactiveOutlineAlpha", 255))
                    onAccepted: (c) => { s(rc, "InactiveOutlineColor", opaque(c)); s(rc, "InactiveOutlineAlpha", Math.round(c.a * 255)) }
                }
                QQC2.CheckBox {
                    text: i18n("Use theme colour")
                    checked: g(rc, "InactiveOutlineUsePalette", false)
                    onToggled: {
                        s(rc, "InactiveOutlineUsePalette", checked); s(rc, "InactiveOutlineUseCustom", !checked)
                        if (checked) s(rc, "InactiveOutlinePalette", 5)
                    }
                }
            }

            // ---- sizes ----
            RowLayout {
                Kirigami.FormData.label: i18n("Border size:")
                Spin { group: rc; key: "OutlineThickness"; fallback: 1; to: 10; unit: "px" }
                QQC2.Label { text: i18n("focused,") }
                Spin { group: rc; key: "InactiveOutlineThickness"; fallback: 1; to: 10; unit: "px" }
                QQC2.Label { text: i18n("others") }
            }
            Spin {
                Kirigami.FormData.label: i18n("Colour change on focus:")
                group: rc; key: "AnimationDuration"; fallback: 250; to: 2000; stepSize: 50; unit: "ms"
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: i18n("0 makes the border jump to the new window instantly.")
            }

            // ================= Rounding =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Rounding") }

            RowLayout {
                Kirigami.FormData.label: i18n("Corner radius:")
                Spin { group: rc; key: "Size"; fallback: 20; to: 50; unit: "px" }
                QQC2.Label { text: i18n("focused,") }
                Spin { group: rc; key: "InactiveCornerRadius"; fallback: 20; to: 50; unit: "px" }
                QQC2.Label { text: i18n("others") }
            }
            QQC2.ComboBox {
                id: shape
                Kirigami.FormData.label: i18n("Corner shape:")
                model: [i18n("Circular (like Hyprland)"), i18n("Squircle (smoother, like macOS)")]
                currentIndex: g(rc, "UseSquircleShape", true) ? 1 : 0
                onActivated: (index) => s(rc, "UseSquircleShape", index === 1)
            }
            QQC2.Slider {
                visible: shape.currentIndex === 1
                Kirigami.FormData.label: i18n("Squircle strength:")
                from: 0.1; to: 1.0; stepSize: 0.05
                value: g(rc, "Squircleness", 0.55)
                onMoved: s(rc, "Squircleness", Math.round(value * 100) / 100)
            }
            Check { Kirigami.FormData.label: i18n("Apply to:"); text: i18n("Tiled windows: round corners")
                    group: rc; key: "DisableRoundTile"; fallback: true; invert: true }
            Check { text: i18n("Tiled windows: border"); group: rc; key: "DisableOutlineTile"; fallback: true; invert: true }
            Check { text: i18n("Maximized windows: round corners"); group: rc; key: "DisableRoundMaximize"; fallback: true; invert: true }
            Check { text: i18n("Maximized windows: border"); group: rc; key: "DisableOutlineMaximize"; fallback: true; invert: true }

            // ================= Dim inactive windows =================
            Kirigami.Separator { objectName: "dimSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Dim inactive windows") }
            Check {
                id: dimOn
                Kirigami.FormData.label: i18n("Dim:")
                text: i18n("Darken windows that don't have focus (like Hyprland's dim_inactive)")
                group: "Plugins"; key: "diminactiveEnabled"; fallback: false
            }
            Spin {
                enabled: dimOn.checked
                Kirigami.FormData.label: i18n("Strength:")
                group: "Effect-diminactive"; key: "Strength"; fallback: 20; from: 5; to: 60; stepSize: 5; unit: "%"
            }
            Check {
                enabled: dimOn.checked
                text: i18n("Keep every window of the focused app bright")
                group: "Effect-diminactive"; key: "DimByGroup"; fallback: false
            }
            Check {
                enabled: dimOn.checked
                text: i18n("Also dim on-top windows (scratchpads, picture-in-picture)")
                group: "Effect-diminactive"; key: "DimKeepAbove"; fallback: false
            }

            // ================= Inactive transparency =================
            Kirigami.Separator { objectName: "transparencySection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Inactive transparency") }
            RowLayout {
                Kirigami.FormData.label: i18n("Transparency:")
                QQC2.ComboBox {
                    objectName: "transparencyPreset"
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 11
                    model: [i18n("Off")].concat(root.transparencyPresets.map(p => p.name)).concat([i18n("Custom")])
                    currentIndex: root.transparencyPresetIndex
                    onActivated: (index) => root.setTransparencyPreset(index)
                }
                QQC2.Slider {
                    id: ioSlider
                    objectName: "transparencyCustom"
                    visible: root.transparencyPresetIndex === root.transparencyPresets.length + 1
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 8
                    from: 30; to: 100; stepSize: 1; snapMode: QQC2.Slider.SnapAlways
                    value: g(root.io, "Opacity", 90)
                    onMoved: s(root.io, "Opacity", Math.round(value))
                }
                QQC2.Label {
                    visible: ioSlider.visible
                    text: i18n("%1% opaque", Math.round(ioSlider.value))
                }
            }
            QQC2.ComboBox {
                objectName: "transparencyMode"
                enabled: root.transparencyOn
                Kirigami.FormData.label: i18n("With dimming:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 11
                model: [i18n("Alongside dimming"), i18n("Instead of dimming")]
                currentIndex: root.transparencyInstead ? 1 : 0
                onActivated: (index) => root.setTransparencyMode(index === 1)
            }
            Spin {
                objectName: "transparencyFade"
                enabled: root.transparencyOn
                Kirigami.FormData.label: i18n("Fade:")
                group: root.io; key: "FadeDuration"; fallback: 150; to: 1000; stepSize: 25; unit: "ms"
            }
            Check {
                objectName: "transparencyKeepAbove"
                enabled: root.transparencyOn
                text: i18n("Keep pinned and always-on-top windows opaque")
                group: root.io; key: "KeepAboveOpaque"; fallback: true
            }
            QQC2.TextField {
                objectName: "transparencyExclude"
                enabled: root.transparencyOn
                Kirigami.FormData.label: i18n("Always opaque apps:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                text: g(root.io, "ExcludeClasses", root.ioDefaultExclude)
                placeholderText: i18n("Window classes, comma-separated, e.g. mpv,vlc")
                onTextEdited: s(root.io, "ExcludeClasses", text)
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                text: i18n("Unfocused windows turn slightly see-through, like Hyprland's inactive_opacity; the focused one stays opaque. "
                    + "Always opaque: fullscreen windows (games, video), picture-in-picture, scratchpads and app pads, panels, "
                    + "notifications, the cheat sheet and setup picker, and apps with their own opacity in Per-app rules. "
                    + "Browsers playing video can't be detected; add their class above if you want them opaque. "
                    + "Instead of dimming switches Dim inactive off; Alongside or Off switches it back on.")
            }
        }
    }

    // ================================ tab: apps ================================
    Component {
        id: appsTab
        Kirigami.FormLayout {
            // ================= Scratchpad =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Scratchpad (Meta+S)") }

            QQC2.ComboBox {
                Kirigami.FormData.label: i18n("Layout:")
                readonly property var keys: ["dwindle", "spiral"]
                model: [i18n("Dwindle (like Hyprland: a new window splits the focused one)"),
                        i18n("Spiral (each window takes a share of what's left)")]
                currentIndex: Math.max(0, keys.indexOf(g(pad, "Layout", "dwindle")))
                onActivated: (index) => s(pad, "Layout", keys[index])
            }
            Spin { Kirigami.FormData.label: i18n("Size:"); group: pad; key: "OverlayPercent"; fallback: 97; from: 50; to: 100; unit: i18n("% of screen") }
            Spin { Kirigami.FormData.label: i18n("Gap between windows:"); group: pad; key: "TileGap"; fallback: 5; to: 100; unit: "px" }
            Spin { Kirigami.FormData.label: i18n("Resize step:"); group: pad; key: "ResizeStep"; fallback: 60; from: 10; to: 400; stepSize: 10; unit: "px" }
            Spin { Kirigami.FormData.label: i18n("Background brightness:"); group: dim; key: "BackgroundBrightness"; fallback: 45; to: 100; stepSize: 5; unit: "%" }
            Spin { Kirigami.FormData.label: i18n("Fade:"); group: dim; key: "FadeDuration"; fallback: 100; to: 1000; stepSize: 25; unit: "ms" }

            // ================= App scratchpads =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("App scratchpads") }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                text: i18n("Each key pops one app up in the middle of the screen, over the dim, and hides it again. "
                    + "It starts the app if it isn't running and follows you to whichever desktop you're on.")
            }
            Repeater {
                model: 6
                delegate: RowLayout {
                    required property int index
                    Kirigami.FormData.label: root.keyLabel("ScratchpadApp" + (index + 1), index + 1)
                    AppPicker { group: pad; key: "AppPad" + (index + 1); fallback: root.appPadDefaults[index] }
                    Spin {
                        group: pad; key: "AppPad" + (index + 1) + "Percent"; fallback: root.appPadSizeDefaults[index]
                        from: 20; to: 100; stepSize: 5; unit: "%"
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.text: i18n("Size, as a share of the screen")
                    }
                }
            }

            // ================= Apps (launch or focus) =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("App keys") }
            Check {
                id: lofOn
                Kirigami.FormData.label: i18n("Launch or focus:")
                text: i18n("A key jumps to its app, starts it, or cycles its windows")
                group: "Plugins"; key: "ashlar-launch-or-focusEnabled"; fallback: true
            }
            Repeater {
                model: 8
                delegate: RowLayout {
                    required property int index
                    enabled: lofOn.checked
                    Kirigami.FormData.label: root.keyLabel("LaunchOrFocus" + (index + 1), index + 1)
                    AppPicker { group: lof; key: "App" + (index + 1); fallback: root.lofDefaults[index] }
                    QQC2.Label {
                        readonly property string newKey: { kcm.revision; return kcm.shortcutText("kwin", "LaunchNew" + (index + 1)) }
                        text: newKey !== "" ? i18n("new window: %1", newKey) : i18n("new window: no key")
                        color: Kirigami.Theme.disabledTextColor
                    }
                }
            }

            // ================= Terminal swallowing =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Terminal swallowing") }
            Check {
                id: swallowOn
                Kirigami.FormData.label: i18n("Swallowing:")
                text: i18n("An app started from a terminal takes the terminal's place until it closes")
                group: "Plugins"; key: "ashlar-swallowEnabled"; fallback: true
            }
            QQC2.TextField {
                enabled: swallowOn.checked
                Kirigami.FormData.label: i18n("Never swallow:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 20
                placeholderText: i18n("window classes, comma-separated, e.g. mpv")
                text: g(swallow, "Exceptions", "")
                onTextEdited: s(swallow, "Exceptions", text)
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: i18n("Apps that should open next to the terminal instead.")
            }
            QQC2.TextField {
                enabled: swallowOn.checked
                Kirigami.FormData.label: i18n("Terminals:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 20
                text: g(swallow, "Terminals", root.defaultTerminals)
                onTextEdited: s(swallow, "Terminals", text)
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: i18n("Window classes that count as terminals.")
            }

            Kirigami.Separator { objectName: "savedSetupsSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Saved setups — Meta+O") }
            ColumnLayout {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 28
                QQC2.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; text: i18n("Capture apps and their desktops, not documents, browser tabs or tile layouts. Desktop Memory must be enabled. Changes stay staged until Apply."); color: Kirigami.Theme.disabledTextColor }
                // Plain Column around Repeaters whose list is replaced while shown (see Float memory).
                Column {
                    Layout.fillWidth: true
                    Repeater {
                        model: root.savedSetups
                        ColumnLayout {
                            required property var modelData
                            required property int index
                            width: parent ? parent.width : 0
                            RowLayout {
                                QQC2.Label { Layout.fillWidth: true; text: modelData.name; elide: Text.ElideRight }
                                QQC2.Button { text: i18n("Load"); enabled: { kcm.revision; return kcm.canLoadSetup(modelData.name) } onClicked: kcm.loadSetup(modelData.name) }
                                QQC2.Button { text: i18n("Remove"); onClicked: root.removeSetup(index) }
                            }
                            QQC2.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; font: Kirigami.Theme.smallFont; color: Kirigami.Theme.disabledTextColor; text: (modelData.apps || []).map(a => a.app + " → " + a.desktop).join(" · ") }
                        }
                    }
                }
                RowLayout {
                    QQC2.TextField { id: setupName; objectName: "setupName"; Layout.fillWidth: true; placeholderText: i18n("Setup name, e.g. Work") }
                    QQC2.Button { text: i18n("Capture / replace"); enabled: setupName.text.trim() !== "" && root.listError === ""; onClicked: kcm.snapshotSetup(setupName.text) }
                }
                Kirigami.InlineMessage { Layout.fillWidth: true; visible: kcm.errorText !== ""; text: kcm.errorText; type: Kirigami.MessageType.Error }
            }
        }
    }

    // ================================ tab: desktops ================================
    Component {
        id: desktopsTab
        Kirigami.FormLayout {
            // ================= Desktops =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Desktops") }

            Check {
                objectName: "jumpLastWindowEnabled"
                Kirigami.FormData.label: i18n("Recent windows:")
                text: { kcm.revision; return i18n("Jump to last window (%1)", kcm.shortcutText("kwin", "JumpLastWindow") || i18n("no key")) }
                group: "Plugins"; key: "ashlar-jump-last-windowEnabled"; fallback: true
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24; wrapMode: Text.Wrap
                color: Kirigami.Theme.disabledTextColor
                text: i18n("Alternates recent normal app windows, restoring minimized ones and following their desktop. Scratchpads, pinned/skip-pager windows and other activities are excluded. Uncheck and Apply to stop the helper. Normal KDE Alt+Tab is independent and remains unchanged; this helper uses Meta+Tab.")
            }

            Check {
                id: dynDesk
                Kirigami.FormData.label: i18n("Dynamic:")
                text: i18n("Make desktops as you go, keep one empty desktop at the end")
                group: "Script-ashlar-dynamic-desktops"; key: "Dynamic"; fallback: true
            }
            Spin {
                enabled: dynDesk.checked
                Kirigami.FormData.label: i18n("Always keep at least:")
                group: "Script-ashlar-dynamic-desktops"; key: "MinDesktops"; fallback: 1; from: 1; to: 9; unit: i18n("desktops")
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                text: i18n("Meta+1 to 9 go to that desktop and make it if needed; add Shift to take the window along, "
                    + "Ctrl+Shift to send it. Empty desktops in the middle stay, so numbers never shift.")
            }

            Check {
                id: deskMemory
                Kirigami.FormData.label: i18n("After logging in:")
                text: i18n("Put windows back on the desktop they were on")
                group: "Plugins"; key: "ashlar-desktop-memoryEnabled"; fallback: false
            }
            Spin {
                enabled: deskMemory.checked
                Kirigami.FormData.label: i18n("For apps opened within:")
                group: "Script-ashlar-desktop-memory"; key: "RestoreMinutes"; fallback: 3; from: 1; to: 30
                unit: i18n("min")
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: i18n("Apps you open after this go to the desktop you're on, as usual.")
            }
            Check {
                id: reopenApps
                enabled: deskMemory.checked
                Kirigami.FormData.label: i18n("Missing apps:")
                text: i18n("Reopen apps that don't come back by themselves")
                group: "Script-ashlar-desktop-memory"; key: "Reopen"; fallback: true
            }
            Spin {
                enabled: deskMemory.checked && reopenApps.checked
                Kirigami.FormData.label: i18n("Wait before reopening:")
                group: "Script-ashlar-desktop-memory"; key: "ReopenAfterSeconds"; fallback: 20; from: 5; to: 120; stepSize: 5
                unit: i18n("s")
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: i18n("Gives apps that restore themselves, like Chromium, time to do it first.")
            }
            QQC2.TextField {
                enabled: deskMemory.checked && reopenApps.checked
                Kirigami.FormData.label: i18n("Never reopen:")
                Layout.preferredWidth: Kirigami.Units.gridUnit * 20
                placeholderText: i18n("app ids, comma-separated, e.g. org.kde.dolphin")
                text: g("Script-ashlar-desktop-memory", "ReopenSkip", "")
                onTextEdited: s("Script-ashlar-desktop-memory", "ReopenSkip", text)
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: i18n("Screenshots, dialogs and settings windows are never reopened anyway. * works as a wildcard.")
            }

            // ================= Shortcuts =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Keyboard") }

            Check {
                Kirigami.FormData.label: i18n("Cheat sheet:")
                text: i18n("Meta+/ shows every Meta shortcut (type to filter, flags clashes)")
                group: "Plugins"; key: "ashlar-cheatsheetEnabled"; fallback: true
            }
            QQC2.Button {
                Kirigami.FormData.label: i18n("Shortcuts:")
                icon.name: "preferences-desktop-keyboard-shortcut"
                text: i18n("Edit Keyboard Shortcuts… (Meta+K)")
                onClicked: kcm.openShortcuts()
            }
            KeybindBackup {
                objectName: "keybindBackup"
                Kirigami.FormData.label: i18n("Your keys:")
                Kirigami.FormData.labelAlignment: Qt.AlignTop   // next to the buttons, not the status below
                backend: QtObject {
                    readonly property bool busy: kcm.keybindsBusy
                    signal finished(var args, bool ok, string error, var result)
                    function run(args) { return kcm.keybinds(args) }
                    Component.onCompleted: kcm.keybindsFinished.connect(finished)
                }
            }

            // ================= Power menu (kwin/power-menu) =================
            Kirigami.Separator { objectName: "powerSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Power menu") }
            RowLayout {
                Kirigami.FormData.label: i18n("Key:")
                Check {
                    id: powerOn
                    objectName: "powerMenuEnabled"
                    text: { kcm.revision; return i18n("Open the power menu with %1", kcm.shortcutText("kwin", "PowerMenu") || i18n("(no key assigned)")) }
                    group: "Plugins"; key: "ashlar-power-menuEnabled"; fallback: true
                }
                QQC2.Button {
                    icon.name: "preferences-desktop-keyboard-shortcut"
                    text: i18n("Change Key…")
                    onClicked: kcm.openShortcuts()
                    QQC2.ToolTip.visible: hovered
                    QQC2.ToolTip.text: i18n("Search for \"Power Menu\" in the shortcuts page")
                }
            }
            ColumnLayout {
                Kirigami.FormData.label: i18n("Entries:")
                enabled: powerOn.checked
                spacing: 0
                Repeater {
                    objectName: "powerEntryList"
                    model: root.powerActions
                    delegate: QQC2.CheckBox {
                        required property var modelData
                        objectName: "powerEntry_" + modelData.id
                        text: modelData.maybe ? i18n("%1 (only if this computer supports it)", modelData.name) : modelData.name
                        checked: root.powerEntries.indexOf(modelData.id) >= 0
                        onToggled: root.setPowerEntry(modelData.id, checked)
                    }
                }
            }
            RowLayout {
                Kirigami.FormData.label: i18n("Log out, reboot, shut down:")
                enabled: powerOn.checked
                QQC2.ComboBox {
                    id: powerConfirm
                    objectName: "powerConfirm"
                    property bool custom: false
                    readonly property var presets: root.powerConfirmPresets
                    readonly property string style: String(g(root.pm, "Confirm", "countdown"))
                    readonly property int secs: Number(g(root.pm, "CountdownSeconds", 5))
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 16
                    model: presets.map(p => p.name)
                    currentIndex: {
                        if (custom) return presets.length - 1
                        const i = presets.findIndex(p => style === "confirm" ? p.confirm === "confirm"
                                                                           : p.confirm === "countdown" && p.seconds === secs)
                        return i < 0 ? presets.length - 1 : i
                    }
                    onActivated: index => {
                        const p = presets[index]
                        custom = p.seconds < 0
                        s(root.pm, "Confirm", p.confirm)
                        if (p.seconds > 0) s(root.pm, "CountdownSeconds", p.seconds)
                    }
                }
                Spin {
                    visible: powerConfirm.currentIndex === powerConfirm.presets.length - 1
                    group: root.pm; key: "CountdownSeconds"; fallback: 5; from: 1; to: 60; unit: i18n("s")
                }
            }
            Check {
                Kirigami.FormData.label: i18n("Key hints:")
                enabled: powerOn.checked
                text: i18n("Show the number and letter keys next to each entry")
                group: root.pm; key: "ShowHints"; fallback: true
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.WordWrap
                color: Kirigami.Theme.disabledTextColor
                text: i18n("Arrows, J/K or Tab move, Enter chooses, a number or the letter (L lock, S suspend, O log out, R reboot, F firmware, P power off) picks directly. Esc, a click outside, switching away or the key again closes it. Log out, reboot and shut down go through Plasma's session manager, so apps can save first; Lock and Suspend act at once.")
            }
        }
    }

    // ================================ tab: system ================================
    Component {
        id: systemTab
        Kirigami.FormLayout {
            // ================= Battery saver =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Battery saver") }
            QQC2.CheckBox {
                id: saverOn
                Kirigami.FormData.label: i18n("Automatic:")
                text: i18n("Lighter visuals while the power profile is Power Save")
                checked: { kcm.revision; return !!kcm.get("systemd", "", "ashlar-battery-saver.service", true) }
                onToggled: kcm.set("systemd", "", "ashlar-battery-saver.service", checked)
            }
            Check {
                enabled: saverOn.checked
                Kirigami.FormData.label: i18n("Turn off:")
                text: i18n("Animations")
                group: "BatterySaver"; key: "Animations"; fallback: true
            }
            Check { enabled: saverOn.checked; text: i18n("Blur"); group: "BatterySaver"; key: "Blur"; fallback: true }
            Check { enabled: saverOn.checked; text: i18n("Dimming of unfocused windows"); group: "BatterySaver"; key: "DimInactive"; fallback: true }
            Check { objectName: "saverTransparency"; enabled: saverOn.checked; text: i18n("Inactive-window transparency (it makes KWin blend what's behind)"); group: "BatterySaver"; key: "InactiveOpacity"; fallback: true }
            Check { enabled: saverOn.checked; text: i18n("Rounded corners and focus borders"); group: "BatterySaver"; key: "Corners"; fallback: false }
            Check {
                enabled: saverOn.checked
                Kirigami.FormData.label: i18n("Notify:")
                text: i18n("Show a notification when it switches")
                group: "BatterySaver"; key: "Notify"; fallback: true
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                text: i18n("Pick Power Save in the battery applet, or let Plasma switch to it when the battery runs low. "
                    + "Everything comes back when you leave Power Save. Changes here apply at the next switch.")
            }

            // ================= Background helpers =================
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Background helpers") }

            QQC2.CheckBox {
                objectName: "rebuildWatcher"
                Kirigami.FormData.label: i18n("KWin updates:")
                text: i18n("Rebuild the border and cursor plugins after each KWin update")
                checked: { kcm.revision; return !!kcm.get("systemd", "", "ashlar-rebuild.path", true) }
                onToggled: {
                    kcm.set("systemd", "", "ashlar-rebuild.path", checked)
                    kcm.set("systemd", "", "ashlar-rebuild.service", checked)
                }
            }

            QQC2.CheckBox {
                Kirigami.FormData.label: i18n("Krohnkite updates:")
                text: i18n("Check that Krohnkite still works with this setup after each update")
                checked: { kcm.revision; return !!kcm.get("systemd", "", "ashlar-krohnkite-guard.path", true) }
                onToggled: {
                    kcm.set("systemd", "", "ashlar-krohnkite-guard.path", checked)
                    kcm.set("systemd", "", "ashlar-krohnkite-guard.service", checked)
                }
            }
            QQC2.CheckBox {
                Kirigami.FormData.label: i18n("At login:")
                text: i18n("Keep new scratchpad apps from nudging the desktop behind it")
                checked: { kcm.revision; return !!kcm.get("systemd", "", "ashlar-login-order.service", true) }
                onToggled: kcm.set("systemd", "", "ashlar-login-order.service", checked)
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                text: i18n("None keeps anything running. The update checks run only when KWin's or Krohnkite's files change "
                    + "and at login (about 0.1 s of CPU, a rebuild about a minute); the login fix runs once per login (under 0.1 s).")
            }

            // ================= Health check =================
            // ashlar-doctor --json, run in the background when this tab is first shown
            // (or a moment after the page's first paint, for the tab badge); never at load.
            Kirigami.Separator { objectName: "healthSection"; Kirigami.FormData.isSection: true; Kirigami.FormData.label: i18n("Health check") }
            RowLayout {
                Kirigami.FormData.label: i18n("Status:")
                spacing: Kirigami.Units.smallSpacing
                Kirigami.Icon {
                    implicitWidth: Kirigami.Units.iconSizes.small; implicitHeight: implicitWidth
                    visible: !kcm.healthRunning
                    source: root.healthIcon(root.health.status)
                }
                QQC2.BusyIndicator { visible: kcm.healthRunning; running: visible
                    implicitWidth: Kirigami.Units.iconSizes.small; implicitHeight: implicitWidth }
                QQC2.Label { objectName: "healthSummary"; text: root.healthSummary }
                QQC2.Button {
                    objectName: "healthCheckButton"
                    icon.name: "view-refresh"
                    text: i18n("Check again")
                    enabled: !kcm.healthRunning
                    onClicked: kcm.runHealthCheck()
                }
            }
            QQC2.CheckBox {
                id: healthShowAll
                objectName: "healthShowAll"
                text: i18n("Show passing checks too")
                visible: (root.health.results || []).length > 0
                checked: root.healthShowAll
                onCheckedChanged: root.healthShowAll = checked
            }
            // A plain Column, not a Layout: the rows are replaced while shown (a check
            // finishing on this tab), and Layouts crashed on that (see Float memory).
            Column {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 28
                spacing: Kirigami.Units.smallSpacing
                visible: root.healthRows.length > 0
                Repeater {
                    objectName: "healthRepeater"
                    model: root.healthRows
                    delegate: RowLayout {
                        required property var modelData
                        width: parent ? parent.width : 0
                        spacing: Kirigami.Units.smallSpacing
                        Kirigami.Icon {
                            Layout.alignment: Qt.AlignTop
                            implicitWidth: Kirigami.Units.iconSizes.small; implicitHeight: implicitWidth
                            source: root.healthIcon(modelData.status)
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0
                            QQC2.Label {
                                Layout.fillWidth: true
                                wrapMode: Text.Wrap
                                text: "<b>" + modelData.area + "</b>  " + modelData.message
                            }
                            Kirigami.SelectableLabel {
                                Layout.fillWidth: true
                                visible: modelData.status !== "ok" && !!modelData.fix
                                wrapMode: Text.Wrap
                                font: Kirigami.Theme.smallFont
                                color: Kirigami.Theme.disabledTextColor
                                text: i18n("Fix: %1", modelData.fix || "")
                            }
                        }
                    }
                }
            }
            QQC2.Label {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 24
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                text: i18n("Checks every script, effect, plugin build, shortcut and helper service; read-only. "
                    + "Same as running ashlar-doctor in a terminal (ashlar-doctor --fix does the safe fixes). "
                    + "It also runs after KWin updates and notifies you about new problems.")
            }
        }
    }
}
