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
  Edge,
  Entity,
  EntityType,
  GraphSnapshot,
  Investigation,
  JsonProperties,
  PluginDescriptor,
  TransformRun,
} from "../api/types";
import {
  appReducer,
  initialState,
  type AppState,
  type LayoutName,
  type LogEntry,
} from "./appState";
import { GraphRequestGate } from "./graphRequest";
import {
  redoCommands,
  undoCommands,
  type GraphHistoryEntry,
} from "./graphHistory";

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
  addEntity(typeId: string, value: string, properties?: JsonProperties): Promise<Entity | undefined>;
  renameEntity(entityId: string, value: string): Promise<Entity | undefined>;
  deleteEntity(entityId: string): Promise<void>;
  addEdge(
    sourceId: string,
    targetId: string,
    label: string,
    properties?: JsonProperties,
  ): Promise<Edge | undefined>;
  deleteEdge(edgeId: string): Promise<void>;
  undo(): Promise<void>;
  redo(): Promise<void>;
  loadPlugins(): Promise<void>;
  refreshPlugins(): Promise<void>;
  refreshSettings(): Promise<void>;
  putSetting(settingId: string, value: string): Promise<boolean>;
  deleteSetting(settingId: string): Promise<void>;
  startTransform(transformId: string, entityId: string): Promise<void>;
  setLayout(layout: LayoutName): void;
  toggleLogs(): void;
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

/** Server ids of restored rows, keyed by the id the history still names. */
type IdRemaps = {
  entities: Map<string, string>;
  edges: Map<string, string>;
};

/** Follow a remap chain to the id the server knows now. */
function resolveId(remap: Map<string, string>, id: string): string {
  let current = id;
  const seen = new Set<string>();
  while (remap.has(current) && !seen.has(current)) {
    seen.add(current);
    current = remap.get(current) as string;
  }
  return current;
}

/** Run one history entry against the API and return its updated form. */
async function applyHistoryEntry(
  entry: GraphHistoryEntry,
  direction: "undo" | "redo",
  investigationId: string,
  remaps: IdRemaps,
  deletedEntityEdges: Map<string, string[]>,
): Promise<GraphHistoryEntry> {
  const commands = direction === "undo" ? undoCommands(entry) : redoCommands(entry);
  let updated = entry;
  for (const command of commands) {
    switch (command.kind) {
      case "deleteEntity":
        await api.deleteEntity(resolveId(remaps.entities, command.entityId));
        if (direction === "redo" && updated.kind === "entityDeleted") {
          updated = { ...updated, restoredEntityId: undefined };
        }
        break;
      case "deleteEdge":
        await api.deleteEdge(resolveId(remaps.edges, command.edgeId));
        if (direction === "redo" && updated.kind === "edgeDeleted") {
          updated = { ...updated, restoredEdgeId: undefined };
        }
        break;
      case "renameEntity":
        await api.renameEntity(resolveId(remaps.entities, command.entityId), command.value);
        break;
      case "createEntity": {
        const entity = await api.addEntity(investigationId, {
          type: command.entity.type,
          value: command.entity.value,
          properties: command.entity.properties,
        });
        if (updated.kind === "entityCreated") {
          remaps.entities.set(resolveId(remaps.entities, updated.entityId), entity.id);
          updated = { ...updated, entityId: entity.id };
        }
        break;
      }
      case "createEdge": {
        const edge = await api.addEdge(investigationId, {
          source_id: resolveId(remaps.entities, command.edge.source_id),
          target_id: resolveId(remaps.entities, command.edge.target_id),
          label: command.edge.label,
          properties: command.edge.properties,
        });
        if (updated.kind === "edgeCreated") {
          remaps.edges.set(resolveId(remaps.edges, updated.edgeId), edge.id);
          updated = { ...updated, edgeId: edge.id };
        }
        break;
      }
      case "restoreEntity": {
        const entity = await api.addEntity(investigationId, {
          type: command.entity.type,
          value: command.entity.value,
          properties: command.entity.properties,
        });
        if (updated.kind !== "entityDeleted") {
          break;
        }
        remaps.entities.set(resolveId(remaps.entities, updated.entityId), entity.id);
        const oldEdgeIds = deletedEntityEdges.get(updated.entityId) ?? [];
        for (const [index, edge] of command.edges.entries()) {
          const restored = await api.addEdge(investigationId, {
            source_id: resolveId(remaps.entities, edge.source_id),
            target_id: resolveId(remaps.entities, edge.target_id),
            label: edge.label,
            properties: edge.properties,
          });
          const oldEdgeId = oldEdgeIds[index];
          if (oldEdgeId !== undefined) {
            remaps.edges.set(resolveId(remaps.edges, oldEdgeId), restored.id);
          }
        }
        updated = { ...updated, restoredEntityId: entity.id };
        break;
      }
      case "restoreEdge": {
        const edge = await api.addEdge(investigationId, {
          source_id: resolveId(remaps.entities, command.edge.source_id),
          target_id: resolveId(remaps.entities, command.edge.target_id),
          label: command.edge.label,
          properties: command.edge.properties,
        });
        if (updated.kind === "edgeDeleted") {
          remaps.edges.set(resolveId(remaps.edges, updated.edgeId), edge.id);
          updated = { ...updated, restoredEdgeId: edge.id };
        }
        break;
      }
    }
  }
  return updated;
}

export function AppProvider({ children }: { children: ReactNode }): ReactNode {
  const [state, dispatch] = useReducer(appReducer, initialState);
  const stateRef = useRef(state);
  const graphRequests = useRef(new GraphRequestGate());
  const investigationEpoch = useRef(0);
  const historyRunningRef = useRef(false);
  const historyEpochRef = useRef(0);
  const historyRemapsRef = useRef<IdRemaps>({ entities: new Map(), edges: new Map() });
  const deletedEntityEdgesRef = useRef(new Map<string, string[]>());
  const pendingHistoryRef = useRef<GraphHistoryEntry[]>([]);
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

  /** Record one mutation; a running history action owns the stacks until it ends. */
  const recordHistory = useCallback((entry: GraphHistoryEntry) => {
    if (historyRunningRef.current) {
      pendingHistoryRef.current.push(entry);
      return;
    }
    dispatch({ kind: "history/push", entry });
  }, []);

  /** Flush edits that landed while a history action ran. */
  const flushPendingHistory = useCallback(() => {
    for (const entry of pendingHistoryRef.current.splice(0)) {
      dispatch({ kind: "history/push", entry });
    }
  }, []);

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
      historyEpochRef.current += 1;
      graphRequests.current.activate(id);
      historyRemapsRef.current = { entities: new Map(), edges: new Map() };
      deletedEntityEdgesRef.current = new Map();
      pendingHistoryRef.current = [];
      dispatch({ kind: "history/reset" });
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
          // The deleted investigation keeps no history, and no inverse may write into it.
          historyEpochRef.current += 1;
          pendingHistoryRef.current = [];
          dispatch({ kind: "history/reset" });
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
    async (
      typeId: string,
      value: string,
      properties?: JsonProperties,
    ): Promise<Entity | undefined> => {
      const id = stateRef.current.activeInvestigationId;
      if (id === null) {
        log({ severity: "warning", message: "Open an investigation before adding entities" });
        return undefined;
      }
      try {
        const knownIds = new Set(
          stateRef.current.graph.entities.map((entity) => entity.id),
        );
        const entity = await api.addEntity(id, { type: typeId, value, properties: properties ?? {} });
        // The server canonicalises by type and value; a repeat add is not a new entity.
        if (!knownIds.has(entity.id)) {
          recordHistory({
            kind: "entityCreated",
            entityId: entity.id,
            entity: { type: entity.type, value: entity.value, properties: entity.properties },
          });
        }
        dispatch({ kind: "selection/set", entityIds: [entity.id], edgeIds: [] });
        log({ severity: "success", message: `Added ${entity.type} ${entity.value}` });
        await loadGraph(id);
        return entity;
      } catch (error) {
        fail("Adding entity", error);
        return undefined;
      }
    },
    [fail, loadGraph, log, recordHistory],
  );

  /** Read the value an entity has now, for rename history. */
  const currentEntityValue = useCallback((entityId: string): string | null => {
    const known = stateRef.current.graph.entities.find((entity) => entity.id === entityId);
    return known?.value ?? null;
  }, []);

  const renameEntity = useCallback(
    async (entityId: string, value: string): Promise<Entity | undefined> => {
      const before = currentEntityValue(entityId);
      try {
        const entity = await api.renameEntity(entityId, value);
        if (before !== null) {
          recordHistory({ kind: "entityRenamed", entityId, before, after: entity.value });
        }
        log({ severity: "success", message: `Renamed entity to ${entity.value}` });
        await refreshGraph();
        return entity;
      } catch (error) {
        fail("Renaming entity", error);
        // The editor shows the API conflict message; the log keeps the failure.
        throw error;
      }
    },
    [currentEntityValue, fail, log, recordHistory, refreshGraph],
  );

  const deleteEntity = useCallback(
    async (entityId: string) => {
      const graph = stateRef.current.graph;
      const entity = graph.entities.find((item) => item.id === entityId);
      const incident = graph.edges.filter(
        (edge) => edge.source_id === entityId || edge.target_id === entityId,
      );
      try {
        await api.deleteEntity(entityId);
        if (entity !== undefined) {
          deletedEntityEdgesRef.current.set(
            entityId,
            incident.map((edge) => edge.id),
          );
          recordHistory({
            kind: "entityDeleted",
            entityId,
            entity: {
              type: entity.type,
              value: entity.value,
              properties: entity.properties,
            },
            edges: incident.map((edge) => ({
              source_id: edge.source_id,
              target_id: edge.target_id,
              label: edge.label,
              properties: edge.properties,
            })),
          });
        }
        dispatch({ kind: "selection/set", entityIds: [], edgeIds: [] });
        log({ severity: "info", message: "Deleted entity and its edges" });
        await refreshGraph();
      } catch (error) {
        fail("Deleting entity", error);
      }
    },
    [fail, log, recordHistory, refreshGraph],
  );

  const addEdge = useCallback(
    async (
      sourceId: string,
      targetId: string,
      label: string,
      properties?: JsonProperties,
    ): Promise<Edge | undefined> => {
      const id = stateRef.current.activeInvestigationId;
      if (id === null) {
        log({ severity: "warning", message: "Open an investigation before adding links" });
        return undefined;
      }
      if (sourceId === targetId) {
        log({ severity: "warning", message: "An entity cannot link to itself" });
        return undefined;
      }
      try {
        const knownIds = new Set(stateRef.current.graph.edges.map((edge) => edge.id));
        const edge = await api.addEdge(id, {
          source_id: sourceId,
          target_id: targetId,
          label,
          properties: properties ?? {},
        });
        // The server canonicalises by source, target, and label; a repeat add is not new.
        if (!knownIds.has(edge.id)) {
          recordHistory({
            kind: "edgeCreated",
            edgeId: edge.id,
            edge: {
              source_id: edge.source_id,
              target_id: edge.target_id,
              label: edge.label,
              properties: edge.properties,
            },
          });
        }
        log({ severity: "success", message: `Added link ${edge.label}` });
        await loadGraph(id);
        return edge;
      } catch (error) {
        fail("Adding link", error);
        return undefined;
      }
    },
    [fail, loadGraph, log, recordHistory],
  );

  const deleteEdge = useCallback(
    async (edgeId: string) => {
      const edge = stateRef.current.graph.edges.find((item) => item.id === edgeId);
      try {
        await api.deleteEdge(edgeId);
        if (edge !== undefined) {
          recordHistory({
            kind: "edgeDeleted",
            edgeId,
            edge: {
              source_id: edge.source_id,
              target_id: edge.target_id,
              label: edge.label,
              properties: edge.properties,
            },
          });
        }
        dispatch({ kind: "selection/set", entityIds: [], edgeIds: [] });
        log({ severity: "info", message: "Deleted link" });
        await refreshGraph();
      } catch (error) {
        fail("Deleting link", error);
      }
    },
    [fail, log, recordHistory, refreshGraph],
  );

  const undo = useCallback(async () => {
    if (historyRunningRef.current) {
      return;
    }
    const entry = stateRef.current.history.undo[stateRef.current.history.undo.length - 1];
    const investigationId = stateRef.current.activeInvestigationId;
    if (entry === undefined || investigationId === null) {
      return;
    }
    const epoch = historyEpochRef.current;
    let succeeded = false;
    historyRunningRef.current = true;
    dispatch({ kind: "history/begin" });
    try {
      const updated = await applyHistoryEntry(
        entry,
        "undo",
        investigationId,
        historyRemapsRef.current,
        deletedEntityEdgesRef.current,
      );
      if (historyEpochRef.current === epoch) {
        dispatch({ kind: "history/undo-complete", entry: updated });
        succeeded = true;
      }
    } catch (error) {
      fail("Undoing change", error);
    } finally {
      historyRunningRef.current = false;
      dispatch({ kind: "history/end" });
      flushPendingHistory();
      if (succeeded) {
        await refreshGraph();
      }
    }
  }, [fail, flushPendingHistory, refreshGraph]);

  const redo = useCallback(async () => {
    if (historyRunningRef.current) {
      return;
    }
    const entry = stateRef.current.history.redo[stateRef.current.history.redo.length - 1];
    const investigationId = stateRef.current.activeInvestigationId;
    if (entry === undefined || investigationId === null) {
      return;
    }
    const epoch = historyEpochRef.current;
    let succeeded = false;
    historyRunningRef.current = true;
    dispatch({ kind: "history/begin" });
    try {
      const updated = await applyHistoryEntry(
        entry,
        "redo",
        investigationId,
        historyRemapsRef.current,
        deletedEntityEdgesRef.current,
      );
      if (historyEpochRef.current === epoch) {
        dispatch({ kind: "history/redo-complete", entry: updated });
        succeeded = true;
      }
    } catch (error) {
      fail("Redoing change", error);
    } finally {
      historyRunningRef.current = false;
      dispatch({ kind: "history/end" });
      flushPendingHistory();
      if (succeeded) {
        await refreshGraph();
      }
    }
  }, [fail, flushPendingHistory, refreshGraph]);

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
      // Transform results change the graph outside operation history.
      historyEpochRef.current += 1;
      historyRemapsRef.current = { entities: new Map(), edges: new Map() };
      deletedEntityEdgesRef.current = new Map();
      pendingHistoryRef.current = [];
      dispatch({ kind: "history/reset" });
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

  const toggleLogs = useCallback(() => {
    dispatch({ kind: "logs/toggle" });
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
      renameEntity,
      deleteEntity,
      addEdge,
      deleteEdge,
      undo,
      redo,
      loadPlugins,
      refreshPlugins,
      refreshSettings,
      putSetting,
      deleteSetting,
      startTransform,
      setLayout,
      toggleLogs,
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
      redo,
      refreshGraph,
      refreshHealth,
      refreshInvestigations,
      refreshPlugins,
      refreshSettings,
      renameEntity,
      renameInvestigation,
      select,
      setFilter,
      setLayout,
      startTransform,
      toggleLogs,
      undo,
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
