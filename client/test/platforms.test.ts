import assert from "node:assert/strict";
import test from "node:test";
import {
  GENERIC_PLATFORM_ICON_SVG,
  USERNAME_PLATFORMS,
  USERNAME_PLATFORM_LABELS,
  USERNAME_PLATFORM_SIMPLE_ICONS,
  normalizePlatformId,
  normalizeProfileUrl,
  platformIconDataUrl,
  svgDataUrl,
} from "../src/platforms.ts";

test("platform ids normalize to stable lowercase ids", () => {
  assert.equal(normalizePlatformId("  GitHub "), "github");
  assert.equal(normalizePlatformId("STACKOVERFLOW"), "stackoverflow");
  assert.equal(normalizePlatformId("Docker Hub"), "dockerhub");
  assert.equal(normalizePlatformId("my-own-site"), null);
});

test("known platforms expose labels and Simple Icons names", () => {
  assert.equal(USERNAME_PLATFORM_LABELS.github, "GitHub");
  assert.equal(USERNAME_PLATFORM_LABELS.dockerhub, "Docker Hub");
  assert.equal(USERNAME_PLATFORM_SIMPLE_ICONS.github, "siGithub");
  assert.equal(USERNAME_PLATFORM_SIMPLE_ICONS.linkedin, null);
  assert.equal(USERNAME_PLATFORM_SIMPLE_ICONS.custom, null);
  for (const platform of USERNAME_PLATFORMS) {
    assert.ok(platform.label.length > 0);
  }
});

test("known platform icons render from Simple Icons", () => {
  const url = platformIconDataUrl("github");
  assert.ok(url.startsWith("data:image/svg+xml,"));
  assert.notEqual(url, platformIconDataUrl("custom"));
  assert.ok(decodeURIComponent(url).includes("<title>GitHub</title>"));
});

test("custom platforms fall back to the generic icon", () => {
  assert.equal(platformIconDataUrl("custom"), platformIconDataUrl("linkedin"));
  assert.ok(platformIconDataUrl("custom").startsWith("data:image/svg+xml,"));
});

test("empty custom profile urls clear the stored url", () => {
  assert.equal(normalizeProfileUrl(""), null);
  assert.equal(normalizeProfileUrl("   "), null);
});

test("invalid custom profile urls are rejected", () => {
  assert.equal(normalizeProfileUrl("not a url"), null);
  assert.equal(normalizeProfileUrl("javascript:alert(1)"), null);
  assert.equal(normalizeProfileUrl("https://example.com/handle"), "https://example.com/handle");
  assert.equal(normalizeProfileUrl("example.com/handle"), "https://example.com/handle");
});

test("svg data urls strip scripts and event handlers", () => {
  const url = svgDataUrl('<svg onload="alert(1)"><script>alert(2)</script><path d="M0 0"/></svg>');
  assert.ok(url.startsWith("data:image/svg+xml,"));
  assert.equal(url.includes("onload"), false);
  assert.equal(url.includes("script"), false);
});

test("generic icon markup stays theme independent", () => {
  assert.ok(GENERIC_PLATFORM_ICON_SVG.startsWith("<svg"));
  assert.equal(GENERIC_PLATFORM_ICON_SVG.includes("<script"), false);
});
