# Per-app rules and saved setups

Per-app rules decide how an app's new windows open: on which desktop, floating or tiled, at what
size, in a scratchpad, on top, and so on. Saved setups (Meta+O) remember which apps are open on
which desktops and bring them back.

## Per-app rules

### Using it

System Settings › Ashlar › Windows › **Per-app rules**. Choose **Add app rule**, select an installed
app or type an exact window class, pick a preset or set the options yourself, then **Add rule** and
**Apply**. Use **Edit → Update rule → Apply** to change a rule and **Remove → Apply** to delete one.

A rule can set:

- desktop number (created if needed), current desktop, or every desktop;
- float or tile, centred at a size, or open maximized;
- main scratchpad or an app scratchpad;
- always on top (also floats), title bar on/off, opacity, and no focus border.

Rules apply to newly opened main windows; dialogs are left alone. Native KDE window rules and
Krohnkite rules you wrote yourself take precedence where they overlap.

An app scratchpad uses the app's existing slot, otherwise the first free one of six. If all six are
taken, the window goes to the main scratchpad. Removing the rule stops the automatic claim but keeps
the slot's app and key.

### How it works

The settings page stores the rules as one JSON list in kwinrc `[Script-ashlar-app-rules] RuleList`.
`tools/ashlar_rules.py apply` (also installed as `ashlar-rules`) compiles each rule into the place
that can do it, then asks KWin to reconfigure:

| Target | Used for |
|---|---|
| KDE window rules (`kwinrulesrc`, groups named `ashlar-*`; also visible on KDE's Window Rules page) | maximized, all desktops, on top, opacity, no title bar |
| Krohnkite `floatConfig` (and the scratchpad's copy `FloatRules`), between `# ashlar-app-rules` markers after your own rules | float / tile |
| rounded-corners exclusions | no focus border |
| `kwin/app-rules` script (`[Script-ashlar-app-rules] Rules`) | open on desktop N (KDE rules store desktops by an id that dynamic desktops do not keep), centred at a size |
| scratchpad (`[Script-ashlar-scratchpad] PadRules`, `AppPadN`) | open in a pad |

Your own rules outside the managed blocks and groups are kept.

## Saved setups

### Using it

Press **Meta+O** to open the picker:

- Type a new name and press Enter to save the current apps and their desktop numbers.
- Type to filter existing setups and press Enter to load one.
- The Save/Replace button saves the current apps even when an existing name is selected.
- Esc, switching away, or Meta+O again closes the picker.

Setups can also be captured on the settings page (Apps › **Saved setups — Meta+O**: enter a name,
**Capture / replace**, then **Apply**). Load is available once the setup has been applied.

Loading moves matching windows that are already open to their desktops and launches missing apps.
Other windows stay open, and scratchpad windows are not taken out of their pads. Up to 20 setups;
each has a `Setups: Load setup N` action that you can bind in KDE's Shortcuts page.

Setups are stored in kwinrc `[Script-ashlar-app-rules] Setups` (JSON). On the command line:

```sh
ashlar-rules snapshot      # what is open now, as setup JSON
ashlar-rules save NAME     # save what is open now as a setup
```

### Limitations

- This recalls apps and desktops, not a full session: documents, terminal commands, browser tabs,
  exact tile geometry and per-desktop layouts are not captured.
- Some single-instance apps cannot open another window just by being launched again.
- Capturing reads desktop memory's records, so keep **Desktop memory** enabled. Those records can
  hold a scratchpad app's location from before it went into the pad.

## Testing

```sh
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest test_ashlar_rules
node kwin/app-rules/test.cjs
node kwin/scratchpad-tests/apppad-test.cjs
ashlar-krohnkite-guard
ctest --test-dir kcm/build -R backend
```

The settings-page tests run in an isolated HOME and D-Bus session with a stand-in compiler
(`kcm/tests/rules-fixture.sh`): editor staging and removal, setup capture and Reset, loading only
saved setups, and calling the compiler after Apply. `KCM_LIVE_TEST=1` additionally runs
`liveRoundTrip` against the real helper and configuration, using a non-existent app class and
removing its test setup afterwards.
