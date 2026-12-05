# Keybind backup: export, import, bring them to a new machine

Your global shortcuts (KDE's, apps', Ashlar's and Krohnkite's) live in KDE's shortcut service
(kglobalaccel). `ashlar-keybinds` (`tools/ashlar_keybinds.py`) saves them to one JSON file and puts
them back, here or on another machine. It's optional: without it a new install gets Ashlar's
default keys.

## Where

- **Settings page** › Desktops & keys › Keyboard › **Your keys**: **Export…** (save dialog, default
  `~/Documents/ashlar-keybinds.json`) and **Import…** (open dialog, then a preview dialog).
- **Command line**:
  ```sh
  ashlar-keybinds export FILE
  ashlar-keybinds import FILE [--only-ashlar] [--dry-run]
  ```
- **Installer**: `./install.sh --keys FILE [--keys-only-ashlar]` queues the file; it's applied once at
  the next login (`ashlar-keybinds-pending.service`, after KWin has started).

## The two import choices

| Choice | What it takes from the file | Installer flag |
|---|---|---|
| **Everything in the file** (default) | every shortcut: KDE, apps, Ashlar | `--keys FILE` |
| **Only Ashlar's keys** | the window-manager component `kwin` only: Ashlar's scripts, Krohnkite and KWin's own window/desktop keys. KDE's and apps' shortcuts stay as they are here | `--keys FILE --keys-only-ashlar` |
| (no import) | nothing: Ashlar's default keys | no `--keys` |

In both cases **your list wins**: each shortcut taken from the file gets exactly the keys it has
there (including "no key" if you cleared it), and any other action that holds one of those keys
loses that key. The preview (and `--dry-run`) lists every change and every action that gives up a
key. Shortcuts the file doesn't mention are left alone.

## What the file holds

`{"format": "ashlar-keybinds", "version": 1, "shortcuts": [...], "desktopFiles": {...}}`

- `shortcuts`: every action that has a key or differs from its default: component, action, their
  readable names, `keys` (Qt key codes: what import uses), `keysText` (for people), `defaults`.
- `desktopFiles`: the `.desktop` files of your own custom commands (System Settings › Shortcuts ›
  Add Command…, kept in `~/.local/share/applications/`). An import recreates the ones that are
  missing (never overwrites) so their shortcut has something to launch.

## Details that matter

- **Missing actions.** A KWin script that isn't loaded yet (first login on a new machine, or a
  feature still off) has no action yet: the import registers it, and when the script starts later
  it keeps the imported key instead of its default (kglobalaccel only applies a default to a fresh
  action). App shortcuts for apps that aren't installed are skipped and listed; nothing is created
  for them.
- **Freeing keys first.** kglobalaccel accepts a key that another action already holds when it's set
  from outside, so the import removes the key from the other action first, clears every action it
  changes, then sets the new keys (a swap between two of your actions can't collide).
- **Order doesn't count.** kglobalaccel keeps its own order of an action's keys; keys are compared
  as sets, so a re-import of the same file changes nothing.
- **A key on two actions in the file** (it was double-booked on the old machine, which the doctor
  warns about) stays on both and is reported.
- **Undo.** Before an import changes anything, the current shortcuts are exported to
  `$XDG_STATE_HOME/ashlar/keybinds-backups/before-import-<time>.json` (the last 10 are kept). The
  backup also lists the actions the import gave a key to with no key, so importing it really undoes.
- **The login queue.** `--keys` copies the file into `~/.local/state/ashlar/keybinds-pending.json`.
  The one-shot unit waits (up to 60 s) for KDE's shortcut service and KWin's actions, waits 4 s for
  the scripts that start at login, imports, renames the file to `keybinds-applied-<time>.json` and
  sends a notification. If the service never came up the file stays and the next login tries again.
- Not covered: multi-key sequences (only each shortcut's first chord is read) and per-context
  shortcuts (rare; only the default context).

## Tests

- `tools/tests/test_ashlar_keybinds.py` (fake kglobalaccel: plan, apply order, undo, queue),
  installer cases in `test_ashlar_install.py` (`KeysTest`).
- `kcm/tests/tst_keybindbackup.qml` (the settings-page row and dialog against a fake backend).
- `tools/tests/keybinds-nested-test.sh`: exports your real shortcuts read-only and imports them into
  a throwaway nested KWin with a fresh home, like a new machine (import, idempotent re-import,
  custom command recreated, late script keeps the imported key, undo, login queue).
