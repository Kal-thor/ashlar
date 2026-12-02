# Float memory

Apps you last had floating open floating again, at the size and place you left them (clamped to
the current work area). Apps you last had tiled open tiled. It works per app (desktop file id, else
window class), not per window, and is on by default. KWin script `kwin/float-memory`.

## Using it

- **Recorded:** floating a window yourself with Meta+T (Krohnkite Toggle Float) or by dragging a
  tile out, and closing an app's last window while it is floating (with its final geometry).
  Tiling it again by hand, or closing the app's last window while tiled, forgets the app.
- **Not recorded:** a new window's first tiling, flips right after a KWin reconfigure (Krohnkite
  reloads and re-decides every window), several windows flipping at once (Float All, layout
  changes), and anything while or just after the window is in the scratchpad, pinned, on all
  desktops, fullscreen/filled, maximized or moved to another desktop. Moves made by the
  scratchpad or pin never become the remembered geometry.
- **Never handled:** dialogs, transients, utility/splash/modal windows, fixed-size or small
  max-size windows, picture-in-picture captions, `org.qt-project.qml` overlays (cheat sheet, power
  menu, setup picker), krunner, plasmashell and spectacle.
- **Explicit rules win:** an app with a per-app rule (listed in `[Script-ashlar-float-memory]
  RuledClasses`, written by `ashlar-rules apply`) or matching a Krohnkite float rule (`FloatRules`,
  a copy of Krohnkite's `floatConfig` kept in step by the settings page and the rules compiler) is
  neither remembered nor changed.

## Settings

System Settings › Ashlar › Windows › **Float memory**: on/off, "also reopen at last size and
position", and the list of remembered apps with **Forget** per app and **Forget all**. Changes are
staged until Apply.

| Where | Key |
|---|---|
| kwinrc `[Plugins]` | `ashlar-float-memoryEnabled` (default on) |
| kwinrc `[Script-ashlar-float-memory]` | `RememberGeometry` (default true), `FloatRules`, `RuledClasses`, `Forget` (`{app: ms}`), `ForgetAllBefore` (ms) |
| `~/.local/state/ashlar/float-memory.conf` | `[General] apps=` JSON `{app: {cls, app, x, y, w, h, t}}` |

Forget and Forget all are written as timestamps; the script drops every entry recorded before that
time and saves.

## How it works

A remembered window must float from its first frame, without first appearing as a tile. The
script does this by steering Krohnkite's own float decision:

1. The script's `windowAdded` handler runs **before Krohnkite's** (handler order is kept by
   `ashlar-login-order`). For a remembered app it sets `skipPager` (Krohnkite floats skip-pager
   windows when `floatSkipPagerWindows` is on) and `keepBelow` as a marker.
2. Inside Krohnkite's `windowAdded`, `addWindow` decides **Floating**, commits the float (layer
   first, which clears `keepBelow`, then the float geometry), and only then binds
   `skipPagerChanged`.
3. The script's `keepBelowChanged` handler fires during that commit and clears `skipPager` before
   Krohnkite listens for it. Krohnkite's state stays Floating (Meta+T still tiles it) and the window
   ends up with normal flags.
4. A `frameGeometryChanged` handler places the window at the remembered rect in the same pass (a
   timer and a 250 ms re-check are the fallback).

If Krohnkite did not commit (for example the window opened on another desktop), the flags are
handed back one tick later and the window tiles as usual. If the handler order is wrong, the
journal says `FLOATMEM: handler order is wrong` and nothing is changed. `tools/krohnkite-deps.json`
has guard entries for the four Krohnkite behaviours this relies on, so `ashlar-krohnkite-guard`
flags a Krohnkite update that changes them.

`kwin/desktop-memory` restores a window at login unless it has `skipSwitcher` (not `skipPager`),
so float memory's brief marker does not block a restore.

### Why not compile remembered apps into Krohnkite's `floatConfig`

That would float natively, but every change needs a kwinrc write and a reconfigure, and a
Krohnkite config reload re-decides every window: user-floated windows of other apps are retiled,
desktops not shown stay undecided until visited, and tile order on other desktops can change. That
would happen on every Meta+T or app close. A config rule is also static per class, and a KWin
script cannot write kwinrc itself. The script approach only touches new windows and costs nothing
per toggle.

## Files

| Path | Role |
|---|---|
| `kwin/float-memory/contents/ui/logic.js` | all logic (pure, tested in Node) |
| `kwin/float-memory/contents/ui/main.qml` | KWin glue and persistence (QtCore `Settings`) |

Cost: 8 signal connections per normal window (dropped on close), no timers while idle (a 5 s lazy
save after a floating move, a 250 ms re-check after a placement), about 100 bytes of state per
remembered app.

## Limitations

- `kwin/swallow` skips skip-pager windows, so a remembered-floating app may not swallow its
  terminal if swallow's `windowAdded` handler runs between float memory's and Krohnkite's.
- New script versions load at the next login (see [Testing](#testing) for loading a test copy).

## Testing

```sh
node kwin/float-memory/test.cjs
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest test_ashlar_rules test_ashlar_doctor
ctest --test-dir kcm/build -R backend    # includes floatMemoryControls
```

- `test.cjs` uses a fake KWin and a fake Krohnkite that follows the real `windowAdded` order
  (construct, decide, commit layer then geometry, then bind `skipPagerChanged`; a reload restores
  the original flags and re-decides).
- `floatMemoryControls` covers the list, Forget, Forget all, the toggles and the float-rules copy;
  set `KCM_SCREENSHOT_DIR` to render the section.
- Live: `python3 kwin/float-memory/live-test.py <new dir>` runs on the real session with its own
  Konsole/KWrite windows. Read its header first: it needs a probe script loaded before Krohnkite's
  last reload (load it, then run `ashlar-login-order`), and refuses a locked screen, an open
  scratchpad, or any Konsole/KWrite window it did not start. `FLOATMEM_SKIP_RULE=1` skips the
  per-app-rule step (which reloads Krohnkite). QML is cached by path per KWin process, so to test a
  new version load a copy from a fresh path under another name and set `FLOATMEM_SCRIPT=<name>`
  (its config group is then `[Script-<name>]`).
