// Theme Manager view against a fake backend (no kcm, no real themes).
// QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input kcm/tests/tst_thememanager.qml
import QtQuick
import QtTest
import "../ui"

Item {
    id: suite
    width: 1500; height: 900

    QtObject {
        id: fake
        property var calls: []
        property bool busy: false
        property string pickerKey: "Meta+Ctrl+Shift+Space"
        property var library: ({})
        signal finished(var args, bool ok, string error, var result)
        function call(args) { calls = calls.concat([args]) }
        function reply(args, ok, error, result) { finished(args, ok, error || "", result || ({})) }
    }

    function th(id, name, extra) {
        const base = { id: id, name: name, kdeName: name, description: "", preview: "", previewUrl: "", ours: false,
                       family: "other", origin: "Third-party", ashlar: false, handTuned: false, system: false,
                       current: false, picker: false, inPicker: false, favourite: false, hidden: false,
                       folders: [], alias: "", canDelete: true, deleteBlock: "", colourKind: "third", snapshot: false }
        return Object.assign(base, extra || {})
    }
    function wall(extra) {
        return Object.assign({ own: false, path: "/w/x.jpg", still: "", video: false, name: "x.jpg", main: false, accent: "",
                               autoAccent: "", effectiveAccent: "", exists: true, image: "/w/x.jpg", thumbUrl: "" }, extra)
    }
    function walls() {
        return [wall({ own: true, path: "/w/lantern.jpg", name: "lantern.jpg", main: true }),
                wall({ path: "/w/red.png", name: "red.png", accent: "#3fa7c4", effectiveAccent: "#3fa7c4" }),
                wall({ path: "/w/clip.mp4", name: "clip.mp4", video: true, still: "/s/clip.jpg", image: "/s/clip.jpg",
                       accent: "auto", autoAccent: "#aa3355", effectiveAccent: "#aa3355" })]
    }
    function sample() {
        return {
            current: "w.mist", pickerCount: 2, unsorted: 1, aetherAvailable: true,
            folders: [{ id: "mine", name: "My themes", smart: "ours", picker: true, count: 2 },
                      { id: "aether", name: "Aether", smart: "aether", picker: false, count: 1 }],
            themes: [
                th("w.mist", "Mistwood", { ours: true, family: "ours", ashlar: true, handTuned: true, current: true, colourKind: "handTuned",
                                           picker: true, inPicker: true, favourite: true, folders: ["mine"],
                                           canDelete: false, deleteBlock: "It's the theme in use: switch to another one first." }),
                th("w.lantern", "Lantern", { ours: true, family: "ours", ashlar: true, picker: true, inPicker: true, folders: ["mine"],
                                             colourKind: "generated",
                                             wallpapers: suite.walls(), wallpaperIndex: 0, recolour: false, wallpaperTimer: 0,
                                             lockImage: "", lockImageUrl: "" }),
                th("a.hunt", "Aether Hunt", { family: "aether", ashlar: true, picker: true, inPicker: false, folders: ["aether"],
                                              colourKind: "generated" }),
                th("org.breeze", "Breeze", { system: true, canDelete: false, deleteBlock: "Installed with the system: it can only be hidden." }),
                th("x.hidden", "Old Theme", { hidden: true, folders: [] })
            ],
            trash: [{ trashId: "t1", id: "x.gone", name: "Gone Theme", time: "2026-11-09 10:00", previewUrl: "", aether: false }]
        }
    }

    // a colour-preview answer (themelib colour_preview) for the given keys
    function preview(keys, base, extra) {
        const term = ["#111111", "#cc3333", "#33cc66", "#cccc33", "#3366cc", "#cc33cc", "#33cccc", "#cccccc",
                      "#555555", "#ff5555", "#55ff88", "#ffff55", "#5588ff", "#ff55ff", "#55ffff", "#ffffff"]
        const k = Object.assign({ bg: null, fg: null, accent: "#e5a14b", secondary: null, tint: "normal", vivid: "normal", mode: "dark" }, keys)
        const b = Object.assign({ bg: null, fg: null, accent: "#e5a14b", secondary: null, tint: "normal", vivid: "normal", mode: "dark" }, base)
        const changed = ["bg", "fg", "accent", "secondary", "tint", "vivid"].filter(x => k[x] !== b[x])
        return Object.assign({
            id: "w.lantern", kind: "generated", keys: k, baseKeys: b, changed: changed, canSave: changed.length > 0,
            palette: { window: "#1c1f22", view: "#16191b", button: "#272b2f", header: "#141618", fg: "#e6e1d8",
                       fg_inactive: "#9a958c", accent: k.accent || "#e5a14b", accent_fg: "#1a1410", hover: "#f0b060",
                       link: "#f2c27e", visited: "#87a3b4", negative: "#e0605a", neutral: "#d8b060", positive: "#80c080",
                       term_bg: "#151719", term_fg: "#e6e1d8", term: term, mode: "dark",
                       border: { a1: "#f0b060", a2: "#87a3b4", i: "#3a3e42" } },
            lint: { ok: true, score: 97, level: "WARN", fails: 0, warns: 1,
                    items: [{ level: "PASS", message: "text on window contrast 12.0 >= 7", fix: "" },
                            { level: "WARN", message: "ANSI colours 1-6 distinct [(2, 6)] (fix: --vivid bold)", fix: "Set Vivid to Bold." }] },
            effective: { bg: "#1c1f22", fg: "#e6e1d8", accent: k.accent || "#e5a14b", secondary: "#87a3b4" },
            snapshot: false, aether: false
        }, extra || {})
    }

    Component { id: viewComp; ThemeManagerView { width: suite.width; height: suite.height; backend: fake } }

    TestCase {
        id: tc
        name: "ThemeManager"
        when: windowShown
        property var v: null

        property var opened: null            // the file dialog the view asked to open (never really opened)
        function init() {
            fake.calls = []
            fake.library = suite.sample()
            v = createTemporaryObject(viewComp, suite)
            verify(v)
            opened = null
            v.openDialog = (d) => { tc.opened = d }
            waitForRendering(v)
        }
        // Repeater delegates of an inline component aren't found by findChild: walk the visual tree.
        function deepFind(root, name) {
            if (!root) return null
            if (root.objectName === name) return root
            const kids = root.children || []
            for (let i = 0; i < kids.length; ++i) { const f = deepFind(kids[i], name); if (f) return f }
            return root.contentItem && root.contentItem !== root ? deepFind(root.contentItem, name) : null
        }
        function card(id) { return findChild(v, "card_" + id) }
        function lastCall() { return fake.calls[fake.calls.length - 1] }

        function test_lists_visible_themes_and_selects_the_first() {
            compare(v.shown.length, 4)                        // hidden one left out
            compare(v.shown[0].id, "w.mist")
            compare(v.selectedId, "w.mist")
            compare(findChild(v, "nameField").text, "Mistwood")
        }
        function test_views_filter() {
            v.currentView = "hidden";      compare(v.shown.map(t => t.id), ["x.hidden"])
            v.currentView = "favourites";  compare(v.shown.map(t => t.id), ["w.mist"])
            v.currentView = "picker";      compare(v.shown.map(t => t.id), ["w.mist", "w.lantern"])
            v.currentView = "folder:aether"; compare(v.shown.map(t => t.id), ["a.hunt"])
            v.currentView = "unsorted";    compare(v.shown.map(t => t.id), ["org.breeze"])
            v.currentView = "trash";       compare(v.shown.map(t => t.trashId), ["t1"])
        }
        function test_search() {
            v.search = "breeze"
            compare(v.shown.map(t => t.id), ["org.breeze"])
            v.search = "w.lan"                             // ids match too
            compare(v.shown.map(t => t.id), ["w.lantern"])
        }
        function test_picker_checkbox_on_a_card() {
            const box = findChild(v, "pick_org.breeze")
            verify(box)
            mouseClick(box)
            compare(lastCall(), ["set", "org.breeze", "picker", "1"])
        }
        function test_folder_off_is_explained_on_the_card() {
            compare(findChild(v, "pick_a.hunt").text, "Picker (folder off)")
        }
        function test_favourite_star() {
            mouseClick(findChild(v, "fav_w.lantern"))
            compare(lastCall(), ["set", "w.lantern", "favourite", "1"])
        }
        function test_rename_from_the_panel() {
            v.selectedId = "w.lantern"
            const f = findChild(v, "nameField")
            compare(f.text, "Lantern")
            f.forceActiveFocus(); f.selectAll()
            keyClick(Qt.Key_X); keyClick(Qt.Key_Return)
            compare(lastCall(), ["rename", "w.lantern", "x"])
        }
        function test_empty_name_on_ashlar_theme_is_refused_locally() {
            v.selectedId = "w.lantern"
            const f = findChild(v, "nameField")
            f.text = ""
            f.commit()
            compare(fake.calls.length, 0)
            compare(f.text, "Lantern")
        }
        function test_empty_name_on_third_party_resets_the_alias() {
            v.selectedId = "org.breeze"
            const f = findChild(v, "nameField")
            f.text = ""
            f.commit()
            compare(lastCall(), ["rename", "org.breeze", ""])
        }
        function test_reorder_math() {
            v.moveTo("org.breeze", "w.lantern")            // moving up: before the target
            compare(lastCall(), ["move", "org.breeze", "w.lantern"])
            v.moveTo("w.mist", "w.lantern")                // moving down: after the target
            compare(lastCall(), ["move", "w.mist", "a.hunt"])
            v.moveTo("w.lantern", "org.breeze")            // down past the end of the shown list
            compare(lastCall(), ["move", "w.lantern", "x.hidden"])
            v.step("a.hunt", -1)
            compare(lastCall(), ["move", "a.hunt", "w.lantern"])
            v.search = "a"                                 // no reordering of a filtered list
            const n = fake.calls.length
            v.moveTo("org.breeze", "w.lantern")
            compare(fake.calls.length, n)
        }
        function test_drag_a_card_onto_a_folder_tags_it() {
            const c = card("org.breeze"), row = findChild(v, "folder_mine")
            verify(c && row)
            const from = c.mapToItem(v, c.width / 2, c.height / 3)
            const to = row.mapToItem(v, row.width / 2, row.height / 2)
            mousePress(v, from.x, from.y)
            for (let i = 1; i <= 12; ++i)
                mouseMove(v, from.x + (to.x - from.x) * i / 12, from.y + (to.y - from.y) * i / 12)
            mouseRelease(v, to.x, to.y)
            compare(lastCall(), ["tag", "org.breeze", "mine", "1"])
        }
        function test_drag_a_card_onto_another_reorders() {
            const a = card("org.breeze"), b = card("w.lantern")
            const from = a.mapToItem(v, a.width / 2, a.height / 3)
            const to = b.mapToItem(v, b.width / 2, b.height / 3)
            mousePress(v, from.x, from.y)
            for (let i = 1; i <= 12; ++i)
                mouseMove(v, from.x + (to.x - from.x) * i / 12, from.y + (to.y - from.y) * i / 12)
            mouseRelease(v, to.x, to.y)
            compare(lastCall(), ["move", "org.breeze", "w.lantern"])
        }
        function test_folder_picker_toggle() {
            const box = findChild(v, "folderPicker_aether")
            verify(box)
            mouseClick(box)
            compare(lastCall(), ["folder-picker", "aether", "1"])
        }
        function test_new_folder() {
            const b = findChild(v, "newFolder")
            verify(b.visible && b.width > 0)
            mouseClick(b)
            const f = findChild(v, "newFolderField")
            verify(f.visible)
            f.text = "Hunt"
            f.accepted()
            compare(lastCall(), ["folder-add", "Hunt"])
            fake.reply(["folder-add", "Hunt"], true, "", { folder: "hunt" })
            compare(v.currentView, "folder:hunt")
        }
        function test_delete_is_blocked_with_a_reason() {
            v.selectedId = "org.breeze"
            verify(!findChild(v, "deleteButton").enabled)
            v.selectedId = "w.mist"
            verify(!findChild(v, "deleteButton").enabled)
        }
        function test_delete_aether_theme_asks_about_aethers_copy() {
            v.selectedId = "a.hunt"
            mouseClick(findChild(v, "deleteButton"))
            compare(lastCall(), ["aether-links", "a.hunt"])
            const dlg = findChild(v, "deleteDialog")
            tryVerify(() => dlg.opened)
            verify(!findChild(dlg, "deleteThemeOnly").enabled)       // wait for the lookup
            fake.reply(["aether-links", "a.hunt"], true, "", { links: { blueprints: [{ name: "Hunt" }], folders: [] } })
            verify(findChild(dlg, "deleteWithAether").visible)
            mouseClick(findChild(dlg, "deleteWithAether"))
            compare(lastCall(), ["delete", "a.hunt", "--aether"])
        }
        function test_delete_plain_theme() {
            v.selectedId = "w.lantern"
            mouseClick(findChild(v, "deleteButton"))
            const dlg = findChild(v, "deleteDialog")
            tryVerify(() => dlg.opened)
            verify(!findChild(dlg, "deleteWithAether").visible)
            mouseClick(findChild(dlg, "deleteThemeOnly"))
            compare(lastCall(), ["delete", "w.lantern"])
        }
        function test_trash_restore() {
            v.currentView = "trash"
            compare(v.selectedId, "t1")
            mouseClick(findChild(v, "restoreButton"))
            compare(lastCall(), ["restore", "t1"])
        }
        function test_use_and_duplicate_buttons() {
            v.selectedId = "w.mist"
            verify(!findChild(v, "useButton").enabled)          // already in use
            v.selectedId = "w.lantern"
            mouseClick(findChild(v, "useButton"))
            compare(lastCall(), ["apply", "w.lantern"])
            mouseClick(findChild(v, "duplicateButton"))
            compare(lastCall(), ["duplicate", "w.lantern"])
            fake.reply(["duplicate", "w.lantern"], true, "", { theme: "w.lantern-copy" })
            compare(v.selectedId, "w.lantern-copy")
        }
        function test_errors_are_shown() {
            fake.reply(["rename", "x"], false, "names can be at most 60 characters")
            const m = findChild(v, "errorMessage")
            verify(m.visible)
            compare(m.text, "names can be at most 60 characters")
        }
        function test_panel_folder_checkboxes() {
            v.selectedId = "w.lantern"
            const mine = findChild(v, "tag_mine"), aether = findChild(v, "tag_aether")
            verify(mine.checked && !aether.checked)
            compare(aether.text, "Aether (off in the picker)")
            mouseClick(aether)
            compare(lastCall(), ["tag", "w.lantern", "aether", "1"])
        }
        // ---------------------------------------------------------------- wallpapers (Phase 3)
        function lastSpec() {
            const c = lastCall()
            compare(c[0], "wallpapers-set")
            compare(c[1], "w.lantern")
            return JSON.parse(c[2])
        }
        function lantern() { v.selectedId = "w.lantern"; waitForRendering(v); return v.selected }
        function test_wallpaper_list_rows() {
            lantern()
            verify(findChild(v, "wallpaperPanel").visible)
            compare(findChild(v, "wallpaperRepeater").count, 3)
            verify(findChild(v, "wallpaper_2").visible)
            verify(!findChild(v, "wpEmpty").visible)
            v.selectedId = "org.breeze"                       // no wallpapers: explained
            verify(findChild(v, "wpEmpty").visible)
            compare(findChild(v, "wallpaperRepeater").count, 0)
            verify(findChild(v, "wpAdd").enabled)
        }
        function test_add_keeps_the_rest_and_selects_the_new_one() {
            const th = lantern()
            v.addWallpaper(th, "file:///home/k/Pictures/new%20pic.webm")
            const spec = lastSpec()
            compare(spec.wallpapers.length, 4)
            compare(spec.wallpapers[0], { own: true, main: true })
            compare(spec.wallpapers[1], { path: "/w/red.png", accent: "#3fa7c4" })
            compare(spec.wallpapers[2], { path: "/w/clip.mp4", accent: "auto", autoAccent: "#aa3355" })
            compare(spec.wallpapers[3], { path: "/home/k/Pictures/new pic.webm" })
            compare(spec.recolour, false); compare(spec.timer, 0); compare(spec.lockImage, "")
            compare(v.wpIndex, 3)
        }
        function test_adding_a_duplicate_is_refused() {
            const th = lantern()
            v.addWallpaper(th, "file:///w/red.png")
            compare(fake.calls.length, 0)
            verify(findChild(v, "errorMessage").visible)
            compare(v.wpIndex, 1)
        }
        function test_first_wallpaper_of_an_empty_theme_is_main() {
            v.selectedId = "org.breeze"
            v.addWallpaper(v.selected, "/p/a.jpg")
            compare(JSON.parse(lastCall()[2]).wallpapers, [{ path: "/p/a.jpg", main: true }])
        }
        function test_remove_main_hands_main_on() {
            lantern()
            mouseClick(findChild(v, "wallpaper_0"))
            mouseClick(findChild(v, "wpRemove"))
            const spec = lastSpec()
            compare(spec.wallpapers.map(w => w.path), ["/w/red.png", "/w/clip.mp4"])
            verify(spec.wallpapers[0].main)
        }
        function test_reorder_buttons() {
            lantern()
            verify(!findChild(v, "wpUp").enabled)              // first row selected
            mouseClick(findChild(v, "wallpaper_1"))
            compare(v.wpIndex, 1)
            mouseClick(findChild(v, "wpUp"))
            compare(lastSpec().wallpapers.map(w => w.own ? "own" : w.path), ["/w/red.png", "own", "/w/clip.mp4"])
            compare(v.wpIndex, 0)
            v.wpIndex = 1
            mouseClick(findChild(v, "wpDown"))
            compare(lastSpec().wallpapers.map(w => w.own ? "own" : w.path), ["own", "/w/clip.mp4", "/w/red.png"])
            v.wpIndex = 2
            verify(!findChild(v, "wpDown").enabled)
        }
        function test_mark_main() {
            lantern()
            verify(!findChild(v, "wpMain").enabled)            // already main
            mouseClick(findChild(v, "wallpaper_2"))
            mouseClick(findChild(v, "wpMain"))
            const spec = lastSpec()
            compare(spec.wallpapers.map(w => !!w.main), [false, false, true])
        }
        function test_accent_none_auto_custom() {
            lantern()
            v.wpIndex = 1
            const box = findChild(v, "wpAccent")
            compare(box.currentIndex, 2)                        // #3fa7c4 = custom
            compare(findChild(v, "wpCustomAccent").text, "#3fa7c4")
            box.activated(0)
            compare(lastSpec().wallpapers[1], { path: "/w/red.png" })
            box.activated(1)
            compare(lastSpec().wallpapers[1], { path: "/w/red.png", accent: "auto" })
            v.wpIndex = 0
            compare(box.currentIndex, 0)
            box.activated(2)                                    // custom: type a colour, then Enter
            const f = findChild(v, "wpCustomAccent")
            tryVerify(() => f.visible)
            const n = fake.calls.length
            f.text = "#11AA22"; f.accepted()
            compare(lastSpec().wallpapers[0], { own: true, main: true, accent: "#11aa22" })
            f.text = "red"; f.accepted()                        // refused locally
            compare(fake.calls.length, n + 1)
            verify(findChild(v, "errorMessage").visible)
        }
        function test_recolour_switch() {
            lantern()
            const sw = findChild(v, "wpRecolour")
            verify(!sw.checked)                                  // off by default
            mouseClick(sw)
            compare(lastSpec().recolour, true)
            compare(lastSpec().wallpapers.length, 3)
        }
        function test_timer_presets_and_custom() {
            lantern()
            const box = findChild(v, "wpTimer")
            compare(box.currentIndex, 0)                         // off by default
            compare(box.count, 6)                                // off, 5, 15, 30, 60, custom
            box.activated(2)
            compare(lastSpec().timer, 15)
            box.activated(5)
            const spin = findChild(v, "wpTimerCustom")
            tryVerify(() => spin.visible)
            spin.value = 7
            mouseClick(findChild(v, "wpTimerSet"))
            compare(lastSpec().timer, 7)
        }
        function test_lock_screen_back_to_following() {
            fake.library.themes[1].lockImage = "/p/lock.png"
            fake.library = Object.assign({}, fake.library)
            lantern()
            const box = findChild(v, "wpLock")
            compare(box.currentIndex, 1)
            box.activated(0)
            compare(lastSpec().lockImage, "")
        }
        function test_wallpaper_controls_wait_while_saving() {
            lantern()
            fake.busy = true
            verify(!findChild(v, "wpAdd").enabled)
            verify(!findChild(v, "wpRecolour").enabled)
            verify(!findChild(v, "wpTimer").enabled)
            fake.busy = false
            verify(findChild(v, "wpAdd").enabled)
        }

        // ---------------------------------------------------------------- colours (Phase 4)
        // scroll the edit panel so the control is on screen, then click it for real
        function click(name, parentItem) {
            const it = findChild(parentItem || v, name)
            verify(it, name)
            if (!parentItem) {
                const fl = findChild(v, "editScroll").contentItem
                const p = it.mapToItem(fl.contentItem, 0, 0)
                fl.contentY = Math.max(0, Math.min(p.y - 20, fl.contentHeight - fl.height))
                waitForRendering(v)
            }
            mouseClick(it)
        }
        function openLantern() {
            v.selectedId = "w.lantern"
            const b = findChild(v, "editColours")
            verify(b.visible && b.enabled)
            click("editColours")
            compare(lastCall(), ["colour-preview", "w.lantern", "{}"])
            fake.reply(["colour-preview", "w.lantern", "{}"], true, "", { preview: suite.preview() })
            verify(v.colourEditing)
        }
        function test_colour_editor_opens_and_seeds() {
            openLantern()
            compare(v.colourKeys.accent, "#e5a14b")
            compare(v.colourKeys.bg, null)
            verify(!("mode" in v.colourKeys))                       // mode follows the background
            const mock = findChild(v, "colourPreviewMock")
            tryVerify(() => mock.visible && mock.height > 50, 2000)
            compare(findChild(v, "colourLint").text, "WARN · 97/100")
            verify(!findChild(v, "colourSave").enabled)              // nothing changed yet
            compare(findChild(v, "colourSwatch_bg").key, null)
        }
        function test_colour_change_is_previewed_debounced_then_saved() {
            openLantern()
            const n = fake.calls.length
            v.setColourKey("accent", "#44aa55")
            v.setColourKey("tint", "soft")
            compare(fake.calls.length, n)                           // debounced
            tryVerify(() => fake.calls.length === n + 1, 2000)
            const sent = lastCall()
            compare(sent[0], "colour-preview")
            compare(JSON.parse(sent[2]), { bg: null, fg: null, accent: "#44aa55", secondary: null, tint: "soft", vivid: "normal" })
            verify(!findChild(v, "colourSave").enabled)              // waiting for the answer
            // an older answer is ignored
            fake.reply(["colour-preview", "w.lantern", "{\"old\":1}"], true, "", { preview: suite.preview({ accent: "#000000" }) })
            verify(v.colourWaiting)
            fake.reply(sent, true, "", { preview: suite.preview({ accent: "#44aa55", tint: "soft" }) })
            verify(!v.colourWaiting)
            compare(findChild(v, "colourPreviewMock").p.accent, "#44aa55")
            verify(findChild(v, "colourSave").enabled)
            click("colourSave")
            compare(lastCall(), ["colour-save", "w.lantern", sent[2]])
            fake.reply(lastCall(), true, "", { preview: suite.preview({ accent: "#44aa55", tint: "soft" },
                                                                         { accent: "#44aa55", tint: "soft" }) })
            verify(!v.colourDirty)
            verify(!findChild(v, "colourSave").enabled)
        }
        function test_lint_fail_blocks_save_and_shows_the_fix() {
            openLantern()
            v.setColourKey("bg", "#808080")
            tryVerify(() => lastCall()[0] === "colour-preview" && lastCall()[2] !== "{}", 2000)
            const fail = { ok: false, score: 76, level: "FAIL", fails: 1, warns: 0,
                           items: [{ level: "FAIL", message: "accent visible on window 1.4 >= 2.5", fix: "Pick a lighter or more colourful accent." }] }
            fake.reply(lastCall(), true, "", { preview: suite.preview({ bg: "#808080" }, {}, { lint: fail, canSave: false }) })
            verify(!findChild(v, "colourSave").enabled)
            verify(findChild(v, "colourSaveBlocked").visible)
            compare(findChild(v, "colourLint").text, "FAIL · 76/100")
            const items = findChild(v, "colourLintItems")
            compare(items.count, 1)
            verify(items.itemAt(0).text.indexOf("Pick a lighter or more colourful accent.") >= 0)
        }
        function test_revert_and_from_wallpaper() {
            openLantern()
            v.setColourKey("accent", "#44aa55")
            verify(v.colourDirty)
            click("colourDiscard")
            compare(v.colourKeys.accent, "#e5a14b")
            click("colourFromWallpaper")
            compare(v.colourKeys, { bg: null, fg: null, accent: null, secondary: null, tint: "normal", vivid: "normal" })
            findChild(v, "colourVivid").activated(2)
            compare(v.colourKeys.vivid, "bold")
            findChild(v, "colourTint").activated(0)
            compare(v.colourKeys.tint, "none")
        }
        function test_another_theme_drops_the_edits() {
            openLantern()
            v.setColourKey("accent", "#44aa55")
            v.selectedId = "org.breeze"
            verify(!v.colourEditing)
            compare(v.colourId, "")
        }
        function test_hand_tuned_asks_copy_or_in_place() {
            v.selectedId = "w.mist"
            click("editColours")
            const dlg = findChild(v, "colourChoiceDialog")
            tryVerify(() => dlg.opened)
            compare(fake.calls.length, 0)
            click("colourInPlaceChoice", dlg)
            compare(lastCall(), ["colour-preview", "w.mist", "{}"])
            verify(v.colourInPlace)
            fake.reply(lastCall(), true, "", { preview: suite.preview({}, {}, { id: "w.mist", kind: "handTuned" }) })
            v.setColourKey("accent", "#44aa55")
            tryVerify(() => lastCall()[2] !== "{}", 2000)
            fake.reply(lastCall(), true, "", { preview: suite.preview({ accent: "#44aa55" }, {}, { id: "w.mist", kind: "handTuned" }) })
            click("colourSave")
            const save = lastCall()
            compare(save[0], "colour-save")
            compare(save[3], "--in-place")
        }
        function test_hand_tuned_edit_a_copy() {
            v.selectedId = "w.mist"
            click("editColours")
            const dlg = findChild(v, "colourChoiceDialog")
            tryVerify(() => dlg.opened)
            click("colourCopyChoice", dlg)
            compare(lastCall(), ["colour-copy", "w.mist"])
            const lib = suite.sample()
            lib.themes.push(suite.th("w.mist-copy", "Mistwood (copy)", { ashlar: true, family: "ours", colourKind: "tuned", folders: ["mine"] }))
            fake.library = lib
            fake.reply(["colour-copy", "w.mist"], true, "", { theme: "w.mist-copy" })
            compare(v.selectedId, "w.mist-copy")
            compare(lastCall(), ["colour-preview", "w.mist-copy", "{}"])
            verify(!v.colourInPlace)
        }
        function test_third_party_offers_only_a_copy() {
            v.selectedId = "org.breeze"
            verify(!findChild(v, "editColours").visible)
            verify(findChild(v, "colourCopy").visible)
            click("colourCopy")
            compare(lastCall(), ["colour-copy", "org.breeze"])
        }
        function test_revert_to_original_when_edited_in_place() {
            const lib = suite.sample()
            lib.themes[0].snapshot = true
            fake.library = lib
            v.selectedId = "w.mist"
            verify(findChild(v, "colourRevertOriginal").visible)
            click("editColours")                                     // already in place: no question
            compare(lastCall(), ["colour-preview", "w.mist", "{}"])
            verify(v.colourInPlace)
            v.closeColours()
            click("colourRevertOriginal")
            const dlg = findChild(v, "revertOriginalDialog")
            tryVerify(() => dlg.opened)
            dlg.accept()
            compare(lastCall(), ["colour-revert", "w.mist"])
        }
        function test_aether_note() {
            v.selectedId = "a.hunt"
            verify(findChild(v, "aetherNote").visible)
            v.selectedId = "w.lantern"
            verify(!findChild(v, "aetherNote").visible)
        }
        // ---------------------------------------------------------------- Phase 5: wizard, Aether, export/import
        function analysis(extra) {
            return Object.assign({ path: "/w/my pic.jpg", video: false, image: "/w/my pic.jpg", imageUrl: "", colorfulness: 0.05,
                                   grey: false, name: "My Pic", suggested: "1",
                                   candidates: [{ spec: "1", hex: "#c8803c", neutral: false, picture: "#a06030" },
                                                { spec: "2", hex: "#3fa7c4", neutral: false, picture: "#308090" },
                                                { spec: "3", hex: "#d8d0c0", neutral: true, picture: "#d8d0c0" }],
                                   presets: [{ spec: "crimson", hex: "#b02030" }, { spec: "teal", hex: "#40a0a0" }] }, extra || {})
        }
        function wizPreview(accent, extra) {
            const p = suite.preview({ accent: accent })
            return Object.assign({ spec: {}, palette: p.palette, lint: p.lint, effective: p.effective, canCreate: true }, extra || {})
        }
        function openWizard() {
            mouseClick(findChild(v, "newThemeButton"))
            const w = findChild(v, "themeWizard")
            tryVerify(() => w.opened)
            return w
        }
        function analysed(w, extra) {
            w.chooseWallpaper("file:///w/my%20pic.jpg")
            compare(lastCall(), ["wizard-analyze", "/w/my pic.jpg"])
            fake.reply(lastCall(), true, "", { analysis: analysis(extra) })
            return JSON.parse(lastCall()[1])
        }
        function test_wizard_analyses_previews_and_creates() {
            const w = openWizard()
            verify(!findChild(w, "wizCreate").enabled)                 // nothing chosen yet
            const spec = analysed(w)
            compare(lastCall()[0], "wizard-preview")
            compare(spec, { wallpaper: "/w/my pic.jpg", accent: "1", mode: "dark", tint: "normal", vivid: "normal" })
            compare(findChild(w, "wizName").text, "My Pic")             // suggested from the file name
            verify(!findChild(w, "wizCreate").enabled)                 // waiting for the preview
            fake.reply(lastCall(), true, "", { preview: wizPreview("#c8803c") })
            const mock = findChild(w, "wizPreviewMock")
            tryVerify(() => mock.visible && mock.height > 50, 2000)
            compare(mock.p.accent, "#c8803c")
            compare(findChild(w, "wizLint").text, "WARN · 97/100")
            verify(findChild(w, "wizCreate").enabled)
            // another accent: debounced, and an older answer is ignored
            waitForRendering(w.contentItem)                           // the Flow places its chips on polish
            mouseClick(deepFind(w.contentItem, "wizCand_2"))
            compare(w.accent, "2")
            verify(!findChild(w, "wizCreate").enabled)
            tryVerify(() => lastCall()[0] === "wizard-preview" && JSON.parse(lastCall()[1]).accent === "2", 2000)
            const sent = lastCall()
            fake.reply(["wizard-preview", JSON.stringify(spec)], true, "", { preview: wizPreview("#000000") })
            verify(w.waiting)
            fake.reply(sent, true, "", { preview: wizPreview("#3fa7c4") })
            compare(mock.p.accent, "#3fa7c4")
            findChild(w, "wizTint").activated(3)
            findChild(w, "wizMode").activated(1)
            tryVerify(() => JSON.parse(lastCall()[1]).tint === "strong", 2000)
            compare(JSON.parse(lastCall()[1]).mode, "light")
            fake.reply(lastCall(), true, "", { preview: wizPreview("#3fa7c4") })
            const name = findChild(w, "wizName")
            name.forceActiveFocus(); name.selectAll()
            keyClick(Qt.Key_H); keyClick(Qt.Key_I)
            compare(w.themeName, "hi")
            mouseClick(findChild(w, "wizCreate"))
            const c = lastCall()
            compare(c[0], "wizard-create")
            compare(JSON.parse(c[1]), { wallpaper: "/w/my pic.jpg", name: "hi", accent: "2", mode: "light", tint: "strong", vivid: "normal" })
            verify(findChild(w, "wizCreating").visible)
            verify(!findChild(w, "wizCreate").enabled)
            const lib = suite.sample()
            lib.themes.push(suite.th("w.hi", "hi", { ashlar: true, family: "ours", colourKind: "generated", folders: ["mine"] }))
            fake.library = lib
            fake.reply(c, true, "", { theme: "w.hi" })
            tryVerify(() => !w.visible)
            compare(v.currentView, "folder:mine")                      // lands in My themes, selected
            compare(v.selectedId, "w.hi")
            verify(findChild(v, "infoMessage").visible)
            verify(!findChild(v, "errorMessage").visible)
        }
        function test_wizard_lint_fail_blocks_create_and_shows_the_fix() {
            const w = openWizard()
            analysed(w)
            const fail = { ok: false, score: 70, level: "FAIL", fails: 1, warns: 0,
                           items: [{ level: "FAIL", message: "accent visible on window 1.2 >= 2.5", fix: "Pick a lighter or more colourful accent." }] }
            fake.reply(lastCall(), true, "", { preview: wizPreview("#222222", { lint: fail, canCreate: false }) })
            verify(!findChild(w, "wizCreate").enabled)
            verify(findChild(w, "wizBlocked").visible)
            const items = findChild(w, "wizLintItems")
            compare(items.count, 1)
            verify(items.itemAt(0).text.indexOf("Pick a lighter or more colourful accent.") >= 0)
            const n = fake.calls.length
            w.create()
            compare(fake.calls.length, n)                              // refused locally too
        }
        function test_wizard_grey_picture_offers_named_accents() {
            const w = openWizard()
            analysed(w, { grey: true })
            verify(findChild(w, "wizGreyHint").visible)
            fake.reply(lastCall(), true, "", { preview: wizPreview("#888888") })
            waitForRendering(w.contentItem)
            mouseClick(deepFind(w.contentItem, "wizPreset_crimson"))
            compare(w.accent, "crimson")
            tryVerify(() => JSON.parse(lastCall()[1]).accent === "crimson", 2000)
        }
        function test_wizard_ignores_an_old_analysis_and_keeps_a_typed_name() {
            const w = openWizard()
            w.chooseWallpaper("/w/a.jpg")
            w.themeName = "Mine"; w.nameEdited = true
            w.chooseWallpaper("/w/b.jpg")
            fake.reply(["wizard-analyze", "/w/a.jpg"], true, "", { analysis: analysis({ path: "/w/a.jpg" }) })
            compare(w.analysis, null)                                  // a's answer came too late
            fake.reply(["wizard-analyze", "/w/b.jpg"], true, "", { analysis: analysis({ path: "/w/b.jpg", name: "B" }) })
            verify(w.analysis)
            compare(w.themeName, "Mine")
        }
        function test_wizard_errors_stay_in_the_wizard() {
            const w = openWizard()
            analysed(w)
            fake.reply(lastCall(), true, "", { preview: wizPreview("#c8803c") })
            w.create()
            fake.reply(lastCall(), false, "ktheme refused it: FAIL text on window")
            verify(w.visible)
            verify(findChild(w, "wizError").visible)
            verify(!findChild(v, "errorMessage").visible)
            mouseClick(findChild(w, "wizCancel"))
            tryVerify(() => !w.visible)
        }
        function test_open_aether() {
            const b = findChild(v, "openAether")
            verify(b.enabled)
            mouseClick(b)
            compare(lastCall(), ["aether-open"])
            fake.reply(["aether-open"], true, "", { aether: { command: "kioclient" } })
            verify(findChild(v, "infoMessage").visible)
            const lib = suite.sample()
            lib.aetherAvailable = false
            fake.library = lib
            verify(!b.enabled)                                         // not installed: disabled (tooltip says why)
            verify(!v.aetherAvailable)
        }
        function test_refresh_when_the_window_comes_back() {
            verify(v.refreshIfIdle())
            compare(lastCall(), ["state"])
            verify(!v.refreshIfIdle())                                 // at most every 3 s
            v.lastRefresh = 0
            fake.busy = true
            verify(!v.refreshIfIdle())                                 // never while something runs
            fake.busy = false
            verify(v.refreshIfIdle())
        }
        function test_export_from_the_card_menu_the_folder_menu_and_the_panel() {
            const dlg = findChild(v, "exportDialog")
            const item = findChild(card("w.lantern"), "cardExport")
            verify(item)
            item.triggered()
            compare(opened, dlg)
            compare(dlg.target, "w.lantern")
            verify(String(dlg.selectedFile).endsWith("/lantern.ashlartheme"))
            const fitem = findChild(findChild(v, "folder_aether"), "folderExport")
            verify(fitem)
            fitem.triggered()
            compare(dlg.target, "folder:aether")
            v.selectedId = "a.hunt"
            opened = null
            click("exportButton")
            compare(opened, dlg)
            compare(dlg.target, "a.hunt")
            dlg.selectedFile = "file:///tmp/out%20dir/hunt.ashlartheme"
            dlg.accepted()
            compare(lastCall(), ["export", "a.hunt", "/tmp/out dir/hunt.ashlartheme"])
            fake.busy = true
            verify(findChild(v, "busyMessage").visible)               // big videos take a while
            verify(!findChild(v, "importButton").enabled)
            verify(!findChild(v, "newThemeButton").enabled)
            fake.busy = false
            fake.reply(lastCall(), true, "", { export: { path: "/tmp/out dir/hunt.ashlartheme", size: 5242880, themes: 1, files: 3, skipped: [] } })
            compare(findChild(v, "infoMessage").text, "Saved hunt.ashlartheme (5.0 MB).")
        }
        function test_import_selects_what_came_in() {
            mouseClick(findChild(v, "importButton"))
            compare(opened, findChild(v, "importDialog"))
            v.importFrom("file:///tmp/sea%20x.ashlartheme")            // what the dialog's onAccepted does
            compare(lastCall(), ["import", "/tmp/sea x.ashlartheme"])
            fake.reply(lastCall(), true, "", { imported: { themes: ["a.hunt"], folder: "", renamed: [{ from: "x", to: "a.hunt", name: "Aether Hunt" }] } })
            compare(v.currentView, "folder:aether")
            compare(v.selectedId, "a.hunt")
            verify(findChild(v, "infoMessage").text.indexOf("renamed: Aether Hunt") >= 0)
            fake.reply(["import", "/tmp/f.ashlartheme"], true, "", { imported: { themes: ["w.lantern", "w.mist"], folder: "mine", renamed: [] } })
            compare(v.currentView, "folder:mine")                      // a folder export comes back as a folder
            compare(v.selectedId, "w.lantern")
            fake.reply(["import", "/tmp/bad.ashlartheme"], false, "bad.ashlartheme is unsafe: it has a file named '../x'")
            verify(findChild(v, "errorMessage").visible)
        }
        function test_render_for_review() {
            if (!Qt.application.arguments.some(a => a.indexOf("render") >= 0)) skip("pass -render to save a PNG")
        }
    }
}
