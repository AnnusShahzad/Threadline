import assert from "node:assert/strict";
import test from "node:test";
import type { Edge, Entity } from "../src/api/types.ts";
import { appReducer, initialState } from "../src/state/appState.ts";
import type { GraphHistoryEntry } from "../src/state/graphHistory.ts";
import { GraphHistoryRunner, historyFailureMessage, type GraphHistoryApi } from "../src/state/graphHistoryRunner.ts";

type Call = { method: string; args: unknown[] };

const entityDraft = { type: "domain", value: "example.test", properties: {} };

const incidentEdge: Edge = {
  id: "edge-old",
  investigation_id: "inv-1",
  source_id: "ent-1",
  target_id: "ent-2",
  label: "linked",
  properties: {},
  transform: null,
  created_at: "2026-01-01T00:00:00Z",
};

function fakeApi(overrides: Partial<GraphHistoryApi> = {}): {
  api: GraphHistoryApi;
  calls: Call[];
} {
  const calls: Call[] = [];
  let entitySeq = 0;
  let edgeSeq = 0;
  const api: GraphHistoryApi = {
    async addEntity(investigationId, body) {
      calls.push({ method: "addEntity", args: [investigationId, body] });
      entitySeq += 1;
      const entity: Entity = {
        id: `new-ent-${entitySeq}`,
        investigation_id: investigationId,
        type: body.type,
        value: body.value,
        properties: body.properties ?? {},
        created_at: "2026-01-01T00:00:00Z",
      };
      return entity;
    },
    async deleteEntity(entityId) {
      calls.push({ method: "deleteEntity", args: [entityId] });
    },
    async renameEntity(entityId, value) {
      calls.push({ method: "renameEntity", args: [entityId, value] });
      return {
        id: entityId,
        investigation_id: "inv-1",
        type: "domain",
        value,
        properties: {},
        created_at: "2026-01-01T00:00:00Z",
      };
    },
    async addEdge(investigationId, body) {
      calls.push({ method: "addEdge", args: [investigationId, body] });
      edgeSeq += 1;
      return {
        id: `new-edge-${edgeSeq}`,
        investigation_id: investigationId,
        source_id: body.source_id,
        target_id: body.target_id,
        label: body.label,
        properties: body.properties ?? {},
        transform: null,
        created_at: "2026-01-01T00:00:00Z",
      };
    },
    async deleteEdge(edgeId) {
      calls.push({ method: "deleteEdge", args: [edgeId] });
    },
    ...overrides,
  };
  return { api, calls };
}

function callArgs(calls: Call[], method: string): unknown[][] {
  return calls.filter((call) => call.method === method).map((call) => call.args);
}

test("undo then redo of a deleted entity uses the recreated entity id", async () => {
  const { api, calls } = fakeApi();
  const runner = new GraphHistoryRunner(api);
  const entry: GraphHistoryEntry = {
    kind: "entityDeleted",
    entityId: "ent-1",
    entity: entityDraft,
    edges: [],
  };

  const undone = await runner.apply(entry, "undo", "inv-1");
  assert.equal(undone.kind, "entityDeleted");
  const restored = undone.kind === "entityDeleted" ? undone : undefined;
  assert.equal(restored?.restoredEntityId, "new-ent-1");

  await runner.apply(undone, "redo", "inv-1");
  assert.deepEqual(callArgs(calls, "deleteEntity"), [["new-ent-1"]]);
});

test("undo restores incident edges with remapped endpoints", async () => {
  const { api, calls } = fakeApi();
  const runner = new GraphHistoryRunner(api);
  const drafts = runner.captureDeletedEntity("ent-1", [incidentEdge]);
  assert.deepEqual(drafts, [
    { source_id: "ent-1", target_id: "ent-2", label: "linked", properties: {} },
  ]);

  const entry: GraphHistoryEntry = {
    kind: "entityDeleted",
    entityId: "ent-1",
    entity: entityDraft,
    edges: drafts,
  };

  await runner.apply(entry, "undo", "inv-1");
  assert.deepEqual(callArgs(calls, "addEdge"), [
    ["inv-1", { source_id: "new-ent-1", target_id: "ent-2", label: "linked", properties: {} }],
  ]);
});

test("a mid-restore failure rejects and leaves the history stacks unchanged", async () => {
  const { api } = fakeApi({
    async addEdge() {
      throw new Error("edge write failed");
    },
  });
  const runner = new GraphHistoryRunner(api);
  const entry: GraphHistoryEntry = {
    kind: "entityDeleted",
    entityId: "ent-1",
    entity: entityDraft,
    edges: [
      {
        source_id: "ent-1",
        target_id: "ent-2",
        label: "linked",
        properties: {},
      },
    ],
  };

  await assert.rejects(() => runner.apply(entry, "undo", "inv-1"), /edge write failed/);

  // The app state moves a stack only on history/undo-complete, which a failed
  // run never reaches, so both stacks stay as they were.
  let state = appReducer(initialState, { kind: "history/push", entry });
  state = appReducer(state, { kind: "history/begin" });
  state = appReducer(state, { kind: "history/end" });
  assert.deepEqual(state.history.undo, [entry]);
  assert.deepEqual(state.history.redo, []);
});

test("a failed history action asks for a graph refresh", () => {
  const message = historyFailureMessage("undo", new Error("edge write failed."));
  assert.ok(message.endsWith("Refresh the graph."), message);
  assert.ok(message.includes("edge write failed"), message);
});

test("entity create and rename invert through the api", async () => {
  const { api, calls } = fakeApi();
  const runner = new GraphHistoryRunner(api);

  await runner.apply(
    { kind: "entityCreated", entityId: "ent-1", entity: entityDraft },
    "undo",
    "inv-1",
  );
  await runner.apply(
    { kind: "entityRenamed", entityId: "ent-1", before: "old", after: "new" },
    "undo",
    "inv-1",
  );
  await runner.apply(
    { kind: "entityRenamed", entityId: "ent-1", before: "old", after: "new" },
    "redo",
    "inv-1",
  );

  assert.deepEqual(callArgs(calls, "deleteEntity"), [["ent-1"]]);
  assert.deepEqual(callArgs(calls, "renameEntity"), [
    ["ent-1", "old"],
    ["ent-1", "new"],
  ]);
});

test("edge create and delete invert through the api", async () => {
  const { api, calls } = fakeApi();
  const runner = new GraphHistoryRunner(api);
  const edge = {
    source_id: "ent-1",
    target_id: "ent-2",
    label: "linked",
    properties: {},
  };

  await runner.apply({ kind: "edgeCreated", edgeId: "edge-1", edge }, "undo", "inv-1");
  const restored = await runner.apply(
    { kind: "edgeDeleted", edgeId: "edge-1", edge },
    "undo",
    "inv-1",
  );
  assert.equal(restored.kind, "edgeDeleted");
  await runner.apply(restored, "redo", "inv-1");

  assert.deepEqual(callArgs(calls, "deleteEdge"), [["edge-1"], ["new-edge-1"]]);
  assert.deepEqual(callArgs(calls, "addEdge"), [
    ["inv-1", { source_id: "ent-1", target_id: "ent-2", label: "linked", properties: {} }],
  ]);
});

test("a stale run stops before the next graph write", async () => {
  let stale = false;
  let edgeCalls = 0;
  const { api } = fakeApi({
    async addEdge(investigationId, body) {
      edgeCalls += 1;
      // The investigation changed while this edge was being restored.
      stale = true;
      return {
        id: `new-edge-${edgeCalls}`,
        investigation_id: investigationId,
        source_id: body.source_id,
        target_id: body.target_id,
        label: body.label,
        properties: body.properties ?? {},
        transform: null,
        created_at: "2026-01-01T00:00:00Z",
      };
    },
  });
  const runner = new GraphHistoryRunner(api);
  const entry: GraphHistoryEntry = {
    kind: "entityDeleted",
    entityId: "ent-1",
    entity: entityDraft,
    edges: [
      { source_id: "ent-1", target_id: "ent-2", label: "linked", properties: {} },
      { source_id: "ent-1", target_id: "ent-3", label: "linked again", properties: {} },
    ],
  };

  const updated = await runner.apply(entry, "undo", "inv-1", () => stale);

  assert.equal(edgeCalls, 1);
  assert.equal(updated.kind, "entityDeleted");
  // The entry stays unrestored, so the caller cannot report a completed undo.
  assert.equal(updated.restoredEntityId, undefined);
});

test("a reset during a restore keeps the remapped entity id for later edges", async () => {
  const secondEdge: Edge = {
    id: "edge-old-2",
    investigation_id: "inv-1",
    source_id: "ent-1",
    target_id: "ent-2",
    label: "linked again",
    properties: {},
    transform: null,
    created_at: "2026-01-01T00:00:00Z",
  };
  const edgeCalls: { source_id: string; target_id: string }[] = [];
  let releaseFirstEdge: () => void = () => {};
  const firstEdgePending = new Promise<void>((resolve) => {
    releaseFirstEdge = resolve;
  });
  let markFirstEdgeStarted: () => void = () => {};
  const firstEdgeStarted = new Promise<void>((resolve) => {
    markFirstEdgeStarted = resolve;
  });
  let edgeSeq = 0;

  const { api } = fakeApi({
    async addEdge(_investigationId, body) {
      edgeSeq += 1;
      edgeCalls.push({ source_id: body.source_id, target_id: body.target_id });
      if (edgeSeq === 1) {
        markFirstEdgeStarted();
        await firstEdgePending;
      }
      return {
        id: `new-edge-${edgeSeq}`,
        investigation_id: "inv-1",
        source_id: body.source_id,
        target_id: body.target_id,
        label: body.label,
        properties: body.properties ?? {},
        transform: null,
        created_at: "2026-01-01T00:00:00Z",
      };
    },
  });
  const runner = new GraphHistoryRunner(api);
  const drafts = runner.captureDeletedEntity("ent-1", [incidentEdge, secondEdge]);
  const entry: GraphHistoryEntry = {
    kind: "entityDeleted",
    entityId: "ent-1",
    entity: entityDraft,
    edges: drafts,
  };

  const run = runner.apply(entry, "undo", "inv-1");
  await firstEdgeStarted;
  runner.reset();
  releaseFirstEdge();
  await run;

  assert.equal(edgeCalls.length, 2);
  assert.equal(edgeCalls[1]?.source_id, "new-ent-1");
  assert.equal(edgeCalls[1]?.target_id, "ent-2");
});
