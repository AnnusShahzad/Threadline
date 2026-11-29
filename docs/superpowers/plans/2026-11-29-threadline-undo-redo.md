# Threadline Undo and Redo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add session-local undo and redo for graph edits, with safe Edit-menu actions and browser-safe keyboard shortcuts.

**Architecture:** A pure graph-history module owns operation types and stack transitions. `AppContext` owns asynchronous inverse execution and records successful mutations. Shortcut matching gains one pure decision helper so browser defaults and editable-field behavior remain testable.

**Tech Stack:** React 19, TypeScript 7, Node test runner, existing REST API.

**Spec:** `docs/superpowers/specs/2026-11-29-threadline-undo-redo-design.md`

## Global Constraints

- Undoable operations: entity create, rename, delete; edge create and delete.
- History is session-local. Investigation switch, reload, or transform start clears it.
- Deleted entity undo recreates entity, properties, and incident links with new IDs. Old transform observations do not return.
- Preserve every current shortcut default. Do not remap browser-reserved chords.
- Outside editable fields, matched app chords call `preventDefault()` before command execution.
- Inside editable fields, app commands never run. Native Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z remain available. Ctrl/Cmd+Y is prevented so browser history cannot open.
- One undo or redo executes at a time.
- No backend schema, API, dependency, or provenance changes.
- Use kernel-style commit subjects, 50 characters maximum.
- Use author and committer `Annus Shahzad <shahzadannus8@gmail.com>`.

## Review Focus

- Typing then Ctrl/Cmd+Z must edit text, not undo graph history.
- Typing then Ctrl/Cmd+Y must not open browser history or redo graph history.
- Undo then redo of deleted entity must delete recreated entity, not stale original ID.
- Failed inverse must leave both stacks unchanged and actionable error visible.
- Transform start after edits must clear stale history.
- Repeated Ctrl/Cmd+Z presses must serialize and never delete two entities concurrently.

---

### Task 1: Pure graph history model

**Files:**
- Create: `client/src/state/graphHistory.ts`
- Create: `client/test/graphHistory.test.ts`
- Create: `client/test/graphHistoryCommands.test.ts`

**Interfaces:**
- Consumes: `Entity`, `Edge`, and `JsonProperties` from `client/src/api/types.ts`.
- Produces: `EntityDraft`, `EdgeDraft`, `GraphHistoryEntry`, `GraphHistoryCommand`, `GraphHistoryState`, `EMPTY_GRAPH_HISTORY`, `pushHistoryEntry`, `moveUndoToRedo`, `moveRedoToUndo`, `resetHistory`, `canUndo`, `canRedo`, `undoCommands`, `redoCommands`.

- [ ] **Step 1: Write failing history-stack tests**

Create `client/test/graphHistory.test.ts` with tests named:

```ts
test("pushHistoryEntry appends undo and clears redo", () => {});
test("moveUndoToRedo moves latest undo entry", () => {});
test("moveRedoToUndo moves latest redo entry", () => {});
test("resetHistory clears both stacks", () => {});
test("canUndo and canRedo reflect stack availability", () => {});
```

Use one `entityRenamed` fixture with `entityId`, `before`, and `after`. Assert exact array contents, not object identity.

In `client/test/graphHistoryCommands.test.ts`, add:

```ts
test("entity create undo deletes created entity", () => {});
test("entity rename undo restores old value", () => {});
test("entity delete undo recreates entity and incident edges", () => {});
test("edge create undo deletes created edge", () => {});
test("edge delete undo recreates edge", () => {});
test("redo updates recreated entity and edge identifiers", () => {});
```

Use exact fixtures for entity type `username`, value `analyst`, properties `{ platform: "github" }`, and one incident edge.

- [ ] **Step 2: Run tests and confirm failure**

Run: `cd client && npm test -- test/graphHistory.test.ts test/graphHistoryCommands.test.ts`

Expected: FAIL because `../src/state/graphHistory.js` does not exist.

- [ ] **Step 3: Define exact history types**

Create `client/src/state/graphHistory.ts` with:

```ts
export type EntityDraft = Pick<Entity, "type" | "value" | "properties">;
export type EdgeDraft = Pick<Edge, "source_id" | "target_id" | "label" | "properties">;

export type GraphHistoryEntry =
  | { kind: "entityCreated"; entityId: string; entity: EntityDraft }
  | { kind: "entityRenamed"; entityId: string; before: string; after: string }
  | {
      kind: "entityDeleted";
      entityId: string;
      entity: EntityDraft;
      edges: EdgeDraft[];
      restoredEntityId?: string;
    }
  | { kind: "edgeCreated"; edgeId: string; edge: EdgeDraft }
  | {
      kind: "edgeDeleted";
      edgeId: string;
      edge: EdgeDraft;
      restoredEdgeId?: string;
    };

export type GraphHistoryCommand =
  | { kind: "deleteEntity"; entityId: string }
  | { kind: "restoreEntity"; entity: EntityDraft; edges: EdgeDraft[] }
  | { kind: "createEntity"; entity: EntityDraft }
  | { kind: "renameEntity"; entityId: string; value: string }
  | { kind: "deleteEdge"; edgeId: string }
  | { kind: "restoreEdge"; edge: EdgeDraft }
  | { kind: "createEdge"; edge: EdgeDraft };

export type GraphHistoryState = {
  undo: GraphHistoryEntry[];
  redo: GraphHistoryEntry[];
};
```

Export `EMPTY_GRAPH_HISTORY` as a fresh frozen state factory or constant safe against mutation.

- [ ] **Step 4: Implement pure stack transitions**

Implement signatures:

```ts
export function pushHistoryEntry(
  state: GraphHistoryState,
  entry: GraphHistoryEntry,
): GraphHistoryState;

export function moveUndoToRedo(
  state: GraphHistoryState,
  entry: GraphHistoryEntry,
): GraphHistoryState;

export function moveRedoToUndo(
  state: GraphHistoryState,
  entry: GraphHistoryEntry,
): GraphHistoryState;

export function resetHistory(): GraphHistoryState;
export function canUndo(state: GraphHistoryState): boolean;
export function canRedo(state: GraphHistoryState): boolean;
export function undoCommands(entry: GraphHistoryEntry): GraphHistoryCommand[];
export function redoCommands(entry: GraphHistoryEntry): GraphHistoryCommand[];
```

`pushHistoryEntry` appends to undo and clears redo. Move functions remove one matching stack tail and append supplied entry to opposite stack. They must not mutate input.

`undoCommands` maps entity create to `deleteEntity`, rename to `renameEntity` with `before`, entity delete to `restoreEntity`, edge create to `deleteEdge`, and edge delete to `restoreEdge`. `redoCommands` maps entity create to `createEntity`, rename to `renameEntity` with `after`, entity delete to `deleteEntity` using `restoredEntityId` when present, edge create to `createEdge`, and edge delete to `deleteEdge` using `restoredEdgeId` when present.

- [ ] **Step 5: Run tests and confirm pass**

Run: `cd client && npm test -- test/graphHistory.test.ts test/graphHistoryCommands.test.ts`

Expected: PASS with 11 tests.

- [ ] **Step 6: Commit**

```bash
git add client/src/state/graphHistory.ts client/test/graphHistory.test.ts client/test/graphHistoryCommands.test.ts
git commit -m "Model graph undo history"
```

---

### Task 2: Integrate history into application state and commands

**Files:**
- Modify: `client/src/state/appState.ts`
- Modify: `client/src/state/AppContext.tsx`
- Modify: `client/src/panels/EntityEditorDialog.tsx`
- Modify: `client/test/appState.test.ts`

**Interfaces:**
- Consumes: Task 1 history types and transition functions.
- Produces: `AppState.history`, `AppCommands.undo()`, `AppCommands.redo()`, `AppCommands.renameEntity()`, expanded `AppCommands.addEntity()`, and `AppCommands.addEdge()`.

- [ ] **Step 1: Write failing app-state tests**

In `client/test/appState.test.ts`, test:

```ts
test("history push clears redo branch", () => {});
test("history reset clears undo and redo", () => {});
test("history running state blocks second action", () => {});
```

Use app reducer actions with exact kinds:

```ts
| { kind: "history/push"; entry: GraphHistoryEntry }
| { kind: "history/undo-complete"; entry: GraphHistoryEntry }
| { kind: "history/redo-complete"; entry: GraphHistoryEntry }
| { kind: "history/reset" }
| { kind: "history/begin" }
| { kind: "history/end" }
```

- [ ] **Step 2: Confirm pure command helper tests still pass**

Run: `cd client && npm test -- test/graphHistory.test.ts test/graphHistoryCommands.test.ts`

Expected: PASS. Task 1 contracts remain unchanged.

- [ ] **Step 3: Run tests and confirm failure**

Run:

```bash
cd client && npm test -- test/appState.test.ts test/graphHistoryCommands.test.ts
```

Expected: FAIL because history state and command helpers do not exist.

- [ ] **Step 4: Add history state to reducer**

In `client/src/state/appState.ts`, import `GraphHistoryEntry` and `GraphHistoryState`. Add:

```ts
history: GraphHistoryState & { running: boolean };
```

Initialize it with empty stacks and `running: false`. Implement reducer actions using Task 1 transition functions. `history/begin` sets `running: true` only when stacks are non-empty. `history/end` always clears `running`.

- [ ] **Step 5: Route all graph writes through commands**

In `client/src/state/AppContext.tsx`, change command signatures to:

```ts
addEntity(
  typeId: string,
  value: string,
  properties?: JsonProperties,
): Promise<Entity | undefined>;
renameEntity(entityId: string, value: string): Promise<Entity | undefined>;
addEdge(
  sourceId: string,
  targetId: string,
  label: string,
  properties?: JsonProperties,
): Promise<Edge | undefined>;
undo(): Promise<void>;
redo(): Promise<void>;
```

`addEntity` records `entityCreated` only after API success. `renameEntity` records `entityRenamed` only after API success. `addEdge` records `edgeCreated` only after API success. `deleteEntity` captures entity and incident edges before API call, then records `entityDeleted` after success. `deleteEdge` captures edge before API call, then records `edgeDeleted` after success.

- [ ] **Step 6: Implement serialized undo and redo**

Use one `historyRunningRef` lock in `AppContext`. Both commands return immediately when lock is set or target stack is empty. Dispatch `history/begin`, execute one inverse, dispatch matching complete action, then dispatch `history/end` in `finally`.

Undo behavior:

- `entityCreated`: delete `entityId`.
- `entityRenamed`: rename `entityId` to `before`.
- `entityDeleted`: recreate entity and incident edges; store recreated ID in `restoredEntityId`.
- `edgeCreated`: delete `edgeId`.
- `edgeDeleted`: recreate edge; store recreated ID in `restoredEdgeId`.

Redo behavior:

- `entityCreated`: recreate entity and update `entityId` to new ID.
- `entityRenamed`: rename `entityId` to `after`.
- `entityDeleted`: delete `restoredEntityId` and clear restored ID.
- `edgeCreated`: recreate edge and update `edgeId` to new ID.
- `edgeDeleted`: delete `restoredEdgeId` and clear restored ID.

After successful inverse, reload active investigation graph. On failure, log one concise error, dispatch no complete action, and keep both stacks unchanged.

- [ ] **Step 7: Reset history at invalidation boundaries**

Dispatch `history/reset` when active investigation changes and when transform execution starts. Do not reset for filters, selection, layout, panels, or settings.

- [ ] **Step 8: Route dialog writes through commands**

In `client/src/panels/EntityEditorDialog.tsx`, replace direct `addEntity` and `renameEntity` API calls with `commands.addEntity` and `commands.renameEntity`. Preserve platform properties and visible conflict error text. Keep entity selection and drop-position behavior unchanged.

- [ ] **Step 9: Run tests and confirm pass**

Run:

```bash
cd client && npm test -- test/appState.test.ts test/graphHistoryCommands.test.ts
```

Expected: PASS.

- [ ] **Step 10: Commit**

```bash
git add client/src/state/appState.ts client/src/state/AppContext.tsx client/src/state/graphHistory.ts client/src/panels/EntityEditorDialog.tsx client/test/appState.test.ts client/test/graphHistoryCommands.test.ts
git commit -m "Track graph edit history"
```

---

### Task 3: Add safe undo and redo shortcuts and Edit menu

**Files:**
- Modify: `client/src/shortcuts/types.ts`
- Modify: `client/src/shortcuts/defaults.ts`
- Modify: `client/src/shortcuts/keys.ts`
- Modify: `client/src/shortcuts/useShortcuts.ts`
- Modify: `client/src/app/menuBar.tsx`
- Modify: `client/src/app/AppShell.tsx`
- Modify: `client/test/shortcuts.test.ts`

**Interfaces:**
- Consumes: Task 2 `commands.undo`, `commands.redo`, and `state.history`.
- Produces: `ShortcutCommand` values `undo` and `redo`, pure `decideShortcutEvent`, Edit menu entries, and shortcut handlers.

- [ ] **Step 1: Write failing shortcut decision tests**

In `client/test/shortcuts.test.ts`, add tests named:

```ts
test("undo defaults to Ctrl or Cmd plus Z", () => {});
test("redo defaults to Ctrl or Cmd plus Y", () => {});
test("outside editable target matched chord prevents default before running", () => {});
test("editable Ctrl Z keeps native text undo", () => {});
test("editable Ctrl Shift Z keeps native text redo", () => {});
test("editable Ctrl Y prevents browser history without running redo", () => {});
test("editable Delete keeps native text deletion", () => {});
test("editable browser reserved chord prevents default without running command", () => {});
```

`decideShortcutEvent` must return:

```ts
export type ShortcutEventDecision = {
  command: ShortcutCommand | null;
  preventDefault: boolean;
  runCommand: boolean;
};
```

- [ ] **Step 2: Run test and confirm failure**

Run: `cd client && npm test -- test/shortcuts.test.ts`

Expected: FAIL because undo/redo commands and decision helper do not exist.

- [ ] **Step 3: Add command types and defaults**

Add `"undo"` and `"redo"` to `ShortcutCommand`, `SHORTCUT_COMMANDS`, and `COMMAND_LABELS`. Add defaults:

```ts
undo: binding("undo", "z", true),
redo: binding("redo", "y", true),
```

Do not change any existing default.

- [ ] **Step 4: Implement pure event decision**

In `client/src/shortcuts/keys.ts`, export `decideShortcutEvent(event, bindings)`.

Rules:

1. Match command with `matchCommand`.
2. No match returns `{ command: null, preventDefault: false, runCommand: false }`.
3. Outside editable target returns `{ command, preventDefault: true, runCommand: true }`.
4. Inside editable target never sets `runCommand: true`.
5. Inside editable target, native Ctrl/Cmd+Z remains unprevented.
6. Inside editable target, unbound Ctrl/Cmd+Shift+Z remains unprevented.
7. Inside editable target, matched Ctrl/Cmd+Y prevents default.
8. Inside editable target, matched modifier-based browser-reserved command prevents default.
9. Inside editable target, plain Delete remains unprevented.

Preserve `shouldIgnoreShortcutEvent` for callers needing old ignore behavior, but route `useShortcuts` through `decideShortcutEvent`.

- [ ] **Step 5: Apply prevention before handler execution**

In `client/src/shortcuts/useShortcuts.ts`, call `decideShortcutEvent`. When `preventDefault` is true, call `event.preventDefault()` before reading or invoking handler. Invoke handler only when `runCommand` is true and handler exists. Keep bindings and handlers in refs so listener does not re-register.

- [ ] **Step 6: Add Edit menu entries**

In `client/src/app/AppShell.tsx`, add Edit menu definition with Undo and Redo items. Use `state.history.undo.length`, `state.history.redo.length`, and `state.history.running` for disabled state. Use `formatBinding` and `ariaKeyShortcuts` for hints. Menu `onSelect` calls `commands.undo()` or `commands.redo()`.

Add shortcut handlers with same command functions. Disable both handlers while `state.history.running` is true.

- [ ] **Step 7: Run tests and confirm pass**

Run: `cd client && npm test -- test/shortcuts.test.ts`

Expected: PASS with existing and new tests.

- [ ] **Step 8: Commit**

```bash
git add client/src/shortcuts/types.ts client/src/shortcuts/defaults.ts client/src/shortcuts/keys.ts client/src/shortcuts/useShortcuts.ts client/src/app/menuBar.tsx client/src/app/AppShell.tsx client/test/shortcuts.test.ts
git commit -m "Add graph undo shortcuts"
```

---

### Task 4: Integration verification and branch review

**Files:**
- Modify only files owned by failing task when a fix is required.

**Interfaces:**
- Consumes: complete Tasks 1–3.
- Produces: verified integration commit.

- [ ] **Step 1: Run client verification**

```bash
cd client && npm test && npm run build
```

Expected: all tests pass and TypeScript/Vite build exits `0`.

- [ ] **Step 2: Run backend regression verification**

```bash
uv run pytest -q
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
```

Expected: all commands exit `0`.

- [ ] **Step 3: Verify shortcut behavior manually**

Check outside editable fields:

- Ctrl/Cmd+Z invokes graph undo and browser undo does not run.
- Ctrl/Cmd+Y invokes graph redo and browser history does not open.
- Existing defaults still invoke Threadline commands.
- Browser new window, open file, address bar, find, downloads, tab switching, and settings actions do not occur.

Check inside text input:

- Ctrl/Cmd+Z edits text.
- Ctrl/Cmd+Shift+Z redoes text.
- Ctrl/Cmd+Y does nothing and does not open browser history.
- Typing and Delete edit text normally.

- [ ] **Step 4: Verify graph history manually**

Create entity, rename it, create edge, delete edge, delete entity. Undo in reverse order, then redo forward. Confirm recreated entities and edges receive new IDs, deleted entity properties return, incident links return, and old transform observations do not return.

- [ ] **Step 5: Run spec and quality reviews**

Review actual branch code against `docs/superpowers/specs/2026-11-29-threadline-undo-redo-design.md`. Fix every confirmed gap. Rerun affected scoped tests, then full verification.

- [ ] **Step 6: Commit fixes when needed**

```bash
git add -A
git commit -m "Harden graph undo history"
```

## Execution Notes

- Task 1 and Task 3 can run in parallel in isolated worktrees.
- Task 2 starts after Task 1 interface exists.
- Integration starts after Tasks 1–3 commits exist.
- Worker must inspect actual code before editing and preserve current integration changes.
- Worker must use CodeGraph when available for symbol and dependency discovery.
- Keep reasoning short. Implement exact steps, test, commit, and report hash plus command results.
