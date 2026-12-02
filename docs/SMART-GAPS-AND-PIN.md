# Smart gaps and pin any window

Smart gaps remove the gaps around a window when it is the only tile on its desktop and output.
Pin (Meta+Ctrl+P) keeps the focused window on top and on every desktop, and restores it exactly
when unpinned.

## Smart gaps

### Using it

- **Meta+Shift+Z** toggles smart gaps on and off.
- With smart gaps on, a sole tile fills the whole work area (the panel stays). A second tile brings
  the normal gaps back.
- The rounded-corners focus outline is not changed by smart gaps.

### Settings

System Settings › Ashlar › Tiling › **Gaps** › **One tiled window**: Normal gaps, Smart gaps
(recommended), Smart gaps + no title bar, or Custom. **Smart gaps shortcut** turns the Meta+Shift+Z
helper on or off. Staged until Apply.

| Key | Meaning |
|---|---|
| kwinrc `[Script-krohnkite] soleWindowNoGaps` | no gaps for a sole tile (stock Krohnkite) |
| kwinrc `[Script-krohnkite] soleWindowNoBorders` | no window decoration (title bar) for a sole tile; not the focus outline |
| kwinrc `[Script-krohnkite] soleWindowOutputOverride` | per-output settings, take precedence |
| kwinrc `[Plugins] ashlar-smart-gapsEnabled` | the Meta+Shift+Z shortcut script |

### How it works

- This is stock Krohnkite behaviour, not a polling helper. Ashlar only sets the keys above.
- `kwin/smart-gaps` registers `SmartGapsToggle` and calls the on-demand D-Bus helper's
  `SmartGapsToggle()` (`io.github.kal_thor.Ashlar.Helper`), implemented in
  `tools/ashlar_zen.py::toggle_smart_gaps`. It shares Zen's lock but changes only the baseline key:
  while Zen is on the screen stays gapless, Zen's saved state is not rewritten, and the chosen
  smart-gaps setting survives turning Zen off.
- Both keys are covered by `tools/krohnkite-deps.json`, so `ashlar-krohnkite-guard` notices if a
  Krohnkite update changes them.

## Pin any window

### Using it

- **Meta+Ctrl+P** toggles pin on the focused window: on top, on every desktop.
- A pinned tile floats and is resized to the configured size, centred. A window that was already
  floating keeps its size and place.
- Pinned windows stay visible in the taskbar and the window switcher.
- Unpinning restores the previous on-top and all-desktops flags and the original desktops. If
  dynamic desktops removed the original desktop, the window goes to the current desktop. A pinned
  tile goes back into the tiling.
- `UnpinAllWindows` (no default key) unpins everything.

### Settings

System Settings › Ashlar › Windows › **Pin any window**: enable/disable, and the pinned tile size
(Small 40%, Balanced 60%, Large 80%, or Custom 20–100% of the work area).

| Key | Meaning |
|---|---|
| kwinrc `[Plugins] ashlar-pin-windowEnabled` | on/off |
| kwinrc `[Script-ashlar-pin-window] SizePercent` | size of a newly pinned tile, default 60 |

### How it works

- `kwin/pin-window` (KWin script). A pinned tile temporarily gets `skipPager`, which stock
  Krohnkite floats when `floatSkipPagerWindows` is on; unpinning clears it and Krohnkite re-tiles
  the window.
- The script re-asserts `keepAbove` if something clears it while pinned, and re-applies the size
  once after 250 ms unless the user has moved or resized the window.
- Not pinnable: scratchpad windows, picture-in-picture windows, shell surfaces, transients and
  windows that already skip the pager, switcher or taskbar.
- If a scratchpad takes a pinned window, the pin script lets go instead of fighting the
  scratchpad's layer handling. Unpin before sending a window to the pad to keep its saved state
  clear.
- Disabling the script from the settings page first runs `UnpinAllWindows`, then unloads it.
  Unloading it any other way skips that cleanup, so run that action first when developing.
- Pins are kept only for the session; they do not survive a script reload or a new login.

### Limitations

- Pinning a tiled Electron (Chromium) window can briefly show it at full size above everything
  before it shrinks, because the client repaints late after a resize. Some client-side title bars
  (for example Electron apps on native Wayland) can flicker after pinning until the pointer leaves
  the window; this happens inside the client, not in the script.
- Multi-monitor setups and native KWin force rules that override window flags are untested.

## Testing

```sh
node kwin/pin-window/test.cjs
node kwin/smart-gaps/test.cjs
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest test_pin_keys
ctest --test-dir kcm/build -R backend    # includes smartGapsAndPinControls
ashlar-krohnkite-guard
```

Live tests run on the real session with temporary Konsole windows and invoke shortcuts over D-Bus;
they refuse to start while the screen is locked or a scratchpad is open (a locked screen leaves new
Wayland clients at stale sizes):

```sh
python3 kwin/pin-window/live-test.py
python3 kwin/smart-gaps/live-test.py
```

They check the sole-tile geometry with smart gaps on and off (for example 1920x1050 vs 1900x1030 on
a 1920x1080 screen with a 30 px panel and 10 px gaps), the second tile restoring the gaps, toggling
during Zen, pin flags and size, pin across a desktop switch, unpin restoring desktop and tile,
scratchpad windows being ignored, and settings-page disable/enable.
