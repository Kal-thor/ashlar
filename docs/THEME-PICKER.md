# Theme picker and btop theming

**Meta+Ctrl+Shift+Space** opens a full-screen picker of Global Themes with previews. Enter or a click
applies the theme through the same theme-extras pipeline as the settings page, so the wallpaper, focus
border, Konsole, btop and Kate/KWrite all follow.

## Using it

- Keys: arrows or H/J/K/L move, Tab/Shift+Tab, Home/End, Enter/Space applies, 1–9 pick within the current
  tab, Esc closes. The picker also closes on a click on the backdrop, when it loses focus, or when you
  press the key again.
- **Tabs:** **All** first, then one tab per folder whose picker toggle is on and that holds an offered theme
  (in the library's folder order), then **Unsorted** when it is non-empty and differs from All. Each tab
  shows its count. Q / E or Ctrl+Shift+Tab / Ctrl+Tab switch tabs (wrapping); clicking a tab works too.
- The current theme is preselected on whichever tab has it. Hover selects only after real pointer motion.
- It opens on the tab used last, or on All if that tab no longer exists.
- Picking the theme already in use does nothing.

### Which themes it offers

The theme library decides (edited in **Manage themes…**, see `docs/THEME-MANAGER.md`). A theme shows if its own
picker toggle is on, it isn't hidden, and it is in no folder or in at least one folder whose picker toggle
is on. Favourites come first, then the manager's order; names are the manager's. New themes start off.

### Styles

**Look › Theme › Picker style** (kwinrc `[Script-ashlar-theme-picker] Style`), read by the helper on every
open, so a change applies the next time the picker opens. Greyed out while the picker is off; Defaults = Grid.

| Style (`Style` value) | Look | Moves | Hover |
|---|---|---|---|
| **Grid** (`grid`, default; also absent/unknown) | card grid: preview, name, "Current" tag, number hints | arrows/HJKL in rows | selects after real motion |
| **List + preview** (`list`) | list (number, accent swatch, name, ★, Current) next to a big preview, name and description | ↑↓ / J K | selects after real motion |
| **Carousel** (`carousel`) | big centre card with smaller neighbours fading out, wraps; dots + n/N | ←→ / H L / Tab | never (cards slide under the pointer); click a neighbour to select, the centre to apply |
| **Blades** (`blades`) | a wide slanted card with the full preview, narrow slanted wallpaper blades on each side | ←→ / H L / Tab | never; click a blade to select, the wide one to apply |

The keys, tabs and close behaviour are the same in every style.

The open and close animation is the shared menu animation (`docs/OVERLAY-FADE.md`).

## How it works

| Path | Role |
|---|---|
| `kwin/theme-picker/` | KWin script `ashlar-theme-picker` (`[Plugins] ashlar-theme-pickerEnabled`, on by default). Registers `ThemePicker` (Meta+Ctrl+Shift+Space), calls the helper, keeps the picker window above and focuses it. Also registers the wallpaper keys and timer (`docs/THEME-MANAGER.md`). |
| `tools/ashlar-helper` | D-Bus `ToggleThemePicker() -> b` on `io.github.kal_thor.Ashlar.Helper`: opens the picker or closes it if open (pid file `$XDG_RUNTIME_DIR/ashlar-themepicker.pid`). Reads the window's stderr and acts on `HYPRTHEME apply <id>` as soon as it is printed. |
| `tools/ashlar_themepicker.py` | Data and the only action. `installed_themes()` (valid packages as `plasma-apply-lookandfeel -l` lists them; a user copy wins), `picker_data()`, `apply(id, allowed)` → `ashlar-theme-extras switch <id>` **only if the id was offered**. `--json` prints what the picker would show; `--thumbnails` makes the Blades cache now. |
| `tools/themepicker/themepicker.qml` | The window: title "Theme picker", full screen, frameless, translucent backdrop, class `org.qt-project.qml`. Picks the style file with `Nav.styleFile(style)` and a `Loader`. |
| `tools/themepicker/ThemePicker.qml` | The Grid style: tab row and card grid (`preview.png`, else `fullscreenpreview`). Emits `apply`, `close`, `tabUsed`. |
| `tools/themepicker/PickerBase.qml`, `TabPills.qml`, `StyleList.qml`, `StyleCarousel.qml`, `StyleBlades.qml` | The other styles, sharing keys and tabs through `PickerBase.qml`. |
| `tools/themepicker/nav.js` | Pure logic: grid keys and tabs (`tabs`, `openState`, `tabKey`, `selectTab`, `tabChoose`, `testPick`, `styleFile`). |
| `themes/theme-extras.py` | `switch <id>`: record originals → `plasma-apply-lookandfeel -a` → extras, holding one lock throughout so the path watcher then has nothing to do. Also the btop extra. |
| `themes/build.py` | `btop_theme(palette)`: the btop theme generator (same palette as the Konsole scheme). |

- **Security:** the helper applies only ids it offered, and saves a tab id only if it was one of the tabs it
  offered.
- **Last tab:** the window prints `HYPRTHEME tab <id>` (`all`, `f:<folder id>`, `unsorted`); the helper saves
  it to `~/.local/state/ashlar/themepicker-tab`. It's a separate small file, so loading the library stays
  read-only.
- **Per-theme data for the styles:** `accent` (the `themes.json` accent, else the scheme's Selection colour;
  kdeglobals for the theme in use), `fullscreen` + size, `wallpaper` + size.
- **Blades wallpaper copies:** `~/.cache/ashlar/picker-blades/<sha1(path)[:16]>-<mtime ns>-<w>x<h>.jpg`, about
  700 px high (niced `magick`). On a cache miss the picker gets the original picture and the helper makes
  the copy in a background thread after the window opened, so opening never waits. A changed wallpaper
  replaces its old copy.
- **Blades rendering:** each slanted shape is a `Canvas` (path + clip + `drawImage` with a cover rect from the
  known pixel size), repainted on every step of the slide; both pictures load up front so selecting never
  flashes. *Why a Canvas:* a shear transform on a clipped Item left black wedges on the software renderer.

## btop follows the theme

- Setting: `~/.config/ashlarrc [Theme] Btop` (default true), the **btop** checkbox under **Look › Theme › Also theme**.
- On a theme change the extras write `~/.config/btop/themes/ashlar-<id>.theme` (Ashlar themes: the
  `themes.json` id; other themes: `ashlar-auto-<scheme>`) and set `color_theme = "ashlar-<id>"` in
  `~/.config/btop/btop.conf`, editing only that line (the file isn't KConfig; never use `kwriteconfig6` on it).
- The original raw `color_theme` value goes into the originals journal
  (`~/.local/state/ashlar/theme-extras-original.json`, plus `btop_conf_existed`). `ashlar-theme-extras reset`
  restores the line exactly, and removes `btop.conf` if Ashlar created it and nothing else was added since.
- **Running btops** reload their config and theme on **SIGUSR2** (the same path as Ctrl+R). The extras signal
  only the user's `btop` processes whose `/proc/<pid>/status` `SigCgt` shows a SIGUSR2 handler, because an
  uncaught SIGUSR2 would kill a btop that is still starting. Signalling also matters for correctness: btop
  rewrites `btop.conf` from memory on exit when its first line lacks the version header, so an unsignalled
  old instance could write the old theme back.
- Colours: background/foreground = the Konsole scheme's (btop in Konsole blends in), highlights and
  selection = accent, graphs = the 16 terminal colours (cpu green→yellow→red, temp blue→magenta→red,
  memory/net ramps from each colour to its bright twin).

## Limitations

- No type-to-search: the letter keys are used for HJKL and QE.
- Only Konsole, btop and Kate/KWrite follow the theme; other apps (browsers, VS Code, Neovim) don't.

## Testing

```sh
node kwin/theme-picker/test.cjs
node tools/themepicker/test-nav.cjs
QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input tools/themepicker/tst_themepicker.qml
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest test_themepicker test_themepicker_styles
cd themes && python3 -m unittest test_theme_extras     # incl. btop/switch with a real SIGUSR2 catcher
ctest --test-dir kcm/build     # themepicker_qml, themePickerControls, themePickerStyleControls
```

- **Test hook:** a one-shot file `$XDG_RUNTIME_DIR/ashlar-themepicker-testpick` containing `<id> [ms]` makes the
  next picker show a "Test mode" banner and pick `<id>` by itself after `ms` (default 1500), only if `<id>` is
  offered. `tab <tab id> [ms]` switches to that tab instead and stays open. The helper deletes the file when
  it reads it; `ashlar-doctor` warns if one is left behind. Open the picker with
  `qdbus6 org.kde.kglobalaccel /component/kwin org.kde.kglobalaccel.Component.invokeShortcut ThemePicker`.
- **Live:** `python3 tools/themepicker/live-test.py <new dir>` (refuses a locked screen; restores the original
  theme). `--styles <new dir> [style]` opens every style, applies once in the given style and puts `Style` back.
  Read it before running it: it makes real theme changes.
- **Doctor:** `ashlar-theme-picker` in the scripts table, `ThemePicker` in the shortcut table, `theme picker`
  (number of offered themes; warns at 0 or on a leftover test pick), `picker style` (unknown `Style`) and
  `picker cache` (over 200 MB, stale temp files, or Blades without `magick`).
