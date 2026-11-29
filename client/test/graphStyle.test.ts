import assert from "node:assert/strict";
import test from "node:test";
import { graphStyle, type GraphTokens } from "../src/graph/graphStyle.ts";

const base: GraphTokens = {
  surfacePanel: "#0b111d",
  textPrimary: "#e8eef8",
  textSecondary: "#aeb9cd",
  textMuted: "#7e8fab",
  warning: "#fbbf24",
};

// prefers-contrast: more bumps --text-muted (tokens.css)
const contrast: GraphTokens = { ...base, textMuted: "#93a5c4" };

function edgeLineColor(tokens: GraphTokens): unknown {
  const edge = graphStyle(tokens).find((rule) => rule.selector === "edge");
  assert.ok(edge !== undefined);
  return edge.style["line-color"];
}

test("rebuilding the style with fresh tokens reaches the cytoscape edge color", () => {
  assert.equal(edgeLineColor(base), "#7e8fab");
  assert.equal(edgeLineColor(contrast), "#93a5c4");
  assert.notEqual(edgeLineColor(base), edgeLineColor(contrast));
});

test("node label background follows the surface token", () => {
  const node = graphStyle({ ...base, surfacePanel: "#111a2a" }).find(
    (rule) => rule.selector === "node",
  );
  assert.ok(node !== undefined);
  assert.equal(node.style["text-background-color"], "#111a2a");
});
