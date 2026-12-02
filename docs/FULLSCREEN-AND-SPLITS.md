# Fullscreen, fill and dwindle split controls

Hyprland-style fullscreen modes and dwindle split controls on top of Krohnkite: real fullscreen,
a "fill" that covers the work area but keeps the gaps and the tile slot, toggling a split's
direction, and choosing which side the next window opens on.

## Keys

| Key | Action | Provided by |
|---|---|---|
| Meta+F | Fill: work area minus the current gaps, panel stays, tile slot kept (Hyprland `fullscreen 1`) | `kwin/fullscreen-fill` `FillToggle` |
| Meta+Shift+F | Real fullscreen on/off (Hyprland `fullscreen 0`) | `kwin/fullscreen-fill` `FullscreenToggle` |
| Meta+J | Toggle the focused window's split, side by side ⇄ stacked (Hyprland `togglesplit`) | stock Krohnkite `KrohnkiteRotatePart` |
| Meta+Ctrl+Shift+H / J / K / L | Next window opens left / below / above / right of the focused tile (Hyprland `layoutmsg preselect`) | `kwin/dwindle-splits` `Preselect{Left,Down,Up,Right}` |

`tools/fullscreen-split-keys` binds Meta+J to Rotate Part (only if the key is free) and prints the
owner of every key; `--check` changes nothing. Meta+Shift+H/J/K/L (move) and Meta+Ctrl+H/J/K/L
(resize) are not touched.

## Fullscreen and fill (`kwin/fullscreen-fill`)

- **Fullscreen** toggles `window.fullScreen`. Krohnkite treats it as `NativeFullscreen`: not
  tileable, on the normal layer (covers the panel), and its dwindle leaf is kept, so leaving
  fullscreen restores the exact tile.
- **Fill** maximizes the window natively (Krohnkite: `NativeMaximized`, leaf kept) and sets its
  frame to the bounding box of the tiles on its desktop and output, i.e. the work area minus the
  outer gaps currently in effect. That follows Zen, smart gaps and per-output overrides without
  reading Krohnkite's config. Pressing it again unmaximizes: KWin restores the previous geometry and
  Krohnkite re-tiles the window into its slot. Other tiles take the space behind the filled window
  and shrink back afterwards (`ashlar_resize_repaint` repaints those shrinks).
- A floating window fills the tiled area (the work area if the desktop has no tiles) and gets its
  floating geometry back afterwards. Pinned windows can use both modes and keep their pin flags.
- If KWin re-fits a filled window (work-area change), the fill is re-applied, at most 3 times per
  fill; interactive resizes are never fought. KWin's own maximize on a filled window unmaximizes it
  and the script forgets it; Meta+F on a plain maximized window turns it into a fill.
- Fill ⇄ fullscreen: Meta+Shift+F on a filled window goes fullscreen and back to the fill;
  Meta+F on a fullscreen window leaves fullscreen into a fill.
- **Ignored:** scratchpad and app-pad windows (the pad has its own size), shell/popup/minimized
  windows, PiP windows (fill only), windows that cannot be fullscreened or maximized.
- **Interplay:** inactive transparency keeps fullscreen windows opaque; cursor-follows-focus skips
  them; resize mode and Meta+=/- leave a filled window alone. Both modes survive desktop switches
  (KWin per-window state).

## Dwindle split controls (`kwin/dwindle-splits` + stock Rotate Part)

- **Toggle split** is stock: Krohnkite's BTree `RotatePart` flips the focused window's parent split
  and locks it. It does nothing on a sole tile or with a scratchpad window focused.
- **Preselect** uses only stock Krohnkite shortcuts. Krohnkite splits the focused tile along its
  longer side and puts the new window second. When armed, the script records the anchor and its
  tile. When the next tiled window on that desktop appears and both tiles have settled inside the
  anchor's old tile (polled every 15 ms, up to `PreselectSettleMs`, default 400), it invokes
  `KrohnkiteRotatePart` if the orientation is wrong and `KrohnkiteShift<dir>` toward the lone
  sibling if the new window should go first (BTree turns that into a side swap). The correction
  happens 15–60 ms after the window appears, as one extra relayout.
- One-shot, like Hyprland. Floating new windows (dialogs) and windows opening on another desktop
  do not use it up. It is cleared by pressing the same key again, focusing another existing window,
  switching desktops, or closing the anchor. Pads, floating and minimized windows cannot be anchors.
- If the result is not a split of the anchor's tile (another layout such as Spiral or Columns, or a
  third window moved in), nothing is invoked and the journal says
  `SPLITS: not a dwindle split ...; preselection dropped`.
- Feedback uses Plasma's OSD (`org.kde.osdService.showText`): "Next window: below" or
  "Preselection cleared".

## Settings

System Settings › Ashlar › Tiling › **Fullscreen and splits**: enable fullscreen/fill
(`[Plugins] ashlar-fullscreen-fillEnabled`), enable dwindle splits
(`[Plugins] ashlar-dwindle-splitsEnabled`), "Show the chosen side on screen"
(`[Script-ashlar-dwindle-splits] PreselectOsd`, default true), and the current Meta+J key.
Staged until Apply. The script ids avoid `fullscreen` because KWin's built-in Fullscreen effect
already uses `fullscreenEnabled`.

## Limitations

- Preselect is an emulation: the new window opens on the default side and is then moved, which
  shows as one quick jump. A native preselect, and **swap split** for a split whose other half is a
  subtree, need the Krohnkite change drafted in
  [upstream/krohnkite-dwindle-preselect-swapsplit.md](upstream/krohnkite-dwindle-preselect-swapsplit.md).
  Today Meta+Shift+arrow toward a lone sibling already swaps sides (stock BTree move).

## Testing

```sh
node kwin/fullscreen-fill/test.cjs
node kwin/dwindle-splits/test.cjs
cd tools/tests && ~/.local/share/ashlar/venv/bin/python -m unittest test_fullscreen_split_keys
ctest --test-dir kcm/build -R backend    # includes fullscreenSplitControls
ashlar-krohnkite-guard                   # Krohnkite behaviours these scripts rely on
```

Live tests (on a temporary desktop with their own Konsole windows; they refuse a locked screen or
an open scratchpad):

```sh
python3 kwin/fullscreen-fill/live-test.py [<output dir>]
python3 kwin/dwindle-splits/live-test.py [<output dir>]
```

The guard manifest checks the NativeFullscreen/NativeMaximized states, the fullscreen layer
commit, that leaves are kept for live windows, RotatePart → toggleSplit, the lone-sibling side
swap, longer-side insertion, and the `KrohnkiteRotatePart` shortcut.

Example geometry on a 1920x1080 screen with a 30 px panel, 10 px outer and 5 px inner gaps:

| Step | Geometry |
|---|---|
| Two tiles | A 10,10 947x1030 · B 962,10 948x1030 |
| Meta+Shift+F on B | B 0,0 1920x1080 |
| Meta+Shift+F again | B 962,10 948x1030 (exact) |
| Meta+F on B | B 10,10 1900x1030 |
| Meta+F again | B 962,10 948x1030 (exact) |
| Preselect down on A (1900x1030), open B | A 10,10 1900x512 · B 10,527 1900x513 |
| Preselect left on B, open C | C 10,527 947x513 · B 962,527 948x513 |
