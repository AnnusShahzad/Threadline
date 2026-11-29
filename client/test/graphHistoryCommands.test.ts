import assert from "node:assert/strict";
import test from "node:test";
import {
  redoCommands,
  undoCommands,
  type EdgeDraft,
  type EntityDraft,
  type GraphHistoryEntry,
} from "../src/state/graphHistory.ts";

const entity: EntityDraft = {
  type: "username",
  value: "analyst",
  properties: { platform: "github" },
};

const edge: EdgeDraft = {
  source_id: "ent-1",
  target_id: "ent-2",
  label: "linked",
  properties: {},
};

test("entity create undo deletes created entity", () => {
  const entry: GraphHistoryEntry = { kind: "entityCreated", entityId: "ent-1", entity };
  assert.deepEqual(undoCommands(entry), [{ kind: "deleteEntity", entityId: "ent-1" }]);
});

test("entity rename undo restores old value", () => {
  const entry: GraphHistoryEntry = {
    kind: "entityRenamed",
    entityId: "ent-1",
    before: "analyst",
    after: "analyst2",
  };
  assert.deepEqual(undoCommands(entry), [
    { kind: "renameEntity", entityId: "ent-1", value: "analyst" },
  ]);
});

test("entity delete undo recreates entity and incident edges", () => {
  const entry: GraphHistoryEntry = {
    kind: "entityDeleted",
    entityId: "ent-1",
    entity,
    edges: [edge],
  };
  assert.deepEqual(undoCommands(entry), [{ kind: "restoreEntity", entity, edges: [edge] }]);
});

test("edge create undo deletes created edge", () => {
  const entry: GraphHistoryEntry = { kind: "edgeCreated", edgeId: "edge-1", edge };
  assert.deepEqual(undoCommands(entry), [{ kind: "deleteEdge", edgeId: "edge-1" }]);
});

test("edge delete undo recreates edge", () => {
  const entry: GraphHistoryEntry = { kind: "edgeDeleted", edgeId: "edge-1", edge };
  assert.deepEqual(undoCommands(entry), [{ kind: "restoreEdge", edge }]);
});

test("redo updates recreated entity and edge identifiers", () => {
  assert.deepEqual(
    redoCommands({ kind: "entityCreated", entityId: "ent-1", entity }),
    [{ kind: "createEntity", entity }],
  );
  assert.deepEqual(
    redoCommands({ kind: "entityRenamed", entityId: "ent-1", before: "analyst", after: "analyst2" }),
    [{ kind: "renameEntity", entityId: "ent-1", value: "analyst2" }],
  );
  assert.deepEqual(
    redoCommands({ kind: "edgeCreated", edgeId: "edge-1", edge }),
    [{ kind: "createEdge", edge }],
  );
  assert.deepEqual(
    redoCommands({
      kind: "entityDeleted",
      entityId: "ent-1",
      entity,
      edges: [edge],
      restoredEntityId: "ent-9",
    }),
    [{ kind: "deleteEntity", entityId: "ent-9" }],
  );
  assert.deepEqual(
    redoCommands({ kind: "entityDeleted", entityId: "ent-1", entity, edges: [edge] }),
    [{ kind: "deleteEntity", entityId: "ent-1" }],
  );
  assert.deepEqual(
    redoCommands({ kind: "edgeDeleted", edgeId: "edge-1", edge, restoredEdgeId: "edge-9" }),
    [{ kind: "deleteEdge", edgeId: "edge-9" }],
  );
  assert.deepEqual(
    redoCommands({ kind: "edgeDeleted", edgeId: "edge-1", edge }),
    [{ kind: "deleteEdge", edgeId: "edge-1" }],
  );
});
