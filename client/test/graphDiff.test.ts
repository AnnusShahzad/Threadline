import assert from "node:assert/strict";
import test from "node:test";
import { diffEdgeState, diffNodeState } from "../src/graph/graphDiff.ts";

const node = {
  label: "alpha",
  icon: "icon-a",
  colour: "#fff",
  dimmed: false,
  highlighted: false,
};

test("node diff emits only changed data", () => {
  assert.deepEqual(diffNodeState(node, { ...node, label: "beta" }), {
    data: { label: "beta" },
    classes: [],
  });
});

test("node diff emits only changed classes", () => {
  assert.deepEqual(diffNodeState(node, { ...node, dimmed: true }), {
    data: {},
    classes: [{ name: "dimmed", enabled: true }],
  });
});

test("node diff ignores unchanged state", () => {
  assert.deepEqual(diffNodeState(node, { ...node }), { data: {}, classes: [] });
});

test("edge diff emits data and class changes", () => {
  assert.deepEqual(
    diffEdgeState(
      { label: "linked", manual: false, dimmed: false },
      { label: "resolved", manual: true, dimmed: true },
    ),
    {
      data: { label: "resolved" },
      classes: [
        { name: "manual", enabled: true },
        { name: "dimmed", enabled: true },
      ],
    },
  );
});
