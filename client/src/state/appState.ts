import type {
  EntityType,
  GraphSnapshot,
  Investigation,
  PluginDescriptor,
  SettingDescriptor,
  TransformRun,
} from "../api/types";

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

export type PanelName = "palette" | "inspector" | "logs";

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
  settings: { available: boolean; error: string | null; items: SettingDescriptor[] };
  layout: LayoutName;
  panels: Record<PanelName, boolean>;
  logs: LogEntry[];
  filter: { typeId: string | null; text: string };
  highlightedEntityIds: string[];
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
  settings: { available: true, error: null, items: [] },
  layout: "grid",
  panels: { palette: true, inspector: true, logs: false },
  logs: [],
  filter: { typeId: null, text: "" },
  highlightedEntityIds: [],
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
  | { kind: "settings/set"; available: boolean; error: string | null; items: SettingDescriptor[] }
  | { kind: "layout/set"; layout: LayoutName }
  | { kind: "panel/toggle"; panel: PanelName }
  | { kind: "panel/show"; panel: PanelName }
  | { kind: "filter/set"; typeId: string | null; text: string }
  | { kind: "highlight/set"; entityIds: string[] }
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
    case "settings/set":
      return {
        ...state,
        settings: { available: action.available, error: action.error, items: action.items },
      };
    case "layout/set":
      return { ...state, layout: action.layout };
    case "panel/toggle":
      return {
        ...state,
        panels: { ...state.panels, [action.panel]: !state.panels[action.panel] },
      };
    case "panel/show":
      return {
        ...state,
        panels: { ...state.panels, [action.panel]: true },
      };
    case "filter/set":
      return { ...state, filter: { typeId: action.typeId, text: action.text } };
    case "highlight/set":
      return { ...state, highlightedEntityIds: action.entityIds };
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
