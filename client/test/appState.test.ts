import assert from "node:assert/strict";
import test from "node:test";
import { appReducer, initialState } from "../src/state/appState.ts";
import type { GraphHistoryEntry } from "../src/state/graphHistory.ts";

const renamed: GraphHistoryEntry = {
  kind: "entityRenamed",
  entityId: "ent-1",
  before: "analyst",
  after: "analyst2",
};

const created: GraphHistoryEntry = {
  kind: "entityCreated",
  entityId: "ent-2",
  entity: { type: "username", value: "analyst", properties: {} },
};

const entity = {
  id: "entity-a",
  investigation_id: "investigation-a",
  type: "domain",
  value: "example.test",
  properties: {},
  created_at: "2026-01-01T00:00:00Z",
};

const run = {
  id: "run-a",
  investigation_id: "investigation-a",
  plugin_id: "plugin-a",
  transform_id: "transform-a",
  status: "succeeded",
  entity_count: 1,
  edge_count: 0,
  error_code: null,
  error_message: null,
  log: "",
  created_at: "2026-01-01T00:00:00Z",
  started_at: "2026-01-01T00:00:00Z",
  completed_at: "2026-01-01T00:00:01Z",
};

function activeState() {
  return {
    ...initialState,
    investigations: [
      {
        id: "investigation-a",
        title: "A",
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      },
    ],
    activeInvestigationId: "investigation-a",
    graph: {
      investigation_id: "investigation-a",
      entities: [entity],
      edges: [],
      observations: [],
    },
    selection: { entityIds: [entity.id], edgeIds: ["edge-a"] },
    runs: [run],
    highlightedEntityIds: [entity.id],
  };
}

test("the logs panel toggles on its own", () => {
  const shown = appReducer(initialState, { kind: "logs/toggle" });

  assert.equal(shown.panels.logs, true);
  assert.equal(appReducer(shown, { kind: "logs/toggle" }).panels.logs, false);
});

test("deleting active investigation clears graph-bound state", () => {
  const next = appReducer(activeState(), { kind: "investigation/remove", id: "investigation-a" });

  assert.equal(next.activeInvestigationId, null);
  assert.deepEqual(next.graph.entities, []);
  assert.deepEqual(next.graph.edges, []);
  assert.deepEqual(next.graph.observations, []);
  assert.deepEqual(next.selection, { entityIds: [], edgeIds: [] });
  assert.deepEqual(next.highlightedEntityIds, []);
  assert.deepEqual(next.runs, []);
});

test("switching investigation clears runs", () => {
  const next = appReducer(activeState(), { kind: "investigation/active", id: "investigation-b" });

  assert.deepEqual(next.runs, []);
});

test("run updates cannot enter another investigation", () => {
  const foreign = appReducer(activeState(), {
    kind: "runs/upsert",
    run: { ...run, id: "run-b", investigation_id: "investigation-b" },
  });
  assert.deepEqual(foreign.runs, [run]);

  const own = appReducer(foreign, {
    kind: "runs/upsert",
    run: { ...run, id: "run-c", investigation_id: "investigation-a" },
  });
  assert.deepEqual(
    own.runs.map((item) => item.id),
    ["run-a", "run-c"],
  );
});

test("transform failure is shown until dismissed or the investigation changes", () => {
  const shown = appReducer(activeState(), {
    kind: "transformError/set",
    label: "Domain to Subdomains",
    message: "crt.sh could not be reached",
  });
  assert.deepEqual(shown.transformError, {
    label: "Domain to Subdomains",
    message: "crt.sh could not be reached",
  });

  const cleared = appReducer(shown, { kind: "transformError/clear" });
  assert.equal(cleared.transformError, null);

  const switched = appReducer(shown, {
    kind: "investigation/active",
    id: "investigation-b",
  });
  assert.equal(switched.transformError, null);
});

test("history push clears redo branch", () => {
  const state = appReducer(initialState, { kind: "history/push", entry: renamed });
  const withRedo = appReducer(state, { kind: "history/undo-complete", entry: renamed });
  assert.deepEqual(withRedo.history.redo, [renamed]);

  const next = appReducer(withRedo, { kind: "history/push", entry: created });
  assert.deepEqual(next.history.undo, [created]);
  assert.deepEqual(next.history.redo, []);
});

test("history reset clears undo and redo", () => {
  const state = appReducer(initialState, { kind: "history/push", entry: renamed });
  const withRedo = appReducer(state, { kind: "history/undo-complete", entry: renamed });

  const next = appReducer(withRedo, { kind: "history/reset" });
  assert.deepEqual(next.history.undo, []);
  assert.deepEqual(next.history.redo, []);
});

test("history running state blocks second action", () => {
  const state = appReducer(initialState, { kind: "history/push", entry: renamed });
  const begun = appReducer(state, { kind: "history/begin" });
  assert.equal(begun.history.running, true);

  const second = appReducer(begun, { kind: "history/begin" });
  assert.equal(second.history.running, true);
  assert.deepEqual(second.history.undo, [renamed]);

  const ended = appReducer(begun, { kind: "history/end" });
  assert.equal(ended.history.running, false);
  assert.deepEqual(ended.history.undo, [renamed]);
});

test("reducer move actions preserve exact entry", () => {
  const state = appReducer(initialState, { kind: "history/push", entry: renamed });
  const undone = appReducer(state, { kind: "history/undo-complete", entry: renamed });
  assert.deepEqual(undone.history.undo, []);
  assert.deepEqual(undone.history.redo, [renamed]);

  const redone = appReducer(undone, { kind: "history/redo-complete", entry: renamed });
  assert.deepEqual(redone.history.undo, [renamed]);
  assert.deepEqual(redone.history.redo, []);
});
