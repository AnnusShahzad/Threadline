import assert from "node:assert/strict";
import test from "node:test";
import { appReducer, initialState } from "../src/state/appState.ts";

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
