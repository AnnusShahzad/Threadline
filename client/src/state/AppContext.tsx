import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  type ReactNode,
} from "react";
import * as api from "../api/client";
import { ApiError } from "../api/client";
import type {
  EntityType,
  GraphSnapshot,
  Investigation,
  PluginDescriptor,
  TransformRun,
} from "../api/types";
import {
  appReducer,
  initialState,
  type AppState,
  type LayoutName,
  type LogEntry,
  type PanelName,
} from "./appState";
import { GraphRequestGate } from "./graphRequest";

const RUN_POLL_TIMEOUT_MS = 120_000;
const RUN_POLL_INTERVAL_MS = 500;

/** Commands the shell, menus, and panels invoke. */
export type AppCommands = {
  refreshHealth(): Promise<void>;
  refreshInvestigations(): Promise<void>;
  createInvestigation(title: string): Promise<void>;
  renameInvestigation(id: string, title: string): Promise<void>;
  deleteInvestigation(id: string): Promise<void>;
  openInvestigation(id: string): Promise<void>;
  refreshGraph(): Promise<void>;
  addEntity(typeId: string, value: string): Promise<void>;
  deleteEntity(entityId: string): Promise<void>;
  addEdge(sourceId: string, targetId: string, label: string): Promise<void>;
  deleteEdge(edgeId: string): Promise<void>;
  loadPlugins(): Promise<void>;
  refreshPlugins(): Promise<void>;
  refreshSettings(): Promise<void>;
  putSetting(settingId: string, value: string): Promise<boolean>;
  deleteSetting(settingId: string): Promise<void>;
  startTransform(transformId: string, entityId: string): Promise<void>;
  setLayout(layout: LayoutName): void;
  togglePanel(panel: PanelName): void;
  showPanel(panel: PanelName): void;
  setFilter(typeId: string | null, text: string): void;
  select(entityIds: string[], edgeIds: string[]): void;
  clearLogs(): void;
  log(entry: Omit<LogEntry, "id" | "at">): void;
};

type AppContextValue = {
  state: AppState;
  commands: AppCommands;
};

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: ReactNode }): ReactNode {
  const [state, dispatch] = useReducer(appReducer, initialState);
  const stateRef = useRef(state);
  const graphRequests = useRef(new GraphRequestGate());
  const investigationEpoch = useRef(0);
  stateRef.current = state;

  const log = useCallback((entry: Omit<LogEntry, "id" | "at">) => {
    dispatch({ kind: "log/append", entry });
  }, []);

  const fail = useCallback(
    (action: string, error: unknown) => {
      const message = error instanceof ApiError ? error.message : String(error);
      log({ severity: "error", message: `${action} failed: ${message}` });
    },
    [log],
  );

  const refreshHealth = useCallback(async () => {
    try {
      const health = await api.fetchHealth();
      dispatch({
        kind: "health",
        health: {
          backend: health.status === "ok" ? "ok" : "degraded",
          database: health.database,
        },
      });
    } catch {
      dispatch({ kind: "health", health: { backend: "unreachable", database: "unknown" } });
    }
  }, []);

  const refreshInvestigations = useCallback(async () => {
    try {
      dispatch({ kind: "investigations/set", investigations: await api.listInvestigations() });
    } catch (error) {
      fail("Loading investigations", error);
    }
  }, [fail]);

  const loadGraph = useCallback(async (investigationId: string): Promise<GraphSnapshot | null> => {
    const token = graphRequests.current.begin(investigationId);
    if (token === null) {
      return null;
    }
    try {
      const graph = await api.fetchGraph(investigationId);
      if (!graphRequests.current.accepts(token, investigationId)) {
        return null;
      }
      dispatch({ kind: "graph/set", graph });
      return graph;
    } catch (error) {
      if (graphRequests.current.accepts(token, investigationId)) {
        fail("Loading graph", error);
      }
      return null;
    }
  }, [fail]);

  const openInvestigation = useCallback(
    async (id: string) => {
      investigationEpoch.current += 1;
      graphRequests.current.activate(id);
      dispatch({ kind: "investigation/active", id });
      await loadGraph(id);
    },
    [loadGraph],
  );

  const createInvestigation = useCallback(
    async (title: string) => {
      try {
        const investigation: Investigation = await api.createInvestigation(title);
        dispatch({ kind: "investigation/upsert", investigation });
        log({ severity: "success", message: `Created investigation ${investigation.title}` });
        await openInvestigation(investigation.id);
      } catch (error) {
        fail("Creating investigation", error);
      }
    },
    [fail, log, openInvestigation],
  );

  const renameInvestigation = useCallback(
    async (id: string, title: string) => {
      try {
        const investigation = await api.renameInvestigation(id, title);
        dispatch({ kind: "investigation/upsert", investigation });
        log({ severity: "success", message: `Renamed investigation to ${investigation.title}` });
      } catch (error) {
        fail("Renaming investigation", error);
      }
    },
    [fail, log],
  );

  const deleteInvestigation = useCallback(
    async (id: string) => {
      try {
        await api.deleteInvestigation(id);
        graphRequests.current.deactivate(id);
        if (stateRef.current.activeInvestigationId === id) {
          investigationEpoch.current += 1;
        }
        dispatch({ kind: "investigation/remove", id });
        log({ severity: "info", message: "Deleted investigation" });
      } catch (error) {
        fail("Deleting investigation", error);
      }
    },
    [fail, log],
  );

  const refreshGraph = useCallback(async () => {
    const id = stateRef.current.activeInvestigationId;
    if (id === null) {
      return;
    }
    await loadGraph(id);
  }, [loadGraph]);

  const addEntity = useCallback(
    async (typeId: string, value: string) => {
      const id = stateRef.current.activeInvestigationId;
      if (id === null) {
        log({ severity: "warning", message: "Open an investigation before adding entities" });
        return;
      }
      try {
        const entity = await api.addEntity(id, { type: typeId, value });
        dispatch({ kind: "selection/set", entityIds: [entity.id], edgeIds: [] });
        log({ severity: "success", message: `Added ${entity.type} ${entity.value}` });
        await loadGraph(id);
      } catch (error) {
        fail("Adding entity", error);
      }
    },
    [fail, loadGraph, log],
  );

  const deleteEntity = useCallback(
    async (entityId: string) => {
      try {
        await api.deleteEntity(entityId);
        dispatch({ kind: "selection/set", entityIds: [], edgeIds: [] });
        log({ severity: "info", message: "Deleted entity and its edges" });
        await refreshGraph();
      } catch (error) {
        fail("Deleting entity", error);
      }
    },
    [fail, log, refreshGraph],
  );

  const addEdge = useCallback(
    async (sourceId: string, targetId: string, label: string) => {
      const id = stateRef.current.activeInvestigationId;
      if (id === null) {
        log({ severity: "warning", message: "Open an investigation before adding links" });
        return;
      }
      if (sourceId === targetId) {
        log({ severity: "warning", message: "An entity cannot link to itself" });
        return;
      }
      try {
        const edge = await api.addEdge(id, { source_id: sourceId, target_id: targetId, label });
        log({ severity: "success", message: `Added link ${edge.label}` });
        await loadGraph(id);
      } catch (error) {
        fail("Adding link", error);
      }
    },
    [fail, loadGraph, log],
  );

  const deleteEdge = useCallback(
    async (edgeId: string) => {
      try {
        await api.deleteEdge(edgeId);
        dispatch({ kind: "selection/set", entityIds: [], edgeIds: [] });
        log({ severity: "info", message: "Deleted link" });
        await refreshGraph();
      } catch (error) {
        fail("Deleting link", error);
      }
    },
    [fail, log, refreshGraph],
  );

  const applyRegistry = useCallback((registry: { plugins: PluginDescriptor[]; entity_types: EntityType[] }) => {
    dispatch({ kind: "plugins/set", plugins: registry.plugins });
    dispatch({ kind: "entityTypes/set", entityTypes: registry.entity_types });
  }, []);

  /** Read the registry the server already built; no folder rescan happens here. */
  const loadPlugins = useCallback(async () => {
    try {
      applyRegistry(await api.listPlugins());
    } catch (error) {
      fail("Loading plugins", error);
    }
  }, [applyRegistry, fail]);

  /** Rescan plugin folders on request. */
  const refreshPlugins = useCallback(async () => {
    try {
      const registry = await api.refreshPlugins();
      applyRegistry(registry);
      log({
        severity: "success",
        message: `Rescanned plugin folders: ${registry.plugins.length} plugins`,
      });
    } catch (error) {
      fail("Refreshing plugins", error);
    }
  }, [applyRegistry, fail, log]);

  const refreshSettings = useCallback(async () => {
    try {
      const settings = await api.listSettings();
      dispatch({
        kind: "settings/set",
        available: settings.available,
        error: settings.error,
        items: settings.settings,
      });
    } catch (error) {
      fail("Loading settings", error);
    }
  }, [fail]);

  const putSetting = useCallback(
    async (settingId: string, value: string): Promise<boolean> => {
      try {
        await api.putSetting(settingId, value);
        log({ severity: "success", message: `Stored setting ${settingId}` });
        await refreshSettings();
        return true;
      } catch (error) {
        fail("Storing setting", error);
        return false;
      }
    },
    [fail, log, refreshSettings],
  );

  const deleteSetting = useCallback(
    async (settingId: string) => {
      try {
        await api.deleteSetting(settingId);
        log({ severity: "info", message: `Removed setting ${settingId}` });
        await refreshSettings();
      } catch (error) {
        fail("Removing setting", error);
      }
    },
    [fail, log, refreshSettings],
  );

  const pollRun = useCallback(
    async (runId: string, investigationId: string, epoch: number): Promise<TransformRun | null> => {
      const isCurrent = (): boolean =>
        stateRef.current.activeInvestigationId === investigationId &&
        investigationEpoch.current === epoch;
      const deadline = performance.now() + RUN_POLL_TIMEOUT_MS;
      for (;;) {
        if (!isCurrent()) {
          return null;
        }
        const remaining = deadline - performance.now();
        if (remaining <= 0) {
          throw new Error(`transform run ${runId} did not finish within 120 seconds`);
        }
        let run: TransformRun;
        try {
          run = await api.fetchTransformRun(runId, AbortSignal.timeout(remaining));
        } catch (error) {
          if (performance.now() >= deadline) {
            throw new Error(`transform run ${runId} did not finish within 120 seconds`);
          }
          throw error;
        }
        if (!isCurrent()) {
          return null;
        }
        dispatch({ kind: "runs/upsert", run });
        const status: string = run.status;
        if (status === "succeeded" || status === "failed") {
          return run;
        }
        if (status !== "queued" && status !== "running") {
          throw new Error(`transform run ${runId} has unknown status ${status}`);
        }
        await new Promise((resolve) => {
          window.setTimeout(resolve, Math.min(RUN_POLL_INTERVAL_MS, remaining));
        });
      }
    },
    [],
  );

  const startTransform = useCallback(
    async (transformId: string, entityId: string) => {
      const id = stateRef.current.activeInvestigationId;
      if (id === null) {
        log({ severity: "warning", message: "Open an investigation before running transforms" });
        return;
      }
      const epoch = investigationEpoch.current;
      const isCurrent = (): boolean =>
        stateRef.current.activeInvestigationId === id && investigationEpoch.current === epoch;
      const before = new Set(
        stateRef.current.graph.entities
          .filter((entity) => entity.investigation_id === id)
          .map((entity) => entity.id),
      );
      try {
        const accepted = await api.startTransformRun({
          investigation_id: id,
          entity_id: entityId,
          transform_id: transformId,
        });
        if (!isCurrent()) {
          return;
        }
        log({ severity: "info", message: `Queued transform ${transformId}`, runId: accepted.run_id });
        const run = await pollRun(accepted.run_id, id, epoch);
        if (run === null || !isCurrent()) {
          return;
        }
        if (run.status === "failed") {
          const reason = run.error_message ?? run.error_code ?? "unknown error";
          log({
            severity: run.error_code === "interrupted" ? "warning" : "error",
            message:
              run.error_code === "interrupted"
                ? `Transform ${transformId} was interrupted: ${reason}`
                : `Transform ${transformId} failed: ${reason}`,
            pluginId: run.plugin_id,
            runId: run.id,
          });
          return;
        }
        const graph = await loadGraph(id);
        if (graph === null || !isCurrent() || graph.investigation_id !== id) {
          return;
        }
        const added = graph.entities
          .filter((entity) => !before.has(entity.id))
          .map((entity) => entity.id);
        dispatch({ kind: "highlight/set", entityIds: added });
        window.setTimeout(() => {
          if (isCurrent()) {
            dispatch({ kind: "highlight/set", entityIds: [] });
          }
        }, 2500);
        log({
          severity: "success",
          message: `Transform ${transformId} added ${run.entity_count} entities and ${run.edge_count} edges`,
          pluginId: run.plugin_id,
          runId: run.id,
        });
      } catch (error) {
        fail("Running transform", error);
      }
    },
    [fail, loadGraph, log, pollRun],
  );

  const setLayout = useCallback((layout: LayoutName) => {
    dispatch({ kind: "layout/set", layout });
  }, []);

  const togglePanel = useCallback((panel: PanelName) => {
    dispatch({ kind: "panel/toggle", panel });
  }, []);

  const showPanel = useCallback((panel: PanelName) => {
    dispatch({ kind: "panel/show", panel });
  }, []);

  const setFilter = useCallback((typeId: string | null, text: string) => {
    dispatch({ kind: "filter/set", typeId, text });
  }, []);

  const select = useCallback((entityIds: string[], edgeIds: string[]) => {
    dispatch({ kind: "selection/set", entityIds, edgeIds });
  }, []);

  const clearLogs = useCallback(() => {
    dispatch({ kind: "log/clear" });
  }, []);

  const commands = useMemo<AppCommands>(
    () => ({
      refreshHealth,
      refreshInvestigations,
      createInvestigation,
      renameInvestigation,
      deleteInvestigation,
      openInvestigation,
      refreshGraph,
      addEntity,
      deleteEntity,
      addEdge,
      deleteEdge,
      loadPlugins,
      refreshPlugins,
      refreshSettings,
      putSetting,
      deleteSetting,
      startTransform,
      setLayout,
      togglePanel,
      showPanel,
      setFilter,
      select,
      clearLogs,
      log,
    }),
    [
      addEdge,
      addEntity,
      clearLogs,
      createInvestigation,
      deleteEdge,
      deleteEntity,
      deleteInvestigation,
      deleteSetting,
      log,
      loadPlugins,
      openInvestigation,
      putSetting,
      refreshGraph,
      refreshHealth,
      refreshInvestigations,
      refreshPlugins,
      refreshSettings,
      renameInvestigation,
      select,
      setFilter,
      setLayout,
      showPanel,
      startTransform,
      togglePanel,
    ],
  );

  useEffect(() => {
    void refreshHealth();
    void refreshInvestigations();
    void loadPlugins();
    void refreshSettings();
  }, [loadPlugins, refreshHealth, refreshInvestigations, refreshSettings]);

  const value = useMemo(() => ({ state, commands }), [state, commands]);
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppContextValue {
  const value = useContext(AppContext);
  if (value === null) {
    throw new Error("useApp must be used inside AppProvider");
  }
  return value;
}
