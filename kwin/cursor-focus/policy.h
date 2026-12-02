#pragma once
#include <algorithm>
#include <cstdint>

// Pure decision logic for "cursor follows keyboard focus" (no KWin types, so
// it is unit-tested by test.cpp).
//
// One conservative token per modified keyboard event. Pointer/touch/tablet
// input cancels it. No timers/polling: the next activation consumes it or it
// expires after windowMs.
struct FocusPolicy {
    int64_t armed = -1;
    int64_t windowMs = 250;
    bool onlyOutside = true;

    void keyboard(int64_t now, bool modified) { armed = modified ? now : -1; }
    void cancel() { armed = -1; }

    // A key event. Non-modifier presses arm only while Meta/Alt/Ctrl is held.
    // Releasing a modifier re-arms a still-live token, because Alt+Tab style
    // switchers activate on release, possibly long after the press.
    void key(int64_t now, bool pressed, bool isModifierKey, bool modifierHeld)
    {
        if (pressed && !isModifierKey) {
            keyboard(now, modifierHeld);
        } else if (!pressed && isModifierKey && armed >= 0) {
            keyboard(now, true);
        }
    }

    bool consume(int64_t now, bool blocked, bool inside)
    {
        const bool ok = armed >= 0 && now >= armed && now - armed <= windowMs;
        cancel();
        return ok && !blocked && !(onlyOutside && inside);
    }
};

// The newly activated window, reduced to what the policy needs.
struct WindowState {
    bool exists = false;
    bool deleted = false;
    bool minimized = false; // hidden scratchpad windows are minimized
    bool hidden = false;
    bool onCurrentDesktop = false;
    bool normalOrDialog = false;
    bool fullScreen = false;
    bool moveResize = false;
};

// globalBlock: screen locked, button held, pointer constrained, no warping,
// or any window in an interactive move/resize.
inline bool eligible(const WindowState &w, bool globalBlock)
{
    return !globalBlock && w.exists && !w.deleted && !w.minimized && !w.hidden
        && w.onCurrentDesktop && w.normalOrDialog && !w.fullScreen && !w.moveResize;
}

struct Point {
    double x;
    double y;
};

inline Point targetPoint(double x, double y, double width, double height, int xPercent, int yPercent)
{
    const int px = std::clamp(xPercent, 10, 90);
    const int py = std::clamp(yPercent, 10, 90);
    return {x + width * px / 100.0, y + height * py / 100.0};
}
