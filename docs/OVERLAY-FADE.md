# Overlay menus: open/close fade and menu animations

Ashlar's full-screen overlay menus (theme picker, power menu, cheat sheet, setup picker) open and close
with a plain fade of the dimmed backdrop instead of KWin's zoom, and the menu card can play a small
animation of its own. One setting covers all four: **System Settings › Ashlar › Look › Menus › Menu animation**.

## The overlays

They are plain `/usr/lib/qt6/bin/qml` windows started by the D-Bus helper (`tools/ashlar-helper`):

| Overlay | QML | Shortcut action |
|---|---|---|
| Theme picker | `tools/themepicker/themepicker.qml` | `ThemePicker` (Meta+Ctrl+Shift+Space) |
| Power menu | `tools/power/powermenu.qml` | `PowerMenu` (Meta+X) |
| Cheat sheet | `tools/cheatsheet/cheatsheet.qml` | `ShowCheatSheet` (Meta+/) |
| Setup picker | `tools/setups/picker.qml` | `SetupPicker` (Meta+O) |

All four are class `org.qt-project.qml`, normal window type, frameless and full screen, with a translucent
dim (`Qt.rgba(0,0,0,0.55)`) as the window colour.

## Why a separate effect

KWin's **Scale** effect (the window open/close zoom) animates every managed normal or dialog window. The
overlays qualify, so Scale zoomed them from 0.8 with opacity 0 over about 200 ms on open and the reverse
on close. Because the whole window is the full-screen dim, the dim visibly "grew in" with the card.

## The effect: `ashlar_overlay_fade` (`kwin/overlay-fade`)

- On `windowAdded`/`windowClosed` it grabs exactly the overlays with
  `effect.grab(w, Effect.WindowAddedGrabRole / WindowClosedGrabRole)`. Scale checks `isGrabbed` before
  animating and cancels its own animation when another effect grabs later, so load order doesn't matter.
- Match: class ends in `org.qt-project.qml` **and** the window is full screen (`fullScreen` or covering its
  output), managed, undecorated, not a popup, normal or dialog. Other windows keep Scale.
- It plays a plain opacity fade (no scale, no geometry change). The window is shown on its first frame;
  only the opacity ramps, so nothing is added to the open time.
- No window flags change, so focus, close-on-focus-loss, keepAbove, Krohnkite (which ignores full-screen
  frameless windows), the scratchpad and the cursor-focus skip list behave as before.
- Enabled with `[Plugins] ashlar_overlay_fadeEnabled` (on by default).

Install or update without a login:

```sh
kpackagetool6 --type=KWin/Effect -i kwin/overlay-fade      # -u to update
qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.loadEffect ashlar_overlay_fade
```

After an update use `reconfigureEffect` or unload and load again.

## Menu animation presets

| Preset | Dim (KWin effect) | Menu card (QML) |
|---|---|---|
| **Fade** (default) | fades | no motion of its own; fades with the dim |
| **Pop** | fades | grows from 82% with a small overshoot (OutBack) |
| **Slide up** | fades | rises 12% of the screen height (OutQuint) |
| **Drop** | fades | comes down 12% with a slight bounce (OutBack) |
| **Blades sweep** | fades | slides in from the right (starts 60% of the width away, 1.5× the time, OutCubic). In the theme picker's Blades style, the blades fly in one after another from a full screen width away (2× the time). |
| **None** | instant | instant |
| **Custom** | *Dim fade* ms | *Menu card* (Fade / Pop / Slide up / Drop / Slide from the side), *Card time* ms, *Curve* (OutCubic / OutBack / OutQuint / Linear) |

- **Speed** (presets): Fast 160 / Normal 260 / Relaxed 400 ms for the card. The dim takes 0.6× of that, so
  the card's motion is what you see.
- **Closing** plays the reverse in 0.7× the time with the mirrored curve (OutCubic → InCubic, OutBack →
  InBack, …). The overlay prints its choice first (`HYPRTHEME apply`, `HYPRPOWER run`, `HYPRPICK`) and then
  animates out; the helper acts on the line at once, so a choice is never delayed by the animation.
- Plasma's animation speed (kdeglobals `[KDE] AnimationDurationFactor`) scales everything; 0 (e.g. the
  battery saver's "no animations") makes it instant.
- **Try it** opens the cheat sheet with the applied settings.

### Settings keys

kwinrc `[Effect-ashlar_overlay_fade]` (the effect can only read its own group, so the shared keys live there):

| Key | Values | Default |
|---|---|---|
| `MenuAnimation` | fade, pop, slide, drop, blades, none, custom | absent = Fade at `FadeInDuration`/`FadeOutDuration`; unknown = Fade |
| `MenuSpeed` | fast, normal, relaxed | normal |
| `CustomDimDuration`, `CustomCardDuration` | ms 0–1000 | 260 |
| `CustomCardStyle` | fade, pop, slide, drop, side | pop |
| `CustomEasing` | OutCubic, OutBack, OutQuint, Linear | OutCubic |
| `FadeInDuration`, `FadeOutDuration` | ms, 0 = instant, capped at 1000 | 100; only used while `MenuAnimation` is absent |

All keys are declared in `kwin/overlay-fade/contents/config/main.xml`. The settings page stages them until
Apply, which writes them and calls `reconfigureEffect ashlar_overlay_fade`. **Defaults** deletes the keys,
so the default is the plain 100 ms fade.

## How it works

- `tools/overlay/overlayanim.js`: pure logic (plan per preset/speed/custom/factor, card values, curves,
  blade stagger). The effect carries a verbatim copy of `dimDurations()` and its constants;
  `kwin/overlay-fade/test.cjs` fails if the copies drift.
- `tools/ashlar_menuanim.py`: the helper reads the group straight from kwinrc on every open (no
  `kreadconfig6` on the open path) and passes it as `"anim"` in each overlay's JSON, plus the animation
  factor. The overlays need no reload.
- `tools/overlay/OverlayAnim.qml`: the shared component. It starts on the window's first frame
  (`afterAnimating`), so the window maps exactly as without it, and is driven by a wall-clock
  `FrameAnimation`: slow first frames of a fresh window make it skip ahead rather than lag. It exposes
  `cardScale`/`cardOpacity`/`cardDy`/`dim`, `blade(k, n, width)` for the sweep, and `close()` → `closed()`.
- Each overlay sets the window colour to the dim (`0.55 * anim.dim`; the theme picker uses each style's
  own alpha) and applies scale/opacity/offset to the card layer only, so nothing that covers the screen
  ever scales.
- **Closing without fighting the effect:** for moving cards the QML animates the card out and fades its own
  dim in the same time (Blades sweep: the dim waits for the blades), then quits; the effect's close fade
  then runs on an already transparent window. Static cards (Fade, None, absent) quit at once and the
  effect's close fade does it all. A close by key (the helper sends SIGTERM, e.g. Meta+/ again) can't
  animate in QML; the effect's fade covers it.
- **Debug:** `touch $XDG_RUNTIME_DIR/ashlar-menuanim-debug` makes every overlay log
  `MENUANIM <name> <phase> t= p= scale= dy= op= dim=` per frame into `$XDG_RUNTIME_DIR/ashlar-menuanim.log`.
  `ashlar-doctor` warns while the flag exists.
- **Doctor:** the generic effect check (installed / enabled / loaded), plus a warning when the effect is off
  while Scale is loaded, and on unknown or out-of-range keys.

## Limitations

- Most of the time from key press to window is the helper and `qml` start-up; the animation adds nothing
  to it.
- A plasmashell tooltip that an overlay covers closes and fades back (`fadingpopups`) after the overlay
  closes; that is unrelated to this effect.

## Testing

```sh
node kwin/overlay-fade/test.cjs        # grabs, fades, presets drive the dim, copied logic matches
QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input tools/overlay/tst_overlayanim.qml
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest test_menuanim test_ashlar_doctor
ctest --test-dir kcm/build             # overlayanim_qml, powermenu_qml, themepicker_qml, menuAnimControls
```

Live, guarded tests (they run on a spare desktop with a test Konsole and restore keys and desktops; read
them before running):

- `~/.local/share/ashlar/venv/bin/python kwin/overlay-fade/live-test.py [--power] [--presets]` polls
  `activeEffects` while opening and closing each overlay (expects `ashlar_overlay_fade`, never `scale`) and
  checks that a normal Konsole still zooms with Scale.
- `tools/overlay/live-test.py <new dir> [--power] [--only <label>]` logs the card curves per preset.
- `--power` only runs the power menu under a dry-run helper checked by `tools/power/live-test/guard.sh`
  (see `docs/POWER-MENU.md`).
