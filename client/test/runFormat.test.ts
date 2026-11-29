import assert from "node:assert/strict";
import test from "node:test";
import {
  formatDuration,
  formatRunDetails,
  formatStatus,
  formatTimestamp,
} from "../src/panels/runFormat.ts";

const timing = {
  status: "succeeded" as const,
  started_at: "2026-01-01T00:00:00.000Z",
  completed_at: "2026-01-01T00:00:01.500Z",
};

test("status labels cover every run status", () => {
  assert.equal(formatStatus("queued"), "Queued");
  assert.equal(formatStatus("running"), "Running");
  assert.equal(formatStatus("succeeded"), "Succeeded");
  assert.equal(formatStatus("failed"), "Failed");
});

test("duration reports queued and running states", () => {
  assert.equal(formatDuration({ ...timing, status: "queued" }), "Queued");
  assert.equal(formatDuration({ ...timing, status: "running" }), "Running");
});

test("duration reports finished runs", () => {
  assert.equal(formatDuration(timing), "1.5s");
  assert.equal(formatDuration({ ...timing, status: "failed" }), "1.5s");
});

test("duration reports sub-second runs in milliseconds", () => {
  assert.equal(
    formatDuration({ ...timing, completed_at: "2026-01-01T00:00:00.250Z" }),
    "250ms",
  );
  assert.equal(
    formatDuration({ ...timing, started_at: "2026-01-01T00:00:00.000Z", completed_at: "2026-01-01T00:00:00.000Z" }),
    "0ms",
  );
});

test("duration reports unavailable for missing timestamps", () => {
  assert.equal(formatDuration({ ...timing, started_at: null }), "Unavailable");
  assert.equal(formatDuration({ ...timing, completed_at: null }), "Unavailable");
});

test("duration reports unavailable for invalid or reversed timestamps", () => {
  assert.equal(formatDuration({ ...timing, started_at: "not-a-date" }), "Unavailable");
  assert.equal(formatDuration({ ...timing, completed_at: "not-a-date" }), "Unavailable");
  assert.equal(
    formatDuration({ ...timing, completed_at: "2025-12-31T23:59:59.000Z" }),
    "Unavailable",
  );
});

test("timestamp formats valid values and rejects invalid ones", () => {
  assert.equal(formatTimestamp("2026-01-01T12:34:56.000Z"), "2026-01-01 12:34:56Z");
  assert.equal(formatTimestamp(null), "Unavailable");
  assert.equal(formatTimestamp("not-a-date"), "Unavailable");
});

test("run details cover diagnostics fields", () => {
  const details = formatRunDetails({
    id: "run-a",
    investigation_id: "investigation-a",
    plugin_id: "plugin-a",
    transform_id: "transform-a",
    status: "failed",
    entity_count: 2,
    edge_count: 1,
    error_code: "plugin_failed",
    error_message: "boom",
    log: "line one\nline two",
    created_at: "2026-01-01T00:00:00.000Z",
    started_at: "2026-01-01T00:00:00.000Z",
    completed_at: "2026-01-01T00:00:00.500Z",
  });

  assert.deepEqual(details, [
    { label: "Plugin", value: "plugin-a" },
    { label: "Transform", value: "transform-a" },
    { label: "Status", value: "Failed" },
    { label: "Error code", value: "plugin_failed" },
    { label: "Error message", value: "boom" },
    { label: "Created", value: "2026-01-01 00:00:00Z" },
    { label: "Started", value: "2026-01-01 00:00:00Z" },
    { label: "Completed", value: "2026-01-01 00:00:00Z" },
    { label: "Duration", value: "500ms" },
    { label: "Entities", value: "2" },
    { label: "Edges", value: "1" },
  ]);
});

test("run details mark absent errors and counts", () => {
  const details = formatRunDetails({
    id: "run-b",
    investigation_id: "investigation-a",
    plugin_id: "plugin-a",
    transform_id: "transform-a",
    status: "queued",
    entity_count: 0,
    edge_count: 0,
    error_code: null,
    error_message: null,
    log: "",
    created_at: "2026-01-01T00:00:00.000Z",
    started_at: null,
    completed_at: null,
  });

  assert.equal(details.find((row) => row.label === "Error code")?.value, "None");
  assert.equal(details.find((row) => row.label === "Error message")?.value, "None");
  assert.equal(details.find((row) => row.label === "Duration")?.value, "Queued");
});
