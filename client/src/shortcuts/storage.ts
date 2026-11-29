import type { ShortcutBinding, ShortcutCommand, ShortcutMap } from "./types";

export const SHORTCUT_STORAGE_KEY = "threadline.shortcuts.v1";
export const SHORTCUT_STORAGE_VERSION = 1;

export type ShortcutStorage = {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
};

/** Local storage when the browser exposes it; privacy modes can block access. */
export function getLocalStorage(): ShortcutStorage | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function parseBinding(entry: unknown, command: ShortcutCommand): ShortcutBinding | null {
  if (typeof entry !== "object" || entry === null) {
    return null;
  }
  const candidate = entry as {
    key?: unknown;
    ctrlOrMeta?: unknown;
    shift?: unknown;
    alt?: unknown;
  };
  if (
    typeof candidate.key !== "string" ||
    candidate.key === "" ||
    typeof candidate.ctrlOrMeta !== "boolean" ||
    typeof candidate.shift !== "boolean" ||
    typeof candidate.alt !== "boolean"
  ) {
    return null;
  }
  return {
    command,
    key: candidate.key,
    ctrlOrMeta: candidate.ctrlOrMeta,
    shift: candidate.shift,
    alt: candidate.alt,
  };
}

function readStoredMap(parsed: unknown, fallback: ShortcutMap): ShortcutMap {
  if (typeof parsed !== "object" || parsed === null) {
    return fallback;
  }
  const payload = parsed as { version?: unknown; bindings?: unknown };
  if (payload.version !== SHORTCUT_STORAGE_VERSION) {
    return fallback;
  }
  if (typeof payload.bindings !== "object" || payload.bindings === null) {
    return fallback;
  }
  const stored = payload.bindings as Record<string, unknown>;
  const map = { ...fallback };
  for (const command of Object.keys(fallback) as ShortcutCommand[]) {
    const binding = parseBinding(stored[command], command);
    if (binding !== null) {
      map[command] = binding;
    }
  }
  return map;
}

/**
 * Loads saved overrides over the given defaults. Unreadable, foreign, or
 * malformed data keeps the defaults, command by command.
 */
export function loadShortcuts(
  fallback: ShortcutMap,
  storage: ShortcutStorage | null = getLocalStorage(),
): ShortcutMap {
  if (storage === null) {
    return fallback;
  }
  let raw: string | null = null;
  try {
    raw = storage.getItem(SHORTCUT_STORAGE_KEY);
  } catch {
    return fallback;
  }
  if (raw === null) {
    return fallback;
  }
  let parsed: unknown = null;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return fallback;
  }
  return readStoredMap(parsed, fallback);
}

/** Persists overrides; returns false when storage is unavailable or full. */
export function saveShortcuts(
  map: ShortcutMap,
  storage: ShortcutStorage | null = getLocalStorage(),
): boolean {
  if (storage === null) {
    return false;
  }
  const bindings: Record<string, ShortcutBinding> = {};
  for (const [command, binding] of Object.entries(map) as [ShortcutCommand, ShortcutBinding][]) {
    bindings[command] = { ...binding, command };
  }
  const payload = { version: SHORTCUT_STORAGE_VERSION, bindings };
  try {
    storage.setItem(SHORTCUT_STORAGE_KEY, JSON.stringify(payload));
    return true;
  } catch {
    return false;
  }
}

/** Drops saved overrides so the defaults apply again. */
export function resetShortcuts(storage: ShortcutStorage | null = getLocalStorage()): void {
  if (storage === null) {
    return;
  }
  try {
    storage.removeItem(SHORTCUT_STORAGE_KEY);
  } catch {
    // Storage can refuse removal; defaults still apply for this session.
  }
}
