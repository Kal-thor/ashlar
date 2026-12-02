// Unit tests for the resize-mode key policy: ctest (or ./keymode_policy_test).
#include "policy.h"
#include <cassert>
#include <cstdio>
#include <string>

using namespace keymode;

static std::string act(int key, Mods m = {}, bool release = false)
{
    const Decision d = classify(key, m, release);
    if (d.verdict == Verdict::Exit) return "exit";
    if (d.verdict == Verdict::Ignore) return "ignore";
    return d.action;
}

int main()
{
    // Arrows and H/J/K/L resize (Hyprland submap semantics: right/down grow).
    assert(act(Key::Right) == "ResizeModeWider");
    assert(act(Key::L) == "ResizeModeWider");
    assert(act(Key::Left) == "ResizeModeNarrower");
    assert(act(Key::H) == "ResizeModeNarrower");
    assert(act(Key::Down) == "ResizeModeTaller");
    assert(act(Key::J) == "ResizeModeTaller");
    assert(act(Key::Up) == "ResizeModeShorter");
    assert(act(Key::K) == "ResizeModeShorter");
    std::puts("PASS arrows and HJKL resize");

    Mods shift; shift.shift = true;
    assert(act(Key::Right, shift) == "ResizeModeWiderBig");
    assert(act(Key::K, shift) == "ResizeModeShorterBig");
    std::puts("PASS Shift = big step");

    Mods alt; alt.alt = true;
    Mods ctrl; ctrl.ctrl = true;
    Mods altShift; altShift.alt = true; altShift.shift = true;
    assert(act(Key::Left, alt) == "FloatMoveLeft");
    assert(act(Key::L, ctrl) == "FloatMoveRight");
    assert(act(Key::Up, alt) == "FloatMoveUp");
    assert(act(Key::J, alt) == "FloatMoveDown");
    assert(act(Key::Down, altShift) == "FloatMoveBigDown");
    std::puts("PASS Alt/Ctrl move instead, Alt+Shift big move");

    assert(act(Key::Escape) == "exit");
    assert(act(Key::Return) == "exit");
    assert(act(Key::Enter) == "exit");
    Mods meta; meta.meta = true;
    assert(act(Key::R, meta) == "exit");
    assert(act(Key::Right, meta) == "exit");
    assert(act('A') == "exit");
    assert(act(Key::Space) == "exit");
    std::puts("PASS Esc/Enter/Meta+R and any other key exit");

    for (int k : {Key::Shift, Key::Control, Key::Alt, Key::Meta, Key::AltGr, Key::SuperL, Key::SuperR, Key::CapsLock, Key::NumLock})
        assert(act(k) == "ignore");
    assert(act(Key::Right, {}, true) == "ignore");
    assert(act(Key::Escape, {}, true) == "ignore");
    std::puts("PASS modifier presses and all releases are ignored");

    // Test hook names (D-Bus Key("Shift+Left")).
    int key = 0; Mods m;
    assert(parse("Shift+Left", key, m) && key == Key::Left && m.shift && !m.alt);
    assert(parse("Alt+h", key, m) && key == Key::H && m.alt);
    assert(parse("Escape", key, m) && key == Key::Escape);
    assert(!parse("Bogus", key, m));
    std::puts("PASS key-name parser for the D-Bus test hook");

    // Timeout clamp: 1..60 s, default 5.
    assert(clampTimeout(0) == 1 && clampTimeout(5) == 5 && clampTimeout(600) == 60);
    std::puts("PASS timeout clamp");
    return 0;
}
