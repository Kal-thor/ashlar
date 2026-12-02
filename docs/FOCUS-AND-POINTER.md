# Focus and pointer: cursor follows focus, focus follows mouse

Two independent options: the pointer jumps into a window that gets keyboard focus, and hovering a window
focuses it without closing open popups. Both live in **System Settings › Ashlar › Windows › Focus and
pointer** and are **off by default**.

One C++ KWin plugin, `ashlar_cursorfocus` (`kwin/cursor-focus`), does both: `CursorFollowsFocus` (the warp)
and `HoverFocus` (popup-aware hover). It is built as an effect so KWin can load and unload it, but it
paints nothing (`isActive()` is always false). The settings page enables it
(`[Plugins] ashlar_cursorfocusEnabled`) when cursor warp is on, or hover is on in popup-aware mode.

## Cursor follows keyboard focus

When a window gets focus from the keyboard (a Meta/Alt/Ctrl shortcut, Alt+Tab), the pointer moves into it.

### Settings

kwinrc `[Effect-ashlar_cursorfocus]`:

| Key | Default | Meaning |
|---|---|---|
| `CursorFollowsFocus` | true (absent = on) | the warp |
| `XPercent`, `YPercent` | 50, 50 (10–90) | where in the window the pointer lands |
| `OnlyOutside` | true | only warp if the pointer is outside the window |

The page offers: Centre if the pointer is outside (default), Centre always, Upper centre (Y 30%) if
outside, and Custom (spin boxes + checkbox).

### How it decides

- An `InputEventSpy` sees every input event before KWin's shortcut filters. A non-modifier key pressed
  while Meta/Alt/Ctrl is held arms a single-use token for 250 ms. Releasing a modifier re-arms a still
  live token, so Alt+Tab held for a while warps when Alt is released.
- Any pointer motion, button, scroll, touch, tablet or swipe input cancels the token. So click and hover
  focus never warp, and the warp's own motion finds no token (no feedback loop).
- On `windowActivated` the token is consumed. The warp happens only if the new window is a visible
  normal or dialog window: not minimized (hidden scratchpads are minimized), not on another desktop or
  activity, not fullscreen, not being moved or resized. It also skips while the screen is locked, a
  mouse button is held, the pointer is constrained (games) or any window is in an interactive move/resize.
- Visible scratchpad windows are normal windows, so the warp moves into them like any other.

Pure logic is in `policy.h`.

## Focus follows mouse

### Why popup-aware

KDE's native `FocusFollowsMouse` focuses every window the pointer crosses. Plasma applet popups (Kickoff,
the clipboard popup, tray and clock popups), KRunner, Ashlar's QML overlays and Qt menus close when they
(or their parent app) lose focus, so moving the pointer across another window on the way to the popup
closes it. Popup-aware hover pauses while such a popup is up.

### Settings

- **Focus follows mouse hover** on writes `[Windows] FocusPolicy=FocusFollowsMouse`, `AutoRaise=false`, and
  `HoverFocus=true` unless it was explicitly set false. Off writes `ClickToFocus` (KWin's default) and
  keeps `HoverFocus` for next time.
- **Keep popups open (popup-aware hover)**, on by default: `[Effect-ashlar_cursorfocus] HoverFocus`. Off means
  KDE's own `FocusFollowsMouse` handles hover and the plugin is only loaded for the warp.
- Delay and raise are KDE's shared `[Windows]` keys: `DelayFocusInterval`, `AutoRaise`, `AutoRaiseInterval`.
- **Popup apps:** `HoverSkipClasses` (comma separated, class or resource name, case-insensitive). Default
  `krunner,org.kde.krunner,org.qt-project.qml` (KRunner is a plain normal window with skip flags; the cheat
  sheet, power menu and setup picker are `org.qt-project.qml`). **Reset app list** restores it.
- `HoverDebug=true` in the same group logs `ASHLAR_HOVER:` lines (schedule, paused, focus, skip, warps) to
  the journal.

Apply runs `reconfigureEffect ashlar_cursorfocus`, KWin `reconfigure`, then loads or unloads the effect if
its `[Plugins]` key changed.

### How it works (`hover.h`)

- **Switching.** kwinrc keeps `FocusPolicy=FocusFollowsMouse`, which is also what System Settings › Window
  Behaviour shows. When `HoverFocus=true` and that policy is set, the loaded plugin sets KWin's
  **runtime** policy to `ClickToFocus` (never written to kwinrc) and does hover focus itself. It re-applies
  this on every KWin reconfigure (`Options::configChanged`) and restores the native policy, delay and
  raise when it is unloaded or the mode is switched off. `supportInformation` shows the runtime policy
  (`focusPolicy: ClickToFocus` = popup-aware is active).
  - *Why not write `ClickToFocus` to kwinrc:* without the plugin (e.g. a stale build after a KWin update,
    before the next login) KDE's own focus follows mouse keeps working; popups just close again until the
    rebuilt plugin loads.
- **Real motion only.** Warps (`event->warp`, e.g. cursor follows focus) never count. On each motion the
  window under the old and the new position are looked up in the current layout, so a window that
  retiles, opens or moves under a still pointer is never "entered", and jitter inside the current window
  never steals focus back after a keyboard focus change.
- **Delay.** When `DelayFocusInterval` ends, the pointer must still be over that window and nothing may
  block. Any other focus change (keyboard, click, a new window) cancels a pending hover. Focus uses
  `Workspace::requestFocus` (no raise); raise only with `AutoRaise=true` after `AutoRaiseInterval`.
- **Pauses.** While any of these is up, crossing windows does nothing; the first real motion after it
  closes focuses the window under the pointer:
  - open: menus, dropdowns, combo boxes (`isPopupWindow()`: xdg_popup and internal popups such as the
    Alt+F3 window menu; X11 popup/dropdown/combo windows). Tooltips never pause.
  - focused: Plasma applet popups (`isAppletPopup()`: Kickoff, clipboard, tray, clock), notifications/OSD
    (only if they have focus), transient windows (dialogs of the focused app, Qt::Tool popups),
    keepAbove + skipTaskbar overlays that aren't scratchpads, and skip-listed apps.
  - globally: screen locked, a mouse button held, constrained pointer, a move/resize, a fullscreen
    effect (Overview) or mouse interception.
- **Targets.** Visible app windows (normal/dialog/utility that want input) only. Never the desktop, the
  panel, menus, applet popups, notifications/OSD, skip-listed apps, minimized windows (hidden
  scratchpads) or windows on other desktops. While a scratchpad window has focus, hover only moves
  between pad windows. A fullscreen window keeps focus.

How common popups are classified (from `kwin/cursor-focus/probe/live-probe.py`):

| Popup | Flags KWin reports | Rule that pauses hover |
|---|---|---|
| KRunner | class `krunner`, normal, skipTaskbar/Switcher/Pager | skip list |
| Kickoff, clipboard popup | `org.kde.plasmashell`, window type 18 (applet popup) | applet popup (focused) |
| OSD, notification | never focused | doesn't pause |
| Cheat sheet | `org.qt-project.qml`, normal, keepAbove | skip list |
| Qt::Tool popup window | normal, transient | transient |
| Qt menu / combo box | xdg_popup (`popupWindow=true`) | open menu |

### KDE native mode

With **Keep popups open** off, KDE's `FocusFollowsMouse` handles hover. In KWin's
`Window::pointerEnterEvent` it only changes focus when the pointer actually moved. `FocusUnderMouse` and
`FocusStrictlyUnderMouse` are avoided because they refocus on retile.

## Both on

The warp lands inside the window that already has focus, so the enter event it causes is a no-op. Warps
are `warp=true` motion, so they never count as hover motion and they cancel a pending hover; hover's own
activation finds no keyboard token. No oscillation or snapping was seen in the nested test.

## Loading and rebuilding

- `loadEffect ashlar_cursorfocus` works in the running KWin for a plugin that hasn't been loaded in that
  session yet, so the first enable needs no login.
- Once a `.so` is loaded, KWin keeps that code mapped for the life of the process: **a rebuilt plugin only
  takes effect after the next login.** `ashlar-doctor` warns when the loaded build is older.
- It is built against KWin's private API. A stale build fails to load (the option then does nothing; KWin
  doesn't crash). `ashlar-rebuild` rebuilds it automatically after KWin updates (stamp = source hash + KWin
  version) and asks you to log in again; manually: `ashlar-rebuild cursorfocus`. See
  `docs/HEALTH-AND-UPDATES.md`.
- Installed at `~/.local/lib/qt6/plugins/kwin/effects/plugins/ashlar_cursorfocus.so`.

## Limitations

- Keyboard focus is inferred from a recent modified key. A window that activates by itself within 250 ms
  of an unrelated Ctrl/Alt/Meta shortcut warps too (e.g. Ctrl+N opening a window). Launch-or-focus that
  launches an app usually maps the window after more than 250 ms, so it doesn't warp; focusing an
  existing window does.
- D-Bus `invokeShortcut` has no key event, so shortcuts triggered that way never warp.
- Real xdg_popup menus were verified in a nested compositor; app context menus rely on the same
  `isPopupWindow()` flag. X11 (Xwayland) menus rely on their window types (unit-tested only).
- Pinned (keep-open) Plasma popups don't pause hover while unfocused (they don't close on focus loss anyway).
- Multi-monitor: the warp targets the window's frame, so warping to another output should work, but it is
  untested.

## Testing

```sh
cmake -S kwin/cursor-focus -B kwin/cursor-focus/build && cmake --build kwin/cursor-focus/build
ctest --test-dir kwin/cursor-focus/build          # focus_policy_test, hover_policy_test
python3 kwin/cursor-focus/nested-test/nested-test.py kwin/cursor-focus/build/bin <new dir>
ctest --test-dir kcm/build                        # focusControls
```

- The nested test runs an isolated `kwin_wayland --virtual` (own XDG dirs, private D-Bus) and drives it with
  real keyboard/pointer events through `org_kde_kwin_fake_input`. It covers warps, hover, delay, popups
  (a close-on-deactivate window and a real right-click menu stay open while crossing windows), reconfigure,
  unload/load, and a `native` negative control where KDE's FFM closes both popups. Overview/WindowView and
  the Meta modifier-only shortcut are disabled in its kwinrc because their QML crashes in the isolated
  environment.
- `kwin/cursor-focus/live-test/live-test.py <new dir>` moves the real pointer (ydotool) on a spare desktop
  between test windows and checks that KRunner, Kickoff and the clipboard popup stay open. It cleans up
  after itself; read it before running it.
- Opt-in settings-page round trip through the real `save()`:
  `KCM_LIVE_FOCUS_TEST=1 bash kcm/tests/run-backend.sh kcm/build/bin/backend_test liveFocusRoundTrip`.
