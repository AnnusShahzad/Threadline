import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  type ReactNode,
} from "react";
import { fetchHealth } from "../api/health";
import {
  appReducer,
  initialState,
  type AppAction,
  type AppState,
  type LayoutName,
  type LogEntry,
  type PanelName,
} from "./appState";

/** Commands the shell, menus, and panels invoke. */
export type AppCommands = {
  refreshHealth(): Promise<void>;
  setLayout(layout: LayoutName): void;
  togglePanel(panel: PanelName): void;
  select(entityIds: string[], edgeIds: string[]): void;
  clearLogs(): void;
  log(entry: Omit<LogEntry, "id" | "at">): void;
};

type AppContextValue = {
  state: AppState;
  dispatch: React.Dispatch<AppAction>;
  commands: AppCommands;
};

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: ReactNode }): ReactNode {
  const [state, dispatch] = useReducer(appReducer, initialState);

  const log = useCallback((entry: Omit<LogEntry, "id" | "at">) => {
    dispatch({ kind: "log/append", entry });
  }, []);

  const refreshHealth = useCallback(async () => {
    try {
      const health = await fetchHealth();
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

  const setLayout = useCallback((layout: LayoutName) => {
    dispatch({ kind: "layout/set", layout });
  }, []);

  const togglePanel = useCallback((panel: PanelName) => {
    dispatch({ kind: "panel/toggle", panel });
  }, []);

  const select = useCallback((entityIds: string[], edgeIds: string[]) => {
    dispatch({ kind: "selection/set", entityIds, edgeIds });
  }, []);

  const clearLogs = useCallback(() => {
    dispatch({ kind: "log/clear" });
  }, []);

  const commands = useMemo<AppCommands>(
    () => ({ refreshHealth, setLayout, togglePanel, select, clearLogs, log }),
    [clearLogs, log, refreshHealth, select, setLayout, togglePanel],
  );

  useEffect(() => {
    void refreshHealth();
  }, [refreshHealth]);

  const value = useMemo(() => ({ state, dispatch, commands }), [state, commands]);
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppContextValue {
  const value = useContext(AppContext);
  if (value === null) {
    throw new Error("useApp must be used inside AppProvider");
  }
  return value;
}
