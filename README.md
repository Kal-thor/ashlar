# Ashlar

Ashlar turns KDE Plasma 6 into a keyboard-first tiling desktop in the spirit of Hyprland and Omarchy,
without leaving KDE. It is a set of KWin scripts and effects, a System Settings page, a few small
background helpers and a wallpaper-based theme system. It sits on top of [Krohnkite] for tiling,
and every part can be switched off from one settings page.

> **Status: early.** Ashlar is built and tested on one machine (CachyOS, Plasma 6.8, Wayland).
> Expect rough edges, and please open an issue when something breaks.

![Tiled windows with the animated focus border, using a theme generated from KDE's stock "Next" wallpaper](docs/screenshots/tiling.png)

| | |
|---|---|
| ![Keybind cheat sheet (Meta+/)](docs/screenshots/cheat-sheet.png) | ![Power menu (Meta+X)](docs/screenshots/power-menu.png) |
| Keybind cheat sheet (Meta+/), read live from your shortcuts | Keyboard power menu (Meta+X) |
| ![The Ashlar page in System Settings](docs/screenshots/settings.png) | ![A theme preview generated from a wallpaper](docs/screenshots/theme-preview.png) |
| System Settings › Ashlar | A theme generated from a wallpaper (preview render) |

## Features

**Tiling and windows**
- Krohnkite tiling with Hyprland-style keys, dwindle split controls (toggle split, preselect the
  side the next window opens on) and a default layout per desktop.
- **Scratchpad** (Meta+S): an Omarchy-style drop-down workspace with its own tiling, fade and dim,
  plus one-key app pads (calculator, etc.).
- Fullscreen (Meta+Shift+F) and *fill* (Meta+F: fill the work area, keep the gaps and the tile slot).
- Floating windows: centre (Meta+C), size presets, keyboard nudge/snap to halves and quarters,
  and **float memory** (apps you last had floating open floating again, same size and place).
- **Resize mode** (Meta+R): a Hyprland-style submap for resizing and moving with the keyboard.
- Pin a window (on top, every desktop), picture-in-picture pinning for video windows, terminal
  swallowing, jump to last window (Meta+Tab), restore last minimized.
- Smart gaps, **Zen mode** (Meta+Z: no gaps, no border), inactive-window transparency.
- Dynamic desktops (made when you go to them), desktop memory across logins, per-app rules and
  saved setups (Meta+O).
- Launch-or-focus keys: one key per app starts it, jumps to it or cycles its windows.
- Optional cursor-follows-focus and focus-follows-mouse.

**Look**
- Animated gradient focus border (a patch on [KDE-Rounded-Corners], rebuilt automatically after
  KWin updates).
- **Themes from wallpapers**: generate a full Global Theme (colours, Konsole, Kate, btop, border,
  wallpaper package) from any picture or video, with a contrast check.
- **Theme picker** (Meta+Ctrl+Shift+Space) in four styles, and per-theme wallpaper cycling.
- **Theme Manager**: library with folders and favourites, a new-theme wizard, a colour editor,
  several wallpapers per theme, and export/import of themes as one `.ashlartheme` file.
- Optional link with [Aether]: themes made there become Plasma themes.

**Overlays and helpers**
- Keybind cheat sheet (Meta+/), read live from your shortcut settings.
- Keybind backup: export every global shortcut to a file and import it here or on another machine
  (everything, or only Ashlar's keys), from the settings page or `ashlar-keybinds`.
- Keyboard power menu (Meta+X).
- Battery saver (turns effects down on battery).
- `ashlar-doctor`: one read-only health check with a fix for every problem it finds.
- `ashlar-rebuild`: rebuilds the compiled parts after KWin or Qt updates.

Each feature has a design note in [`docs/`](docs/).

## Requirements

- KDE Plasma **6** on **Wayland** (tested on 6.8; X11 is not supported).
- [Krohnkite] (KWin tiling script), from the KDE Store (System Settings › Window Management › KWin
  Scripts › Get New…) or its source. The installer works without it and says what needs it.
- Python **3.11+** and `uv` (or Python's `venv` module). The helpers get their own venv with [`jeepney`].
- `kpackagetool6`, `qdbus6`, `kreadconfig6`/`kwriteconfig6` (part of Plasma), `notify-send`.
- ImageMagick 7 (`magick`) and `ffmpeg` for themes.
- To build the settings page and the compiled plugins: CMake, Ninja, a C++ compiler,
  extra-cmake-modules, Qt 6 and KF6 development packages; the KWin headers and libepoxy for the
  cursor-focus and resize-mode plugins; libsystemd headers for the battery-saver watcher. The animated
  border is built against the Arch (AUR) package `kwin-effect-rounded-corners-git`; elsewhere it is
  skipped and the stock border stays.
- Optional: Smart Video Wallpaper Reborn for video wallpapers, [Aether], btop.

`./install.sh` checks all of this first and prints the package names for Arch, Fedora,
Debian/Ubuntu and openSUSE. On Arch: `base-devel cmake ninja extra-cmake-modules kwin qt6-base
qt6-declarative qt6-tools uv imagemagick ffmpeg libnotify`.

## Install

From a clone of this repository, as your normal user (no sudo):

```sh
./install.sh --dry-run    # optional: show every step, change nothing
./install.sh
```

Then **log out and back in**, open **System Settings › Ashlar**, switch on what you want and run
`ashlar-doctor` to check the result. The installer never touches the running KWin and doesn't write
your KWin, shortcut or Krohnkite settings (shortcuts only with `--keys`, below); a few Ashlar scripts are on by default, the rest are
switched on from the settings page.

Options: `--dev` (symlink the commands to this clone instead of copying it: for working on Ashlar),
`--no-border` (skip the animated focus border), `--no-build` (skip everything compiled: settings
page, KWin plugins, border, battery-saver watcher), `--dry-run`, `--help`.

**Bringing your keybinds along (optional).** On the old machine, export them (settings page ›
Desktops & keys › Your keys › Export…, or `ashlar-keybinds export ~/my-keys.json`). On the new one:

```sh
./install.sh --keys ~/my-keys.json                     # every shortcut in the file replaces the one here
./install.sh --keys ~/my-keys.json --keys-only-ashlar  # only the window-manager keys; KDE/app keys stay
```

Without `--keys` you get Ashlar's default keys. The file is applied once at the next login, after
your current shortcuts are saved to `~/.local/state/ashlar/keybinds-backups/` (import that file to
undo). See [`docs/KEYBIND-BACKUP.md`](docs/KEYBIND-BACKUP.md).

What it installs (listed in `~/.local/share/ashlar/install-manifest.json`):

- a runtime copy of the clone in `~/.local/share/ashlar/app/` (tools, themes, KWin sources; no tests
  or docs), so the clone can be moved or deleted; with `--dev` nothing is copied
- a Python venv in `~/.local/share/ashlar/venv/` (with `jeepney`)
- the KWin scripts and JS effects (`kpackagetool6`, in `~/.local/share/kwin/`)
- the settings page and the compiled plugins in `~/.local/lib/qt6/plugins/` (built in `~/.cache/ashlar/`)
  and `~/.config/plasma-workspace/env/ashlar.sh`, which puts that directory on `QT_PLUGIN_PATH`
- the `ashlar-*` commands and `ktheme` in `~/.local/bin/`
- the D-Bus helper service in `~/.local/share/dbus-1/services/`
- the user services in `~/.config/systemd/user/`. A first install enables them (rebuild after KWin
  updates, Krohnkite update check, theme extras, battery saver, login-order fix, reopen apps, a
  one-shot that applies keybinds queued with `--keys`); they
  start at the next login and each can be switched off on the settings page.

## Update

```sh
git pull && ./install.sh
```

Re-running is an upgrade: only what changed is copied, rebuilt or re-installed, and services you
switched off stay off. Log out and in afterwards: KWin loads new script versions at login.
`ashlar-rebuild` rebuilds the compiled parts by itself after KWin updates.

## Uninstall

```sh
./uninstall.sh            # or ~/.local/share/ashlar/app/uninstall.sh if the clone is gone
```

It stops and removes the services, the KWin scripts and effects, the settings page, the plugins,
the commands, the D-Bus and env files and Ashlar's entries in `kwinrc` (backed up first), then asks
you to log out. Your themes, `~/.config/ashlarrc`, `~/.config/ashlar-themes.json` and Ashlar's
state stay unless you add `--purge` (which also removes the Global Themes Ashlar built; switch to
another Global Theme first, and run `ashlar-theme-extras reset` first if you want your previous
Konsole/Kate/btop colours back). `--dry-run` shows the plan, `--yes` skips the question. Shortcuts
the scripts registered stay listed in System Settings › Shortcuts.

## Development

- Install with `./install.sh --dev`: the commands then run from the clone, so edits to tools take
  effect at once (KWin scripts and the settings page still need `./install.sh --dev` and a new login).
- Unit tests: `cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest discover`,
  `cd themes && python3 -m unittest test_theme_extras`, `cd themes/ktheme && python3 -m unittest test_ktheme`,
  `node kwin/<script>/test.cjs`, and `ctest --test-dir kcm/build` for the settings page.
- `*live-test.py` scripts drive a real session on a spare desktop; they are tools for development,
  read each one before running it.
- Krohnkite is not forked. Proposed upstream changes live in [`docs/upstream/`](docs/upstream/).

## Licence

Ashlar is licensed under the **GNU General Public License v3.0 or later** (see [`LICENSE`](LICENSE)).
`rounded-corners/animated-gradient.patch` modifies [KDE-Rounded-Corners] (GPL-3.0).
`kwin/cursor-focus/nested-test/fake-input.xml` is a KWin protocol file (LGPL-2.1-or-later, its own header).
Wallpapers are not included; themes you build from your own pictures keep those pictures' licences.

[Krohnkite]: https://codeberg.org/anametologin/Krohnkite
[KDE-Rounded-Corners]: https://github.com/matinlotfali/KDE-Rounded-Corners
[Aether]: https://github.com/omacom/aether
[`jeepney`]: https://pypi.org/project/jeepney/
