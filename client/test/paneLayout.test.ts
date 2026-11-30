import assert from "node:assert/strict";
import test from "node:test";
import {
  DEFAULT_PANE_WIDTHS,
  PANE_LIMITS,
  clampPaneWidth,
  defaultPaneSections,
  defaultPaneVisibility,
  parsePaneSections,
  parsePaneVisibility,
  parsePaneWidths,
  readPaneVisibility,
  readPaneWidths,
  responsivePaneWidths,
  revealPaneSection,
  serializePaneSections,
  serializePaneVisibility,
  setPaneVisibility,
  togglePaneVisibility,
  writePaneVisibility,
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
  assert.deepEqual(readPaneWidths(fakeStorage({ "threadline.paneWidths.v2": "{not json" })), DEFAULT_PANE_WIDTHS);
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

  assert.equal(storage.items.get("threadline.paneWidths.v2"), '{"left":420,"right":280}');
  assert.deepEqual(readPaneWidths(storage), { left: 420, right: 280 });
});

test("the responsive fallback reaches the parser", () => {
  const responsive = { left: 240, right: 296 };

  assert.deepEqual(parsePaneWidths(null, responsive), responsive);
  assert.deepEqual(parsePaneWidths("{not json", responsive), responsive);
  assert.deepEqual(parsePaneWidths(JSON.stringify({ left: 900 }), responsive), responsive);
});

test("a valid stored width wins over the responsive fallback", () => {
  const storage = fakeStorage({ "threadline.paneWidths.v2": JSON.stringify({ left: 300 }) });

  assert.deepEqual(readPaneWidths(storage, { left: 240, right: 296 }), {
    left: 300,
    right: 296,
  });
});

test("a legacy v1 payload is ignored and the responsive width applies", () => {
  const storage = fakeStorage({
    "threadline.paneWidths.v1": JSON.stringify({ left: 264, right: 320 }),
  });

  assert.deepEqual(readPaneWidths(storage, { left: 240, right: 296 }), {
    left: 240,
    right: 296,
  });
});

test("an invalid stored width falls back to the responsive width", () => {
  const storage = fakeStorage({ "threadline.paneWidths.v2": JSON.stringify({ left: 900 }) });

  assert.deepEqual(readPaneWidths(storage, { left: 240, right: 296 }), {
    left: 240,
    right: 296,
  });
});

test("without a document the responsive width falls back to the limits defaults", () => {
  assert.deepEqual(responsivePaneWidths(), {
    left: PANE_LIMITS.left.default,
    right: PANE_LIMITS.right.default,
  });
});

test("revealing a section opens its body", () => {
  const state = { ...defaultPaneSections(), entities: true, results: true };

  assert.deepEqual(revealPaneSection(state, "entities"), { ...state, entities: false });
  assert.deepEqual(revealPaneSection(state, "results"), { ...state, results: false });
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

test("panes are visible by default", () => {
  assert.deepEqual(defaultPaneVisibility(), { left: true, right: true });
});

test("visibility serializes each side independently", () => {
  assert.equal(serializePaneVisibility({ left: false, right: true }), '{"left":false,"right":true}');
  assert.equal(serializePaneVisibility({ left: true, right: false }), '{"left":true,"right":false}');
  assert.deepEqual(parsePaneVisibility('{"left":false,"right":true}'), {
    left: false,
    right: true,
  });
  assert.deepEqual(parsePaneVisibility('{"left":true,"right":false}'), {
    left: true,
    right: false,
  });
});

test("malformed visibility falls back to both panes visible", () => {
  assert.deepEqual(parsePaneVisibility("{not json"), defaultPaneVisibility());
  assert.deepEqual(parsePaneVisibility("null"), defaultPaneVisibility());
  assert.deepEqual(parsePaneVisibility('"left"'), defaultPaneVisibility());
  assert.deepEqual(
    readPaneVisibility(fakeStorage({ "threadline.paneVisibility.v1": "{not json" })),
    defaultPaneVisibility(),
  );
});

test("an invalid visibility side falls back to both panes visible", () => {
  assert.deepEqual(parsePaneVisibility(JSON.stringify({ middle: false })), defaultPaneVisibility());
  assert.deepEqual(
    parsePaneVisibility(JSON.stringify({ left: false, right: "yes" })),
    defaultPaneVisibility(),
  );
});

test("visibility round trips through storage", () => {
  const storage = fakeStorage();

  writePaneVisibility({ left: false, right: true }, storage);

  assert.equal(storage.items.get("threadline.paneVisibility.v1"), '{"left":false,"right":true}');
  assert.deepEqual(readPaneVisibility(storage), { left: false, right: true });
});

test("toggling visibility changes one side only", () => {
  const visible = defaultPaneVisibility();

  assert.deepEqual(togglePaneVisibility(visible, "left"), { left: false, right: true });
  assert.deepEqual(togglePaneVisibility(visible, "right"), { left: true, right: false });
  assert.deepEqual(togglePaneVisibility({ left: false, right: false }, "left"), {
    left: true,
    right: false,
  });
});

test("visibility can be set on one side only", () => {
  assert.deepEqual(setPaneVisibility({ left: false, right: false }, "left", true), {
    left: true,
    right: false,
  });
  assert.deepEqual(setPaneVisibility({ left: true, right: true }, "right", false), {
    left: true,
    right: false,
  });
});
