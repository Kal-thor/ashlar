# Zen mode and Global Theme extras

**Zen mode** (Meta+Z) removes gaps, the focus border and rounded corners, for the whole session or only the
current desktop, and puts everything back exactly when turned off. **Theme extras** make the focus
border, Konsole, btop, Kate/KWrite and the wallpaper follow KDE's Global Theme, however it is changed.

## Zen mode

### Using it

Press **Meta+Z** to toggle. Settings are in **System Settings › Ashlar › Tiling › Zen mode**:

- **Scope:** Whole session (default) or Only the current desktop. Changing scope turns Zen off.
- **When Zen is on:** No gaps or borders (default), No gaps but keep borders, No borders but keep gaps, or
  Custom (override gaps, Zen gap size, hide focus outline and rounded corners).
- **Show an on-screen notice when toggled.**

kwinrc `[Script-ashlar-zen]`:

| Key | Default | Meaning |
|---|---|---|
| `Scope` | `session` | `session` or `desktop` |
| `Gaps` | true | override gaps while Zen is on |
| `Gap` | 0 | gap size in px while Zen is on |
| `Borders` | true | hide the focus border and rounding |
| `Osd` | false | show an on-screen notice |

Command line: `ashlar-zen --status | --on | --off | --toggle [--desktop ID]`.

### How it works

- `kwin/zen/contents/code/main.js` registers `ZenToggle` (Meta+Z) and calls the on-demand D-Bus helper
  `io.github.kal_thor.Ashlar.Helper`, because KWin scripts can't write config files. The work is done by
  `tools/ashlar_zen.py`; calls are serialized.
- **Gaps:** Zen prepends stock Krohnkite overrides in kwinrc `[Script-krohnkite]`: a surface label in
  `srfDefineCfg` and zero gaps for it in `gapsOverrideConfig`. Session scope matches every output and
  desktop; desktop scope lists desktop names. Zen's lines go first, so they win over your own overrides.
  No Krohnkite code is changed.
- **Borders:** kwinrc `[Round-Corners] ZenDesktops` = `*` or a list of desktop ids, read by Ashlar's patched
  rounded-corners effect (`rounded-corners/animated-gradient.patch`). Only that effect is reconfigured.
- Zen does **not** change panel visibility, dimming, theme colours or which effects are enabled; the
  battery saver stays the owner of effect enable state.
- **Exact restore:** `~/.local/state/ashlar/zen.json` keeps the original raw value of every key Zen changes,
  and what it wrote. Turning Zen off writes the originals back (or deletes keys that weren't set). If you
  edited a key while Zen was on, only Zen's own lines are removed and your edit stays.
- Zen doesn't survive a logout: the script calls the helper at startup, which restores everything.
- **Smart gaps** (Meta+Shift+Z) changes Krohnkite's `soleWindowNoGaps` under Zen's lock without touching
  Zen's saved or written keys; turning Zen off keeps the new choice. See `docs/SMART-GAPS-AND-PIN.md`.

### Limitations

- Per-desktop border hiding needs the rebuilt rounded-corners effect, which only loads at the next login.
  Session scope works with any build.
- Krohnkite reloads on KWin reconfigure, which resets layouts and manual float choices to their configured
  defaults. Zen restores configuration values exactly, not transient tiler state.
- Krohnkite's per-desktop gap overrides match desktop names, not ids. Desktops with duplicate names, or
  names containing commas, colons, newlines or leading/trailing whitespace, can't get individual gap
  overrides; border hiding still uses desktop ids.

## Global Theme extras

`themes/theme-extras.py` (`ashlar-theme-extras`) applies what a Global Theme package can't carry:

| Extra | What it writes |
|---|---|
| Focus border | kwinrc `[Round-Corners]` colour/palette/gradient keys only (thickness, radius and speed are left alone) |
| Konsole | default profile → matching colour scheme |
| Kate/KWrite | `[KTextEditor Renderer] Color Theme` in katerc/kwriterc |
| btop | theme file + `color_theme` (see `docs/THEME-PICKER.md`) |
| Wallpaper | desktop and lock screen from the theme's wallpaper list (`docs/THEME-MANAGER.md`) |

- KDE stays the source of truth. `ashlar-theme-extras.path` watches `~/.config/kdeglobals` and
  `~/.config/kdedefaults/package` (inotify, no polling) and starts the oneshot `ashlar-theme-extras.service`,
  which runs `sync`. So changes made in System Settings › Global Theme are picked up too.
- `sync` acts only when the theme **id** changed since the last run, so manual choices made afterwards
  (e.g. another Konsole scheme) are kept.
- Ashlar-built themes (`themes.json`) use hand-tuned values. Any other valid Global Theme gets derived extras:
  the border follows its palette; Konsole and Kate use a matching stock scheme or one generated from its colours.
- The first change records the exact previous values in `~/.local/state/ashlar/theme-extras-original.json`;
  `reset` puts them back.

Settings: **Look › Theme** (`~/.config/ashlarrc [Theme]` `BorderMode` = tuned | palette | accent | keep |
custom, and `Konsole`, `Editor`, `Wallpaper`, `Btop` true/false). Custom border colours per theme:
`[ThemeBorder-<package id>]` `Active`, `Active2`, `Inactive` (`"r,g,b[,a]"`).

```sh
ashlar-theme-extras sync | apply [--id ID] | plan [--id ID] | status | reset
ashlar-theme-extras switch ID [--reapply | --keep-wallpaper]
ashlar-theme-extras wallpaper next|prev|refresh|status
```

## Testing

```sh
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest test_ashlar_zen
cd themes && python3 -m unittest test_theme_extras
node kwin/zen/test.cjs
ctest --test-dir kcm/build     # zenControls
```

- `kwin/zen/live-test.py` toggles Zen in the real session through D-Bus and checks real window geometries,
  session and per-desktop gaps, exact key restore, the panel, and the interplay with the battery saver.
- `themes/test-theme-extras-live.py` applies several Global Themes through KDE's own command and checks the
  watcher, border, Konsole/Kate choices and wallpaper, then resets. It needs
  `THEME_LIVE_EVIDENCE=<new empty dir>` for its logs and refuses a locked screen.
- Both make real changes: read their restore logic before running them.
