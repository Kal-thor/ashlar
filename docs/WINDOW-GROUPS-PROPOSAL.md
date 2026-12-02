# Proposal: shared-tile window groups in Krohnkite

> **Status: design proposal, not implemented.** Nothing in Ashlar does this today. It describes an
> upstream Krohnkite feature (not a fork, not an Ashlar script) and has not been submitted
> upstream. All type names and APIs below are proposed, not existing.

A window group is several application windows sharing **one tile**, Omarchy-style. One member is
shown at a time; switching members changes the occupant, not the layout. This document describes
the model, lifecycle rules, keys and tests such a feature would need.

## Goal and scope

Switching members keeps the tile identity, its place in the tree, split ratios and neighbouring
tile rectangles unchanged, as long as the work area and size constraints are unchanged. The tile
persists across member switches, closing the founding window and ordinary operations during one
engine lifetime. It does **not** survive a script reload, logout or app restart. Geometry can still
change on resize, membership changes, work-area changes or explicit layout operations.

Initial scope: normal tileable windows on the same output, desktop and activity; BTree layout
first. Excluded from group creation: dialogs/transients, scratchpad windows, ignored, docked,
floating, maximized/fullscreen and all-desktop windows. No nested groups, auto-grouping by app,
mandatory tab decorations or cross-session matching.

## Krohnkite today

Observed in Krohnkite 0.9.11.0 (commit e345c9a); paths relative to the Krohnkite source:

| Code | Consequence |
|---|---|
| `src/engine/window.ts`: `WindowClass` | one wrapper per backend window; layout and lifecycle are tied to it |
| `src/engine/windowstore.ts`: `getVisibleTileables`, `moveGroup` | layouts take visible windows; `moveGroup` only reorders a list, it is not tile sharing |
| `src/layouts/btreelayout.ts`: `apply`, `synchronize` | BTree keys geometry by window id and keeps leaves while the window lives |
| `src/layouts/dwindletree.ts`: `DwindleLeaf`, `swapContents` | a leaf holds a `windowId`; a leaf without metrics collapses and its sibling expands |
| `src/layouts/btreelayout.ts`: `handleShortcut` | `SwapUp`/`SwapDown` only see rendered windows, so they cannot target hidden leaves |
| `src/engine/engine.ts`: `beginArrangeBatch`, `endArrangeBatch` | nested arrange batching exists; it is not a compositor transaction |
| `src/driver/kwinwindow.ts`: `setMinimizedByScript`, `restoreManagedState` | script minimization exists but records only one original minimized state |
| `src/engine/layoutstore.ts` | layouts are cached per surface; group lifetime must not belong to one layout instance |
| `tests/btreelayout.test.cjs` | tests run the source in a Node VM (`npm test`, `npm run typecheck`, `npm run check`) |

### Why minimize-cycling is not enough

Keeping A and B as separate leaves and minimizing them alternately keeps two slots, not one shared
slot: each absent leaf collapses on its own, parents can re-orient and neighbours move. Swapping
window ids inside the tree would leave membership, lifecycle, capacity and focus undefined, and the
public swap shortcuts cannot reach hidden members anyway.

## Model: windows versus tiles

Keep `WindowClass` as the wrapper for a real window. Add an engine-owned tile registry with a
reverse membership index. Layouts consume tiles.

```text
TileId: opaque, engine-generated, never a window id
TileRecord:
  id: TileId
  members: ordered WindowId[]           # non-empty; a singleton is normal
  selectedMember: WindowId | null
  surfaceScope: output + desktop + activity
  geometry / weight / layout attributes # independent of the selected member
  generation: transaction counter

Per-member: tileId, userMinimized, suppressionReasons (groupInactive, capacity, layout…)

TileStore: tileForWindow(windowId), resolveTile(tileId), joinInto(sourceWindowId, targetTileId),
           detachMember(windowId), selectMember(tileId, windowId)
```

### Invariants

1. Every tiled window belongs to exactly one tile; an ungrouped window is a singleton tile.
2. A group is a tile with several members, not a parallel window tree.
3. Layouts see at most one item per tile. Capacity, master order, directional neighbours and drag
   targets count tiles, not members.
4. A shown tile has exactly one selected, eligible member; a fully minimized tile shows none.
5. A hidden group member stays managed and keeps its membership.
6. BTree leaves, metrics and rendered geometry use `TileId`.
7. Closing or detaching the founding member does not rename the tile. An empty tile is removed from
   every cached layout and the registry.
8. Selecting a member never changes topology, order, ratios or minimum-size metrics.

Minimum size is the componentwise maximum over all members (including minimized ones), so
selection cannot change constraints. A join is rejected if the result cannot fit the tile's area.
A member with a smaller maximum size may sit inside the allocation rather than resize neighbours.

## Membership

- **Join:** mark a destination tile, navigate normally to a source window, add it. Both must share
  scope; no drag/resize in progress. The destination keeps its `TileId`, the source becomes the
  selected member and its old singleton tile is removed (one reflow). A source already in another
  group is rejected rather than merging groups.
- **Detach:** removes the selected member into a new singleton next to the group, using normal
  placement. The group keeps its id and selects the next member; the detached window gets focus.
  Detaching the last member does nothing. "Dissolve" (all members to singletons) is a later option.
- **New windows** open as independent tiles; they never join a group automatically. Dialogs follow
  their owner without becoming members.
- **Layout changes:** the registry outlives layouts. Unsupported layouts dissolve groups explicitly
  (restoring only group-owned hiding) and notify the user.

## Switching members atomically

Two requirements:

- **Model:** no observer or arrange pass sees zero or two tiles during a switch.
- **Presentation:** the user sees one replacement in the same rectangle, without neighbour motion,
  a blank frame or an overlap flash. Arrange batching alone does not guarantee this.

Proposed steps: validate the target and the tile generation, queuing conflicting events; snapshot
state and enter an exception-safe arrange batch; prepare the target's geometry while still hidden;
swap visibility through a driver presentation layer (without touching desktop or skip-pager flags);
focus the target once it is presentable; release the batch and reconcile once. If the target
closes or refuses, pick the next member or restore the old one. Always release the batch.

**Open question:** KWin scripting has no known frame-atomic way to swap two windows in one
rectangle. Minimization may be used as the hiding mechanism inside a real group, but before shipping
it has to be tested with animations, focus-stealing protection and asynchronous client resizes. If
that cannot meet the requirement, the guarantee must be narrowed or a KWin capability requested.

## Hidden members and lifecycle

Visibility combines separate reasons (user minimized, inactive group member, layout, capacity);
removing one must not clear another. The existing `setMinimizedByScript` bookkeeping must be
extended or replaced so two owners never write competing states.

| Event | Proposed behaviour |
|---|---|
| Close selected member | select the next eligible member; last member closed deletes the tile |
| Close hidden member | remove it without changing the visible member or geometry |
| Minimize selected member | record user intent and select the next member; if all are minimized, suspend the tile (keeps identity, takes no space) |
| Restore a member | select it and clear only its own minimized intent |
| Cycle members | skip minimized, dead and ineligible members; no-op if none |
| Urgency | mark the tile; never auto-switch or steal focus |
| Taskbar / Alt+Tab activation of a hidden member | route through member selection |
| Directional focus | visits the tile once and focuses its selected member |
| Resize | changes the tile allocation; all members get it when shown |
| Move/swap/drag in the layout | operates on the tile with all members |
| Group-aware move to desktop/output | moves every member as one operation |
| External per-window desktop/output change | detaches only that member |
| Output removal / desktop deletion | keep groups whose scope survives; otherwise split them safely |
| Float, scratchpad, ignore rule | detach the member first, then hand it over |
| Native maximize/fullscreen | suspend group presentation; block cycling until it ends; restore the same tile |
| Modal dialog on the selected member | block cycling while it is open |
| Capacity / Monocle hiding | counts one tile; restoring capacity never shows all members |
| Disable / reload | release group-owned hiding, keep user intent, dissolve groups |
| Crash | no crash-atomic cleanup; members must stay reachable via the taskbar |

**Scratchpad boundary:** a member sent to a scratchpad detaches and the rest of the group keeps its
tile; a returned window is a normal singleton. Group actions while the pad has focus do nothing
(with feedback) rather than act on the desktop behind it. Group hiding must not use skip-pager,
which scratchpads and Krohnkite's floating already use.

## Keys

Upstream actions should register **without default keys**. Suggested bindings, centred on Meta+G
(which is KDE's Grid View by default, so it would have to be moved):

| Key | Action |
|---|---|
| Meta+G | next member; on a singleton, show "not grouped" |
| Meta+Shift+G | previous member |
| Meta+Ctrl+G | mark this tile as join target; on another window, join it into the marked tile. Again on the marked tile cancels |
| Meta+Ctrl+Shift+G | detach the current member |

Join mode is not a keyboard grab: normal navigation keeps working. The marked tile is shown
visibly; the mark clears on cancel, invalid target, scope/layout change or timeout. Existing
desktop, navigation, move, resize, layout and scratchpad keys are not changed.

## Compatibility

- Opt-in; with it off, behaviour and action ids are unchanged.
- Add a small tile-facing layout contract rather than a fake `WindowClass` with a replaced id.
  Unconverted layouts keep the old path.
- Audit every use of window order, master selection, capacity, focus timestamps, metrics, drag ids
  and per-surface weight; converting BTree leaves alone is not enough.
- Keep group state out of app ids, titles, KWin dynamic properties and config. On reload, groups
  dissolve safely rather than being guessed back.

## Phases

1. **Feasibility:** agree on scope and lifecycle; prototype to measure signal order and whether a
   flicker-free switch is possible.
2. **Singleton tiles, feature off:** registry, tile-scoped attributes, BTree adapted; existing tests
   plus singleton-equivalence tests.
3. **Minimal groups:** join, detach, next/previous, ownership-aware hiding, atomic switching,
   close/minimize/restore, focus, resize; BTree only.
4. **Boundaries:** capacity, native states, desktop/output moves, scratchpad detach, reload
   cleanup, shortcut UI. Release as opt-in only when all of this passes.
5. **Later:** other layouts, a member chooser or tab indicator, whole-group moves, session
   persistence.

## Tests and acceptance

Automated (extend the Node harness, e.g. `tests/windowgroups.test.cjs`):

- With no groups, results are identical with the feature on and off.
- On a non-trivial BTree with unequal ratios, join three windows, snapshot after the join, cycle
  repeatedly: tile ids, topology, ratios, metrics, tile count and neighbour rectangles stay exact.
- Removing the founder, selected, hidden and last members; empty tiles fully cleaned up.
- Join validation, stale marks, repeated detach, scope mismatches.
- Every minimize/restore combination, combined with capacity, Monocle and group hiding in every
  removal order.
- Faults injected at each switching step leave a valid registry, no leaked batch and no
  unreachable member. Rapid next/previous requests converge without focus ping-pong.
- Random event sequences check the invariants after every transaction.

Live KWin acceptance (in a disposable session, with animations on and off, Wayland and XWayland
clients):

- [ ] Three members share a tile next to several neighbours; cycling keeps neighbours
      pixel-identical with no intermediate geometry commits.
- [ ] Exactly one member shown; frame captures show no blank or overlap flash (or the claim is
      dropped).
- [ ] Focus, directional navigation, taskbar/Alt+Tab activation and urgency behave as above.
- [ ] Close, minimize, restore, modal dialogs, refused closes and app crashes leave the intended
      member reachable.
- [ ] Resizes apply to every member; desktop and output moves follow the whole-tile vs detach rule.
- [ ] Scratchpad send/return works in either event order; nothing leaks into the pad.
- [ ] Capacity counts tiles; layout change, disable and reload release only group-owned hiding.
- [ ] Existing tests pass; existing shortcut ids are unchanged; proposed keys are checked for
      clashes before being bound.

## Open decisions

The tile-facing contract and migration, whether flicker-free switching is achievable, per-member
minimize semantics, native-state handling, dissolving on unsupported layouts, detach on external
moves versus explicit group moves, and where Grid View goes if Meta+G is used. Session persistence,
tabs, automatic grouping and a public scratchpad integration API are out of scope.
