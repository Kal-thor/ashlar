# Health check and rebuilds after updates

`ashlar-doctor` is a read-only health check for the whole setup, with a one-line fix for every
problem. `ashlar-rebuild` rebuilds the compiled parts when KWin or their sources change, and runs
automatically after KWin updates. This page also covers how the background services are kept small.

Installing and updating Ashlar itself is `./install.sh` (re-run it after `git pull`; see the README).
In a normal install the project files live in `~/.local/share/ashlar/app/` and the `ashlar-*`
commands point there; with `./install.sh --dev` they point into the clone. Paths like
`tools/systemd/` below are relative to whichever of the two is installed. The installer runs
`ashlar-rebuild` for the compiled parts and builds the settings page itself (stamp
`~/.local/state/ashlar/kcm.stamp`, build directory `~/.cache/ashlar/build/kcm`).

## `ashlar-doctor`

`tools/ashlar_doctor.py`, installed as `~/.local/bin/ashlar-doctor`. Read-only; takes about a second.

```sh
ashlar-doctor            # OK/WARN/FAIL per component, one-line fix under each problem
ashlar-doctor --quiet    # problems and the summary only
ashlar-doctor --json     # machine-readable (used by the settings page)
ashlar-doctor --fix      # opt-in safe fixes, then check again
```

Exit status: 0 all OK, 1 something failed, 2 only warnings.

| Area | What it checks |
|---|---|
| KWin | owns `org.kde.KWin`; the systemd user environment's `QT_PLUGIN_PATH` includes `~/.local/lib/qt6/plugins`; `libkwin` has not been replaced since this KWin started (an update that needs a new login) |
| scripts | each Ashlar KWin script is installed, enabled (`[Plugins] ashlar-<id>Enabled`, else the package's `EnabledByDefault`) and loaded (`isScriptLoaded`) |
| effects | `ashlar_scratchpad_dim`, `ashlar_resize_repaint`, `ashlar_overlay_fade` (WARN if off while Scale is loaded: overlay menus would zoom), `kwin4_effect_shapecorners`, `ashlar_cursorfocus`, `diminactive`: installed, enabled, loaded. Effects paused by the battery saver count as OK |
| hover focus | with focus follows mouse and `[Effect-ashlar_cursorfocus] HoverFocus=true`, the plugin must be enabled and KWin's runtime focus policy must be ClickToFocus (see [FOCUS-AND-POINTER.md](FOCUS-AND-POINTER.md)) |
| plugins | `ashlar-rebuild` stamps match the running KWin and the source, and the journal shows the running KWin loaded the installed build (marker string in the `.so`) |
| shortcuts | every expected Ashlar action (skipping disabled scripts) still owns its default key in the kglobalaccel daemon; if not, who owns it. Clashes come from the same data as the Meta+/ cheat sheet (`tools/ashlar_keys.py`) |
| services | every `ashlar-*` unit: daemons running, path units watching, oneshots' last result; disabled counts as OK (a choice) except the rebuild watcher (WARN). Installed unit files must match the sources in `tools/systemd/` or `themes/`. Obsolete units WARN |
| Krohnkite | `ashlar-krohnkite-guard --quiet --read-only` (does not record the version, so a later `--notify` still fires) |
| helper | `io.github.kal_thor.Ashlar.Helper` answers over D-Bus activation (round trip in ms) |
| power | power-menu dry-run flag left behind; an idle plasma-shutdown that would block the next logout |
| config | `floatSkipPagerWindows=true`, layout order, no FocusUnderMouse policies, float sizes, cursor percentages, scratchpad size, border speed, `AnimationDurationFactor=0` without the battery saver, battery saver state stuck on, float memory state file |

`--fix` only does safe things: runs `ashlar-rebuild` for stale builds (no live reload), loads
enabled-but-unloaded effects (not stale plugins), starts Ashlar scripts only if Krohnkite is already
loaded (it never loads or reloads Krohnkite), and starts enabled path units that stopped.

**Settings page:** System Settings › Ashlar › System › **Health check**. It runs
`ashlar-doctor --json` in the background when the page opens and shows a summary ("1 failure,
1 warning, 38 OK"), each problem with a selectable "Fix:" line, an optional "Show passing checks
too" and "Check again". **Background helpers › KWin updates** enables or disables the rebuild
watcher. Unit toggles use `systemctl --user enable|disable --now --no-block`, so Apply never waits
for a oneshot.

## `ashlar-rebuild`

`tools/ashlar_rebuild.py`, installed as `~/.local/bin/ashlar-rebuild`. A plugin built for an older
KWin does not load, so after a KWin update the border would fall back to the stock effect and
cursor focus or resize mode would silently stop working.

| Target | What | Installed to | Stamp in `~/.local/state/ashlar/` |
|---|---|---|---|
| `border` | patched rounded-corners effect (animated border), built by `tools/build-animated-border --no-reload` | `~/.local/lib/qt6/plugins/kwin/effects/plugins/kwin4_effect_shapecorners.so` | `animated-border.stamp`: `<commit> kwin=<ver> patch=<hash>` |
| `cursorfocus` | `kwin/cursor-focus` | `…/plugins/ashlar_cursorfocus.so` | `cursorfocus.stamp`: `src=<hash> kwin=<ver>` |
| `keymode` | `kwin/resize-mode` (Meta+R keyboard grab) | `…/plugins/ashlar_keymode.so` | `keymode.stamp` |
| `profile-watch` | `tools/profile-watch` (battery saver watcher) | `~/.local/lib/ashlar/ashlar-profile-watch` | `profile-watch.stamp`: `src=<hash>` |

Build directories are under `~/.cache/ashlar/`. The KWin version in the stamps comes from pacman;
without pacman it is read from `kwin_wayland --version`, and the border (built against the Arch
package `kwin-effect-rounded-corners-git`) is unavailable.

```sh
ashlar-rebuild --check [--json]   # exit 0 up to date, 2 rebuild needed
ashlar-rebuild                    # rebuild what is stale
ashlar-rebuild cursorfocus        # force one target
ashlar-rebuild --auto             # what the service runs: rebuild, notify, run the doctor
```

- Installs by copy and rename, so a KWin that has the old `.so` mapped keeps using it.
- Rebuilt KWin plugins are **never reloaded live**. After a KWin update the running KWin is still
  the old one, so loading a plugin built for the new one would fail and drop the effect for the
  rest of the session. The notification says to log out and in.
- A binary without a stamp is adopted (stamp written, no build) when it is newer than its sources
  and than libkwin's ctime (pacman keeps build-time mtimes, so ctime is the install time).
- `--auto` notifies when something was rebuilt, critically when a build failed, and critically when
  the doctor reports failures that differ from the last notified set (`doctor-notified.json`), so a
  persistent problem is not announced at every login.

Units (`tools/systemd/`):

- `ashlar-rebuild.path`: `PathChanged=/usr/lib/libkwin.so.6` and the system
  `kwin4_effect_shapecorners.so`.
- `ashlar-rebuild.service`: oneshot, waits 20 s for the package manager to finish, then
  `ashlar-rebuild --auto`; `Nice=10`, `SuccessExitStatus=2`. Also runs at login.

## Background services

| Process | Kind | Notes |
|---|---|---|
| Battery saver (`ashlar-battery-saver.service`) | resident | idles in `ashlar-profile-watch`, a ~150-line C + sd-bus watcher (about 0.35 MB PSS) |
| D-Bus helper (`io.github.kal_thor.Ashlar.Helper`) | on demand, exits after 60 s idle | imports lazily; cold start ~100 ms |
| Path units (rebuild, Krohnkite guard, theme extras) | systemd inotify | no process while idle |

- **Battery saver:** `tools/ashlar-battery-saver` with no arguments `exec`s the C watcher, which
  runs `ashlar-battery-saver --follow <profile>` at start and on each `ActiveProfile` change, one
  at a time. `ExecStopPost=… --off` restores the normal settings on stop; the watcher waits for a
  running switch before exiting, so stopping mid-switch still restores. If the binary is missing,
  a Python watcher (using jeepney) is the fallback.
- **Helper:** runs Python with `-I -S` (venv site-packages added by hand), and heavy modules are
  imported only by the calls that use them.
- KWin scripts and effects run inside KWin; their memory cannot be measured separately.

## Testing

```sh
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest \
    test_ashlar_doctor test_ashlar_rebuild test_profile_watch test_battery_saver \
    test_helper test_krohnkite_guard test_ashlar_install
ctest --test-dir kcm/build -R backend    # includes healthSection
```

- `test_ashlar_install.py` runs the installer's plan, upgrade and uninstall in a temporary HOME with a
  fake `kpackagetool6` and file-only systemd (`ASHLAR_INSTALL_NO_SYSTEMCTL=1`), plus the kwinrc clean-up
  and the path safety checks. A real sandbox run: point `HOME`, the `XDG_*` variables and
  `XDG_RUNTIME_DIR` at a temporary directory, set `ASHLAR_INSTALL_NO_SYSTEMCTL=1` and run
  `dbus-run-session -- ./install.sh`, then `uninstall.sh --yes --purge`.
- `test_profile_watch.py` runs the watcher against a private dbus-daemon with a fake
  power-profiles-daemon.
- `healthSection` uses a fake doctor in an isolated HOME: non-blocking run, summary, problem rows,
  show-all, Check again, the rebuild toggle, and the error shown when the doctor is missing.
- To try the battery saver by hand: `powerprofilesctl set power-saver`, check that animations and
  blur are off, then `powerprofilesctl set balanced`.
