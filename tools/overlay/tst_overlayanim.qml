import QtQuick
import QtTest

// qmltestrunner for the shared menu animation. Run offscreen:
//   QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input tools/overlay/tst_overlayanim.qml
// Every preset reaches its end state, the reverse runs and ends at the start state with the dim
// gone, None / factor 0 / Fade are instant, Blades sweep moves the blades.
Item {
    id: suite
    width: 1000; height: 1000

    Component {
        id: animComponent
        OverlayAnim { screenHeight: 1000; screenWidth: 1000 }
    }
    SignalSpy { id: closedSpy; signalName: "closed" }

    TestCase {
        name: "OverlayAnim"
        when: windowShown

        function make(config, props) {
            const a = createTemporaryObject(animComponent, suite, Object.assign({ config: config }, props || {}))
            verify(a)
            closedSpy.clear()
            closedSpy.target = a
            return a
        }
        function openFully(a) {
            a.start()
            tryVerify(() => !a.running && a.progress === 1, 2000, "open animation reaches the end")
        }
        function closeFully(a) {
            a.close()
            closedSpy.wait(2000)
            compare(closedSpy.count, 1)
        }

        function test_presets_reach_their_final_state_data() {
            return [
                { tag: "pop", cfg: { preset: "pop", speed: "fast" }, scale0: 0.82, dy0: 0 },
                { tag: "slide", cfg: { preset: "slide", speed: "fast" }, scale0: 1, dy0: 120 },
                { tag: "drop", cfg: { preset: "drop", speed: "fast" }, scale0: 1, dy0: -120 },
                { tag: "blades-not-sweep", cfg: { preset: "blades", speed: "fast" }, scale0: 1, dy0: 0, dx0: 600 },
                { tag: "custom-side", cfg: { preset: "custom", cardStyle: "side", cardDuration: 120 }, scale0: 1, dy0: 0, dx0: 600 },
                { tag: "custom-slide-outback", cfg: { preset: "custom", cardStyle: "slide", cardDuration: 120, easing: "OutBack" }, scale0: 1, dy0: 120 },
                { tag: "custom-fade", cfg: { preset: "custom", cardStyle: "fade", cardDuration: 100 }, scale0: 1, dy0: 0 },
            ]
        }
        function test_presets_reach_their_final_state(d) {
            const a = make(d.cfg)
            verify(a.plan.animated)
            // first frame = start state
            compare(a.progress, 0)
            compare(a.cardOpacity, 0)
            fuzzyCompare(a.cardScale, d.scale0, 1e-9)
            fuzzyCompare(a.cardDy, d.dy0, 1e-9)
            fuzzyCompare(a.cardDx, d.dx0 || 0, 1e-9)
            openFully(a)
            compare(a.cardOpacity, 1); compare(a.cardScale, 1); compare(a.cardDy, 0); compare(a.cardDx, 0); compare(a.dim, 1)
        }

        function test_reverse_runs_shorter_and_ends_at_the_start_state() {
            const a = make({ preset: "slide", speed: "relaxed" })
            compare(a.plan.cardIn, 400); compare(a.plan.cardOut, 280); compare(a.plan.closeEasing, "InQuint")
            openFully(a)
            const t0 = Date.now()
            a.close()
            verify(a.closing)
            compare(closedSpy.count, 0)                    // not instant: the window stays until it's done
            wait(60)
            verify(a.progress < 1 && a.progress > 0, "mid-way: " + a.progress)
            verify(a.dim < 1, "the dim fades with it")
            closedSpy.wait(2000)
            const took = Date.now() - t0
            verify(took >= 150 && took < 600, "close took " + took + " ms")
            compare(a.progress, 0); compare(a.dim, 0); compare(a.cardOpacity, 0)
            fuzzyCompare(a.cardDy, 120, 1e-9)
            a.close()                                      // a second close does nothing
            compare(closedSpy.count, 1)
        }

        function test_close_while_opening_reverses_from_where_it_is() {
            const a = make({ preset: "pop", speed: "relaxed" })
            a.start()
            wait(60)
            const p = a.progress
            verify(p > 0 && p < 1)
            closeFully(a)
            compare(a.progress, 0)
        }

        function test_none_is_instant_both_ways() {
            const a = make({ preset: "none", speed: "relaxed" })
            compare(a.plan.animated, false); compare(a.plan.closeAnimated, false)
            compare(a.progress, 1)                         // the first frame already shows the card
            a.start()
            compare(a.progress, 1); compare(a.cardOpacity, 1); compare(a.cardScale, 1)
            a.close()
            compare(closedSpy.count, 1)                    // synchronous: quits at once
        }

        function test_fade_and_legacy_keep_the_card_still() {
            for (const cfg of [{}, { preset: "fade", speed: "relaxed" }]) {
                const a = make(cfg)
                compare(a.plan.card, "static")
                compare(a.progress, 1); compare(a.cardOpacity, 1)
                a.start(); compare(a.running, false)
                a.close(); compare(closedSpy.count, 1)     // the effect's close fade does the rest
            }
        }

        function test_factor_zero_is_instant() {
            for (const p of ["pop", "slide", "drop", "custom"]) {
                const a = make({ preset: p, speed: "relaxed", factor: 0, cardDuration: 400 })
                compare(a.plan.cardIn, 0, p)
                compare(a.progress, 1, p)
                a.start(); compare(a.running, false, p)
                a.close(); compare(closedSpy.count, 1, p)
            }
        }

        function test_factor_scales_durations() {
            const a = make({ preset: "pop", speed: "normal", factor: 2 })
            compare(a.plan.cardIn, 520); compare(a.plan.cardOut, 364)
        }

        function test_blades_sweep_moves_blades_not_the_card() {
            const a = make({ preset: "blades", speed: "fast" }, { sweepStyle: true })
            compare(a.plan.card, "sweep"); verify(a.sweeping)
            compare(a.cardScale, 1); compare(a.cardOpacity, 1); compare(a.cardDy, 0)
            compare(a.blade(0, 5, 1000).dx, 1000); compare(a.blade(4, 5, 1000).opacity, 0)
            openFully(a)
            for (let k = 0; k < 5; k++) { compare(a.blade(k, 5, 1000).dx, 0); compare(a.blade(k, 5, 1000).opacity, 1) }
            closeFully(a)
            compare(a.blade(2, 5, 1000).dx, 1000)
        }

        function test_starts_on_the_first_frame_of_its_window() {
            const a = make({ preset: "pop", speed: "fast" }, { window: suite.Window.window })
            tryVerify(() => a.started, 1000, "afterAnimating starts it")
            tryVerify(() => a.progress === 1, 2000)
        }

        function test_close_before_start_is_still_instant_safe() {
            const a = make({ preset: "drop", speed: "fast" })
            closeFully(a)
            a.start()                                      // too late: stays closed
            compare(a.progress, 0)
        }
    }
}
