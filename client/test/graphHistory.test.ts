import assert from "node:assert/strict";
import test from "node:test";
import {
  EMPTY_GRAPH_HISTORY,
  canRedo,
  canUndo,
  moveRedoToUndo,
  moveUndoToRedo,
  pushHistoryEntry,
  resetHistory,
  type GraphHistoryEntry,
  type GraphHistoryState,
} from "../src/state/graphHistory.ts";

const renamed: GraphHistoryEntry = {
  kind: "entityRenamed",
  entityId: "ent-1",
  before: "analyst",
  after: "analyst2",
};

const created: GraphHistoryEntry = {
  kind: "entityCreated",
  entityId: "ent-2",
  entity: { type: "username", value: "analyst", properties: { platform: "github" } },
};

test("pushHistoryEntry appends undo and clears redo", () => {
  const state: GraphHistoryState = { undo: [], redo: [renamed] };
  const next = pushHistoryEntry(state, created);
  assert.deepEqual(next.undo, [created]);
  assert.deepEqual(next.redo, []);
  assert.deepEqual(state.undo, []);
  assert.deepEqual(state.redo, [renamed]);
});

test("moveUndoToRedo moves latest undo entry", () => {
  const state: GraphHistoryState = { undo: [created, renamed], redo: [] };
  const next = moveUndoToRedo(state, renamed);
  assert.deepEqual(next.undo, [created]);
  assert.deepEqual(next.redo, [renamed]);
  assert.deepEqual(state.undo, [created, renamed]);
  assert.deepEqual(state.redo, []);
});

test("moveRedoToUndo moves latest redo entry", () => {
  const state: GraphHistoryState = { undo: [], redo: [created, renamed] };
  const next = moveRedoToUndo(state, renamed);
  assert.deepEqual(next.undo, [renamed]);
  assert.deepEqual(next.redo, [created]);
  assert.deepEqual(state.undo, []);
  assert.deepEqual(state.redo, [created, renamed]);
});

test("resetHistory clears both stacks", () => {
  const next = resetHistory();
  assert.deepEqual(next, { undo: [], redo: [] });
  assert.notStrictEqual(next.undo, EMPTY_GRAPH_HISTORY.undo);
  assert.ok(Object.isFrozen(EMPTY_GRAPH_HISTORY.undo));
  assert.ok(Object.isFrozen(EMPTY_GRAPH_HISTORY.redo));
});

test("canUndo and canRedo reflect stack availability", () => {
  assert.equal(canUndo({ undo: [], redo: [] }), false);
  assert.equal(canRedo({ undo: [], redo: [] }), false);
  assert.equal(canUndo({ undo: [created], redo: [] }), true);
  assert.equal(canRedo({ undo: [created], redo: [] }), false);
  assert.equal(canUndo({ undo: [], redo: [created] }), false);
  assert.equal(canRedo({ undo: [], redo: [created] }), true);
});
