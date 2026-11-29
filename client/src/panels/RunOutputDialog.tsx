import { Fragment, useState } from "react";
import type { TransformRun } from "../api/types";
import { Dialog } from "../app/Dialog";
import { formatRunDetails } from "./runFormat";
import "../styles/runs.css";

export type RunOutputDialogProps = {
  run: TransformRun;
  onClose(): void;
};

type CopyFeedback = {
  state: "idle" | "copied" | "failed";
  message: string;
};

/** Shows one run's diagnostics and its bounded, already redacted log. */
export function RunOutputDialog({ run, onClose }: RunOutputDialogProps): React.ReactElement {
  const [feedback, setFeedback] = useState<CopyFeedback>({ state: "idle", message: "" });
  const details = formatRunDetails(run);
  const log = run.log;

  const copyLog = async (): Promise<void> => {
    try {
      await navigator.clipboard.writeText(log);
      setFeedback({ state: "copied", message: "Output copied to clipboard." });
    } catch {
      setFeedback({ state: "failed", message: "Copy failed. Select the log text and copy it manually." });
    }
  };

  return (
    <Dialog
      title={`Run output · ${run.transform_id}`}
      onClose={onClose}
      footer={
        <button type="button" className="button" onClick={onClose}>
          Close
        </button>
      }
    >
      <dl className="run-output__details">
        {details.map((row) => (
          <Fragment key={row.label}>
            <dt className="run-output__label">{row.label}</dt>
            <dd className="run-output__value">{row.value}</dd>
          </Fragment>
        ))}
      </dl>

      <section className="run-output__section">
        <header className="run-output__header">
          <h3 className="run-output__heading">Output</h3>
          <button
            type="button"
            className="button run-output__copy"
            onClick={() => void copyLog()}
            disabled={log === ""}
          >
            Copy output
          </button>
        </header>
        {feedback.state === "idle" ? null : (
          <p className="run-output__feedback" data-state={feedback.state} role="status">
            {feedback.message}
          </p>
        )}
        {log === "" ? (
          <p className="run-output__empty">This run recorded no output.</p>
        ) : (
          <pre className="run-output__log">{log}</pre>
        )}
      </section>
    </Dialog>
  );
}
