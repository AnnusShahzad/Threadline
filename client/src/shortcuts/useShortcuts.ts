import { useCallback, useEffect, useRef, useState } from "react";
import { defaultShortcutMap } from "./defaults.ts";
import { decideShortcutEvent } from "./keys.ts";
import { loadShortcuts, resetShortcuts, saveShortcuts } from "./storage.ts";
import type { ShortcutCommand, ShortcutKeyEvent, ShortcutMap } from "./types.ts";

export type ShortcutHandlers = Partial<Record<ShortcutCommand, () => void>>;

/**
 * Applies one key event: browser defaults stop before the app handler runs,
 * and typing targets never trigger app commands.
 */
export function handleShortcutEvent(
  event: ShortcutKeyEvent & { preventDefault(): void },
  bindings: ShortcutMap,
  handlers: ShortcutHandlers,
): void {
  const decision = decideShortcutEvent(event, bindings);
  if (decision.preventDefault) {
    event.preventDefault();
  }
  if (!decision.runCommand || decision.command === null) {
    return;
  }
  const handler = handlers[decision.command];
  if (handler === undefined) {
    return;
  }
  handler();
}

/**
 * Runs bound commands from a global keydown listener. Typing targets and open
 * dialogs keep their native behavior, and browser defaults stop before a
 * command runs.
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
      handleShortcutEvent(event, bindingsRef.current, handlersRef.current);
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
