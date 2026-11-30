import type { ShortcutBinding, ShortcutCommand, ShortcutMap } from "./types";

export const SHORTCUT_COMMANDS: readonly ShortcutCommand[] = [
  "newInvestigation",
  "openInvestigation",
  "addEntity",
  "addLink",
  "deleteSelection",
  "runTransform",
  "openFilters",
  "toggleLogs",
  "toggleLeftPane",
  "toggleRightPane",
  "openSettings",
  "layoutGrid",
  "layoutConcentric",
  "layoutBreadthfirst",
  "undo",
  "redo",
];

export const COMMAND_LABELS: Record<ShortcutCommand, string> = {
  newInvestigation: "New investigation",
  openInvestigation: "Open investigation",
  addEntity: "Add entity",
  addLink: "Add link",
  deleteSelection: "Delete selection",
  runTransform: "Run transform",
  openFilters: "Open filters",
  toggleLogs: "Toggle logs",
  toggleLeftPane: "Toggle left panel",
  toggleRightPane: "Toggle right panel",
  openSettings: "Open settings",
  layoutGrid: "Grid layout",
  layoutConcentric: "Concentric layout",
  layoutBreadthfirst: "Breadth-first layout",
  undo: "Undo",
  redo: "Redo",
};

function binding(
  command: ShortcutCommand,
  key: string,
  ctrlOrMeta = false,
  shift = false,
  alt = false,
): ShortcutBinding {
  return { command, key, ctrlOrMeta, shift, alt };
}

export const DEFAULT_SHORTCUTS: ShortcutMap = {
  newInvestigation: binding("newInvestigation", "n", true),
  openInvestigation: binding("openInvestigation", "o", true),
  addEntity: binding("addEntity", "a", true, true),
  addLink: binding("addLink", "l", true),
  deleteSelection: binding("deleteSelection", "delete"),
  runTransform: binding("runTransform", "enter", true),
  openFilters: binding("openFilters", "f", true),
  toggleLogs: binding("toggleLogs", "j", true),
  toggleLeftPane: binding("toggleLeftPane", "b", true),
  toggleRightPane: binding("toggleRightPane", "i", true),
  openSettings: binding("openSettings", ",", true),
  layoutGrid: binding("layoutGrid", "1", true),
  layoutConcentric: binding("layoutConcentric", "2", true),
  layoutBreadthfirst: binding("layoutBreadthfirst", "3", true),
  undo: binding("undo", "z", true),
  redo: binding("redo", "y", true),
};

/** Fresh copy so callers can mutate a map without changing the defaults. */
export function defaultShortcutMap(): ShortcutMap {
  const map = {} as ShortcutMap;
  for (const command of SHORTCUT_COMMANDS) {
    map[command] = { ...DEFAULT_SHORTCUTS[command] };
  }
  return map;
}
