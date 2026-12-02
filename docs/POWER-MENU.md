# Power menu (Meta+X)

A keyboard power menu in the style of the cheat sheet: a centred card on a dimmed backdrop with
Lock, Suspend, Hibernate, Log out, Reboot, Reboot to firmware, Shut down and Cancel. It uses the
current colour scheme and icon theme.

## Using it

| Key | Does |
|---|---|
| Meta+X | open; again closes |
| ↑/↓, ←/→, J/K, Tab/Shift+Tab | move (H/L also move unless an entry uses that letter: L = Lock, H = Hibernate) |
| Enter / Space | choose the selected entry |
| 1–9 | choose entry N |
| L S H O R F P C | Lock, Suspend, Hibernate, Log out, Reboot, Firmware (UEFI), Power off, Cancel |
| Esc, click outside, switching away | close (cancels any countdown) |

Click a row to choose it. Hover only selects once the pointer actually moves, so a pointer that
happens to rest over "Reboot" when the menu opens does not make Enter reboot.

Log out, Reboot, Reboot to firmware and Shut down are destructive. By default they count down 5 s;
Enter or the same key again acts at once, Esc or any other key cancels and returns to the menu,
closing the menu always cancels. You can switch to "ask to confirm" instead; there is deliberately
no "no confirmation" option. Lock, Suspend and Hibernate act at once.

Hibernate is shown only if logind's `CanHibernate` is `yes` or `challenge`; Reboot to firmware only
if `CanRebootToFirmwareSetup` is.

## Settings

System Settings › Ashlar › System › **Power menu**. Stored in kwinrc `[Script-ashlar-power-menu]`:

- `Entries`: comma list, default `lock,suspend,hibernate,logout,reboot,firmware,shutdown`. Cancel
  is always shown.
- `Confirm`: `countdown` (default) or `confirm`. Anything else counts as countdown.
- `CountdownSeconds`: default 5, clamped to 1–60 (presets 3/5/10 s or custom).
- `ShowHints`: default true; shows the number/letter key chips.
- `[Plugins] ashlar-power-menuEnabled`: turns the key on or off. The section also shows the
  current key and a "Change Key…" button.

The menu reads its settings each time it opens.

## How it works

- `kwin/power-menu/` (KWin script): registers `PowerMenu` on Meta+X, calls the helper's
  `TogglePowerMenu`, then keeps the menu window above and focused.
- `tools/ashlar-helper` `TogglePowerMenu()`: writes the entries (filtered by logind `Can*` and the
  settings) to `$XDG_RUNTIME_DIR/ashlar-power.json` and starts
  `/usr/lib/qt6/bin/qml tools/power/powermenu.qml`. A second call kills it (pid file
  `ashlar-power.pid`). It reads the window's stderr and acts only on `HYPRPOWER run <id>`, and only
  if `<id>` was one of the entries it offered.
- `tools/power/powermenu.qml`: a full-screen frameless window hosting `PowerMenu.qml` (the card).
  Keyboard and countdown logic is in `nav.js` (pure functions). The window class is the generic
  `org.qt-project.qml`, like the cheat sheet, so the existing exclusions (scratchpad, reopen,
  app rules, inactive transparency) already cover it, and Krohnkite leaves it alone because it is
  fullscreen.
- `tools/ashlar_power.py`: entries, settings, call table, `run()` and dry run. CLI: `--json`,
  `--check-calls`, `--dry-run ACTION`.
- Open/close animation: the `ashlar_overlay_fade` effect gives the menu a plain fade instead of
  KWin's Scale zoom; see [OVERLAY-FADE.md](OVERLAY-FADE.md).

### D-Bus calls

The helper makes these calls with jeepney (the command lines are what it logs).
`ashlar_power.py --check-calls` checks them against live introspection.

| Entry | Call |
|---|---|
| Lock | `qdbus6 org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver.Lock` |
| Suspend | `busctl --system call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager Suspend b true` |
| Hibernate | `… org.freedesktop.login1.Manager Hibernate b true` |
| Log out | `qdbus6 org.kde.Shutdown /Shutdown org.kde.Shutdown.logout` |
| Reboot | `qdbus6 org.kde.Shutdown /Shutdown org.kde.Shutdown.logoutAndReboot` |
| Shut down | `qdbus6 org.kde.Shutdown /Shutdown org.kde.Shutdown.logoutAndShutdown` |
| Firmware | `… org.freedesktop.login1.Manager SetRebootToFirmwareSetup b true`, then `org.kde.Shutdown.logoutAndReboot` |

Why these:

- `org.kde.Shutdown` (plasma-shutdown) ends the session the same way the KDE logout screen does,
  so apps get to save, but without KDE's own confirm dialog (`org.kde.LogoutPrompt`).
- `loginctl lock-session` is not used: the helper runs outside the login session and logind
  rejects it ("Caller does not belong to any known session").
- `--check-calls` never activates a service: `org.kde.Shutdown` is D-Bus activatable, and an idle
  plasma-shutdown started by introspection keeps the name and makes the next real logout do
  nothing. Activatable-but-not-running services are reported as SKIP, and `ashlar-doctor` warns
  when plasma-shutdown has been idle for more than 5 minutes.

## Test mode

The menu runs in dry-run mode if either is true:

- `ASHLAR_POWER_DRY_RUN=1` is in the helper's environment, or
- `$XDG_RUNTIME_DIR/ashlar-power-dryrun` exists.

In dry-run mode the helper only logs `HYPRPOWER dry-run <id>: <call>` (to the journal and
`$XDG_RUNTIME_DIR/ashlar-power.log`) and the menu shows a "Test mode" banner. The flag is checked
at execution time. `ashlar-doctor` warns if the flag file was left behind. Never test the menu
without dry-run mode.

## Testing

```sh
node tools/power/test-nav.cjs                 # keyboard, countdown, confirm, mouse logic
QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input tools/power/tst_powermenu.qml
node kwin/power-menu/test.cjs
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest \
    test_power test_helper_power test_power_keys test_power_no_activation
ctest --test-dir kcm/build -R backend      # includes powerMenuControls
```

- `tst_powermenu.qml` drives the real card with real key events: moving, Enter, number keys, Esc,
  the countdown firing exactly once, Esc cancelling it, the confirm style, row and backdrop clicks,
  a resting pointer, and one action per open.
- `test_power.py` covers entries per capability, exact call strings, that dry run sends nothing,
  and refusal of entries that were not offered.
- `tools/power/live-test/` has scripts for a live run against a dry-run helper; `guard.sh` checks
  that the bus owner is the dry-run helper, the flag file exists and the screen is not locked
  before each click.

## Limitations

- Reboot to firmware sets the logind flag before logging out. If an app cancels the logout, the
  flag stays set and the next reboot goes to the firmware setup. To clear it:
  `busctl --system call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager SetRebootToFirmwareSetup b false`.
- Polkit prompts (for example suspend while another session is active) are untested.
- The menu takes about 1 s to appear because it starts a fresh QML runtime, like the cheat sheet.
