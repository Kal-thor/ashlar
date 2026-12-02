# Theme Manager

A window for organising KDE Global Themes: folders, names, order, favourites, which themes the theme
picker offers, several wallpapers per theme, a key-colour editor, a new-theme wizard and
export/import. Open it from **System Settings › Ashlar › Look › Theme › Manage themes…**.

## Using it

The window has three parts: a folder sidebar, a theme grid and an edit panel for the selected theme.
Choosing and applying themes happens here (**Use this theme**), in the theme picker
(`docs/THEME-PICKER.md`) or in System Settings › Global Theme. The settings page itself only shows
**Manage themes…** and the theme in use; the border, extras and picker settings stay below it.

### Folders

- Folders work as tags: a theme can be in several.
- Three smart folders are created on first run: **My themes** (`io.github.kal_thor.ashlar.wallpapertheme.*`),
  **Aether** (`io.github.kal_thor.ashlar.aether.*`) and **KDE / third-party**. New themes are filed into the matching
  one. Smart folders can be renamed or deleted, and you can add your own.
- The sidebar also has All, Favourites, In the theme picker, Unsorted (themes in no folder), Hidden and
  Recently deleted.
- Each folder has a picker toggle. A theme shows in the picker only if its own toggle is on, it isn't
  hidden, and it is in no folder or in at least one folder whose toggle is on.

### Per theme

- **Rename.** Ashlar-built themes (in `themes.json`) are renamed everywhere: picker, Ashlar and KDE System
  Settings (package metadata). Third-party themes get an alias that only Ashlar shows. Renaming never
  changes a theme's id or package, so configs keep working.
- **Picker toggle**, **favourite** (favourites are listed first), **hide**.
- **Duplicate.** An Ashlar theme becomes a new `themes.json` entry `<id>-copy`, built with
  `build.py --only`; a third-party theme becomes a copied package `<id>.copy`.
- **Delete** moves everything to a trash (`~/.local/share/ashlar/theme-trash/<stamp>-<id>/`, manifest plus
  moved files); **Recently deleted** can restore or purge it. The theme in use and system themes in
  `/usr/share` can't be deleted, only hidden. Deleting an Aether-made theme asks each time whether to
  delete Aether's copy too (blueprint in `~/.config/aether/blueprints`, generated folder in
  `~/.config/aether/themes`; both go into the same trash entry).
- Grid keys: drag to reorder (this sets the picker order) or drop on a sidebar row, right-click menu,
  F2 rename, Delete, Ctrl+D duplicate, Ctrl+←/→ move. There's a search box.
- Every edit is saved at once. New themes (wizard, ktheme, Aether, import, duplicate, a third-party
  install) start with the picker toggle **off**.

### Wallpapers

Each theme has a list of wallpapers (pictures or videos), one marked as main. The edit panel's
**Wallpapers** section has Add…, Remove, Move up/down and Main, a thumbnail per row (videos show their
still), and flags missing files.

- **Cycling:** **Meta+Ctrl+Shift+W** = next, **Meta+Ctrl+Alt+Shift+W** = previous, in list order, wrapping,
  skipping files that are gone. Plasma's OSD shows the name and n/N. A theme with one wallpaper shows a
  hint instead. Nothing cycles if **Look › Theme › Also theme › Wallpaper** is off.
- **Timer** (per theme, off by default): Off / 5 / 15 / 30 / 60 minutes / Custom 1–1440. A timer tick is
  quiet (no OSD) and skipped while the screen is locked; a key press restarts the countdown.
- **Per-wallpaper accent:** the theme's accent (default), **From the picture** (computed once when saved),
  or a custom `#rrggbb`.
- **Recolour with wallpaper** (per theme, off by default): when on, changing wallpaper also swaps in that
  wallpaper's accent and focus-border colours. When off, only the picture changes.
- **Lock screen:** follows the desktop wallpaper (a video gives its still), unless the theme has a lock
  picture of its own.
- Applying a theme (picker, System Settings, `ashlar-wallpaper-theme apply`, **Use this theme**) starts at its
  main wallpaper. Refreshing the extras of the theme in use (Apply on the settings page, a manager save)
  keeps the wallpaper showing now.
- Every theme starts with only its own wallpaper; third-party themes start with none, so applying them
  leaves the desktop wallpaper alone until you add one.

### Colour editor

**Edit colours…** edits key colours only: **Background**, **Text**, **Accent**, **Second accent** (each a swatch
with a colour dialog, or "from the wallpaper"), plus **Tint** (None / Soft / Normal / Strong) and **Vivid**
(Muted / Normal / Bold). A light background makes a light theme. Everything else (surface ladder,
inactive text, hover, links, status colours, the 16 terminal colours, focus border) is derived by
ktheme's rules and lint-checked.

- A mock preview (window, sidebar, text/link colours, status dots, buttons, a terminal with the ANSI
  colours, a panel, the focus-border gradient) updates 250 ms after each change.
- The lint line shows PASS / WARN / FAIL with a score; each WARN or FAIL lists a fix. **FAIL disables Save.**
- **Revert** drops edits since the last save; **From the wallpaper** sets every key back to auto. Selecting
  another theme drops unsaved edits.
- If the saved theme is in use it is re-applied (colours, border, Konsole, btop, Kate) and the wallpaper
  showing now stays.

How Save writes depends on the theme:

| Kind | What Save does |
|---|---|
| **generated** (made by ktheme, incl. Aether) | `ktheme new --replace` with the keys, then `build.py --only`. The entry's scheme, package, source and description are kept. |
| **tuned** (an Ashlar copy of a hand-tuned theme) | derive, then replace only the values the changed keys feed (`derive.merge_edit` / `DEPENDS`); other hand-tuned extras stay. |
| **handTuned** (a `themes.json` entry without `_generated_by`) | asks **Edit a copy** or **Edit in place**. In place first takes a snapshot in `~/.local/share/ashlar/theme-snapshots/<id>/` (`manifest.json` = exact entry and index, `files/` = built files); **Revert to original** puts the entry and the exact files back. |
| **third** (not in `themes.json`, e.g. Breeze) | never edited. **Edit a copy** makes a generated theme `<slug>-ashlar` named "<Name> (Ashlar)", seeded from its colour scheme and wallpaper. |

Aether themes are generated, so they can be edited in place, but the panel warns that the next Apply in
Aether rebuilds the theme and replaces those edits.

### New theme and Aether

**New theme…** opens a wizard:

1. **Wallpaper** (picture or video; a video is analysed from the frame `ktheme new` uses, 3 s in).
2. **Accent:** ktheme's candidates 1–4 (1 preselected) and the named presets. A grey wallpaper asks you to
   pick a named accent.
3. **Look:** Mode (Dark / Light), Tint, Vivid.
4. **Name:** prefilled from the file name.

The same mock preview and lint line are shown; FAIL disables **Create**. Create runs `ktheme new` and
`build.py --only <id>` (id = slug of the name, `-2`… if taken). The theme isn't applied; it lands in
**My themes**, picker off. Any failure rolls back `themes.json` and every built file.

**Open Aether** starts Aether detached. Themes made there arrive through `ashlar-aether-bridge`
(`docs/AETHER.md`) in the Aether folder; the manager re-reads the library when its window is activated
again. The button is disabled with "Aether isn't installed" when `aether` isn't on `PATH`.

### Export and import

**Export…** (card menu, folder ⋮ menu, edit panel) writes one theme or a whole folder to a single
`.ashlartheme` file, wallpapers and videos included (files can be large). **Import…** reads one back.
Nothing is applied on import. Third-party packages are imported as they are: like a Global Theme from
the KDE Store, only import files you trust.

## How it works

### Files

| Path | Role |
|---|---|
| `tools/ashlar_themelib.py` (`ashlar-themelib`) | The single source of truth. Every command prints JSON `{"ok", "error"?, "state", …}`. |
| `~/.config/ashlar-themes.json` | Library state: folders, per-theme picker/folders/alias/favourite/hidden, wallpapers, order. |
| `$ASHLAR_THEME_DATA/themes.json` (default `~/.local/share/ashlar/themes/`) | Ashlar theme definitions (palettes), written only through ktheme or with ktheme-derived values. |
| `~/.local/state/ashlar/wallpaper-cycle.json` | Runtime state: which wallpaper each theme shows now (remembered by file, so reordering doesn't jump), plus the accent snapshot for recolouring. |
| `~/.local/share/ashlar/wallpaper-stills/` | Video stills (and the wizard's analysed frames). |
| `~/.local/share/ashlar/wallpapers/<theme id>/` | Wallpapers of imported themes. |
| `kcm/ui/ThemeManager.qml` | The window (a dialog transient for System Settings, so it floats centred). |
| `kcm/ui/ThemeManagerView.qml` | Sidebar, grid, edit panel. Talks only to a `backend` object. |
| `kcm/ui/ThemeWizard.qml`, `kcm/ui/ThemeMockPreview.qml` | The wizard sheet and the shared mock preview. |
| `kcm/ashlar.cpp` | `themeLib(args)` runs themelib in a queued async `QProcess`; `themeLibrary`, `themeLibraryBusy`, `themeLibFinished`. |
| `themes/theme-extras.py` | Applies wallpapers, recolour and lock screen; `wallpaper next/prev/refresh/status`. |
| `kwin/theme-picker/` | Registers the wallpaper keys and holds the timer. |
| `tools/ashlar-helper` | D-Bus `CycleWallpaper(step, timer)` and `WallpaperTimer()`; shows the OSD. |

### themelib commands

```
ashlar-themelib state
ashlar-themelib set ID picker|favourite|hidden 0|1 | rename ID NAME | move ID BEFORE_ID|""
ashlar-themelib tag ID FOLDER 0|1 | folder-add NAME | folder-rename FID NAME | folder-delete FID
ashlar-themelib folder-picker FID 0|1 | folder-move FID BEFORE_FID|"" | duplicate ID
ashlar-themelib aether-links ID | delete ID [--aether] | restore TRASH_ID | purge TRASH_ID | apply ID
ashlar-themelib wallpapers-set ID JSON | wallpaper-probe PATH [--accent]
ashlar-themelib colour-preview ID [KEYS] | colour-save ID KEYS [--in-place] | colour-snapshot ID
ashlar-themelib colour-revert ID | colour-copy ID
ashlar-themelib wizard-analyze PATH | wizard-preview JSON | wizard-create JSON | aether-open
ashlar-themelib export ID|folder:FID FILE | import FILE
```

`KEYS` = `{"bg", "fg", "accent", "secondary": "#rrggbb"|null, "tint", "vivid"}` (`null` = from the wallpaper).
`colour-preview`, `wizard-analyze` and `wizard-preview` are read-only.

### Wallpaper data

Each library entry has `wallpapers`: a list of `{"own": true}` (the theme's own wallpaper from
`themes.json`, so it follows rebuilds; for a video theme the video plus its still) or `{"path", "still"?}`,
each with optional `"main": true`, `"accent": "auto"|"#rrggbb"` and `"autoAccent"`. Per theme also
`recolour`, `wallpaperTimer` (minutes) and `lockImage`, stored only when not default. Auto accents are
ktheme's first candidate with derive.py's lift, computed once at save.

Switching reuses theme-extras' wallpaper code: Smart Video Wallpaper Reborn for videos (never
`reloadConfig()`, which left it decoding behind windows), `plasma-apply-wallpaperimage` for pictures, all
under the extras lock.

### Recolour with wallpaper

A wallpaper change with recolour on runs `plasma-apply-colorscheme -a <hex>` (fast; it rewrites only the
accent-derived keys of `[Colors:*]` and doesn't persist `[General] AccentColor`). For tuned and custom
borders it also sets `OutlineColor` = accent and `OutlineColor2` = a darker shade; palette borders follow
Highlight by themselves. Before the first swap the `[Colors:*]` groups and `AccentColor` are snapshotted;
going to a wallpaper without an accent, turning recolour off, or `ashlar-theme-extras reset` writes the
snapshot back byte-exact and re-sends KDE's change signals. A Global Theme apply rewrites the colour
groups anyway, so the snapshot is dropped then.

### Wallpaper timer

A `QTimer` inside the theme-picker KWin script; no resident process. theme-extras mirrors the current
theme's minutes into kwinrc `[Script-ashlar-theme-picker] WallpaperTimerMinutes` and, when the value changes,
invokes the keyless action `WallpaperTimerSync`; the script then asks the helper `WallpaperTimer()`.
(A running script can't re-read kwinrc without a KWin reconfigure, which would also reload Krohnkite.)
Off costs nothing; each tick costs the same as a key press (helper + theme-extras, about half a second,
then both exit).

### .ashlartheme format

A zip (stdlib; random access, so the manifest is checked before anything is extracted; pictures and
videos stored, JSON deflated; zip64 for big files).

- `manifest.json`: `{"format": "ashlar-theme", "version": 1, "app", "created", "folder": {"name"}|null,
  "themes": [...], "files": {key: {"path": "files/<key>", "name", "size"}}}`.
- Per theme: `package`, `name`, `kind` (`ashlar` = in `themes.json`, or `third`), `family`, and `library`
  (`wallpapers` as `{own}` or `{file: key}` plus main/accent/autoAccent, `recolour`, `wallpaperTimer`,
  `lockImage: key`, `alias` for third-party themes).
  - Ashlar themes carry the full `themes.json` `entry` (its wallpaper/video paths blanked, so no paths from
    the exporter's home end up in the file) and `entryFiles` `{field: key}`.
  - Third-party themes carry the installed look-and-feel package under `packages/<n>/`, plus
    `colourScheme` `{name, file}` if its scheme is in `~/.local/share/color-schemes`.
- `files/<n>-<name>`: every wallpaper, video, lock picture and colour scheme, once each. A video theme's
  still isn't exported; `build.py` makes it again.

Export writes `<file>.part` and renames at the end. Missing extra wallpapers are left out and listed; a
missing own wallpaper refuses the export.

Import validates first: member names (no absolute paths, `..`, backslashes, links, encryption,
duplicates), compression ratio, total size ≤ 64 GiB and free space, manifest ≤ 16 MiB, `format` and
`version` (newer → "made by a newer Ashlar"), every key and size, ids/package/scheme/icons against strict
patterns, no line breaks in any theme string, and the entry must pass ktheme lint. It never overwrites:
a clashing id becomes `<id>-2` and the name gets " (2)"; a taken colour-scheme name gets a number; a
third-party package becomes `<pkg>-2` (its scheme is reused when byte-identical). Wallpapers go to
`~/.local/share/ashlar/wallpapers/<theme id>/` (shared files are hard-linked). Ashlar themes are appended
to `themes.json` and built with `build.py --only`. Imported themes start with the picker off in their
family's smart folder; a folder export re-creates the folder. Any failure rolls everything back.

## Limitations

- Per-monitor wallpapers aren't supported.
- Hand-tuned themes can only be edited through the snapshot-backed in-place path or as a copy;
  `ktheme new` refuses hand-tuned ids.
- The wizard and import were tested in a sandbox; file dialogs go through the XDG portal.

## Testing

```sh
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest discover -p 'test_*.py'
#   test_themelib.py, test_themelib_phase5.py (sandboxed XDG dirs, fake build.py), test_helper_wallpaper.py
cd themes && python3 -m unittest test_theme_extras
cd themes/ktheme && python3 -m unittest test_ktheme
node kwin/theme-picker/test.cjs
QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input kcm/tests/tst_thememanager.qml
ctest --test-dir kcm/build       # incl. thememanager_qml, themePickerControls, themeWizardQml
```

- `kcm/tests/run-backend.sh` sets `QT_NO_XDG_DESKTOP_PORTAL=1`: otherwise a QQC2 window activates
  xdg-desktop-portal on the private bus, whose children keep ctest's pipes open and the run hangs.
  `KCM_TEST_KDEGLOBALS=<file>` copies a palette into the sandbox for screenshots
  (`KCM_SCREENSHOT_DIR=<dir>`).
- Opt-in on-screen test with your real home:
  `KCM_LIVE_THEME_MANAGER=<png> [KCM_LIVE_THEME_MANAGER_WAIT=s] [KCM_LIVE_THEME_MANAGER_SELECT=<id>]
  [KCM_LIVE_THEME_MANAGER_COLOURS=1|<keys JSON>] bash kcm/tests/run-backend.sh kcm/build/bin/backend_test liveThemeManager`.
- `python3 themes/wallpaper-live-test.py <new dir>` cycles wallpapers in the real session (refuses a locked
  screen, restores everything and diffs configs). Read it before running it.
