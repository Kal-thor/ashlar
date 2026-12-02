# Krohnkite PR draft: native dwindle preselect and swap split (BTree)

Draft of an upstream Krohnkite change; not yet submitted. Patch:
[`krohnkite-dwindle-preselect-swapsplit.patch`](krohnkite-dwindle-preselect-swapsplit.patch),
against Krohnkite 0.9.11.0 (commit e345c9a). It applies with `patch -p1`; with it, `npm test` passes
and `tsc --noEmit` is clean.

## Title

BTree: add Preselect Left/Right/Up/Down and Swap Split (Hyprland `layoutmsg preselect`, `swapsplit`)

## Description

Hyprland's dwindle layout lets you choose where the next window opens (`layoutmsg preselect
l|r|u|d`) and swap the two halves of a split (`swapsplit`). The BTree layout already has
`togglesplit` (Rotate Part) but not these two.

- `KrohnkitePreselect{Left,Right,Up,Down}` (no default keys): remembers a side for the focused
  tile. The next window that splits that tile uses the chosen direction and half (the split is
  locked, like a manual Rotate Part), then the preselection is cleared. Pressing the same
  preselection again clears it. A preselection on a window that is not the anchor of the next
  insertion is not used. It is dropped when its window leaves the tree. A notification ("BTree:
  next window below") uses the existing `notificationDuration`.
- `KrohnkiteSwapSplit` (no default key): swaps the children of the focused window's parent split
  (`DwindleTree.swapSides`, which already exists and is used for moves toward a lone sibling).
- Other layouts ignore the new actions (`handleShortcut` returns false).

Tests: five new cases in `tests/btreelayout.test.cjs` (preselect down on a wide tile, left/up put
the new window first, one-shot and clear on repeat, ignored for a different anchor, swap split with
a subtree sibling).

## Why

A KWin script outside Krohnkite (Ashlar's `ashlar-dwindle-splits`) can only emulate preselect by
letting the window open on the default side and then invoking Rotate Part / Shift: one extra
relayout that shows as a quick jump. With this change the window opens in the right place in the
first arrange.
