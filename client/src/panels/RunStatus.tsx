import { memo } from "react";
import type { TransformRun } from "../api/types";

export type RunStatusProps = {
  runs: TransformRun[];
};

function durationMs(run: TransformRun): string {
  if (run.status === "queued") {
    return "Queued";
  }
  if (run.status === "running") {
    return "Running";
  }
  if (run.started_at === null || run.completed_at === null) {
    return "Unavailable";
  }
  const start = Date.parse(run.started_at);
  const end = Date.parse(run.completed_at);
  if (Number.isNaN(start) || Number.isNaN(end)) {
    return "Unavailable";
  }
  return `${((end - start) / 1000).toFixed(1)}s`;
}

/** Recent transform runs with counts, duration, source, and errors. */
export const RunStatus = memo(function RunStatus({ runs }: RunStatusProps): React.ReactElement {
  if (runs.length === 0) {
    return <p className="panel__empty">Run a transform from a selected node.</p>;
  }

  return (
    <ul className="run-status">
      {[...runs].reverse().map((run) => (
        <li className="run-status__item" key={run.id} data-status={run.status}>
          <span className="run-status__transform">{run.transform_id}</span>
          <span className="run-status__state">{run.status}</span>
          <span className="run-status__counts">{run.entity_count} entities</span>
          <span className="run-status__counts">{run.edge_count} edges</span>
          <span className="run-status__duration">{durationMs(run)}</span>
          <span className="run-status__source">{run.plugin_id}</span>
          {run.error_message === null ? null : (
            <span className="run-status__error">{run.error_message}</span>
          )}
        </li>
      ))}
    </ul>
  );
});
