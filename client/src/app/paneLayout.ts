import { readPaneWidthTokens } from "./paneWidthTokens.ts";

export type PaneSide = "left" | "right";

export type PaneWidth = Record<PaneSide, number>;

/** Widths the analyst set; a missing side follows the responsive token. */
export type PaneWidthOverrides = Partial<Record<PaneSide, number>>;

export type PaneSectionId =
  | "investigations"
  | "entities"
  | "inspector"
  | "transforms"
  | "runs"
  | "results";

/** `true` means the section body is hidden. */
export type PaneSectionState = Record<PaneSectionId, boolean>;

/** `true` means the pane is visible. */
export type PaneVisibility = Record<PaneSide, boolean>;

export const PANE_WIDTHS_STORAGE_KEY = "threadline.paneWidths.v1";
export const PANE_SECTIONS_STORAGE_KEY = "threadline.paneSections.v1";
export const PANE_VISIBILITY_STORAGE_KEY = "threadline.paneVisibility.v1";

type PaneLimits = {
  min: number;
  default: number;
  max: number;
};

export const PANE_LIMITS: Record<PaneSide, PaneLimits> = {
  left: { min: 220, default: 264, max: 420 },
  right: { min: 280, default: 320, max: 520 },
};

export const DEFAULT_PANE_WIDTHS: PaneWidth = {
  left: PANE_LIMITS.left.default,
  right: PANE_LIMITS.right.default,
};

export const PANE_SECTION_IDS: readonly PaneSectionId[] = [
  "investigations",
  "entities",
  "inspector",
  "transforms",
  "runs",
  "results",
];

type StorageLike = {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
};

export function defaultPaneWidths(): PaneWidth {
  return { ...DEFAULT_PANE_WIDTHS };
}

/** Panel widths the stylesheet tokens define for this viewport. */
export function responsivePaneWidths(): PaneWidth {
  const tokens = readPaneWidthTokens();
  return {
    left: tokens.left ?? PANE_LIMITS.left.default,
    right: tokens.right ?? PANE_LIMITS.right.default,
  };
}

export function clampPaneWidth(side: PaneSide, width: number): number {
  const limits = (PANE_LIMITS as Record<string, PaneLimits | undefined>)[side];
  if (limits === undefined) {
    return DEFAULT_PANE_WIDTHS.left;
  }
  if (!Number.isFinite(width)) {
    return limits.default;
  }
  return Math.min(limits.max, Math.max(limits.min, Math.round(width)));
}

export function serializePaneWidths(widths: PaneWidthOverrides): string {
  const record: Record<string, number> = {};
  for (const side of ["left", "right"] as const) {
    const width = widths[side];
    if (width !== undefined) {
      record[side] = clampPaneWidth(side, width);
    }
  }
  return JSON.stringify(record);
}

export function parsePaneWidthOverrides(raw: string | null): PaneWidthOverrides {
  const overrides: PaneWidthOverrides = {};
  if (raw === null) {
    return overrides;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return overrides;
  }
  if (typeof parsed !== "object" || parsed === null) {
    return overrides;
  }
  const record = parsed as Record<string, unknown>;
  for (const side of ["left", "right"] as const) {
    const width = parseStoredWidth(record[side], side);
    if (width !== null) {
      overrides[side] = width;
    }
  }
  return overrides;
}

export function parsePaneWidths(
  raw: string | null,
  fallback: PaneWidth = defaultPaneWidths(),
): PaneWidth {
  const overrides = parsePaneWidthOverrides(raw);
  return {
    left: overrides.left ?? fallback.left,
    right: overrides.right ?? fallback.right,
  };
}

function parseStoredWidth(value: unknown, side: PaneSide): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return null;
  }
  const limits = PANE_LIMITS[side];
  if (value < limits.min || value > limits.max) {
    return null;
  }
  return Math.round(value);
}

export function defaultPaneSections(): PaneSectionState {
  return {
    investigations: false,
    entities: false,
    inspector: false,
    transforms: false,
    runs: false,
    results: false,
  };
}

/** Open one section body inside its pane. */
export function revealPaneSection(
  state: PaneSectionState,
  section: PaneSectionId,
): PaneSectionState {
  return { ...state, [section]: false };
}

export function serializePaneSections(state: PaneSectionState): string {
  return JSON.stringify(PANE_SECTION_IDS.filter((id) => state[id]));
}

export function parsePaneSections(raw: string | null): PaneSectionState {
  const state = defaultPaneSections();
  if (raw === null) {
    return state;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return state;
  }
  if (!Array.isArray(parsed)) {
    return state;
  }
  for (const entry of parsed) {
    if (typeof entry === "string" && isPaneSectionId(entry)) {
      state[entry] = true;
    }
  }
  return state;
}

function isPaneSectionId(value: string): value is PaneSectionId {
  return (PANE_SECTION_IDS as readonly string[]).includes(value);
}

export function defaultPaneVisibility(): PaneVisibility {
  return { left: true, right: true };
}

export function setPaneVisibility(
  state: PaneVisibility,
  side: PaneSide,
  visible: boolean,
): PaneVisibility {
  return { ...state, [side]: visible };
}

export function togglePaneVisibility(state: PaneVisibility, side: PaneSide): PaneVisibility {
  return setPaneVisibility(state, side, !state[side]);
}

export function serializePaneVisibility(state: PaneVisibility): string {
  return JSON.stringify({
    left: state.left !== false,
    right: state.right !== false,
  });
}

export function parsePaneVisibility(raw: string | null): PaneVisibility {
  const defaults = defaultPaneVisibility();
  if (raw === null) {
    return defaults;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return defaults;
  }
  if (typeof parsed !== "object" || parsed === null) {
    return defaults;
  }
  const record = parsed as Record<string, unknown>;
  const left = record.left;
  const right = record.right;
  if (
    (left !== undefined && typeof left !== "boolean") ||
    (right !== undefined && typeof right !== "boolean")
  ) {
    return defaults;
  }
  return {
    left: left ?? defaults.left,
    right: right ?? defaults.right,
  };
}

function browserStorage(): StorageLike | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    return window.localStorage;
  } catch {
    // Storage access can throw when the browser blocks it for this origin.
    return null;
  }
}

export function readPaneWidths(
  storage: StorageLike | null = browserStorage(),
  fallback: PaneWidth = responsivePaneWidths(),
): PaneWidth {
  if (storage === null) {
    return fallback;
  }
  try {
    return parsePaneWidths(storage.getItem(PANE_WIDTHS_STORAGE_KEY), fallback);
  } catch {
    return fallback;
  }
}

/** Stored widths the analyst set; a missing side follows the responsive token. */
export function readPaneWidthOverrides(
  storage: StorageLike | null = browserStorage(),
): PaneWidthOverrides {
  if (storage === null) {
    return {};
  }
  try {
    return parsePaneWidthOverrides(storage.getItem(PANE_WIDTHS_STORAGE_KEY));
  } catch {
    return {};
  }
}

export function writePaneWidths(
  widths: PaneWidthOverrides,
  storage: StorageLike | null = browserStorage(),
): void {
  if (storage === null) {
    return;
  }
  try {
    storage.setItem(PANE_WIDTHS_STORAGE_KEY, serializePaneWidths(widths));
  } catch {
    // Quota or blocked storage must not break the workspace.
  }
}

export function readPaneSections(storage: StorageLike | null = browserStorage()): PaneSectionState {
  if (storage === null) {
    return defaultPaneSections();
  }
  try {
    return parsePaneSections(storage.getItem(PANE_SECTIONS_STORAGE_KEY));
  } catch {
    return defaultPaneSections();
  }
}

export function writePaneSections(
  state: PaneSectionState,
  storage: StorageLike | null = browserStorage(),
): void {
  if (storage === null) {
    return;
  }
  try {
    storage.setItem(PANE_SECTIONS_STORAGE_KEY, serializePaneSections(state));
  } catch {
    // Quota or blocked storage must not break the workspace.
  }
}

export function readPaneVisibility(
  storage: StorageLike | null = browserStorage(),
): PaneVisibility {
  if (storage === null) {
    return defaultPaneVisibility();
  }
  try {
    return parsePaneVisibility(storage.getItem(PANE_VISIBILITY_STORAGE_KEY));
  } catch {
    return defaultPaneVisibility();
  }
}

export function writePaneVisibility(
  state: PaneVisibility,
  storage: StorageLike | null = browserStorage(),
): void {
  if (storage === null) {
    return;
  }
  try {
    storage.setItem(PANE_VISIBILITY_STORAGE_KEY, serializePaneVisibility(state));
  } catch {
    // Quota or blocked storage must not break the workspace.
  }
}
