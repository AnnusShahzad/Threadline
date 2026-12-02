import assert from "node:assert/strict";
import test from "node:test";
import { entityIconDataUrl, personPhotoUrl } from "../src/graph/entityIcon.ts";

const username = (properties: Record<string, string>) => ({ type: "username", properties });

test("username icons prefer the platform brand", () => {
  const url = entityIconDataUrl(username({ platform: "github" }), "at-sign", "#a78bfa");
  const svg = decodeURIComponent(url);
  assert.ok(svg.includes("<title>GitHub</title>"));
  assert.ok(svg.includes(`fill="#a78bfa"`));
});

test("person photos are used only when they are data URLs", () => {
  const photo = "data:image/png;base64,AAA";
  assert.equal(personPhotoUrl({ type: "person", properties: { image: photo } }), photo);
  assert.equal(personPhotoUrl({ type: "person", properties: {} }), null);
  assert.equal(personPhotoUrl({ type: "person", properties: { image: "https://x/y" } }), null);
  assert.equal(personPhotoUrl({ type: "domain", properties: { image: photo } }), null);
});

test("brand icons carry explicit dimensions for canvas rendering", () => {
  const svg = decodeURIComponent(
    entityIconDataUrl(username({ platform: "github" }), "at-sign", "#a78bfa"),
  );
  assert.ok(svg.includes('width="24"'));
  assert.ok(svg.includes('height="24"'));
});

test("an unknown platform falls back to the entity type icon", () => {
  const typed = entityIconDataUrl(username({}), "at-sign", "#a78bfa");
  const unknown = entityIconDataUrl(username({ platform: "my-own-site" }), "at-sign", "#a78bfa");
  assert.equal(unknown, typed);
});

test("a platform without a brand mark falls back to the entity type icon", () => {
  const typed = entityIconDataUrl(username({}), "at-sign", "#a78bfa");
  const linkedin = entityIconDataUrl(username({ platform: "linkedin" }), "at-sign", "#a78bfa");
  assert.equal(linkedin, typed);
});

test("other entity types ignore platform properties", () => {
  const plain = entityIconDataUrl({ type: "domain", properties: {} }, "globe", "#38bdf8");
  const branded = entityIconDataUrl(
    { type: "domain", properties: { platform: "github" } },
    "globe",
    "#38bdf8",
  );
  assert.equal(branded, plain);
});

test("an unknown entity type falls back to the generic icon", () => {
  const url = entityIconDataUrl({ type: "mystery", properties: {} }, undefined, "#38bdf8");
  assert.equal(url, entityIconDataUrl({ type: "mystery", properties: {} }, undefined, "#38bdf8"));
  assert.notEqual(url, entityIconDataUrl({ type: "domain", properties: {} }, "globe", "#38bdf8"));
});

test("the same platform and colour return one icon", () => {
  const first = entityIconDataUrl(username({ platform: "gitlab" }), "at-sign", "#f59e0b");
  const second = entityIconDataUrl(username({ platform: "gitlab" }), "at-sign", "#f59e0b");
  assert.equal(second, first);
  assert.ok(decodeURIComponent(first).includes(`fill="#f59e0b"`));
});

test("a different colour does not collide with the cached icon", () => {
  const violet = entityIconDataUrl(username({ platform: "npm" }), "at-sign", "#a78bfa");
  const amber = entityIconDataUrl(username({ platform: "npm" }), "at-sign", "#f59e0b");
  assert.notEqual(violet, amber);
  assert.ok(decodeURIComponent(violet).includes(`fill="#a78bfa"`));
  assert.ok(decodeURIComponent(amber).includes(`fill="#f59e0b"`));
  // The amber request must not replace the violet entry.
  assert.equal(entityIconDataUrl(username({ platform: "npm" }), "at-sign", "#a78bfa"), violet);
});
