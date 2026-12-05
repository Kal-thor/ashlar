# Roadmap

What Ashlar already does, what is planned, and ideas that are parked. Everything here works from
outside Krohnkite (KWin scripts, effects, small helpers, the settings page) unless it says it needs
an upstream change.

## Done

**Tiling and layout**
- Smart gaps (sole tile without gaps, Meta+Shift+Z) — [SMART-GAPS-AND-PIN.md](SMART-GAPS-AND-PIN.md)
- Zen mode (Meta+Z: no gaps, no focus outline) — [ZEN-AND-THEMES.md](ZEN-AND-THEMES.md)
- Fullscreen (Meta+Shift+F) and fill (Meta+F) — [FULLSCREEN-AND-SPLITS.md](FULLSCREEN-AND-SPLITS.md)
- Dwindle split controls: toggle split (Meta+J), preselect the next window's side — [FULLSCREEN-AND-SPLITS.md](FULLSCREEN-AND-SPLITS.md)
- Default layout per desktop — [NAVIGATION-AND-LAYOUTS.md](NAVIGATION-AND-LAYOUTS.md)
- Scratchpad (Meta+S) with its own tiling and Monocle (Meta+M while open), plus app pads (calculator, system monitor, …)
- Dynamic desktops (Meta+1–9 create desktops as needed) and desktop memory across logins

**Windows**
- Floating windows: centre (Meta+C) and cycle size presets — [FLOATING-WINDOWS.md](FLOATING-WINDOWS.md)
- Resize mode (Meta+R) and keyboard move/snap for floating windows — [KEYBOARD-WINDOW-CONTROL.md](KEYBOARD-WINDOW-CONTROL.md)
- Float memory (apps reopen floating where you left them) — [FLOAT-MEMORY.md](FLOAT-MEMORY.md)
- Pin any window (Meta+Ctrl+P) — [SMART-GAPS-AND-PIN.md](SMART-GAPS-AND-PIN.md)
- Picture-in-picture pinning, terminal swallowing, restore last minimized
- Jump to last window (Meta+Tab) — [NAVIGATION-AND-LAYOUTS.md](NAVIGATION-AND-LAYOUTS.md)
- Per-app rules and saved setups (Meta+O) — [APP-RULES-AND-SETUPS.md](APP-RULES-AND-SETUPS.md)
- Launch-or-focus app keys (Meta+Return, Meta+B, Meta+E and free slots)
- Cursor follows focus and popup-aware focus follows mouse — [FOCUS-AND-POINTER.md](FOCUS-AND-POINTER.md)
- Inactive transparency and dim inactive — [INACTIVE-TRANSPARENCY.md](INACTIVE-TRANSPARENCY.md)

**Look**
- Animated gradient focus border (patch on KDE-Rounded-Corners, rebuilt after KWin updates)
- Theme switcher with matching Konsole/Kate colours — [ZEN-AND-THEMES.md](ZEN-AND-THEMES.md)
- Theme picker (Meta+Ctrl+Shift+Space) in Grid / List / Carousel / Blades styles — [THEME-PICKER.md](THEME-PICKER.md)
- Theme Manager: library, new-theme wizard, colour editor, several wallpapers per theme, export/import — [THEME-MANAGER.md](THEME-MANAGER.md)
- Aether link — [AETHER.md](AETHER.md)
- Menu open/close animations for the overlays — [OVERLAY-FADE.md](OVERLAY-FADE.md)

**Overlays and system**
- Keybind cheat sheet (Meta+/), read live from the shortcut daemon, flags clashes
- Keybind backup: export/import every global shortcut, everything or only Ashlar's keys, `install.sh --keys` — [KEYBIND-BACKUP.md](KEYBIND-BACKUP.md)
- Power menu (Meta+X) — [POWER-MENU.md](POWER-MENU.md)
- Battery saver (follows the Power Save profile)
- `ashlar-doctor` health check and `ashlar-rebuild` after KWin updates — [HEALTH-AND-UPDATES.md](HEALTH-AND-UPDATES.md)

## Planned

- **Installer and uninstaller** (`ashlar install` / `ashlar remove`): idempotent install of every
  script, effect, helper, unit and kwinrc key into `~/.local`, with a backup of everything it
  touches and a dry run. `remove` unloads plugins, releases keys, removes Ashlar's kwinrc groups and
  units, and leaves Krohnkite alone. Today the install is manual (see the README).
- **One CLI front door** (`ashlar <command>`): a single dispatcher over the `ashlar-*` commands
  (`ashlar doctor|theme|wallpaper|zen|rules|reopen|keys|guard`), with `--help` per subcommand and
  shell completion. The old names stay as symlinks.
- **Export / import the whole setup**: settings, scripts, keys and the border patch in one folder;
  one command to restore it on another machine. (Keys are done: `ashlar-keybinds`; the rest is open.)
- **Blades type-to-search**: filter-as-you-type in the Blades picker style. Letters are used for
  navigation (HJKL/QE) today, so this needs a separate search mode.
- **Native swap split** (Hyprland `swapsplit`) and native preselect: needs the Krohnkite patch in
  [upstream/](upstream/krohnkite-dwindle-preselect-swapsplit.md). Until then, Meta+Shift+arrow
  toward a lone sibling swaps sides.
- **Desktop dots in the panel**: a Waybar-style occupied/current desktop indicator.
- **Window hints**: letters over windows; type one to focus that window.
- **Restore tiling after relog**: desktop memory puts each window back on its desktop, but the
  dwindle tree, split ratios and tile order are lost. Save the tree per desktop (and the
  scratchpad's) and rebuild it as windows come back.
- **Multi-monitor and dock profiles**: per-output gaps and layouts, and "when this set of outputs
  appears, use this arrangement, these desktop names and these layouts" (kscreen-doctor). Ashlar is
  only tested on a single built-in screen so far.
- **Doctor FAIL on key clashes**: the cheat sheet already reports conflicts; `ashlar-doctor` should
  FAIL (not WARN) when two Ashlar actions share a key, and name the clashing pair and the fix.
- **README screenshots** and a short clip.

## Ideas / parked

- **Window groups** (several windows sharing one tile, Omarchy-style). Needs a Krohnkite change;
  design in [WINDOW-GROUPS-PROPOSAL.md](WINDOW-GROUPS-PROPOSAL.md).
- **Layout keys while the scratchpad is open**: Meta+M toggles Monocle inside the pad, but
  Meta+\ / Meta+| (next/previous layout) and the split keys still act on the desktop behind the
  pad. This is intentional for now; routing them to the pad is an option.
- **Pinned Electron windows**: pinning a tiled Electron window can briefly show it at full size
  before it shrinks, and some client-side title bars flicker after pinning. A hide-while-resizing
  workaround was tried and removed; revisit if it becomes a common complaint.
