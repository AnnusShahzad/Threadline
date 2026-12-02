import type {
  EntityType,
  GraphSnapshot,
  Investigation,
  PluginDescriptor,
  SettingDescriptor,
  TransformRun,
} from "../api/types";
import {
  EMPTY_GRAPH_HISTORY,
  canRedo,
  canUndo,
  moveRedoToUndo,
  moveUndoToRedo,
  pushHistoryEntry,
  resetHistory,
  type GraphHistoryEntry,
  type GraphHistoryState,
} from "./graphHistory.ts";

/** One client-side event. Client logs never carry secret values. */
export type LogEntry = {
  id: number;
  at: string;
  severity: "info" | "success" | "warning" | "error";
  message: string;
  pluginId?: string;
  runId?: string;
};

export type LayoutName = "grid" | "concentric" | "breadthfirst";

export type HealthState = {
  backend: "unknown" | "ok" | "degraded" | "unreachable";
  database: string;
};

export type AppState = {
  health: HealthState;
  investigations: Investigation[];
  activeInvestigationId: string | null;
  graph: GraphSnapshot;
  entityTypes: EntityType[];
  plugins: PluginDescriptor[];
  selection: { entityIds: string[]; edgeIds: string[] };
  runs: TransformRun[];
  transformError: { label: string; message: string } | null;
  settings: { available: boolean; error: string | null; items: SettingDescriptor[] };
  layout: LayoutName;
  panels: { logs: boolean };
  logs: LogEntry[];
  filter: { typeId: string | null; text: string };
  highlightedEntityIds: string[];
  history: GraphHistoryState & { running: boolean };
};

const MAX_LOG_ENTRIES = 500;

const EMPTY_GRAPH: GraphSnapshot = {
  investigation_id: "",
  entities: [],
  edges: [],
  observations: [],
};

export const initialState: AppState = {
  health: { backend: "unknown", database: "unknown" },
  investigations: [],
  activeInvestigationId: null,
  graph: EMPTY_GRAPH,
  entityTypes: [],
  plugins: [],
  selection: { entityIds: [], edgeIds: [] },
  runs: [],
  transformError: null,
  settings: { available: true, error: null, items: [] },
  layout: "grid",
  panels: { logs: false },
  logs: [],
  filter: { typeId: null, text: "" },
  highlightedEntityIds: [],
  history: { ...EMPTY_GRAPH_HISTORY, running: false },
};

export type AppAction =
  | { kind: "health"; health: HealthState }
  | { kind: "investigations/set"; investigations: Investigation[] }
  | { kind: "investigation/active"; id: string | null }
  | { kind: "investigation/upsert"; investigation: Investigation }
  | { kind: "investigation/remove"; id: string }
  | { kind: "graph/set"; graph: GraphSnapshot }
  | { kind: "entityTypes/set"; entityTypes: EntityType[] }
  | { kind: "plugins/set"; plugins: PluginDescriptor[] }
  | { kind: "selection/set"; entityIds: string[]; edgeIds: string[] }
  | { kind: "runs/upsert"; run: TransformRun }
  | { kind: "transformError/set"; label: string; message: string }
  | { kind: "transformError/clear" }
  | { kind: "settings/set"; available: boolean; error: string | null; items: SettingDescriptor[] }
  | { kind: "layout/set"; layout: LayoutName }
  | { kind: "logs/toggle" }
  | { kind: "filter/set"; typeId: string | null; text: string }
  | { kind: "highlight/set"; entityIds: string[] }
  | { kind: "history/push"; entry: GraphHistoryEntry }
  | { kind: "history/undo-complete"; entry: GraphHistoryEntry }
  | { kind: "history/redo-complete"; entry: GraphHistoryEntry }
  | { kind: "history/reset" }
  | { kind: "history/begin" }
  | { kind: "history/end" }
  | { kind: "log/append"; entry: Omit<LogEntry, "id" | "at"> }
  | { kind: "log/clear" };

let nextLogId = 1;

export function appReducer(state: AppState, action: AppAction): AppState {
  switch (action.kind) {
    case "health":
      return { ...state, health: action.health };
    case "investigations/set":
      return { ...state, investigations: action.investigations };
    case "investigation/active":
      return {
        ...state,
        activeInvestigationId: action.id,
        graph: { ...EMPTY_GRAPH, investigation_id: action.id ?? "" },
        selection: { entityIds: [], edgeIds: [] },
        runs: [],
        transformError: null,
        highlightedEntityIds: [],
      };
    case "investigation/upsert": {
      const existing = state.investigations.filter((item) => item.id !== action.investigation.id);
      return { ...state, investigations: [...existing, action.investigation] };
    }
    case "investigation/remove": {
      const investigations = state.investigations.filter((item) => item.id !== action.id);
      if (state.activeInvestigationId !== action.id) {
        return { ...state, investigations };
      }
      return {
        ...state,
        investigations,
        activeInvestigationId: null,
        graph: EMPTY_GRAPH,
        selection: { entityIds: [], edgeIds: [] },
        runs: [],
        transformError: null,
        highlightedEntityIds: [],
      };
    }
    case "graph/set":
      return { ...state, graph: action.graph };
    case "entityTypes/set":
      return { ...state, entityTypes: action.entityTypes };
    case "plugins/set":
      return { ...state, plugins: action.plugins };
    case "selection/set":
      return {
        ...state,
        selection: { entityIds: action.entityIds, edgeIds: action.edgeIds },
      };
    case "runs/upsert": {
      if (
        state.activeInvestigationId === null ||
        action.run.investigation_id !== state.activeInvestigationId
      ) {
        return state;
      }
      const existing = state.runs.filter((run) => run.id !== action.run.id);
      return { ...state, runs: [...existing, action.run] };
    }
    case "transformError/set":
      return { ...state, transformError: { label: action.label, message: action.message } };
    case "transformError/clear":
      return { ...state, transformError: null };
    case "settings/set":
      return {
        ...state,
        settings: { available: action.available, error: action.error, items: action.items },
      };
    case "layout/set":
      return { ...state, layout: action.layout };
    case "logs/toggle":
      return {
        ...state,
        panels: { logs: !state.panels.logs },
      };
    case "filter/set":
      return { ...state, filter: { typeId: action.typeId, text: action.text } };
    case "highlight/set":
      return { ...state, highlightedEntityIds: action.entityIds };
    case "history/push":
      return {
        ...state,
        history: { ...pushHistoryEntry(state.history, action.entry), running: state.history.running },
      };
    case "history/undo-complete":
      return {
        ...state,
        history: { ...moveUndoToRedo(state.history, action.entry), running: state.history.running },
      };
    case "history/redo-complete":
      return {
        ...state,
        history: { ...moveRedoToUndo(state.history, action.entry), running: state.history.running },
      };
    case "history/reset":
      return { ...state, history: { ...resetHistory(), running: false } };
    case "history/begin":
      // Only one history action runs at a time.
      if (state.history.running) {
        return state;
      }
      return {
        ...state,
        history: {
          ...state.history,
          running: canUndo(state.history) || canRedo(state.history),
        },
      };
    case "history/end":
      return { ...state, history: { ...state.history, running: false } };
    case "log/append": {
      const entry: LogEntry = {
        ...action.entry,
        id: nextLogId,
        at: new Date().toISOString(),
      };
      nextLogId += 1;
      const logs = [...state.logs, entry];
      return { ...state, logs: logs.slice(Math.max(0, logs.length - MAX_LOG_ENTRIES)) };
    }
    case "log/clear":
      return { ...state, logs: [] };
  }
}
