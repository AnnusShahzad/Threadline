import { memo, useEffect, useRef, useState } from "react";
import type { TransformRun } from "../api/types";
import { RunOutputDialog } from "./RunOutputDialog";
import { formatDuration, formatStatus } from "./runFormat";
import "../styles/runs.css";

export type RunStatusProps = {
  runs: TransformRun[];
};

/** Accessible name for one run row: action first, then the run facts. */
function runName(run: TransformRun, action: string): string {
  const facts = [
    run.transform_id,
    formatStatus(run.status),
    `${run.entity_count} entities`,
    `${run.edge_count} edges`,
    formatDuration(run),
  ];
  if (run.error_message !== null) {
    facts.push(run.error_message);
  }
  return `${action}. ${facts.join(", ")}`;
}

/** Recent transform runs with counts, duration, source, and errors. */
export const RunStatus = memo(function RunStatus({ runs }: RunStatusProps): React.ReactElement {
  const [selectedRun, setSelectedRun] = useState<TransformRun | null>(null);
  const triggerRef = useRef<HTMLElement | null>(null);

  const openRun = (run: TransformRun, trigger: HTMLElement): void => {
    triggerRef.current = trigger;
    setSelectedRun(run);
  };

  useEffect(() => {
    if (selectedRun !== null) {
      return;
    }
    const trigger = triggerRef.current;
    triggerRef.current = null;
    trigger?.focus();
  }, [selectedRun]);

  if (runs.length === 0) {
    return <p className="panel__empty">Run a transform from a selected node.</p>;
  }

  return (
    <>
      <ul className="run-status">
        {[...runs].reverse().map((run) => {
          const failed = run.status === "failed";
          const action = failed ? "View output" : "Inspect";
          return (
            <li className="run-status__item" key={run.id} data-status={run.status}>
              <button
                type="button"
                className="run-status__open"
                onClick={(event) => openRun(run, event.currentTarget)}
                aria-label={runName(run, action)}
              >
                <span className="run-status__transform">{run.transform_id}</span>
                <span className="run-status__state">{formatStatus(run.status)}</span>
                <span className="run-status__counts">{run.entity_count} entities</span>
                <span className="run-status__counts">{run.edge_count} edges</span>
                <span className="run-status__duration">{formatDuration(run)}</span>
                <span className="run-status__source">{run.plugin_id}</span>
                {run.error_message === null ? null : (
                  <span className="run-status__error">{run.error_message}</span>
                )}
                <span className="run-status__action">{action}</span>
              </button>
            </li>
          );
        })}
      </ul>
      {selectedRun === null ? null : (
        <RunOutputDialog run={selectedRun} onClose={() => setSelectedRun(null)} />
      )}
    </>
  );
});
