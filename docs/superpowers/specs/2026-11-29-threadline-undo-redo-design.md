# Threadline Undo and Redo Design

## Goal

Add session-local undo and redo for graph edits. Cover entity creation, entity rename, entity deletion, edge creation, and edge deletion. Expose keyboard shortcuts and visible Edit-menu actions.

## Scope

Undoable operations:

- Create entity
- Rename entity
- Delete entity
- Create edge
- Delete edge

Not undoable:

- Transform runs and observations
- Investigation creation, rename, or deletion
- Settings, layout, filters, and selection changes
- UI-only panel state

## History Model

Client owns per-investigation undo and redo stacks. Each successful mutation pushes one typed operation containing data needed to reverse and replay it.

- New successful mutation clears redo stack.
- Investigation switch clears both stacks.
- Reload clears both stacks because history is session-local.
- Starting a transform clears both stacks because transform results can change graph outside operation history.
- Failed mutations never enter history.
- One undo or redo executes at a time.

## Operation Semantics

### Create entity

- Undo deletes newly created entity and its incident edges.
- Redo recreates entity with same type, value, and properties. New entity receives new ID.

### Rename entity

- Undo restores previous value.
- Redo restores renamed value.
- Conflict or missing entity stops action. Stack remains unchanged.

### Delete entity

Before deletion, capture entity, properties, and incident edges.

- Undo recreates entity and incident edges. New IDs are assigned.
- Redo deletes recreated entity and incident edges.
- Original transform observations do not return.

### Create edge

- Undo deletes created edge.
- Redo recreates edge with same source, target, label, and properties. New edge receives new ID.

### Delete edge

- Undo recreates edge with captured source, target, label, and properties.
- Redo deletes recreated edge.

## Components

### `client/src/state/graphHistory.ts`

Own history types and pure stack operations:

- Operation variants for entity and edge mutations
- Push operation and clear redo branch
- Pop undo and redo operation
- Reset by investigation
- Available undo and redo state

### `client/src/state/AppContext.tsx`

- Capture successful graph mutation data.
- Push operations after successful API calls.
- Execute undo and redo through existing entity and edge APIs.
- Serialize history execution.
- Refresh graph after successful inverse.
- Preserve history and show actionable error after failed inverse.
- Clear history on investigation switch and transform start.
- Expose `undo`, `redo`, `canUndo`, and `canRedo`.

### `client/src/state/appState.ts`

Represent history availability in application state so menus and shortcuts re-render correctly. Keep domain operation data in `graphHistory.ts` rather than duplicating graph state.

### `client/src/shortcuts/types.ts` and `client/src/shortcuts/defaults.ts`

Add commands:

- `undo`: Ctrl/Cmd+Z
- `redo`: Ctrl/Cmd+Y

Preserve every existing default. Do not remap browser-reserved chords.

### `client/src/shortcuts/useShortcuts.ts`

Apply explicit browser safeguards:

- Outside editable fields: call `preventDefault()` before running matched app command.
- Inside editable fields: never run app commands.
- Inside editable fields: allow native Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z text undo and redo.
- Inside editable fields: prevent Ctrl/Cmd+Y so browser history cannot open.
- Prevent other browser-reserved app chords inside editable fields without running app actions.
- Preserve shortcut override storage and conflict detection.

### `client/src/app/menuBar.tsx` and `client/src/app/AppShell.tsx`

- Add Edit menu entries for Undo and Redo.
- Show shortcut hints.
- Disable entries when corresponding stack is empty.
- Wire menu actions and shortcut actions to same commands.
- Keep one command path for menu, shortcut, and programmatic callers.

## Error Handling

- API failure during undo or redo logs one concise error.
- Failed inverse does not mutate either stack.
- Duplicate entity conflict during rename undo leaves original value and history unchanged.
- Missing entity or edge leaves history unchanged and asks user to refresh graph.
- History execution guard prevents concurrent undo and redo calls.

## Security and Data Integrity

- Use existing API validation for every inverse operation.
- Never expose secrets or persisted transform logs.
- Do not recreate observations or fabricate transform provenance.
- Do not change backend schema for this feature.

## Testing

Client tests:

- Push and pop undo operations.
- Push clears redo branch.
- Undo and redo preserve operation order.
- Investigation switch resets history.
- Transform start resets history.
- Create, rename, and delete entity inverses.
- Create and delete edge inverses.
- Delete entity recreates captured properties and incident edges.
- Failed inverse retains history.
- `canUndo` and `canRedo` update correctly.
- Undo and redo shortcut defaults.
- Editable field suppresses app commands.
- Editable Ctrl/Cmd+Z keeps native behavior.
- Editable Ctrl/Cmd+Shift+Z keeps native behavior.
- Editable Ctrl/Cmd+Y prevents browser action.
- Outside editable, matched browser-reserved chords call `preventDefault()` before command execution.

Verification:

- `cd client && npm test`
- `cd client && npm run build`
- `uv run pytest -q`
- `uv run ruff check src tests`
- `uv run ruff format --check src tests`
- `uv run mypy src`

## Acceptance

- User can undo and redo graph edits in order.
- Redo branch disappears after a new mutation.
- Undo and redo never run concurrently.
- Edit menu and shortcuts share one implementation.
- Browser actions cannot fire accidentally from preserved default chords.
- Text inputs retain native undo and redo behavior.
- No backend schema or provenance changes.
