import QtQuick
import QtTest
import "../overlay"

// qmltestrunner for the power menu card. Run offscreen:
//   QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input tools/power/tst_powermenu.qml
// Nothing here can power anything off: PowerMenu only emits run(id).
Item {
    id: suite
    width: 1200; height: 800

    readonly property var sample: [
        { id: "lock", label: "Lock", icon: "system-lock-screen", key: "l", destructive: false },
        { id: "suspend", label: "Suspend", icon: "system-suspend", key: "s", destructive: false },
        { id: "logout", label: "Log out", icon: "system-log-out", key: "o", destructive: true },
        { id: "reboot", label: "Reboot", icon: "system-reboot", key: "r", destructive: true },
        { id: "shutdown", label: "Shut down", icon: "system-shutdown", key: "p", destructive: true },
        { id: "cancel", label: "Cancel", icon: "dialog-cancel", key: "c", destructive: false }
    ]

    Component {
        id: menuComponent
        PowerMenu { anchors.fill: parent; entries: suite.sample; seconds: 2; keyLabel: "Meta+X" }
    }
    SignalSpy { id: runSpy; signalName: "run" }
    SignalSpy { id: closeSpy; signalName: "close" }

    TestCase {
        name: "PowerMenu"
        when: windowShown

        function make(props) {
            const m = createTemporaryObject(menuComponent, suite, props || {})
            verify(m)
            runSpy.clear(); closeSpy.clear()
            runSpy.target = m; closeSpy.target = m
            m.forceActiveFocus()
            return m
        }

        function test_lists_every_entry_with_hints() {
            const m = make()
            compare(m.rowCount, 6)
            compare(m.hintFor(0), "1 L")
            compare(m.currentIndex, 0)
        }

        function test_arrow_and_vim_keys_move() {
            const m = make()
            keyClick(Qt.Key_Down); compare(m.currentIndex, 1)
            keyClick(Qt.Key_J); compare(m.currentIndex, 2)
            keyClick(Qt.Key_K); compare(m.currentIndex, 1)
            keyClick(Qt.Key_Tab); compare(m.currentIndex, 2)
            keyClick(Qt.Key_Backtab); compare(m.currentIndex, 1)
            keyClick(Qt.Key_Up); keyClick(Qt.Key_Up); compare(m.currentIndex, 5)
            compare(runSpy.count, 0)
        }

        function test_enter_on_lock_runs_it() {
            make()
            keyClick(Qt.Key_Return)
            compare(runSpy.count, 1)
            compare(runSpy.signalArguments[0][0], "lock")
        }

        function test_number_key_runs_suspend() {
            make()
            keyClick(Qt.Key_2)
            compare(runSpy.count, 1)
            compare(runSpy.signalArguments[0][0], "suspend")
        }

        function test_escape_closes() {
            make()
            keyClick(Qt.Key_Escape)
            compare(closeSpy.count, 1)
            compare(runSpy.count, 0)
        }

        function test_countdown_shows_and_escape_cancels_it() {
            const m = make()
            keyClick(Qt.Key_R)
            compare(m.phase, "countdown")
            compare(m.remaining, 2)
            verify(m.statusText.indexOf("Rebooting in 2") === 0, m.statusText)
            keyClick(Qt.Key_Escape)
            compare(m.phase, "menu")
            wait(2600)                    // longer than the countdown
            compare(runSpy.count, 0)      // cancelled: nothing ran
            compare(closeSpy.count, 0)    // and the menu stayed open
        }

        function test_countdown_runs_when_it_reaches_zero() {
            const m = make()
            keyClick(Qt.Key_R)
            tryCompare(m, "remaining", 1, 1600)
            compare(runSpy.count, 0)
            tryCompare(runSpy, "count", 1, 1600)
            compare(runSpy.signalArguments[0][0], "reboot")
            wait(1200)
            compare(runSpy.count, 1)      // exactly once
        }

        function test_enter_skips_the_countdown() {
            make()
            keyClick(Qt.Key_O); keyClick(Qt.Key_Return)
            compare(runSpy.count, 1)
            compare(runSpy.signalArguments[0][0], "logout")
        }

        function test_confirm_style() {
            const m = make({ confirm: "confirm" })
            keyClick(Qt.Key_P)
            compare(m.phase, "confirm")
            wait(2600)
            compare(runSpy.count, 0)      // never runs by itself
            keyClick(Qt.Key_P)
            compare(runSpy.count, 1)
            compare(runSpy.signalArguments[0][0], "shutdown")
        }

        function test_mouse_click_on_a_row() {
            const m = make()
            const row = m.rowItem(1)
            verify(row)
            mouseClick(row)
            compare(runSpy.count, 1)
            compare(runSpy.signalArguments[0][0], "suspend")
        }

        function test_click_on_backdrop_closes_but_card_does_not() {
            const m = make()
            mouseClick(m, 5, 5)
            compare(closeSpy.count, 1)
            closeSpy.clear()
            mouseClick(m.card, 5, 5)
            compare(closeSpy.count, 0)
        }

        function test_test_mode_banner() {
            const m = make({ dryRun: true })
            verify(m.testModeVisible)
            const n = make()
            verify(!n.testModeVisible)
        }

        function test_pointer_resting_on_a_row_at_open_does_not_select_it() {
            const m = make()
            const row = m.rowItem(3)
            mouseMove(row, 20, 10)         // first pointer event: where it already was
            compare(m.currentIndex, 0)     // Enter would still lock, not reboot
            mouseMove(row, 40, 12)         // the user really moves the mouse
            compare(m.currentIndex, 3)
        }

        function test_nothing_after_run() {
            const m = make()
            keyClick(Qt.Key_L)
            keyClick(Qt.Key_S)
            compare(runSpy.count, 1)      // one action per open
        }
    }
    // ---- menu animation: the card layer under OverlayAnim, as powermenu.qml wires it ----
    Component {
        id: animatedComponent
        Item {
            id: host
            anchors.fill: parent
            property var config: ({})
            property var log: []
            readonly property alias anim: anim
            readonly property alias menu: menu
            OverlayAnim { id: anim; config: host.config; screenHeight: 800; onClosed: host.log.push("closed") }
            PowerMenu {
                id: menu
                anchors.fill: parent
                entries: suite.sample; seconds: 2
                scale: anim.cardScale
                opacity: anim.cardOpacity
                transform: Translate { y: anim.cardDy }
                onRun: id => { host.log.push("run " + id); anim.close() }
                onClose: { host.log.push("close"); anim.close() }
            }
        }
    }
    TestCase {
        name: "PowerMenuAnimation"
        when: windowShown

        function host(config) {
            const h = createTemporaryObject(animatedComponent, suite, { config: config })
            verify(h)
            h.menu.forceActiveFocus()
            return h
        }

        function test_pop_scales_the_card_layer_in() {
            const h = host({ preset: "pop", speed: "fast" })
            compare(h.menu.scale, 0.82); compare(h.menu.opacity, 0)
            h.anim.start()
            tryVerify(() => h.anim.progress === 1, 2000)
            compare(h.menu.scale, 1); compare(h.menu.opacity, 1)
        }

        function test_run_goes_out_before_the_close_animation() {
            const h = host({ preset: "slide", speed: "relaxed" })
            h.anim.start(); tryVerify(() => h.anim.progress === 1, 2000)
            keyClick(Qt.Key_L)                                   // Lock: no countdown
            compare(h.log.join(","), "run lock")                // the helper already has it; the card still animates
            verify(h.anim.closing && h.anim.running)
            tryVerify(() => h.log.length === 2, 2000)
            compare(h.log[1], "closed")
            compare(h.menu.opacity, 0)
            fuzzyCompare(h.anim.cardDy, 0.12 * 800, 1e-9)
        }

        function test_none_closes_at_once() {
            const h = host({ preset: "none" })
            h.anim.start()
            compare(h.menu.opacity, 1)
            keyClick(Qt.Key_Escape)
            compare(h.log.join(","), "close,closed")
        }
    }
}
