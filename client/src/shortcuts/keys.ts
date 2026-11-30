import type {
  ShortcutBinding,
  ShortcutCommand,
  ShortcutKeyEvent,
  ShortcutMap,
  ShortcutPlatform,
} from "./types";

export type ShortcutCombination = {
  key: string;
  ctrlOrMeta: boolean;
  shift: boolean;
  alt: boolean;
};

const NAMED_KEYS: Record<string, string> = {
  escape: "escape",
  esc: "escape",
  enter: "enter",
  return: "enter",
  tab: "tab",
  backspace: "backspace",
  delete: "delete",
  del: "delete",
  insert: "insert",
  home: "home",
  end: "end",
  pageup: "pageup",
  pagedown: "pagedown",
  arrowup: "arrowup",
  arrowdown: "arrowdown",
  arrowleft: "arrowleft",
  arrowright: "arrowright",
  up: "arrowup",
  down: "arrowdown",
  left: "arrowleft",
  right: "arrowright",
  space: "space",
  spacebar: "space",
  capslock: "capslock",
};

const CODE_TOKENS: Record<string, string> = {
  Space: "space",
  Enter: "enter",
  NumpadEnter: "enter",
  Escape: "escape",
  Tab: "tab",
  Backspace: "backspace",
  Delete: "delete",
  Insert: "insert",
  Home: "home",
  End: "end",
  PageUp: "pageup",
  PageDown: "pagedown",
  ArrowUp: "arrowup",
  ArrowDown: "arrowdown",
  ArrowLeft: "arrowleft",
  ArrowRight: "arrowright",
  Comma: ",",
  Period: ".",
  Slash: "/",
  Semicolon: ";",
  Quote: "'",
  Backquote: "`",
  BracketLeft: "[",
  BracketRight: "]",
  Backslash: "\\",
  Minus: "-",
  Equal: "=",
  CapsLock: "capslock",
};

const MODIFIER_KEYS = new Set([
  "control",
  "meta",
  "alt",
  "shift",
  "altgraph",
  "capslock",
  "os",
]);

const KEY_DISPLAY: Record<string, string> = {
  escape: "Escape",
  enter: "Enter",
  tab: "Tab",
  backspace: "Backspace",
  delete: "Delete",
  insert: "Insert",
  home: "Home",
  end: "End",
  pageup: "PageUp",
  pagedown: "PageDown",
  arrowup: "ArrowUp",
  arrowdown: "ArrowDown",
  arrowleft: "ArrowLeft",
  arrowright: "ArrowRight",
  space: "Space",
  capslock: "CapsLock",
};

/** Physical key fallback for layouts and IMEs that report no logical character. */
export function codeToToken(code: string | undefined): string | null {
  if (code === undefined || code === "") {
    return null;
  }
  const direct = CODE_TOKENS[code];
  if (direct !== undefined) {
    return direct;
  }
  const letter = /^Key([A-Z])$/.exec(code);
  if (letter !== null) {
    return (letter[1] ?? "").toLowerCase();
  }
  const digit = /^(?:Digit|Numpad)([0-9])$/.exec(code);
  if (digit !== null) {
    return digit[1] ?? "";
  }
  return null;
}

/**
 * Canonical key token. Logical keys win so a binding follows the printed key
 * on any layout; physical codes only back up keys that report no character.
 */
export function normalizeKey(key: string, code?: string): string {
  if (key === " " || key === "Spacebar") {
    return "space";
  }
  if (key === "") {
    return codeToToken(code) ?? "";
  }
  const lower = key.toLowerCase();
  if (lower === "unidentified" || lower === "dead") {
    return codeToToken(code) ?? lower;
  }
  const named = NAMED_KEYS[lower];
  if (named !== undefined) {
    return named;
  }
  if (/^f([1-9]|1[0-2])$/.test(lower)) {
    return lower;
  }
  return lower;
}

export function isModifierKey(token: string): boolean {
  return MODIFIER_KEYS.has(normalizeKey(token));
}

/** Stable identity of a key combination, used for conflict comparison. */
export function combinationKey(binding: ShortcutCombination): string {
  return [
    binding.ctrlOrMeta ? "mod" : "nomod",
    binding.shift ? "shift" : "noshift",
    binding.alt ? "alt" : "noalt",
    normalizeKey(binding.key),
  ].join("+");
}

export function bindingFromEvent(
  event: ShortcutKeyEvent,
  command: ShortcutCommand,
): ShortcutBinding {
  return {
    command,
    key: normalizeKey(event.key, event.code),
    ctrlOrMeta: event.ctrlKey || event.metaKey,
    shift: event.shiftKey,
    alt: event.altKey,
  };
}

export function matchBinding(event: ShortcutKeyEvent, binding: ShortcutBinding): boolean {
  if (binding.ctrlOrMeta !== (event.ctrlKey || event.metaKey)) {
    return false;
  }
  if (binding.shift !== event.shiftKey) {
    return false;
  }
  if (binding.alt !== event.altKey) {
    return false;
  }
  return normalizeKey(event.key, event.code) === normalizeKey(binding.key);
}

/** First command whose binding matches the event, in map order. */
export function matchCommand(event: ShortcutKeyEvent, map: ShortcutMap): ShortcutCommand | null {
  for (const [command, binding] of Object.entries(map) as [ShortcutCommand, ShortcutBinding][]) {
    if (matchBinding(event, binding)) {
      return command;
    }
  }
  return null;
}

/** Command already using the candidate combination, or null when free. */
export function findConflict(
  candidate: ShortcutCombination,
  map: ShortcutMap,
  ignoreCommand?: ShortcutCommand,
): ShortcutCommand | null {
  const wanted = combinationKey(candidate);
  for (const [command, binding] of Object.entries(map) as [ShortcutCommand, ShortcutBinding][]) {
    if (command === ignoreCommand) {
      continue;
    }
    if (combinationKey(binding) === wanted) {
      return command;
    }
  }
  return null;
}

/** Duck-typed so the check works without a DOM. */
export function isEditableTarget(target: EventTarget | null): boolean {
  if (target === null || typeof target !== "object") {
    return false;
  }
  const element = target as {
    tagName?: unknown;
    isContentEditable?: unknown;
    getAttribute?: (name: string) => string | null;
  };
  const tag = typeof element.tagName === "string" ? element.tagName.toLowerCase() : "";
  if (tag === "input" || tag === "textarea") {
    return true;
  }
  if (element.isContentEditable === true) {
    return true;
  }
  const editable =
    typeof element.getAttribute === "function" ? element.getAttribute("contenteditable") : null;
  return editable !== null && editable !== "false";
}

/** Duck-typed so the check works without a DOM. */
export function isDialogTarget(target: EventTarget | null): boolean {
  if (target === null || typeof target !== "object") {
    return false;
  }
  const element = target as { closest?: (selector: string) => Element | null };
  if (typeof element.closest !== "function") {
    return false;
  }
  const dialog = element.closest('[role="dialog"]');
  return dialog !== null && dialog !== undefined;
}

/**
 * True when the target's document holds an open dialog.
 *
 * Focus can sit on body or static text while a modal is open, so the dialog
 * lookup goes through the owner document, not the target's ancestry.
 */
function hasOpenDialog(target: EventTarget | null): boolean {
  if (target === null || typeof target !== "object") {
    return false;
  }
  const element = target as {
    ownerDocument?: { querySelector?: (selector: string) => unknown } | null;
    querySelector?: (selector: string) => unknown;
  };
  // A document target has no owner document; it queries itself.
  const scope =
    element.ownerDocument !== null && element.ownerDocument !== undefined
      ? element.ownerDocument
      : element;
  if (typeof scope.querySelector !== "function") {
    return false;
  }
  const dialog = scope.querySelector('[role="dialog"]');
  return dialog !== null && dialog !== undefined;
}

export type ShortcutEventDecision = {
  command: ShortcutCommand | null;
  preventDefault: boolean;
  runCommand: boolean;
};

/**
 * Resolves a key event into app intent. Editable targets keep native text
 * editing, open dialogs keep their own keys, and browser-reserved chords must
 * not open browser UI either.
 */
export function decideShortcutEvent(
  event: ShortcutKeyEvent,
  bindings: ShortcutMap,
): ShortcutEventDecision {
  const command = matchCommand(event, bindings);
  if (command === null) {
    return { command: null, preventDefault: false, runCommand: false };
  }
  const target = event.target ?? null;
  if (isDialogTarget(target) || hasOpenDialog(target)) {
    return { command, preventDefault: false, runCommand: false };
  }
  if (!isEditableTarget(target)) {
    return { command, preventDefault: true, runCommand: true };
  }
  const nativeTextChord =
    (event.ctrlKey || event.metaKey) &&
    !event.altKey &&
    normalizeKey(event.key, event.code) === "z";
  if (nativeTextChord) {
    return { command, preventDefault: false, runCommand: false };
  }
  const binding = bindings[command];
  const modifierBased = binding.ctrlOrMeta || binding.shift || binding.alt;
  return { command, preventDefault: modifierBased, runCommand: false };
}

export function displayKey(key: string): string {
  const token = normalizeKey(key);
  const named = KEY_DISPLAY[token];
  if (named !== undefined) {
    return named;
  }
  if (/^f([1-9]|1[0-2])$/.test(token)) {
    return token.toUpperCase();
  }
  if (token.length === 1) {
    return token.toUpperCase();
  }
  return token;
}

export function detectPlatform(): ShortcutPlatform {
  if (typeof navigator === "undefined") {
    return "other";
  }
  const agent = `${navigator.userAgent ?? ""} ${navigator.platform ?? ""}`.toLowerCase();
  return agent.includes("mac") ? "mac" : "other";
}

export function formatBinding(
  binding: ShortcutBinding,
  platform: ShortcutPlatform = detectPlatform(),
): string {
  const parts: string[] = [];
  if (binding.ctrlOrMeta) {
    parts.push(platform === "mac" ? "Cmd" : "Ctrl");
  }
  if (binding.shift) {
    parts.push("Shift");
  }
  if (binding.alt) {
    parts.push("Alt");
  }
  parts.push(displayKey(binding.key));
  return parts.join("+");
}

/** WAI-ARIA key token, for example "Control+Shift+A" or "Delete". */
export function ariaKeyShortcuts(
  binding: ShortcutBinding,
  platform: ShortcutPlatform = detectPlatform(),
): string {
  const parts: string[] = [];
  if (binding.ctrlOrMeta) {
    parts.push(platform === "mac" ? "Meta" : "Control");
  }
  if (binding.shift) {
    parts.push("Shift");
  }
  if (binding.alt) {
    parts.push("Alt");
  }
  parts.push(displayKey(binding.key));
  return parts.join("+");
}

const ARIA_MODIFIERS: Record<string, string> = {
  ctrl: "Control",
  control: "Control",
  cmd: "Meta",
  command: "Meta",
  "⌘": "Meta",
  alt: "Alt",
  option: "Alt",
  shift: "Shift",
};

/** Turns a visible hint such as "Cmd+Shift+P" into the ARIA key token form. */
export function ariaKeyShortcutsFromLabel(label: string): string {
  return label
    .split("+")
    .map((part) => {
      const token = part.trim();
      return ARIA_MODIFIERS[token.toLowerCase()] ?? token;
    })
    .join("+");
}
