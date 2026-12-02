// Unit tests for the popup-aware hover focus logic in hover.h (pure, no KWin).
#include "hover.h"
#include <cassert>
#include <iostream>

static HoverWin app(const char *cls = "org.kde.konsole")
{
    HoverWin w;
    w.exists = true;
    w.normal = true;
    w.resourceClass = cls;
    w.resourceName = cls;
    return w;
}

int main()
{
    // ---- who does hover focus: KWin's native policy or this plugin
    {
        assert(popupAwareHover(true, "FocusFollowsMouse"));
        assert(!popupAwareHover(false, "FocusFollowsMouse")); // popup-aware mode off: native FFM
        assert(!popupAwareHover(true, "ClickToFocus"));       // hover focus off
        assert(!popupAwareHover(true, "FocusUnderMouse"));    // other native policies stay native
        assert(!popupAwareHover(true, "FocusStrictlyUnderMouse"));
        std::cout << "PASS plugin takes over only kwinrc FocusFollowsMouse with HoverFocus on\n";
    }
    const SkipList defaults = parseSkipList(kDefaultHoverSkipClasses);

    // ---- skip list parsing
    {
        SkipList s = parseSkipList(" KRunner, org.qt-project.qml ,,  ");
        assert(s.size() == 2);
        assert(matchesSkipList(s, "krunner", ""));
        assert(matchesSkipList(s, "", "ORG.QT-PROJECT.QML"));
        assert(!matchesSkipList(s, "org.kde.konsole", "konsole"));
        assert(parseSkipList("").empty());
        assert(matchesSkipList(defaults, "krunner", "krunner"));
        assert(matchesSkipList(defaults, "org.qt-project.qml", "qml"));
        std::cout << "PASS skip list: trimmed, case-insensitive, class or name\n";
    }

    // ---- classification from flags recorded live (probe/popupprobe.js)
    {
        HoverWin konsole = app();
        assert(popupKind(konsole, defaults) == PopupKind::None);

        HoverWin kickoff; // Kickoff, third-party start menus, clipboard popup: windowType 18
        kickoff.exists = true; kickoff.appletPopup = true; kickoff.skipTaskbar = true; kickoff.skipSwitcher = true;
        kickoff.resourceClass = "org.kde.plasmashell"; kickoff.resourceName = "plasmashell";
        assert(popupKind(kickoff, defaults) == PopupKind::WhileActive);

        HoverWin krunner = app("krunner"); // normal + skip flags, no keepAbove
        krunner.skipTaskbar = krunner.skipSwitcher = krunner.skipPager = true;
        assert(popupKind(krunner, defaults) == PopupKind::WhileActive);

        HoverWin sheet = app("org.qt-project.qml"); // cheat sheet / power menu / setup picker
        sheet.keepAbove = true;
        assert(popupKind(sheet, defaults) == PopupKind::WhileActive);
        assert(popupKind(sheet, parseSkipList("krunner")) == PopupKind::None);

        HoverWin osd; osd.exists = true; osd.osd = true; osd.resourceClass = "org.kde.plasmashell";
        HoverWin note; note.exists = true; note.notification = true; note.resourceClass = "org.kde.plasmashell";
        assert(popupKind(osd, defaults) == PopupKind::WhileActive);
        assert(popupKind(note, defaults) == PopupKind::WhileActive);
        std::cout << "PASS live-probed shell popups, KRunner and qml helpers pause hover while active\n";

        HoverWin menu; menu.exists = true; menu.popupWindow = true; // xdg_popup menu/combo/dropdown
        assert(popupKind(menu, defaults) == PopupKind::WhileOpen);
        HoverWin x11menu; x11menu.exists = true; x11menu.menu = true; // X11 popupMenu/dropdownMenu/comboBox
        assert(popupKind(x11menu, defaults) == PopupKind::WhileOpen);
        HoverWin tip; tip.exists = true; tip.popupWindow = true; tip.tooltip = true;
        assert(popupKind(tip, defaults) == PopupKind::None);
        std::cout << "PASS menus and xdg popups pause while open; tooltips never\n";

        HoverWin dialog = app(); dialog.normal = false; dialog.dialog = true; dialog.transient = true;
        assert(popupKind(dialog, defaults) == PopupKind::WhileActive);
        HoverWin toolPanel = app("org.qt-project.qml"); toolPanel.transient = true; // Qt::Tool child window
        assert(popupKind(toolPanel, parseSkipList("")) == PopupKind::WhileActive);
        HoverWin overlay = app("some.overlay"); overlay.keepAbove = true; overlay.skipTaskbar = true;
        assert(popupKind(overlay, defaults) == PopupKind::WhileActive);
        std::cout << "PASS transient dialogs and keepAbove+skipTaskbar overlays pause while active\n";

        HoverWin pad = app("org.kde.kcalc"); // scratchpad window: keepAbove + all skip flags
        pad.keepAbove = pad.skipTaskbar = pad.skipSwitcher = pad.skipPager = true;
        assert(popupKind(pad, defaults) == PopupKind::None);
        assert(isPadWindow(pad));
        HoverWin pin = app(); pin.keepAbove = true; pin.skipPager = true; // pinned window
        assert(popupKind(pin, defaults) == PopupKind::None);
        assert(!isPadWindow(pin));
        HoverWin panel; panel.exists = true; panel.dock = true; panel.skipTaskbar = panel.skipSwitcher = panel.skipPager = true;
        panel.resourceClass = "org.kde.plasmashell";
        assert(popupKind(panel, parseSkipList("org.kde.plasmashell")) == PopupKind::None);
        assert(!isPadWindow(panel));
        HoverWin desk; desk.exists = true; desk.desktop = true; desk.resourceClass = "org.kde.plasmashell";
        assert(popupKind(desk, parseSkipList("org.kde.plasmashell")) == PopupKind::None);
        std::cout << "PASS scratchpad, pinned windows, panel and desktop are not popups\n";
    }

    // ---- is hover focus paused right now?
    {
        HoverWin a = app(), b = app("org.kde.dolphin");
        a.active = true;
        assert(!hoverPaused({a, b}, defaults));
        HoverWin menu; menu.exists = true; menu.popupWindow = true;
        assert(hoverPaused({a, b, menu}, defaults));
        menu.visible = false; // closed / minimized / other desktop
        assert(!hoverPaused({a, b, menu}, defaults));
        HoverWin kickoff; kickoff.exists = true; kickoff.appletPopup = true;
        assert(!hoverPaused({a, b, kickoff}, defaults)); // open but inactive (pinned popup)
        a.active = false; kickoff.active = true;
        assert(hoverPaused({a, b, kickoff}, defaults));
        HoverWin note; note.exists = true; note.notification = true;
        a.active = true; kickoff.active = false;
        assert(!hoverPaused({a, b, note}, defaults)); // a notification on screen never blocks
        std::cout << "PASS paused while a menu is open or a popup is active, not for inactive popups\n";
    }

    // ---- hover targets
    {
        HoverWin active = app(); active.active = true;
        HoverWin b = app("org.kde.dolphin");
        assert(hoverTarget(b, &active, defaults));
        assert(!hoverTarget(active, &active, defaults)); // already focused
        HoverWin hidden = b; hidden.visible = false;      // minimized = hidden scratchpad
        assert(!hoverTarget(hidden, &active, defaults));
        HoverWin panel = b; panel.normal = false; panel.dock = true;
        HoverWin desk = b; desk.normal = false; desk.desktop = true;
        assert(!hoverTarget(panel, &active, defaults) && !hoverTarget(desk, &active, defaults));
        HoverWin menu = b; menu.normal = false; menu.popupWindow = true;
        HoverWin note = b; note.normal = false; note.notification = true;
        HoverWin noInput = b; noInput.wantsInput = false;
        assert(!hoverTarget(menu, &active, defaults) && !hoverTarget(note, &active, defaults)
               && !hoverTarget(noInput, &active, defaults));
        HoverWin dialog = b; dialog.normal = false; dialog.dialog = true;
        HoverWin utility = b; utility.normal = false; utility.utility = true;
        assert(hoverTarget(dialog, &active, defaults) && hoverTarget(utility, &active, defaults));
        assert(hoverTarget(b, nullptr, defaults)); // nothing focused yet
        HoverWin sheet = b; sheet.resourceClass = "org.qt-project.qml"; sheet.resourceName = "qml";
        HoverWin launcher = b; launcher.normal = false; launcher.appletPopup = true;
        assert(!hoverTarget(sheet, &active, defaults) && !hoverTarget(launcher, &active, defaults));
        HoverWin transientDialog = dialog; transientDialog.transient = true; // e.g. another app's Save dialog
        HoverWin overlay = b; overlay.keepAbove = true; overlay.skipTaskbar = true;
        assert(hoverTarget(transientDialog, &active, defaults) && hoverTarget(overlay, &active, defaults));
        std::cout << "PASS targets: visible app windows only, never desktop/panel/popups/hidden pads\n";

        HoverWin padA = app("org.kde.kcalc");
        padA.keepAbove = padA.skipTaskbar = padA.skipSwitcher = padA.skipPager = true;
        HoverWin padB = padA; padB.resourceClass = "org.kde.kwrite";
        padA.active = true;
        assert(hoverTarget(padB, &padA, defaults));   // between pad windows is fine
        assert(!hoverTarget(b, &padA, defaults));     // not behind the open pad
        assert(hoverTarget(padB, &active, defaults)); // into a shown pad from outside
        HoverWin fs = active; fs.fullScreen = true;
        assert(!hoverTarget(b, &fs, defaults));       // never away from a fullscreen game
        std::cout << "PASS scratchpad hover stays inside an open pad; fullscreen keeps focus\n";
    }

    // ---- tracker: real motion only, delay, popups, warps
    {
        const uintptr_t A = 1, B = 2, C = 3;
        HoverTracker t;
        assert(t.motion(false, A, B, false, true) == HoverAction::Schedule && t.pending == B);
        assert(t.motion(false, B, B, false, true) == HoverAction::None && t.pending == B); // moving inside B
        assert(t.fire(B, false, true));
        assert(t.pending == 0);
        std::cout << "PASS entering a window by real motion schedules it once\n";

        // Windows moving under a still pointer: there is no motion event at all.
        // A 1 px jitter afterwards stays inside whatever is under the pointer now.
        assert(t.motion(false, C, C, false, true) == HoverAction::None);
        std::cout << "PASS no focus without crossing into another window (retile, keyboard focus)\n";

        assert(t.motion(true, B, A, false, true) == HoverAction::None && t.pending == 0); // warp
        t.motion(false, A, B, false, true);
        assert(t.motion(true, B, A, false, true) == HoverAction::Cancel && t.pending == 0);
        std::cout << "PASS pointer warps never focus and cancel a pending hover\n";

        t.motion(false, A, B, false, true);
        assert(t.motion(false, B, A, false, false) == HoverAction::Cancel); // back into the active window
        assert(!t.fire(B, false, true));
        t.motion(false, A, B, false, true);
        assert(!t.fire(C, false, true)); // pointer no longer over B when the delay ends
        t.motion(false, A, B, false, true);
        assert(!t.fire(B, true, true));  // a popup opened during the delay
        t.motion(false, A, B, false, true);
        t.activated(false);              // keyboard focus change during the delay
        assert(!t.fire(B, false, true));
        std::cout << "PASS the delay is re-checked: leave, popup or keyboard focus cancels\n";

        HoverTracker p;
        assert(p.motion(false, A, B, true, true) == HoverAction::None); // popup open: swallowed
        assert(p.pending == 0 && p.resume);
        assert(p.motion(false, B, B, true, true) == HoverAction::None);
        assert(p.motion(false, B, B, false, true) == HoverAction::Schedule && p.pending == B); // popup closed
        assert(!p.resume);
        std::cout << "PASS hover resumes on the first real motion after a popup closes\n";

        HoverTracker q;
        q.motion(false, A, B, true, true);
        q.activated(true); // the popup closing hands focus back: keep the resume
        assert(q.resume);
        q.activated(false); // a keyboard focus change: drop it
        assert(!q.resume);
        assert(q.motion(false, B, B, false, true) == HoverAction::None);
        q.motion(false, A, B, true, true);
        q.motion(true, B, B, false, true); // a warp drops it too
        assert(!q.resume);
        std::cout << "PASS resume survives the popup's own focus hand-back, not keyboard focus or warps\n";
    }
}
