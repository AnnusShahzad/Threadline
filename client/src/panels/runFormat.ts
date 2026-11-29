import type { TransformRun } from "../api/types";

/** Display rows for one run, including failure diagnostics. */
export type RunDetail = {
  label: string;
  value: string;
};

/** Timing fields of one run, enough to derive its duration. */
export type RunTiming = Pick<TransformRun, "status" | "started_at" | "completed_at">;

const STATUS_LABELS: Record<TransformRun["status"], string> = {
  queued: "Queued",
  running: "Running",
  succeeded: "Succeeded",
  failed: "Failed",
};

/** Human-readable label for a run status. */
export function formatStatus(status: TransformRun["status"]): string {
  return STATUS_LABELS[status];
}

/** Elapsed run time in seconds, or a state label while the run is unfinished. */
export function formatDuration(run: RunTiming): string {
  if (run.status === "queued") {
    return "Queued";
  }
  if (run.status === "running") {
    return "Running";
  }
  const milliseconds = durationMs(run);
  if (milliseconds === null) {
    return "Unavailable";
  }
  if (milliseconds < 1000) {
    return `${milliseconds}ms`;
  }
  return `${(milliseconds / 1000).toFixed(1)}s`;
}

/** Elapsed milliseconds of one finished run, or null when timing is unusable. */
function durationMs(run: RunTiming): number | null {
  if (run.started_at === null || run.completed_at === null) {
    return null;
  }
  const start = Date.parse(run.started_at);
  const end = Date.parse(run.completed_at);
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) {
    return null;
  }
  return end - start;
}

/** Stable UTC timestamp for display, or "Unavailable" when absent or unparsable. */
export function formatTimestamp(value: string | null): string {
  if (value === null) {
    return "Unavailable";
  }
  const parsed = Date.parse(value);
  if (Number.isNaN(parsed)) {
    return "Unavailable";
  }
  return `${new Date(parsed).toISOString().slice(0, 19).replace("T", " ")}Z`;
}

/** Diagnostic rows shown by the run output dialog. */
export function formatRunDetails(run: TransformRun): RunDetail[] {
  return [
    { label: "Plugin", value: run.plugin_id },
    { label: "Transform", value: run.transform_id },
    { label: "Status", value: formatStatus(run.status) },
    { label: "Error code", value: run.error_code ?? "None" },
    { label: "Error message", value: run.error_message ?? "None" },
    { label: "Created", value: formatTimestamp(run.created_at) },
    { label: "Started", value: formatTimestamp(run.started_at) },
    { label: "Completed", value: formatTimestamp(run.completed_at) },
    { label: "Duration", value: formatDuration(run) },
    { label: "Entities", value: String(run.entity_count) },
    { label: "Edges", value: String(run.edge_count) },
  ];
}
