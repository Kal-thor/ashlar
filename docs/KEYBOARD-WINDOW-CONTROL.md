# Keyboard window control: resize mode and floating move/snap

Resize mode (Meta+R) is a Hyprland-style submap: while it is on, arrows or H/J/K/L resize the
focused window, tiled or floating. Separate global keys nudge floating windows and snap them to
halves and quarters of the work area.

## Keys

| Key | Action |
|---|---|
| **Meta+R** | toggle resize mode |
| in the mode: arrows or H/J/K/L | Left/H narrower, Right/L wider, Up/K shorter, Down/J taller |
| in the mode: Shift + those | 4× step |
| in the mode: Alt (or Ctrl) + those | move the floating window instead (Shift: 4×) |
| in the mode: Esc, Enter, Meta+R, any other key | leave (the key is swallowed, not typed) |
| Meta+Ctrl+Alt+arrows | nudge the focused floating window (`MoveStep`, default 40 px) |
| Meta+Ctrl+Alt+Shift+arrows | nudge 4× |
| Meta+Ctrl+Alt+H / J / K / L | snap to the left / bottom / top / right half of the work area |
| Meta+Ctrl+Alt+U / I / N / M | snap to the top-left / top-right / bottom-left / bottom-right quarter |
| Meta+C | centre (see [FLOATING-WINDOWS.md](FLOATING-WINDOWS.md)) |

Meta+R is a default Spectacle key (region recording). `tools/resize-mode-keys` (idempotent) gives
Meta+R to `kwin/ResizeMode` and leaves Meta+Shift+R with Spectacle; it prints the owner of every key,
and `--check` only prints. Meta+Alt+arrows stay with KDE (Switch Window).

The mode also ends on a focus change, desktop switch, screen lock, the window closing, the effect
being unloaded, and after `ResizeModeTimeout` seconds without a key (default 5). Each key restarts
the timer. A small hint pill at the bottom of the window's screen shows that the mode is on.

## Settings

System Settings › Ashlar › Windows › **Floating windows**. Stored in kwinrc
`[Script-ashlar-float-tools]`:

| Key | Meaning |
|---|---|
| `MoveStep` | nudge step: Fine 20 / Normal 40 / Coarse 80 / Custom 1–1000 px |
| `ResizeStep` | resize step for floating windows (same presets); tiles use the tiler's own step |
| `ResizeModeTimeout` | 3 / 5 / 10 s or Custom 1–60 |
| `ResizeModeIndicator` | show the hint pill (default true) |

`[Plugins] ashlar_keymodeEnabled` is the "Resize mode" checkbox; Apply loads or unloads the effect.
float-tools reads the steps on every key press and the effect reads the timeout and indicator each
time the mode starts, so no reconfigure is needed.

## How it works

- `kwin/float-tools` (KWin script) registers Meta+R (`ResizeMode`), which calls
  `io.github.kal_thor.Ashlar.KeyMode.Toggle` on KWin's D-Bus, plus keyless step actions
  `ResizeMode{Wider,Narrower,Taller,Shorter}[Big]` and the move/snap actions.
- `kwin/resize-mode` is a small C++ KWin effect, `ashlar_keymode`
  (`~/.local/lib/qt6/plugins/kwin/effects/plugins/ashlar_keymode.so`). When the mode starts it
  takes KWin's effect keyboard grab (`effects->grabKeyboard`), classifies each key with the pure
  functions in `policy.h`, and sends an async `invokeShortcut` for the matching step action. It
  paints the hint pill itself, in the colour scheme's colours.
- **Floating windows** are resized and moved directly by float-tools: the top-left corner stays put,
  minimum 100 px, min/max size respected, always clamped into the work area
  (`clientArea(PlacementArea)`). Fast or held keys build on the pending target until the client
  commits, and only the newest placement may re-assert itself.
- **Tiles and scratchpad windows** go through `kwin/resize-both`'s keyless
  `ResizeWidth{Grow,Shrink}` / `ResizeHeight{Grow,Shrink}` actions, which reuse its edge-aware
  resize (Krohnkite's resize direction is inverted for tiles at the right or bottom edge), so Right
  always widens. Shift = 4 tiler steps. Move and snap ignore tiles and pads; Meta+Shift+arrows
  swaps tiles.

### Why a KWin effect keyboard grab

- Plain keys are never bound globally, so nothing can stay stuck: the grab lives only in KWin's
  memory. Unloading the effect, a KWin crash or restart, or a plugin reload all release it (the
  destructor also calls `ungrabKeyboard`). A freshly loaded effect starts inactive.
- Global shortcuts still run first (KWin's global-shortcut filter comes before the effect filter),
  so Meta+R toggles the mode off and Meta+arrows / Meta+1–9 still work and end the mode.
- Auto-repeat works (holding Right keeps resizing) and no key reaches the client while the mode is
  on.
- Rejected alternatives: temporarily binding plain arrows/HJKL as kglobalaccel shortcuts (they are
  saved to kglobalshortcutsrc, so a crash mid-mode leaves them captured, and every enter/exit is a
  D-Bus round trip), and a focused overlay window (steals focus from the target, flickers, needs a
  client process).

## Limitations

- The effect is compiled against the exact KWin version. `ashlar-rebuild` (target `keymode`)
  rebuilds it after KWin updates; the new build loads at the next login. See
  [HEALTH-AND-UPDATES.md](HEALTH-AND-UPDATES.md).
- Only one effect can hold the keyboard grab. If another one holds it (for example Overview),
  Meta+R does nothing.
- Layouts without resize support (Monocle, Spread, Stair, Cascade, Floating) cannot resize tiles.
- Resizing a floating window keeps its top-left corner (like Hyprland's `resizeactive`); only at the
  work-area edge is it shifted back in.
- The work area and the hint follow the window's screen; multi-monitor setups are untested.

## Testing

```sh
cmake -S kwin/resize-mode -B kwin/resize-mode/build && cmake --build kwin/resize-mode/build
ctest --test-dir kwin/resize-mode/build      # keymode_policy: key mapping, Shift, Alt/Ctrl move, exits, timeout clamp
node kwin/float-tools/test.cjs               # move/snap/resize steps, clamping, tile/pad no-ops
node kwin/resize-both/test.cjs
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest test_keyboard_window_keys test_ashlar_rebuild
ctest --test-dir kcm/build -R backend        # includes keyboardControls
```

- `python3 kwin/resize-mode/nested-test/nested-test.py <build bin dir> <new dir>` runs an isolated
  nested `kwin_wayland --virtual` with **real key events** (fake-input): entering and leaving the
  mode, steps, Shift, Alt moves, auto-repeat, no key reaching the client, every exit path, typing
  after exit, unloading mid-mode releasing the grab, and the Meta+Ctrl+Alt nudge/snap keys. It never
  touches the running session.
- `python3 kwin/resize-mode/live-test.py <new dir>` runs on the real session (refuses a locked
  screen or an open scratchpad; uses a spare desktop and its own Konsole windows). D-Bus
  `invokeShortcut` produces no key events, so it drives the mode through the effect's test hook.
