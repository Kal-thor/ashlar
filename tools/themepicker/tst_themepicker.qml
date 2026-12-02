import QtQuick
import QtTest
import "../overlay"

// qmltestrunner for the theme picker grid. Run offscreen:
//   QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input tools/themepicker/tst_themepicker.qml
// Nothing here changes a theme: ThemePicker only emits apply(id).
Item {
    id: suite                      // not "top": that resolves to something else inside the component
    width: 1600; height: 1000

    readonly property var sample: [
        { id: "io.github.kal_thor.ashlar.wallpapertheme.beast", name: "Beast", preview: "", ours: true, folders: ["mine"] },
        { id: "io.github.kal_thor.ashlar.wallpapertheme.eclipse", name: "Eclipse", preview: "", ours: true, folders: ["mine", "dark"] },
        { id: "io.github.kal_thor.ashlar.wallpapertheme.ember", name: "Ember", preview: "", ours: true, folders: ["mine"] },
        { id: "io.github.kal_thor.ashlar.wallpapertheme.mistwood", name: "Mistwood", preview: "", ours: true, folders: ["mine"] },
        { id: "org.kde.breezedark.desktop", name: "Breeze Dark", preview: "", ours: false, folders: ["kde", "dark"] }
    ]
    // folders as the helper passes them (picker on, library order); "empty" holds no offered theme
    readonly property var sampleFolders: [
        { id: "mine", name: "My themes", picker: true },
        { id: "empty", name: "Empty", picker: true },
        { id: "dark", name: "Dark", picker: true },
        { id: "kde", name: "KDE / third-party", picker: true }
    ]

    Component {
        id: pickerComponent
        ThemePicker { anchors.fill: parent; themes: suite.sample; current: "io.github.kal_thor.ashlar.wallpapertheme.ember"; keyLabel: "Meta+Ctrl+Shift+Space" }
    }
    Component {
        id: tabbedComponent
        ThemePicker { anchors.fill: parent; themes: suite.sample; folders: suite.sampleFolders
                      current: "org.kde.breezedark.desktop"; keyLabel: "Meta+Ctrl+Shift+Space" }
    }
    SignalSpy { id: applySpy; signalName: "apply" }
    SignalSpy { id: closeSpy; signalName: "close" }
    SignalSpy { id: tabSpy; signalName: "tabUsed" }

    TestCase {
        name: "ThemePicker"
        when: windowShown

        function make(props) {
            const p = createTemporaryObject(pickerComponent, suite, props || {})
            verify(p)
            applySpy.clear(); closeSpy.clear()
            applySpy.target = p; closeSpy.target = p
            p.forceActiveFocus()
            waitForRendering(p)            // the Grid positions cards on polish
            return p
        }

        function makeTabbed(props) {
            const p = createTemporaryObject(tabbedComponent, suite, props || {})
            verify(p)
            applySpy.clear(); closeSpy.clear(); tabSpy.clear()
            applySpy.target = p; closeSpy.target = p; tabSpy.target = p
            p.forceActiveFocus()
            waitForRendering(p)
            return p
        }
        function tabIds(p) { return p.tabs.map(t => t.id).join(",") }

        function test_tabs_all_first_then_non_empty_folders() {
            const p = makeTabbed()
            compare(tabIds(p), "all,f:mine,f:dark,f:kde")       // no "empty" tab, no Unsorted (nothing unsorted)
            compare(p.tabCount, 4)
            verify(p.tabItem(0).active)
            compare(p.cardCount, 5)                              // All = every offered theme
            compare(p.currentIndex, 4)                           // Breeze Dark is current
        }

        function test_no_folders_means_only_all() {
            const p = make()
            compare(p.tabCount, 1)
            compare(p.currentTabId, "all")
        }

        function test_opens_on_the_last_tab_or_all() {
            let p = makeTabbed({ lastTab: "f:dark" })
            compare(p.currentTabId, "f:dark")
            compare(p.cardCount, 2)
            compare(p.currentIndex, 1)                           // current theme preselected on that tab
            verify(p.cardItem(1).isCurrent)
            p = makeTabbed({ lastTab: "f:gone" })
            compare(p.currentTabId, "all")
        }

        function test_ctrl_tab_and_q_e_switch_tabs() {
            const p = makeTabbed()
            keyClick(Qt.Key_Tab, Qt.ControlModifier); compare(p.currentTabId, "f:mine")
            compare(p.cardCount, 4)
            compare(p.currentIndex, 0)                           // current theme isn't here: first card
            keyClick(Qt.Key_E); compare(p.currentTabId, "f:dark")
            compare(p.currentIndex, 1)                           // Breeze Dark preselected again
            keyClick(Qt.Key_Backtab, Qt.ControlModifier | Qt.ShiftModifier); compare(p.currentTabId, "f:mine")
            keyClick(Qt.Key_Q); compare(p.currentTabId, "all")
            keyClick(Qt.Key_Q); compare(p.currentTabId, "f:kde")      // wraps
            compare(tabSpy.count, 5)
            compare(tabSpy.signalArguments[4][0], "f:kde")
            compare(applySpy.count, 0)
            compare(closeSpy.count, 0)
        }

        function test_plain_tab_still_moves_inside_the_tab() {
            const p = makeTabbed({ lastTab: "f:mine" })
            keyClick(Qt.Key_Tab); compare(p.currentIndex, 1)
            compare(p.currentTabId, "f:mine")
            keyClick(Qt.Key_L); keyClick(Qt.Key_L); keyClick(Qt.Key_L); compare(p.currentIndex, 0)   // wraps in 4
        }

        function test_numbers_index_the_current_tab() {
            makeTabbed({ lastTab: "f:dark" })
            keyClick(Qt.Key_1)
            compare(applySpy.count, 1)
            compare(applySpy.signalArguments[0][0], "io.github.kal_thor.ashlar.wallpapertheme.eclipse")
        }

        function test_clicking_a_tab_and_a_card() {
            const p = makeTabbed()
            mouseClick(p.tabItem(3))
            compare(p.currentTabId, "f:kde")
            compare(tabSpy.count, 1)
            compare(tabSpy.signalArguments[0][0], "f:kde")
            waitForRendering(p)
            mouseClick(p.cardItem(0))
            compare(applySpy.count, 1)
            compare(applySpy.signalArguments[0][0], "org.kde.breezedark.desktop")
        }

        function test_panel_keeps_its_size_across_tabs() {
            const p = makeTabbed()
            const w = p.card.width, h = p.card.height
            keyClick(Qt.Key_E); keyClick(Qt.Key_E); keyClick(Qt.Key_E)
            waitForRendering(p)
            compare(p.currentTabId, "f:kde")
            compare(p.card.width, w)
            compare(p.card.height, h)
        }

        function test_test_hook_switches_tab_and_stays_open() {
            const p = makeTabbed({ testPick: { tab: "f:mine", ms: 50 } })
            verify(p.testModeVisible)
            tryCompare(p, "currentTabId", "f:mine", 2000)
            wait(200)
            compare(applySpy.count, 0)
            compare(closeSpy.count, 0)
            compare(tabSpy.signalArguments[0][0], "f:mine")
        }

        function test_test_hook_pick_from_another_tab() {
            const p = makeTabbed({ lastTab: "f:kde", testPick: { id: "io.github.kal_thor.ashlar.wallpapertheme.beast", ms: 50 } })
            tryCompare(applySpy, "count", 1, 2000)
            compare(applySpy.signalArguments[0][0], "io.github.kal_thor.ashlar.wallpapertheme.beast")
        }

        function test_unsorted_tab_when_some_themes_have_no_folder() {
            const loose = suite.sample.concat([{ id: "loose.theme", name: "Loose", preview: "", folders: [] }])
            const p = makeTabbed({ themes: loose })
            compare(tabIds(p), "all,f:mine,f:dark,f:kde,unsorted")
            keyClick(Qt.Key_Q)
            compare(p.currentTabId, "unsorted")
            compare(p.cardCount, 1)
        }

        function test_shows_every_theme_with_current_preselected() {
            const p = make()
            compare(p.cardCount, 5)
            compare(p.cols, 3)
            compare(p.currentIndex, 2)          // Ember is the active theme
            verify(p.cardItem(2).isCurrent)
            verify(p.cardItem(2).selected)
            verify(!p.cardItem(0).isCurrent)
        }

        function test_cards_fit_on_screen() {
            const p = make()
            verify(p.card.width <= suite.width && p.card.height <= suite.height,
                   p.card.width + "x" + p.card.height)
            verify(p.cardWidth > 100)
        }

        function test_arrow_and_vim_keys_move() {
            const p = make()
            keyClick(Qt.Key_Right); compare(p.currentIndex, 3)
            keyClick(Qt.Key_K); compare(p.currentIndex, 0)
            keyClick(Qt.Key_L); compare(p.currentIndex, 1)
            keyClick(Qt.Key_J); compare(p.currentIndex, 4)
            keyClick(Qt.Key_H); compare(p.currentIndex, 3)
            keyClick(Qt.Key_Up); compare(p.currentIndex, 0)
            keyClick(Qt.Key_Left); compare(p.currentIndex, 4)   // wraps
            keyClick(Qt.Key_Tab); compare(p.currentIndex, 0)
            compare(applySpy.count, 0)
        }

        function test_enter_applies_the_selected_theme() {
            make()
            keyClick(Qt.Key_Down)                 // ember (2) -> no card below in a 3+2 grid -> last card
            keyClick(Qt.Key_Return)
            compare(applySpy.count, 1)
            compare(applySpy.signalArguments[0][0], "org.kde.breezedark.desktop")
        }

        function test_number_key_applies_directly() {
            make()
            keyClick(Qt.Key_1)
            compare(applySpy.count, 1)
            compare(applySpy.signalArguments[0][0], "io.github.kal_thor.ashlar.wallpapertheme.beast")
        }

        function test_escape_closes_without_applying() {
            make()
            keyClick(Qt.Key_Escape)
            compare(closeSpy.count, 1)
            compare(applySpy.count, 0)
        }

        function test_click_on_a_card() {
            const p = make()
            mouseClick(p.cardItem(3))
            compare(applySpy.count, 1)
            compare(applySpy.signalArguments[0][0], "io.github.kal_thor.ashlar.wallpapertheme.mistwood")
        }

        function test_click_on_backdrop_closes_but_panel_does_not() {
            const p = make()
            mouseClick(p, 5, 5)
            compare(closeSpy.count, 1)
            closeSpy.clear()
            const q = make()
            mouseClick(q.card, 5, 5)
            compare(closeSpy.count, 0)
            compare(applySpy.count, 0)
        }

        function test_pointer_resting_on_a_card_at_open_does_not_select_it() {
            const p = make()
            const c = p.cardItem(0)
            mouseMove(c, 30, 20)              // first pointer event: where it already was
            compare(p.currentIndex, 2)        // Enter still means the current theme
            mouseMove(c, 60, 30)              // the user really moves the mouse
            compare(p.currentIndex, 0)
        }

        function test_one_choice_per_open() {
            make()
            keyClick(Qt.Key_1)
            keyClick(Qt.Key_2)
            keyClick(Qt.Key_Escape)
            compare(applySpy.count, 1)
            compare(closeSpy.count, 0)
        }

        function test_test_hook_picks_by_itself() {
            const p = make({ testPick: { id: "io.github.kal_thor.ashlar.wallpapertheme.beast", ms: 100 } })
            verify(p.testModeVisible)
            tryCompare(applySpy, "count", 1, 2000)
            compare(applySpy.signalArguments[0][0], "io.github.kal_thor.ashlar.wallpapertheme.beast")
        }

        function test_test_hook_ignores_a_theme_not_offered() {
            const p = make({ testPick: { id: "evil.theme", ms: 50 } })
            wait(400)
            compare(applySpy.count, 0)
        }

        function test_no_test_banner_normally() {
            const p = make()
            verify(!p.testModeVisible)
        }

        function test_empty_list_shows_a_hint_and_never_applies() {
            const p = make({ themes: [] })
            compare(p.cardCount, 0)
            keyClick(Qt.Key_Return)
            compare(applySpy.count, 0)
        }
    }

    // ---- picker styles: every style themepicker.qml can load, same keys and signals
    SignalSpy { id: sApply; signalName: "apply" }
    SignalSpy { id: sClose; signalName: "close" }
    SignalSpy { id: sTab; signalName: "tabUsed" }

    TestCase {
        name: "PickerStyles"
        when: windowShown

        function init_data() {
            return [
                { tag: "grid", file: "ThemePicker.qml", moves: false },
                { tag: "list", file: "StyleList.qml", moves: false },
                { tag: "carousel", file: "StyleCarousel.qml", moves: true },
                { tag: "blades", file: "StyleBlades.qml", moves: true }
            ]
        }
        // every test_ below runs once per style (init_data rows)
        function load(d, props) {
            const c = Qt.createComponent(Qt.resolvedUrl(d.file))
            compare(c.status, Component.Ready, c.errorString())
            const base = { width: suite.width, height: suite.height, themes: suite.sample, folders: suite.sampleFolders,
                           current: "io.github.kal_thor.ashlar.wallpapertheme.eclipse", keyLabel: "Meta+Ctrl+Shift+Space" }
            for (const k in (props || {})) base[k] = props[k]
            const p = createTemporaryObject(c, suite, base)
            verify(p)
            sApply.clear(); sClose.clear(); sTab.clear()
            sApply.target = p; sClose.target = p; sTab.target = p
            p.forceActiveFocus()
            waitForRendering(p)
            wait(250)                       // slide animations settle
            return p
        }
        function test_keys_move_switch_tabs_and_apply(d) {
            const p = load(d)
            compare(p.tabs.map(t => t.id).join(","), "all,f:mine,f:dark,f:kde")
            compare(p.currentIndex, 1)                                   // current theme preselected
            keyClick(p.cols === 1 ? Qt.Key_J : Qt.Key_L); compare(p.currentIndex, 2)
            keyClick(Qt.Key_Tab); compare(p.currentIndex, 3)
            keyClick(Qt.Key_Right); compare(p.currentIndex, 4)
            keyClick(Qt.Key_H); compare(p.currentIndex, 3)
            keyClick(Qt.Key_E); compare(p.currentTab, 1); compare(sTab.count, 1); compare(p.currentIndex, 1)
            keyClick(Qt.Key_Tab, Qt.ControlModifier); compare(p.currentTab, 2)
            keyClick(Qt.Key_Q); compare(p.currentTab, 1)
            compare(sApply.count, 0)
            keyClick(Qt.Key_3)
            compare(sApply.count, 1)
            compare(sApply.signalArguments[0][0], "io.github.kal_thor.ashlar.wallpapertheme.ember")   // My themes #3
        }
        function test_enter_applies_and_escape_closes(d) {
            load(d)
            keyClick(Qt.Key_Return)
            compare(sApply.signalArguments[0][0], "io.github.kal_thor.ashlar.wallpapertheme.eclipse")
            load(d)
            keyClick(Qt.Key_Escape)
            compare(sClose.count, 1); compare(sApply.count, 0)
        }
        function test_one_choice_per_open(d) {
            load(d)
            keyClick(Qt.Key_1); keyClick(Qt.Key_2); keyClick(Qt.Key_Escape)
            compare(sApply.count, 1); compare(sClose.count, 0)
        }
        function test_backdrop_click_closes(d) {
            const p = load(d)
            mouseClick(p, 5, 5)
            compare(sClose.count, 1); compare(sApply.count, 0)
        }
        function test_clicks_on_cards(d) {
            let p = load(d)
            if (!d.moves) {
                if (p.card) { mouseClick(p.card, 5, 5); compare(sClose.count, 0) }   // the panel itself doesn't close
                mouseClick(p.cardItem(3))
                compare(sApply.count, 1)
                compare(sApply.signalArguments[0][0], "io.github.kal_thor.ashlar.wallpapertheme.mistwood")
                return
            }
            mouseClick(p.cardItem(2))                 // a neighbour: selects, nothing applied
            compare(p.currentIndex, 2); compare(sApply.count, 0); compare(sClose.count, 0)
            wait(300)
            mouseClick(p.cardItem(2))                 // now the big one: applies
            compare(sApply.count, 1)
            compare(sApply.signalArguments[0][0], "io.github.kal_thor.ashlar.wallpapertheme.ember")
        }
        function test_hover_selects_only_after_real_motion(d) {
            const i = d.moves ? 2 : 0
            let p = load(d), c = p.cardItem(i)
            const pt = c.mapToItem(suite, c.width / 2, c.height / 2)
            p.visible = false
            mouseMove(suite, pt.x, pt.y)                   // the pointer rests there before the picker opens
            p = load(d); c = p.cardItem(i)
            mouseMove(c, c.width / 2, c.height / 2)        // first pointer event: where it already was
            compare(p.currentIndex, 1)
            mouseMove(c, c.width / 2 + 12, c.height / 2 + 6)
            // fixed layouts select on real motion; sliding ones never select by hover
            compare(p.currentIndex, d.moves ? 1 : 0)
            compare(sApply.count, 0)
        }
        function test_test_hook_picks_by_itself(d) {
            const p = load(d, { testPick: { id: "org.kde.breezedark.desktop", ms: 100 } })
            verify(p.testModeVisible)
            tryCompare(sApply, "count", 1, 2000)
            compare(sApply.signalArguments[0][0], "org.kde.breezedark.desktop")
        }
        function test_test_hook_tab_and_not_offered(d) {
            let p = load(d, { testPick: { tab: "f:dark", ms: 50 } })
            tryCompare(p, "currentTabId", "f:dark", 2000)
            compare(sApply.count, 0); compare(sClose.count, 0)
            p = load(d, { testPick: { id: "evil.theme", ms: 50 } })
            wait(300)
            compare(sApply.count, 0)
        }
        function test_opens_on_the_last_tab(d) {
            const p = load(d, { lastTab: "f:kde" })
            compare(p.currentTabId, "f:kde")
        }
        function test_no_test_banner_normally(d) {
            verify(!load(d).testModeVisible)
        }
        function test_empty_list_never_applies(d) {
            const p = load(d, { themes: [], folders: [] })
            keyClick(Qt.Key_Return); keyClick(Qt.Key_1)
            compare(sApply.count, 0)
            keyClick(Qt.Key_Escape)
            compare(sClose.count, 1)
        }
        function test_blades_paint_their_canvas(d) {
            if (d.tag !== "blades") skip("blades only")
            const p = load(d)
            tryVerify(() => p.cardItem(1).paints > 0, 2000)
            const before = p.cardItem(2).paints
            keyClick(Qt.Key_L)                       // the slide repaints while width animates
            tryCompare(p.cardItem(2), "width", p.expandedW, 2000)
            verify(p.cardItem(2).paints >= before + 3, "repaints during the slide: " + (p.cardItem(2).paints - before))
        }
    }

    // ---- menu animation: the styles under themepicker.qml's OverlayAnim ----
    Component {
        id: animComponent
        OverlayAnim { screenHeight: 1000 }
    }
    SignalSpy { id: animClosed; signalName: "closed" }
    TestCase {
        name: "PickerMenuAnimation"
        when: windowShown

        function loadStyle(file, props) {
            const c = Qt.createComponent(file)
            compare(c.status, Component.Ready, c.errorString())
            const base = { width: suite.width, height: suite.height, themes: suite.sample, folders: suite.sampleFolders,
                           current: "io.github.kal_thor.ashlar.wallpapertheme.eclipse", keyLabel: "Meta+Ctrl+Shift+Space" }
            for (const k in (props || {})) base[k] = props[k]
            const p = createTemporaryObject(c, suite, base)
            verify(p)
            waitForRendering(p)
            return p
        }
        function backdropShown(p) {                 // the full-size dim a style draws itself
            for (let i = 0; i < p.children.length; i++)
                if (p.children[i].objectName === "styleBackdrop") return p.children[i].visible
            return false
        }

        function test_backdrop_moves_to_the_window_colour_data() {
            return [{ tag: "list", file: "StyleList.qml", alpha: 0.55 }, { tag: "carousel", file: "StyleCarousel.qml", alpha: 0.8 },
                    { tag: "blades", file: "StyleBlades.qml", alpha: 0.8 }]
        }
        function test_backdrop_moves_to_the_window_colour(d) {
            verify(backdropShown(loadStyle(d.file)), "alone (tests, mockups) a style draws its dim")
            verify(!backdropShown(loadStyle(d.file, { drawBackdrop: false })), "themepicker.qml draws it as the window colour")
            const nav = Qt.createQmlObject('import QtQuick; import "nav.js" as Nav; QtObject { function a(f) { return Nav.backdropAlpha(f) } }', suite)
            compare(nav.a(d.file), d.alpha)
            compare(nav.a("ThemePicker.qml"), 0.55)
            nav.destroy()
        }

        function test_blades_sweep_slides_blades_in_from_the_right() {
            const a = createTemporaryObject(animComponent, suite, { config: { preset: "blades", speed: "fast" }, sweepStyle: true })
            const p = loadStyle("StyleBlades.qml", { drawBackdrop: false, anim: a })
            verify(p.sweeping)
            compare(p.firstVisible, 0); compare(p.visibleCount, 5)
            // start state: every blade off to the right and invisible
            for (let i = 0; i < 5; i++) {
                verify(p.cardItem(i).sweep.dx > 0, "blade " + i + " starts off to the right")
                compare(p.cardItem(i).opacity, 0)
            }
            a.start()
            wait(60)
            verify(p.cardItem(0).sweep.dx < p.cardItem(4).sweep.dx, "staggered: the left blade leads")
            tryVerify(() => a.progress === 1, 2000)
            for (let i = 0; i < 5; i++) { compare(p.cardItem(i).sweep.dx, 0); compare(p.cardItem(i).opacity, 1) }
            animClosed.clear(); animClosed.target = a
            a.close()
            animClosed.wait(2000)
            verify(p.cardItem(2).sweep.dx > 0, "the reverse sends them back out")
        }

        function test_other_presets_leave_the_blades_alone() {
            const a = createTemporaryObject(animComponent, suite, { config: { preset: "pop" }, sweepStyle: true })
            const p = loadStyle("StyleBlades.qml", { anim: a })
            verify(!p.sweeping)
            compare(p.cardItem(1).sweep, null); compare(p.cardItem(1).opacity, 1)
        }

        function test_apply_is_reported_before_the_close_animation_ends() {
            // themepicker.qml's order: print the choice, then animate out, quit on closed()
            const a = createTemporaryObject(animComponent, suite, { config: { preset: "slide", speed: "relaxed" } })
            const p = loadStyle("StyleList.qml", { drawBackdrop: false, anim: a })
            const log = []
            p.apply.connect(id => { log.push("apply " + id); a.close() })
            a.closed.connect(() => log.push("closed"))
            a.start(); tryVerify(() => a.progress === 1, 2000)
            p.forceActiveFocus()
            keyClick(Qt.Key_Return)
            compare(log, ["apply io.github.kal_thor.ashlar.wallpapertheme.eclipse"])   // the action is out, the window still animates
            tryVerify(() => log.length === 2, 2000)
            compare(log[1], "closed")
        }
    }
}
