# Jump to last window and default layout per desktop

Meta+Tab switches between the two most recently used windows, across desktops. Default layouts per
desktop give each desktop its starting Krohnkite layout (for example Dwindle on 1, Monocle on 3).

## Jump to last window (Meta+Tab)

### Using it

- **Meta+Tab** (`kwin/JumpLastWindow`) alternates between the most recently activated app windows,
  including minimized windows and windows on another desktop.
- Excluded: hidden scratchpads, skip-pager and pinned windows, shell windows, closed windows and
  windows in other activities.
- History is kept per session and starts when the script loads.
- KDE's normal Alt+Tab (`Walk Through Windows`) is independent and not changed.

### Settings

System Settings › Ashlar › Desktops › **Recent windows** enables or disables the script
(`[Plugins] ashlar-jump-last-windowEnabled`). Unchecking and Apply unloads it immediately; checking
and Apply starts it again.

### How it works

`kwin/jump-last-window` keeps a most-recently-used list from window activation. A window taken out
of a scratchpad is re-checked when it leaves the pad, because clearing its skip flags does not
necessarily produce another activation.

## Default layout per desktop

### Using it

System Settings › Ashlar › Tiling › **Default layout per desktop**: Keep current assignments,
Dwindle on 1 / Monocle on 3, or Custom. For Custom, choose a desktop number or name and a layout,
click Stage, then Apply. Inherit removes an assignment.

These are **initial defaults**, not layouts forced on every visit: you can still switch layouts by
hand. Defaults apply when a desktop is created, at login, and when the tiler is reconfigured.

### How it works

- Uses stock Krohnkite: `[Script-krohnkite] screenDefaultLayout` with `layoutPerDesktop=true`
  (enabled automatically when you assign a layout). Entries such as `:Desktop 3:monocle` match
  desktops by name; existing output/activity rules are kept. The first match wins, so Ashlar's
  all-output desktop assignments are written before existing rules.
- Settings are applied with an ordinary KWin reconfigure; Krohnkite is not forked, restarted or
  unloaded.
- Dynamic desktops that are recreated get their assignment back when their name matches.

### Limitations

- Assignments follow desktop names: if you rename a desktop, update its assignment.
- Duplicate names, and names with commas, colons, newlines or leading/trailing spaces, are
  rejected.
- A tiler reconfigure resets layouts switched by hand and manual floating choices (stock Krohnkite
  behaviour).

## Testing

```sh
node kwin/jump-last-window/test.cjs
node kwin/jump-last-window/stock-layout-test.cjs
ctest --test-dir kcm/build -R backend    # includes desktopLayoutControls
python3 kwin/jump-last-window/live-test.py
```

The live test checks two-window alternation, restoring a minimized window, excluding a hidden
scratchpad window, pruning closed windows, alternating across desktops, disabling and re-enabling
from the settings page (the action does nothing while disabled), that Alt+Tab keeps its owner, and
that a recreated named desktop inherits its default layout.

Smart gaps (Meta+Shift+Z) are described in [SMART-GAPS-AND-PIN.md](SMART-GAPS-AND-PIN.md).
