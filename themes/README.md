# Wallpaper themes

KDE Plasma Global Themes generated from a wallpaper: colour scheme, Konsole and editor colours, focus
border, wallpaper and lock screen. The code is in this folder; the theme definitions (`themes.json`),
video stills and previews live in `$ASHLAR_THEME_DATA` (default `~/.local/share/ashlar/themes`).
Wallpapers are not included.

## Files

| Path | Role |
|---|---|
| `ktheme/` | `ktheme`: makes a theme from a wallpaper by rules (analyse, derive, lint) |
| `build.py` | builds and installs the themes in `themes.json` |
| `ashlar-wallpaper-theme` | list / apply / reset from the command line |
| `theme-extras.py` (`ashlar-theme-extras`) | applies the extras a Global Theme package can't carry (see `docs/ZEN-AND-THEMES.md`) |
| `ashlar-theme-extras.path`, `.service` | run the extras when the Global Theme changes, including in System Settings |
| `ashlar-aether-bridge` | turns Aether themes into Global Themes (see `docs/AETHER.md`) |
| `testdata/themes.json` | sample definitions used by the tests |

## Use

```
ashlar-wallpaper-theme list
ashlar-wallpaper-theme current
ashlar-wallpaper-theme apply <id>
ashlar-wallpaper-theme reset        # back to the look from before the first apply
```

`apply` switches the Global Theme (colours, icons, Breeze style and decoration, desktop and lock-screen
wallpaper) and the extras: focus border, the Konsole default profile ("Global Theme"), btop and the
Kate/KWrite editor theme. Open Konsole/KWrite windows keep their old colours until reopened. Panels and
layout are never touched (the packages have no layout script).

Choosing a theme in System Settings › Global Theme, in the theme picker (`docs/THEME-PICKER.md`) or in the
Theme Manager (`docs/THEME-MANAGER.md`) does the same. The Theme Manager also handles several wallpapers
per theme, a key-colour editor, a new-theme wizard and export/import.

## Add a theme

**With ktheme** (`ktheme/ktheme.py`, linked as `ktheme`):

```
ktheme options <wallpaper>        # render one preview per accent candidate
ktheme new --wallpaper <file> --name "Mistwood" [--accent auto|1-4|NAME|#hex] [--mode dark|light]
ktheme install <id>
ktheme apply <id>
```

It derives the whole palette from the wallpaper with rules measured from hand-tuned themes, lint-gates
contrast (`ktheme lint <id>|all`), and marks entries `_generated_by`. `ktheme remove <id>` deletes a
generated theme; hand-tuned entries (without `_generated_by`) are refused. Benchmark against the hand-tuned
themes: `python3 ktheme/calibrate.py --render`. The Theme Manager's **New theme…** wizard is a GUI for the
same flow.

**By hand:** add an entry to `themes.json` (palette, wallpaper path, 16 terminal colours), then
`python3 build.py` (or `--only <id>`). It writes under `~/.local/share`: `color-schemes/`, `konsole/`,
`org.kde.syntax-highlighting/themes/`, `wallpapers/`, `plasma/look-and-feel/`, and renders
`$ASHLAR_THEME_DATA/previews/<id>.png`. `--no-install` renders previews only.

## Live (video) wallpapers

A theme with a `"video"` plays it through
[Smart Video Wallpaper Reborn](https://github.com/luisbocanegra/plasma-smart-video-wallpaper-reborn)
(AUR `plasma6-wallpapers-smart-video-wallpaper-reborn`, or build it into `~/.local`:
`cmake -B build -DCMAKE_INSTALL_PREFIX=$HOME/.local -DKDE_INSTALL_QMLDIR=lib/qml && cmake --build build && cmake --install build`,
which plasmashell finds without sudo). Rebuild a `~/.local` copy after a big Plasma/Qt upgrade if options
stop working.

`theme-extras.py` (`VIDEO_SETTINGS`) sets: crop to fill, muted, looped, **paused whenever a window is visible
on the current desktop** (tiled windows are never "maximized", so the plugin's default would keep decoding
behind them), paused below 20% battery. Playing on an empty desktop costs roughly a third of a CPU core;
paused, about 1%. The lock screen uses the still (`stills/<id>.jpg`, the frame at `still_at` seconds), which
is also the fallback if the plugin is missing. Switching to a picture theme puts the image plugin back.

## Testing

```sh
python3 -m unittest test_theme_extras
cd ktheme && python3 -m unittest test_ktheme
```

`test-theme-extras-live.py` and `wallpaper-live-test.py` make real theme changes in your session and restore
them afterwards; read them before running.
