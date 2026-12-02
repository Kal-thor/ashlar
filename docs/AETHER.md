# Aether bridge

Makes themes from [Aether](https://github.com/omacom/aether) reach Plasma. Outside Omarchy, Aether only writes
files to `~/.config/aether/theme/` that nothing in Plasma reads. `ashlar-aether-bridge` turns each Aether
Apply into a KDE Global Theme, so the panel, window colours, focus border, Konsole, btop, Kate and the
wallpaper follow.

## Setup

Aether runs custom apps from `~/.config/aether/custom/<name>/` on every Apply. Create
`~/.config/aether/custom/kde-ashlar/` with three files:

`config.json`
```json
{
    "template": "palette.env"
}
```

`palette.env`
```
accent={accent}
mode={theme_type}
background={background}
```

`post-apply.sh` (executable)
```sh
#!/bin/bash
setsid -f "$HOME/.local/bin/ashlar-aether-bridge" >/dev/null 2>&1 < /dev/null
```

`ashlar-aether-bridge` is `themes/ashlar-aether-bridge`, linked into `~/.local/bin` by the install steps in
the README.

## How it works

1. On Apply, Aether renders `palette.env` to `~/.config/aether/theme/kde-ashlar-palette.env` and runs
   `post-apply.sh`, which starts the bridge detached.
2. The bridge takes the newest file in `~/.config/aether/theme/backgrounds/` and Aether's accent and mode,
   then runs `ktheme new --source aether --replace` (lint-gated). If lint fails it retries with the same
   accent and `--tint soft --vivid bold`, then with ktheme's auto accent. Aether's untouched default palette
   (`#89b4fa` on `#1e1e2e`) counts as "no accent" and uses auto.
3. `ktheme install` and `ktheme apply` (theme-extras: focus border, Konsole, btop, Kate, wallpaper).
4. A desktop notification reports the result. Log: `~/.local/state/ashlar/aether-bridge.log`.

- Id and name: `aether-<words from the wallpaper file name>` / "Aether <Words>". Applying the same wallpaper
  again replaces that theme instead of adding a new one.
- If nothing changed and the theme is already applied, the run is skipped (`--force` overrides).
- `ashlar-aether-bridge --dry-run` prints the plan without changing anything.

## Where the themes show up

- Package `io.github.kal_thor.ashlar.aether.<id>` (`themes.json` `package`, `source: aether`), listed in
  System Settings › Global Theme.
- In the Theme Manager they land in the **Aether** smart folder with the picker toggle off; switch it on
  to show the theme in the theme picker. **Open Aether** in the manager starts Aether. Deleting an
  Aether theme there offers to delete Aether's copy too. See `docs/THEME-MANAGER.md`.
- Remove one from the command line: `ktheme remove <id>`.
- Editing an Aether theme's colours in the manager works, but the next Apply in Aether rebuilds it.

## Limitations

- `aether --generate` from the command line enables the Zed and VS Code outputs by default; pass
  `--no-zed --no-vscode` if you don't want them.
