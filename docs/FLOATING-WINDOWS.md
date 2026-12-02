# Floating windows: centre and cycle sizes

Keys to centre a floating window and to cycle it through size presets, from the KWin script
`kwin/float-tools`. The same script also provides keyboard move/snap and the Meta+R resize mode
(see [KEYBOARD-WINDOW-CONTROL.md](KEYBOARD-WINDOW-CONTROL.md)).

## Keys

| Key | Action id | What it does |
|---|---|---|
| Meta+C | `FloatCenter` | Centre the focused floating window on its screen's work area (panels excluded). Size unchanged. |
| Meta+Shift+C | `FloatCycleSize` | Resize to the next size preset, centred. |
| Meta+Ctrl+C | `FloatCycleSizeBack` | Same, previous preset. |

The keys are listed in the Meta+/ cheat sheet (Windows group). Meta+Alt+arrows is not used: it is
KDE's "Switch to Window Left/Right/Up/Down".

## Behaviour

- **Floating windows only.** Tiles (Krohnkite sets `keepBelow` on them) are a silent no-op; press
  Meta+T to float a tile first. Also skipped: scratchpad windows (`skipSwitcher`), PiP windows,
  fullscreen, maximized, minimized, non-normal/popup and immovable windows; cycling also skips
  fixed-size windows. Pinned windows (Meta+Ctrl+P) can be centred and resized.
- **Never pins.** Layer (`keepAbove`), desktops and pager flags are not touched.
- **Which size comes next:** if the window matches a preset (±2 px), the next or previous one,
  wrapping around. Otherwise the next preset larger (forward) or smaller (back) than its current
  size, measured as max(width %, height %). The last step is remembered per window with the size it
  produced, so a client with a maximum size still advances; any outside size change (a drag,
  another script, the app) makes it decide again.
- **Krohnkite's float commit:** the geometry is set at once (no added latency, no hiding). After
  250 ms it is set once more only if something else changed it, the user did not start a drag, and
  the window is still floating. Only the newest placement per window may re-assert, so fast cycling
  does not bounce back to an older size.
- Scripted shrinks are animated by KDE's Geometry Change effect; with the rounded-corners effect,
  the area the old frame covered was not always repainted. The JS effect `ashlar_resize_repaint`
  (`kwin/resize-repaint`) repaints the screen on a scripted shrink and again when the animation
  ends.

## Settings

System Settings › Ashlar › Windows › **Floating windows**.

| Key | Meaning |
|---|---|
| kwinrc `[Plugins] ashlar-float-toolsEnabled` | on/off (default on) |
| kwinrc `[Script-ashlar-float-tools] Sizes` | percent of the work area, comma-separated, default `40,60,80` |
| kwinrc `[Plugins] ashlar_resize_repaintEnabled` | the repaint effect above |

`Sizes` is read on every key press: numbers are clamped to 10–100, deduplicated and sorted; an
unusable list falls back to the default. Presets on the settings page: Small/Medium/Large
(40,60,80), Two sizes (50,80), Fine steps (30,45,60,75,90), Custom (text field). To add a preset,
add an entry to the `presets` array of the `floatSizes` ComboBox in `kcm/ui/main.qml`.

## Limitations

- Many apps (Konsole, for example) remember their last window size, so the size a window floats at,
  and therefore the first cycle step, depends on the app.
- Uses the window's own screen (`clientArea(PlacementArea, window)`); multi-monitor setups are
  untested.

## Testing

```sh
node kwin/float-tools/test.cjs     # centre, no-op cases, re-assert, cycle order/wrap, list parsing, size-limited clients
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest test_float_keys
ctest --test-dir kcm/build -R backend    # includes floatingControls; KCM_SCREENSHOT_DIR renders the section
python3 kwin/float-tools/live-test.py    # live, opt-in
```

The live test uses its own Konsole on a temporary desktop and invokes the shortcuts over D-Bus; it
refuses a locked screen or an open scratchpad. On a 1920x1050 work area, for example: centring a
700x450 window puts it at (610,300); cycling gives 60% 1152x630 at (384,210), 80% 1536x840 at
(192,105), 40% 768x420 at (576,315).
