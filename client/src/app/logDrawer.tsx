import { useMemo, useState } from "react";
import type { LogEntry } from "../state/appState";

export type LogDrawerProps = {
  logs: LogEntry[];
  onClear(): void;
};

type SeverityFilter = "all" | LogEntry["severity"];

/** Bounded client log drawer; values from the server never include secrets. */
export function LogDrawer({ logs, onClear }: LogDrawerProps): React.ReactElement {
  const [severity, setSeverity] = useState<SeverityFilter>("all");
  const [pluginId, setPluginId] = useState<string>("all");
  const [runId, setRunId] = useState<string>("all");
  const [collapsed, setCollapsed] = useState(false);

  const pluginIds = useMemo(() => {
    const ids = new Set<string>();
    for (const entry of logs) {
      if (entry.pluginId !== undefined) {
        ids.add(entry.pluginId);
      }
    }
    return [...ids].sort();
  }, [logs]);

  const runIds = useMemo(() => {
    const ids = new Set<string>();
    for (const entry of logs) {
      if (entry.runId !== undefined) {
        ids.add(entry.runId);
      }
    }
    return [...ids].sort();
  }, [logs]);

  const visible = useMemo(
    () =>
      logs.filter((entry) => {
        if (severity !== "all" && entry.severity !== severity) {
          return false;
        }
        if (pluginId !== "all" && entry.pluginId !== pluginId) {
          return false;
        }
        if (runId !== "all" && entry.runId !== runId) {
          return false;
        }
        return true;
      }),
    [logs, pluginId, runId, severity],
  );

  return (
    <section className="log-drawer" aria-label="Client log" data-collapsed={collapsed}>
      <div className="log-drawer__bar">
        <h2 className="log-drawer__title">Log</h2>
        <label className="log-drawer__filter">
          Severity
          <select
            value={severity}
            onChange={(event) => setSeverity(event.target.value as SeverityFilter)}
          >
            <option value="all">All</option>
            <option value="info">Info</option>
            <option value="success">Success</option>
            <option value="warning">Warning</option>
            <option value="error">Error</option>
          </select>
        </label>
        <label className="log-drawer__filter">
          Plugin
          <select value={pluginId} onChange={(event) => setPluginId(event.target.value)}>
            <option value="all">All</option>
            {pluginIds.map((id) => (
              <option key={id} value={id}>
                {id}
              </option>
            ))}
          </select>
        </label>
        <label className="log-drawer__filter">
          Run
          <select value={runId} onChange={(event) => setRunId(event.target.value)}>
            <option value="all">All</option>
            {runIds.map((id) => (
              <option key={id} value={id}>
                {id.slice(0, 8)}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="log-drawer__clear" onClick={onClear}>
          Clear
        </button>
        <button
          type="button"
          className="log-drawer__clear"
          aria-expanded={!collapsed}
          onClick={() => setCollapsed((current) => !current)}
        >
          {collapsed ? "Expand" : "Hide"}
        </button>
      </div>
      {collapsed ? null : (
        <ol className="log-drawer__list">
          {visible.length === 0 ? (
            <li className="log-drawer__empty">No matching events.</li>
          ) : (
            visible.map((entry) => (
              <li key={entry.id} className="log-drawer__entry" data-severity={entry.severity}>
                <time className="log-drawer__time" dateTime={entry.at}>
                  {entry.at.slice(11, 19)}
                </time>
                <span className="log-drawer__severity">{entry.severity}</span>
                <span className="log-drawer__message">{entry.message}</span>
                {entry.pluginId === undefined ? null : (
                  <span className="log-drawer__plugin">{entry.pluginId}</span>
                )}
                {entry.runId === undefined ? null : (
                  <span className="log-drawer__run">{entry.runId.slice(0, 8)}</span>
                )}
              </li>
            ))
          )}
        </ol>
      )}
    </section>
  );
}
