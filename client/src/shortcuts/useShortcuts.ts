import { useCallback, useEffect, useRef, useState } from "react";
import { defaultShortcutMap } from "./defaults";
import { matchCommand, shouldIgnoreShortcutEvent } from "./keys";
import { loadShortcuts, resetShortcuts, saveShortcuts } from "./storage";
import type { ShortcutCommand, ShortcutMap } from "./types";

export type ShortcutHandlers = Partial<Record<ShortcutCommand, () => void>>;

/**
 * Runs bound commands from a global keydown listener. Typing targets are
 * ignored except for Escape, and browser defaults stay unless a command runs.
 */
export function useShortcuts(
  bindings: ShortcutMap,
  handlers: ShortcutHandlers,
  enabled = true,
): void {
  const bindingsRef = useRef(bindings);
  const handlersRef = useRef(handlers);
  bindingsRef.current = bindings;
  handlersRef.current = handlers;

  useEffect(() => {
    if (!enabled) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent): void => {
      if (shouldIgnoreShortcutEvent(event)) {
        return;
      }
      const command = matchCommand(event, bindingsRef.current);
      if (command === null) {
        return;
      }
      const handler = handlersRef.current[command];
      if (handler === undefined) {
        return;
      }
      event.preventDefault();
      handler();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [enabled]);
}

export type ShortcutBindingsState = {
  bindings: ShortcutMap;
  /** Applies and persists the map; returns false when storage refused the write. */
  setBindings(next: ShortcutMap): boolean;
  resetBindings(): void;
};

/** Loads saved shortcuts and keeps local storage in sync with state. */
export function useShortcutBindings(): ShortcutBindingsState {
  const [bindings, setBindingsState] = useState<ShortcutMap>(() =>
    loadShortcuts(defaultShortcutMap()),
  );

  const setBindings = useCallback((next: ShortcutMap): boolean => {
    const saved = saveShortcuts(next);
    setBindingsState(next);
    return saved;
  }, []);

  const resetBindings = useCallback((): void => {
    resetShortcuts();
    setBindingsState(defaultShortcutMap());
  }, []);

  return { bindings, setBindings, resetBindings };
}
