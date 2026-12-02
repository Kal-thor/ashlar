# Inactive transparency

Hyprland's `decoration:inactive_opacity` for Plasma: windows without focus turn slightly see-through and
the focused window stays opaque. Settings are in **System Settings › Ashlar › Look › Inactive
transparency**, right below *Dim inactive windows*. Off by default.

## Settings

- **Transparency:** Off / Subtle (95%) / Hyprland (90%) / Strong (80%) / Custom (a slider, 30–100%). The
  presets are the `transparencyPresets` array in `kcm/ui/main.qml`; add one there.
- **With dimming:** *Instead of dimming* switches KDE's Dim inactive off; *Alongside* switches it back on.
  Turning transparency Off while it was set to *Instead* gives dimming back.
- **Fade**, **Keep pinned and always-on-top windows opaque**, **Always opaque apps** (the class list).
- **System › Battery saver › Turn off › Inactive-window transparency** (kwinrc `[BatterySaver] InactiveOpacity`,
  default on): translucent windows force KWin to blend everything behind them.
- **Apply:** turning it off unloads the effect, which cancels every animation and restores windows exactly;
  turning it on runs `loadEffect`; other changes run `reconfigureEffect ashlar_inactive_opacity`.

kwinrc `[Effect-ashlar_inactive_opacity]`, declared in `contents/config/main.xml` (without that file
`effect.readConfig` always returns the defaults):

| Key | Default | Meaning |
|---|---|---|
| `[Plugins] ashlar_inactive_opacityEnabled` | false | on/off |
| `Opacity` | 90 | % for unfocused windows (clamped to 10–100) |
| `FadeDuration` | 150 | ms, scaled by Plasma's animation speed (instant when animations are off) |
| `KeepAboveOpaque` | true | pinned and always-on-top windows stay opaque |
| `ExcludeClasses` | `mpv,vlc,org.kde.haruna,celluloid,io.github.celluloid_player.celluloid,smplayer,totem,org.gnome.totem` | always opaque; case-insensitive match on whole tokens of `resourceName resourceClass` |
| `Mode` | alongside | `alongside` or `instead` (of Dim inactive); only the settings page reads it |

## What always stays opaque

- The focused window.
- Fullscreen windows (games, video).
- Picture-in-picture: the caption matches `picture.in.picture`, re-checked when the PiP script sets keepAbove.
- Scratchpad and app pads (`keepAbove + skipSwitcher`); they keep their own dim.
- Pinned and always-on-top windows, unless `KeepAboveOpaque=false`. Even then, pads and PiP stay opaque.
- Anything that isn't a normal window or a dialog: panels, desktop, notifications, OSDs, menus, tooltips,
  applet popups, the lock screen, splash screens.
- Ashlar's overlays (`org.qt-project.qml`: cheat sheet, setup picker) and KRunner.
- Windows with their own opacity: a window seen with opacity < 1 (a Per-app rule or a kwinrulesrc opacity
  rule) is left alone for good, so the rule's value is never multiplied.
- Minimized windows and windows on other desktops.

Browsers playing video can't be detected; add `chromium` or `firefox` to the list if you want them opaque.

## How it works

A JS KWin effect, `ashlar_inactive_opacity` (`kwin/inactive-opacity/`, installed to
`~/.local/share/kwin/effects/ashlar_inactive_opacity/`). It holds one persistent `set()` Opacity animation
per eligible unfocused window, the same mechanism as KDE's Translucency effect.

*Why not KDE's built-in Translucency effect* (key `Inactive`)? It can't leave out scratchpads,
picture-in-picture, pinned windows or a list of apps (it only knows `ExcludeFullScreen`), it multiplies
per-app opacity rules, its fade length is fixed, and its `MoveResize` default (80%) also makes windows
translucent while you drag them.

- **Dim inactive** stays KDE's built-in `diminactive`. The two multiply: with 20% dim and 90% opacity, an
  unfocused window shows 0.9 × its dimmed colour plus 10% of what's behind it.
- **Other desktops:** KWin's `AnimationEffect::prePaintWindow` force-enables painting for any window that
  holds an animation, so a held animation on another desktop's window would make it show through a
  translucent window on the current one. Windows off the current desktop therefore hold no animation: on
  `desktopChanged` and `windowDesktopsChanged` the animation is cancelled without a fade-back (a fade would
  paint them too).
- **Blur:** Better Blur only blurs behind windows that ask for it, so ordinary translucent windows show what's
  behind them sharp, not frosted. Apps that request blur (Konsole with blur, Plasma) look frosted as before.
- Opacity doesn't change geometry, so it doesn't cause stale strips with rounded corners. The animation
  repaints its window every frame while it runs, then stops.
- **Doctor:** `ashlar_inactive_opacity` is in the effect table; warnings for `Opacity` outside 10–100,
  `Mode=instead` with Dim inactive on, and KDE's Translucency effect also setting `Inactive<100` (the two
  would multiply).

## Limitations

- KWin quirk: a window-opacity change made by a script shows only after the client next damages its
  surface, with or without this effect. The tests make the clients repaint once before measuring.
- Video playing in a browser isn't detected (see above).

## Turning it off

- Settings page → Inactive transparency → **Off** → Apply. That unloads the effect and keeps the other settings.
- By hand:
  ```sh
  kwriteconfig6 --file kwinrc --group Plugins --key ashlar_inactive_opacityEnabled false
  qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.unloadEffect ashlar_inactive_opacity
  ```
- Full removal: delete `[Effect-ashlar_inactive_opacity]` and `[Plugins] ashlar_inactive_opacityEnabled` from
  kwinrc, then `kpackagetool6 --type=KWin/Effect --remove ashlar_inactive_opacity`.

## Testing

```sh
node kwin/inactive-opacity/test.cjs       # real main.js in a fake scripted-effect environment
python3 kwin/inactive-opacity/nested-test/nested-test.py <new dir>
ctest --test-dir kcm/build                # transparencyControls
```

- The nested test runs a real, isolated `kwin_wayland --virtual` (private D-Bus and XDG dirs) and measures
  white windows on black with spectacle + magick: inactive ≈ 0.90, active 1.0, exclusions 1.0, reconfigure
  to 80%, `KeepAboveOpaque=false`, alongside Dim inactive, unload back to baseline, no show-through from
  another desktop, and a window's own opacity winning instead of multiplying.
- `python3 kwin/inactive-opacity/live-test.py <new dir>` runs in your session on a spare desktop with its
  own test windows. It refuses a locked screen or a pad holding windows and aborts if the screen locks.
  Opacity is solved independently of background and dimming:
  a = (white_on − black_on) / (white_off − black_off).
- Opt-in settings-page round trip through the real `save()`:
  `QT_QPA_PLATFORM=offscreen KCM_LIVE_TRANSPARENCY_TEST=1 bash kcm/tests/run-backend.sh kcm/build/bin/backend_test liveTransparencyRoundTrip`.
