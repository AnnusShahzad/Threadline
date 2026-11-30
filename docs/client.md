# The Threadline client

The client is a React 19 and TypeScript application rendered by Vite, with Cytoscape.js as
the graph renderer. It adds no state-management library, no routing library, and no
drag-and-drop dependency: plain React, native HTML drag events, and the fetch API are
enough at this scale. `client/tsconfig.json` compiles with `strict`,
`noUnusedLocals`, `noUnusedParameters`, and `noUncheckedIndexedAccess`.

## Shell

`client/src/app/AppShell.tsx` lays out one fixed three-pane workspace for desktop and
laptop screens; there is no mobile layout.

- Menu bar: File, Edit, View, Transform, Tools, and Help menus.
- Toolbar: icon-first actions for entity and link editing, zoom and fit, layout, filter
  clearing, logs, and settings.
- Left panes: Investigations and Entities (the entity palette).
- Right panes: Inspector, Transforms, Runs, and Results (the filter and entity list).
- Centre: the graph canvas.
- Bottom: a status bar showing backend health, database state, node and edge counts, and
  active runs, plus a logs drawer the toolbar toggles.
- Dialogs: Settings, Plugin manager, Shortcut settings, the entity editor, and the run
  output viewer.

Each side pane can be collapsed with its toggle button, resized with its separator
(pointer drag, arrow keys, or double-click to reset), and every pane section can be
collapsed on its own. Keyboard shortcuts cover the same commands as the menus and are
editable in the Shortcut settings dialog. Layouts are `grid`, `concentric`, and
`breadthfirst`.

## State

`client/src/state/appState.ts` holds one reducer for the whole application: health,
investigations, the active investigation, the graph snapshot, entity types, plugins,
selection, runs, settings, layout, panel state, logs, the filter, the highlight set, and
the graph edit history. `client/src/state/AppContext.tsx` turns that state into commands
the shell and panels call, and owns every asynchronous call to `client/src/api/client.ts`.
Panels never call the API directly.

Two guards keep stale answers off the canvas:

- `client/src/state/graphRequest.ts` issues a token per graph request and drops any
  response whose token has been superseded, so a response from a previous investigation
  can never replace the current graph.
- `client/src/state/AppContext.tsx` polls one transform run every 500 ms for up to 120
  seconds, and stops as soon as the analyst switches investigation.

## Graph rendering

`client/src/graph/cytoscapeAdapter.ts` owns the Cytoscape instance and every mutation of
it. React never touches Cytoscape: `client/src/graph/GraphCanvas.tsx` builds a snapshot
spec (entity, icon data URL, colour, dimmed, highlighted) and hands it to the adapter,
which diffs it in `client/src/graph/graphDiff.ts` and adds, updates, or removes only what
changed. Node positions are remembered, so a node that arrives with a later snapshot keeps
its place, and dropped entities drop out of that map.

A node draws one icon above its value. The icon comes from the entity type, except for a
Username entity, where the `platform` property selects a brand mark from
`client/src/platforms.ts`. An edge whose `transform` is null is an analyst link and is
drawn apart from transform results. Filtering dims everything that does not match instead
of removing it.

## Graph edit history

Creating, renaming, or deleting an entity, and creating or deleting an edge, are undoable.
`client/src/state/graphHistory.ts` holds the pure stacks: one typed entry per successful
mutation, a push that clears the redo branch, and command lists for the inverse and the
replay of each entry. `client/src/state/graphHistoryRunner.ts` runs those commands through
the same entity and edge endpoints the analyst used, remapping the new server ids a
restore receives. Observations and transform provenance are never recreated by an undo.

History is session-local. Switching investigation clears both stacks, and so does starting
a transform, because transform results change the graph outside the history. One undo or
redo runs at a time; a failed inverse logs one line and leaves both stacks untouched.

## Local storage

The browser keeps view state only, under four keys:

| Key | Contents |
| --- | --- |
| `threadline.paneWidths.v2` | the analyst's left and right pane widths |
| `threadline.paneSections.v1` | which pane sections are collapsed |
| `threadline.paneVisibility.v1` | which side panes are visible |
| `threadline.shortcuts.v1` | shortcut overrides |

Every reader falls back to its defaults when the stored value is missing or malformed, so a
blocked or full localStorage cannot break the workspace. No investigation data lives in the
browser: durable findings stay in SQLite.

## Tests and build

`npm test` runs the unit tests with the Node test runner, and `npm run build` type-checks
and bundles the production client into `client/dist`. See
[docs/running.md](running.md) for the commands and [docs/contributing.md](contributing.md)
for the checks a change must pass.