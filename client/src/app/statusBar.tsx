import type { AppState } from "../state/appState";

export type StatusBarProps = {
  state: AppState;
  onToggleLogs(): void;
};

function healthLabel(state: AppState): string {
  switch (state.health.backend) {
    case "ok":
      return "Backend ok";
    case "degraded":
      return "Backend degraded";
    case "unreachable":
      return "Backend unreachable";
    default:
      return "Backend unknown";
  }
}

export function StatusBar({ state, onToggleLogs }: StatusBarProps): React.ReactElement {
  const activeRuns = state.runs.filter((run) => run.status === "queued" || run.status === "running");
  const lastLog = state.logs[state.logs.length - 1];
  const selected = state.selection.entityIds[0];
  const selectedEntity = selected === undefined ? undefined : state.graph.entities.find((entity) => entity.id === selected);
  const pluginState = state.plugins.length === 0 ? "no plugins" : `${state.plugins.length} plugins`;

  return (
    <footer className="status-bar" aria-label="Application status">
      <span className="status-bar__zone" data-state={state.health.backend}>
        {healthLabel(state)}
      </span>
      <span className="status-bar__zone" data-state={state.health.database}>
        db {state.health.database}
      </span>
      <span className="status-bar__zone">
        {state.activeInvestigationId === null
          ? "No investigation"
          : state.investigations.find((item) => item.id === state.activeInvestigationId)?.title ?? "Investigation"}
      </span>
      <span className="status-bar__zone">
        {selectedEntity === undefined ? "No selection" : `${selectedEntity.type} ${selectedEntity.value}`}
      </span>
      <span className="status-bar__zone">{state.graph.entities.length} nodes</span>
      <span className="status-bar__zone">{state.graph.edges.length} edges</span>
      <span className="status-bar__zone">{pluginState}</span>
      <span className="status-bar__zone">{activeRuns.length} active runs</span>
      <span
        className="status-bar__zone"
        data-severity={lastLog?.severity ?? "info"}
        role="status"
        aria-live="polite"
        aria-atomic="true"
      >
        {lastLog === undefined ? "No events" : lastLog.message}
      </span>
      <button
        type="button"
        className="status-bar__zone status-bar__button"
        aria-pressed={state.panels.logs}
        onClick={onToggleLogs}
      >
        {state.panels.logs ? "Hide logs" : "Show logs"}
      </button>
    </footer>
  );
}
