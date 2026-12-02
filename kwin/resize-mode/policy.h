// SPDX-License-Identifier: GPL-3.0-or-later
// Ashlar resize mode: pure key policy (no Qt/KWin), tested by test.cpp.
// Key codes are Qt::Key values; the effect passes QKeyEvent::key() straight in.
#pragma once
#include <cctype>
#include <string>

namespace keymode {

namespace Key {
enum : int {
    Escape = 0x01000000, Return = 0x01000004, Enter = 0x01000005,
    Left = 0x01000012, Up = 0x01000013, Right = 0x01000014, Down = 0x01000015,
    Shift = 0x01000020, Control = 0x01000021, Meta = 0x01000022, Alt = 0x01000023,
    CapsLock = 0x01000024, NumLock = 0x01000025, SuperL = 0x01000053, SuperR = 0x01000054,
    HyperL = 0x01000056, HyperR = 0x01000057, AltGr = 0x01001103,
    Space = 0x20, H = 'H', J = 'J', K = 'K', L = 'L', R = 'R',
};
}

struct Mods {
    bool shift = false, ctrl = false, alt = false, meta = false;
};

enum class Verdict { Ignore, Exit, Dispatch };
struct Decision {
    Verdict verdict;
    std::string action;   // float-tools action to invoke when Dispatch
};

inline bool isModifier(int key)
{
    switch (key) {
    case Key::Shift: case Key::Control: case Key::Meta: case Key::Alt: case Key::AltGr:
    case Key::SuperL: case Key::SuperR: case Key::HyperL: case Key::HyperR:
    case Key::CapsLock: case Key::NumLock:
        return true;
    default:
        return false;
    }
}

// Every non-modifier press is consumed while the mode holds the keyboard grab:
// mapped keys step, Esc/Enter/Meta+anything (incl. Meta+R) and unknown keys exit.
inline Decision classify(int key, Mods m, bool release)
{
    if (release || isModifier(key)) return {Verdict::Ignore, {}};
    if (m.meta || key == Key::Escape || key == Key::Return || key == Key::Enter) return {Verdict::Exit, {}};
    const char *dir = nullptr, *resize = nullptr;
    switch (key) {
    case Key::Left: case Key::H: dir = "Left"; resize = "Narrower"; break;
    case Key::Right: case Key::L: dir = "Right"; resize = "Wider"; break;
    case Key::Up: case Key::K: dir = "Up"; resize = "Shorter"; break;
    case Key::Down: case Key::J: dir = "Down"; resize = "Taller"; break;
    default: return {Verdict::Exit, {}};
    }
    if (m.alt || m.ctrl) return {Verdict::Dispatch, std::string(m.shift ? "FloatMoveBig" : "FloatMove") + dir};
    return {Verdict::Dispatch, std::string("ResizeMode") + resize + (m.shift ? "Big" : "")};
}

// "Shift+Alt+Left" style names for the D-Bus test hook.
inline bool parse(const std::string &name, int &key, Mods &m)
{
    m = {};
    std::string rest = name;
    for (;;) {
        const auto plus = rest.find('+');
        if (plus == std::string::npos) break;
        const std::string mod = rest.substr(0, plus);
        if (mod == "Shift") m.shift = true;
        else if (mod == "Ctrl") m.ctrl = true;
        else if (mod == "Alt") m.alt = true;
        else if (mod == "Meta") m.meta = true;
        else return false;
        rest = rest.substr(plus + 1);
    }
    static const struct { const char *n; int k; } names[] = {
        {"Left", Key::Left}, {"Right", Key::Right}, {"Up", Key::Up}, {"Down", Key::Down},
        {"Escape", Key::Escape}, {"Return", Key::Return}, {"Enter", Key::Enter}, {"Space", Key::Space},
    };
    for (const auto &n : names)
        if (rest == n.n) { key = n.k; return true; }
    if (rest.size() == 1 && std::isalpha(static_cast<unsigned char>(rest[0]))) {
        key = std::toupper(static_cast<unsigned char>(rest[0]));
        return true;
    }
    return false;
}

inline int clampTimeout(int seconds)
{
    return seconds < 1 ? 1 : seconds > 60 ? 60 : seconds;
}

}
