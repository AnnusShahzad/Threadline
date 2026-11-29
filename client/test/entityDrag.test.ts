import assert from "node:assert/strict";
import test from "node:test";
import {
  ENTITY_DRAG_MIME,
  parseEntityPayload,
  readEntityDrag,
  serializeEntityPayload,
  type EntityDragSource,
} from "../src/graph/entityDrag.ts";

const KNOWN_TYPES = ["domain", "username"];

function source(mime: string, text: string): EntityDragSource {
  return {
    types: [mime],
    getData: (requested: string) => (requested === mime ? text : ""),
  };
}

test("payload survives a round trip", () => {
  const text = serializeEntityPayload("domain");
  assert.deepEqual(parseEntityPayload(text), {
    kind: "threadline-entity-type",
    typeId: "domain",
  });
});

test("malformed JSON is rejected", () => {
  assert.equal(parseEntityPayload("{not json"), null);
});

test("payload without a type is rejected", () => {
  assert.equal(parseEntityPayload(JSON.stringify({ kind: "threadline-entity-type" })), null);
  assert.equal(
    parseEntityPayload(JSON.stringify({ kind: "threadline-entity-type", typeId: "  " })),
    null,
  );
});

test("payload of another kind is rejected", () => {
  assert.equal(parseEntityPayload(JSON.stringify({ kind: "other", typeId: "domain" })), null);
});

test("drop with the wrong MIME type is rejected", () => {
  const drag = source("text/plain", serializeEntityPayload("domain"));
  assert.equal(readEntityDrag(drag, KNOWN_TYPES), null);
});

test("drop of an unknown entity type is rejected", () => {
  const drag = source(ENTITY_DRAG_MIME, serializeEntityPayload("unknown_type"));
  assert.equal(readEntityDrag(drag, KNOWN_TYPES), null);
});

test("drop of a known entity type is accepted", () => {
  const drag = source(ENTITY_DRAG_MIME, serializeEntityPayload("username"));
  assert.deepEqual(readEntityDrag(drag, KNOWN_TYPES), {
    kind: "threadline-entity-type",
    typeId: "username",
  });
});
