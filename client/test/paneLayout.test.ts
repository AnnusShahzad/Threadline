import assert from "node:assert/strict";
import test from "node:test";
import {
  DEFAULT_PANE_WIDTHS,
  PANE_LIMITS,
  clampPaneWidth,
  defaultPaneSections,
  parsePaneSections,
  parsePaneWidths,
  readPaneWidths,
  serializePaneSections,
  writePaneWidths,
  type PaneSide,
} from "../src/app/paneLayout.ts";

function fakeStorage(initial: Record<string, string> = {}) {
  const items = new Map(Object.entries(initial));
  return {
    items,
    getItem(key: string): string | null {
      return items.get(key) ?? null;
    },
    setItem(key: string, value: string): void {
      items.set(key, value);
    },
  };
}

test("clamp keeps widths at min, default, and max", () => {
  assert.equal(clampPaneWidth("left", PANE_LIMITS.left.min), 220);
  assert.equal(clampPaneWidth("left", PANE_LIMITS.left.default), 264);
  assert.equal(clampPaneWidth("left", PANE_LIMITS.left.max), 420);
  assert.equal(clampPaneWidth("right", PANE_LIMITS.right.min), 280);
  assert.equal(clampPaneWidth("right", PANE_LIMITS.right.default), 320);
  assert.equal(clampPaneWidth("right", PANE_LIMITS.right.max), 520);
});

test("clamp pulls above-max widths back to the max", () => {
  assert.equal(clampPaneWidth("left", 900), PANE_LIMITS.left.max);
  assert.equal(clampPaneWidth("right", 5000), PANE_LIMITS.right.max);
  assert.equal(clampPaneWidth("left", 10), PANE_LIMITS.left.min);
});

test("invalid JSON falls back to default widths", () => {
  assert.deepEqual(parsePaneWidths("{not json"), DEFAULT_PANE_WIDTHS);
  assert.deepEqual(parsePaneWidths("null"), DEFAULT_PANE_WIDTHS);
  assert.deepEqual(readPaneWidths(fakeStorage({ "threadline.paneWidths.v1": "{not json" })), DEFAULT_PANE_WIDTHS);
});

test("an invalid side falls back to default widths", () => {
  assert.deepEqual(parsePaneWidths(JSON.stringify({ middle: 300 })), DEFAULT_PANE_WIDTHS);
  assert.deepEqual(parsePaneWidths(JSON.stringify({ left: 300, middle: 300 })), {
    ...DEFAULT_PANE_WIDTHS,
    left: 300,
  });
  assert.equal(clampPaneWidth("middle" as PaneSide, 300), DEFAULT_PANE_WIDTHS.left);
});

test("non-finite and non-numeric widths fall back to defaults", () => {
  assert.equal(clampPaneWidth("left", Number.NaN), PANE_LIMITS.left.default);
  assert.equal(clampPaneWidth("right", Number.POSITIVE_INFINITY), PANE_LIMITS.right.default);
  assert.deepEqual(parsePaneWidths(JSON.stringify({ left: "wide", right: null })), DEFAULT_PANE_WIDTHS);
  assert.deepEqual(parsePaneWidths(JSON.stringify({ left: 900 })), DEFAULT_PANE_WIDTHS);
});

test("written widths are clamped and stored under the pane width key", () => {
  const storage = fakeStorage();

  writePaneWidths({ left: 900, right: 100 }, storage);

  assert.equal(storage.items.get("threadline.paneWidths.v1"), '{"left":420,"right":280}');
  assert.deepEqual(readPaneWidths(storage), { left: 420, right: 280 });
});

test("collapsed sections serialize as a list of ids", () => {
  const state = { ...defaultPaneSections(), runs: true, results: true };

  assert.equal(serializePaneSections(state), '["runs","results"]');
  assert.deepEqual(parsePaneSections('["runs","results"]'), state);
  assert.deepEqual(parsePaneSections('["runs","unknown"]'), {
    ...defaultPaneSections(),
    runs: true,
  });
  assert.deepEqual(parsePaneSections("{not json"), defaultPaneSections());
});
