#pragma once
// Pure decision logic for popup-aware focus follows mouse (no KWin types, so
// it is unit-tested by hover_test.cpp). main.cpp turns KWin windows into
// HoverWin values and runs HoverTracker from its InputEventSpy.
//
// Why: KDE's native FocusFollowsMouse focuses whatever the pointer crosses.
// Plasma applet popups, KRunner, the clipboard popup and Qt menus close when
// their window (or their parent) loses focus, so crossing another window on
// the way closed them. Here hover focus pauses while such a popup is up.
#include <algorithm>
#include <cctype>
#include <cstdint>
#include <string>
#include <vector>

// kwinrc [Effect-ashlar_cursorfocus] HoverSkipClasses default. Windows of
// these apps pause hover focus while they have focus. org.qt-project.qml is
// the class of our cheat sheet, power menu and setup picker.
inline constexpr const char *kDefaultHoverSkipClasses = "krunner,org.kde.krunner,org.qt-project.qml";

using SkipList = std::vector<std::string>;

// The plugin replaces native hover focus only when the user chose KDE's
// FocusFollowsMouse in kwinrc AND popup-aware hover (HoverFocus) is on. It
// then forces KWin's runtime policy to ClickToFocus (never written to kwinrc)
// and focuses on hover itself. Without the plugin, native FFM keeps working.
inline bool popupAwareHover(bool hoverFocusKey, const std::string &kwinrcFocusPolicy)
{
    return hoverFocusKey && kwinrcFocusPolicy == "FocusFollowsMouse";
}

inline std::string lowerTrimmed(const std::string &s)
{
    size_t a = 0, b = s.size();
    while (a < b && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
    std::string out = s.substr(a, b - a);
    std::transform(out.begin(), out.end(), out.begin(), [](unsigned char c) { return std::tolower(c); });
    return out;
}

// Comma-separated, case-insensitive, surrounding spaces and empty entries ignored.
inline SkipList parseSkipList(const std::string &text)
{
    SkipList out;
    size_t start = 0;
    while (start <= text.size()) {
        size_t end = text.find(',', start);
        if (end == std::string::npos) end = text.size();
        std::string item = lowerTrimmed(text.substr(start, end - start));
        if (!item.empty()) out.push_back(item);
        start = end + 1;
    }
    return out;
}

// An entry matches the window's resource class or resource name exactly.
inline bool matchesSkipList(const SkipList &list, const std::string &resourceClass, const std::string &resourceName)
{
    const std::string c = lowerTrimmed(resourceClass), n = lowerTrimmed(resourceName);
    for (const auto &item : list) {
        if ((!c.empty() && item == c) || (!n.empty() && item == n)) return true;
    }
    return false;
}

// A window, reduced to the flags the decisions need (all read from KWin).
struct HoverWin {
    bool exists = false;
    bool visible = true;       // not deleted/minimized/hidden; on the current desktop+activity
    bool active = false;
    bool normal = false;
    bool dialog = false;
    bool utility = false;
    bool desktop = false;
    bool dock = false;
    bool menu = false;         // X11 popupMenu / dropdownMenu / comboBox / menu types
    bool popupWindow = false;  // xdg_popup (Qt/GTK/Electron menus, combos) or internal popup
    bool tooltip = false;      // tooltip or drag-and-drop icon
    bool appletPopup = false;  // Plasma applet popup: Kickoff, third-party start menus, clipboard, tray...
    bool notification = false; // notification or critical notification
    bool osd = false;
    bool transient = false;    // has a parent window (dialogs, Qt::Tool children)
    bool keepAbove = false;
    bool skipTaskbar = false;
    bool skipPager = false;
    bool skipSwitcher = false;
    bool fullScreen = false;
    bool wantsInput = true;
    std::string resourceClass;
    std::string resourceName;
};

enum class PopupKind {
    None,
    WhileOpen,   // pauses hover while it is on screen: menus close with their parent's focus
    WhileActive, // pauses hover while it has focus: closes when it loses focus
};

// Scratchpad windows: keepAbove + skipSwitcher + skipPager on an app window.
inline bool isPadWindow(const HoverWin &w)
{
    return w.keepAbove && w.skipSwitcher && w.skipPager && (w.normal || w.dialog || w.utility) && !w.desktop && !w.dock;
}

inline PopupKind popupKind(const HoverWin &w, const SkipList &skip)
{
    if (!w.exists || w.desktop || w.dock || w.tooltip) return PopupKind::None;
    if (w.menu || w.popupWindow) return PopupKind::WhileOpen;
    if (w.appletPopup || w.notification || w.osd) return PopupKind::WhileActive;
    if (isPadWindow(w)) return PopupKind::None;
    if (matchesSkipList(skip, w.resourceClass, w.resourceName)) return PopupKind::WhileActive;
    if (w.transient) return PopupKind::WhileActive;
    if (w.keepAbove && w.skipTaskbar && !w.skipPager) return PopupKind::WhileActive;
    return PopupKind::None;
}

// Hover focus waits while a menu is open or a popup-like window has focus.
inline bool hoverPaused(const std::vector<HoverWin> &windows, const SkipList &skip)
{
    for (const auto &w : windows) {
        if (!w.exists || !w.visible) continue;
        const PopupKind k = popupKind(w, skip);
        if (k == PopupKind::WhileOpen || (k == PopupKind::WhileActive && w.active)) return true;
    }
    return false;
}

// May hovering `t` give it focus? `active` is the focused window or nullptr.
inline bool hoverTarget(const HoverWin &t, const HoverWin *active, const SkipList &skip)
{
    if (!t.exists || !t.visible || t.active || !t.wantsInput) return false;
    if (t.desktop || t.dock || !(t.normal || t.dialog || t.utility)) return false;
    // Never INTO a menu, shell popup or skip-listed app. Inactive dialogs and
    // overlays are fine: focusing them closes nothing.
    if (popupKind(t, skip) == PopupKind::WhileOpen || t.appletPopup || t.notification || t.osd
        || matchesSkipList(skip, t.resourceClass, t.resourceName)) {
        return false;
    }
    if (active && active->exists) {
        if (active->fullScreen) return false;                       // games, videos
        if (isPadWindow(*active) && !isPadWindow(t)) return false;  // an open scratchpad acts like a desktop
    }
    return true;
}

enum class HoverAction { None, Schedule, Cancel };

// Window ids are opaque (pointers in KWin, small ints in tests); 0 = none.
// before/after: window under the pointer just before and after a motion
// event, both looked up in the CURRENT layout. So a window that moved or
// appeared under a still pointer never counts as "entered".
struct HoverTracker {
    uintptr_t pending = 0;
    bool resume = false; // an enter was swallowed by a popup; the next real motion counts as one

    HoverAction cancelPending()
    {
        if (!pending) return HoverAction::None;
        pending = 0;
        return HoverAction::Cancel;
    }

    HoverAction motion(bool warp, uintptr_t before, uintptr_t after, bool paused, bool eligible)
    {
        if (warp) {
            resume = false;
            return cancelPending();
        }
        if (paused) {
            if (before != after) resume = true;
            return cancelPending();
        }
        if (before == after && !resume) return HoverAction::None; // moving inside one window
        resume = false;
        if (!eligible || !after) return cancelPending();
        pending = after;
        return HoverAction::Schedule;
    }

    // The delay ended: focus only if the pointer is still over that window.
    bool fire(uintptr_t under, bool paused, bool eligible)
    {
        const bool ok = pending && under == pending && !paused && eligible;
        pending = 0;
        return ok;
    }

    // Focus changed by something other than hover. fromPopup: the window that
    // lost focus was a popup (it closed and handed focus back).
    void activated(bool fromPopup)
    {
        pending = 0;
        if (!fromPopup) resume = false;
    }
};
