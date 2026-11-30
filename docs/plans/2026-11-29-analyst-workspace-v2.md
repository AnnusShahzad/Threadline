# Analyst Workspace V2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `subagent-driven-development` for integration tasks. Parallel workers must use isolated worktrees and obey file ownership below.

**Goal:** Upgrade Threadline’s desktop analyst workspace with an IDE-grade design system, resizable/collapsible panes, editable shortcuts, drag-to-graph entities, entity renaming, username platform identity, visible run output, and stronger accessibility.

**Architecture:** Build independent feature modules in parallel from one shared contract commit, then integrate them in one focused pass. Shared files have one owner per worker. Integration runs after every module lands.

**Tech Stack:** React 19, TypeScript 7, Cytoscape.js, Lucide React, Simple Icons, native HTML drag-and-drop, FastAPI, Pydantic, SQLite, CSS custom properties, Node test runner, pytest.

---

## Non-negotiable constraints

- Desktop and laptop only. Keep fixed three-pane workspace. No mobile breakpoint work.
- Preserve dark navy/cyan identity, existing graph behavior, API compatibility, and all 60 existing handlers.
- No new global state library, component library, routing library, or drag-and-drop dependency.
- Use native HTML drag-and-drop and Pointer Events.
- Use localStorage for pane sizes, collapsed sections, and shortcut overrides.
- Every keyboard action needs visible focus and an accessible name.
- Drag-and-drop requires a keyboard-accessible equivalent.
- All commits use `Annus Shahzad <shahzadannus8@gmail.com>` as author and committer.
- Kernel-style commit subjects, 50 characters maximum.

## Shared contracts

Integration code depends on these exact names.

```ts
export type PaneSide = "left" | "right";
export type PaneWidth = Record<PaneSide, number>;

export type ShortcutCommand =
  | "newInvestigation"
  | "openInvestigation"
  | "addEntity"
  | "addLink"
  | "deleteSelection"
  | "runTransform"
  | "openFilters"
  | "toggleLogs"
  | "toggleLeftPane"
  | "toggleRightPane"
  | "openSettings"
  | "layoutGrid"
  | "layoutConcentric"
  | "layoutBreadthfirst";

export type ShortcutBinding = {
  command: ShortcutCommand;
  key: string;
  ctrlOrMeta: boolean;
  shift: boolean;
  alt: boolean;
};

export type DraggedEntityPayload = {
  kind: "threadline-entity-type";
  typeId: string;
};

export type UsernamePlatformId =
  | "github" | "gitlab" | "google" | "facebook" | "instagram"
  | "linkedin" | "x" | "reddit" | "telegram" | "tiktok" | "youtube"
  | "stackoverflow" | "discord" | "twitch" | "steam" | "pypi" | "npm"
  | "dockerhub" | "custom";
```

CSS variable contract:

```css
--surface-canvas
--surface-panel
--surface-raised
--surface-hover
--surface-active
--border-subtle
--border-default
--border-strong
--text-primary
--text-secondary
--text-muted
--accent
--accent-strong
--accent-soft
--danger
--warning
--success
--focus
--radius-small
--radius-medium
--radius-large
--control-height
--panel-header-height
--motion-fast
--motion-normal
--ease-standard
--panel-left-width
--panel-right-width
```

---

## Parallel task ownership

Workers must not edit files owned by another worker.

| Worker | Owned files |
|---|---|
| Design system | `client/src/styles/tokens.css`, `client/src/styles.css`, new `client/src/styles/foundations.css`, new `client/src/styles/components.css` |
| Panes | `client/src/app/AppShell.tsx`, `client/src/app/PaneResizer.tsx`, `client/src/app/CollapsiblePaneSection.tsx`, `client/src/app/paneLayout.ts`, `client/src/styles/shell.css`, `client/test/paneLayout.test.ts` |
| Shortcuts | new `client/src/shortcuts/*`, new `client/src/app/ShortcutSettingsDialog.tsx`, new `client/src/styles/shortcuts.css`, `client/src/app/menuBar.tsx`, `client/test/shortcuts.test.ts` |
| Entity interaction | backend graph API/schema/repository, `client/src/api/client.ts`, `client/src/api/types.ts`, `client/src/graph/GraphCanvas.tsx`, `client/src/graph/cytoscapeAdapter.ts`, `client/src/graph/entityDrag.ts`, `client/src/panels/EntityPalette.tsx`, new `client/src/panels/EntityEditorDialog.tsx`, new `client/src/styles/entityEditor.css`, related tests |
| Run output | `client/src/panels/RunStatus.tsx`, new `client/src/panels/RunOutputDialog.tsx`, new `client/src/styles/runs.css`, new pure formatter and tests |
| Username platform | `src/threadline/entities/builtin.py`, new `client/src/platforms.ts`, new `client/src/panels/UsernamePlatformPicker.tsx`, new `client/src/styles/platforms.css`, `client/package.json`, `client/package-lock.json`, related tests |

---

## Task 1: Design-system foundation

**Agent must load `design-system` and `accessibility` skills.**

1. Refactor `tokens.css` into semantic role tokens listed above. Keep existing token aliases temporarily for compatibility.
2. Add `foundations.css` for reset, typography, focus, selection, scrollbar, reduced motion, and native control normalization.
3. Add `components.css` for reusable field, button, menu, panel header, badge, dialog, separator, and empty-state recipes.
4. Import new styles before feature styles. Preserve Hallmark stamp and zero-literal-color rule.
5. Add documented token aliases; remove aliases only after integration confirms no consumer.
6. Run `npm test`, `npm run build`, Hallmark `sloplint` static sweep.
7. Commit: `Establish workspace design tokens`.

**Acceptance:** One decision owns each token. No literal color/font outside token block. Focus ring immediate and visible. Reduced motion supported.

---

## Task 2: Resizable and collapsible panes

**Agent must load `accessibility` and `make-interfaces-feel-better` skills.**

1. Implement `paneLayout.ts` with constants:
   - left min `220`, default `264`, max `420`
   - right min `280`, default `320`, max `520`
   - storage key `threadline.paneWidths.v1`
2. Implement `PaneResizer.tsx` as a semantic `role="separator"` with `aria-orientation="vertical"`, `aria-valuemin`, `aria-valuemax`, `aria-valuenow`.
3. Pointer drag changes pane width. Arrow keys change by `16px`; Shift+Arrow by `48px`; Home resets default; double-click resets default.
4. Widths persist in localStorage. Invalid stored values fall back to defaults.
5. Implement `CollapsiblePaneSection.tsx` with button header, Lucide chevron, `aria-expanded`, `aria-controls`, and stable panel ID.
6. Replace right-pane sections with collapsible sections: `inspector`, `transforms`, `runs`, `results`.
7. Left-pane sections: `investigations`, `entities`.
8. Collapsed state persists in `threadline.paneSections.v1`.
9. AppShell grid uses `--panel-left-width` and `--panel-right-width`. Graph remains `minmax(0, 1fr)`.
10. Test clamping, persistence fallback, and section-state serialization.
11. Commit: `Make analyst panes adaptable`.

**Acceptance:** No pane exceeds max. Graph never becomes negative-width. Resizer works pointer and keyboard. Sections collapse without losing content state.

---

## Task 3: Editable keyboard shortcuts

**Agent must load `accessibility` skill.**

1. Create `shortcuts/types.ts` with `ShortcutCommand`, `ShortcutBinding`, and `ShortcutMap` from shared contract.
2. Create `shortcuts/defaults.ts`:

| Command | Default |
|---|---|
| newInvestigation | Ctrl/Cmd+N |
| openInvestigation | Ctrl/Cmd+O |
| addEntity | Ctrl/Cmd+Shift+A |
| addLink | Ctrl/Cmd+L |
| deleteSelection | Delete |
| runTransform | Ctrl/Cmd+Enter |
| openFilters | Ctrl/Cmd+F |
| toggleLogs | Ctrl/Cmd+J |
| toggleLeftPane | Ctrl/Cmd+B |
| toggleRightPane | Ctrl/Cmd+I |
| openSettings | Ctrl/Cmd+, |
| layoutGrid | Ctrl/Cmd+1 |
| layoutConcentric | Ctrl/Cmd+2 |
| layoutBreadthfirst | Ctrl/Cmd+3 |

3. Normalize keys independent of keyboard layout. Detect conflicts by normalized combination.
4. Create `storage.ts` with localStorage key `threadline.shortcuts.v1`, safe parse, versioned shape, reset.
5. Create `ShortcutSettingsDialog.tsx`: command list, current binding, click-to-record, conflict message, reset defaults, close/cancel.
6. Create `useShortcuts.ts`: global `keydown`; ignore editable targets except Escape; prevent browser default only for bound commands.
7. Modify `menuBar.tsx` to support optional `shortcutLabel` and `aria-keyshortcuts` on menu items.
8. Export pure functions for matching, formatting, and conflict detection. Test them.
9. Commit: `Add customizable analyst shortcuts`.

**Acceptance:** Default commands work. User can change binding. Conflicting binding is rejected. Shortcut survives reload. No shortcut fires while typing in input/textarea/contenteditable.

---

## Task 4: Drag-to-graph and entity rename

**Agent must load `accessibility` and `frontend-patterns` skills.**

1. Add backend `PATCH /api/entities/{entity_id}` accepting `{value}` only.
2. Repository rename normalizes value, preserves properties, rejects duplicate canonical entity with 409, and updates `updated_at` only if schema supports it. If no timestamp column exists, keep current response contract.
3. Client API adds `renameEntity(entityId, value)`.
4. Palette rows become native draggable sources. `dragstart` writes `application/x-threadline-entity-type` JSON payload. Custom drag image is icon plus type, opacity `0.65`.
5. Graph surface accepts entity-type drop, prevents browser navigation, and reports drop coordinates.
6. On drop, open `EntityEditorDialog` for selected type and drop point. Submit creates entity, then positions it at converted model coordinates. Existing layout must not move it.
7. Add keyboard equivalent: palette row exposes “Add to graph” action in accessible menu; no drag required.
8. Add graph `dblclick` callback for node. Double-click opens rename dialog prefilled with current value.
9. Rename submits PATCH, refreshes graph, keeps entity selected. Conflict message names existing entity.
10. Add GraphAdapter method to set model position without replacing positions on later snapshot diffs.
11. Test drag payload validation, backend rename conflict, adapter position retention, and client helper.
12. Commit: `Enable direct entity manipulation`.

**Acceptance:** Drag ghost follows pointer and drops as entity. Mouse release without valid drop creates nothing. Double-click renames. Keyboard can add entity without dragging. Failed rename preserves original value.

---

## Task 5: Run output and diagnostics viewer

**Agent must load `accessibility` skill.**

1. Make each run row keyboard-focusable. Failed row exposes “View output” action.
2. Create `RunOutputDialog.tsx` showing plugin, transform, status, error code, error message, timestamps, duration, entity/edge counts, and full bounded `run.log`.
3. Use semantic `<dialog>`-style modal behavior through existing `Dialog` component or a dedicated accessible dialog with focus trap and Escape close.
4. Log output uses monospace, preserves whitespace, wraps long lines, and offers Copy output button.
5. Copy success and failure use visible inline feedback, not toast.
6. No secret values appear; backend already redacts secrets before persistence.
7. Add pure formatter for duration/status/timestamps. Test failure output formatting.
8. Commit: `Expose transform run diagnostics`.

**Acceptance:** User opens full failed-run output in one action. Dialog restores focus. Copy works. Empty logs show explicit empty state.

---

## Task 6: Username platform identity

**Agent must load `accessibility` and `design-system` skills.**

1. Add `simple-icons` as runtime dependency using named imports only. Do not bundle full icon index.
2. Create `platforms.ts` with platform list from shared contract, display labels, Simple Icons names, and generated sanitized SVG data URLs.
3. `github` uses Lucide `Github` only if Simple Icons import is unavailable. Other brands use Simple Icons. `custom` uses `AtSign`.
4. Extend Username entity definition with property `platform` and optional `profile_url`.
5. Create `UsernamePlatformPicker.tsx`: searchable select, known platform options, custom domain input. Selected platform persists in entity properties.
6. Platform normalization is lowercase stable ID. Unknown custom domain stores `custom` plus `profile_url`.
7. Add pure tests for normalization, known platform icon, custom fallback, and sanitized SVG output.
8. Commit: `Identify username platforms`.

**Acceptance:** Username can carry GitHub, Google, Facebook, Instagram, LinkedIn, and other listed platforms. Graph integration later resolves icon by entity property, not type alone.

---

## Task 7: Integration, accessibility, and release gate

1. Cherry-pick worker commits into integration branch.
2. Wire shortcut commands into AppShell. Avoid duplicate browser defaults. Add Shortcut Settings access under Tools menu.
3. Wire pane components and collapsible sections into left/right panes.
4. Wire platform picker into entity creation for `username`; pass platform property to entity API.
5. Wire graph icon resolver to prefer entity platform icon, then entity-type icon, then generic fallback.
6. Wire run-output action into RunStatus and AppShell.
7. Wire EntityEditorDialog into palette drop and graph double-click.
8. Add persistence migration/fallback for invalid localStorage values.
9. Accessibility pass:
   - resizers keyboard-operable with announced values
   - collapsible headers expose state
   - drag ghost has useful accessible label
   - keyboard add path equals drag path
   - dialogs trap/restore focus
   - shortcuts dialog announces conflicts
   - run output dialog scrolls and copies
   - no color-only state
10. Run:
   - `uv run pytest -q`
   - `uv run ruff check .`
   - `uv run ruff format --check .`
   - `uv run mypy src`
   - `cd client && npm test && npm run build && npm audit --omit=dev`
   - Hallmark `sloplint` with render at 1280/1440/1920
   - Playwright desktop E2E covering resize, collapse, shortcut edit, drag/drop, rename, platform username, run output
11. Commit integration: `Integrate adaptive analyst workspace`.
12. Final review commit only if fixes required: `Harden adaptive analyst workspace`.

## Parallel execution protocol

- Create one worktree per worker from the plan commit.
- Worker starts by reading only its task section and shared contracts.
- Worker must not edit files outside ownership.
- Worker runs its scoped tests and commit before returning.
- Integration waits for all worker commits, cherry-picks in dependency order, then resolves shared-file integration.
- Tests may run in parallel after implementation. Failure stops integration only for affected feature.
- Do not push during parallel implementation.
