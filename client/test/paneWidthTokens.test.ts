import assert from "node:assert/strict";
import test from "node:test";
import { parsePaneWidthToken, readPaneWidthTokens } from "../src/app/paneWidthTokens.ts";

test("panel width tokens parse px values", () => {
  assert.equal(parsePaneWidthToken("240px"), 240);
  assert.equal(parsePaneWidthToken(" 296px "), 296);
});

test("panel width tokens reject malformed and non-px values", () => {
  assert.equal(parsePaneWidthToken(""), null);
  assert.equal(parsePaneWidthToken("wide"), null);
  assert.equal(parsePaneWidthToken("50%"), null);
  assert.equal(parsePaneWidthToken("0px"), null);
  assert.equal(parsePaneWidthToken("-12px"), null);
});

test("no document reports no panel width tokens", () => {
  assert.deepEqual(readPaneWidthTokens(), { left: null, right: null });
});
