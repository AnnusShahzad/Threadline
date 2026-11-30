export type ShortcutCommand =
  | "newInvestigation"
  | "openInvestigation"
  | "addEntity"
  | "addLink"
  | "deleteSelection"
  | "runTransform"
  | "openFilters"
  | "toggleLogs"
  | "toggleLeftPane"
  | "toggleRightPane"
  | "openSettings"
  | "layoutGrid"
  | "layoutConcentric"
  | "layoutBreadthfirst"
  | "undo"
  | "redo";

export type ShortcutBinding = {
  command: ShortcutCommand;
  key: string;
  ctrlOrMeta: boolean;
  shift: boolean;
  alt: boolean;
};

export type ShortcutMap = Record<ShortcutCommand, ShortcutBinding>;

/** Structural view of a keyboard event so matching stays testable without a DOM. */
export type ShortcutKeyEvent = {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  shiftKey: boolean;
  altKey: boolean;
  code?: string;
  target?: EventTarget | null;
};

export type ShortcutPlatform = "mac" | "other";
