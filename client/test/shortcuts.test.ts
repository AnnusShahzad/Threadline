import assert from "node:assert/strict";
import test from "node:test";
import {
  COMMAND_LABELS,
  DEFAULT_SHORTCUTS,
  SHORTCUT_COMMANDS,
  defaultShortcutMap,
} from "../src/shortcuts/defaults.ts";
import {
  ariaKeyShortcuts,
  ariaKeyShortcutsFromLabel,
  bindingFromEvent,
  decideShortcutEvent,
  findConflict,
  formatBinding,
  isDialogTarget,
  isEditableTarget,
  matchCommand,
  normalizeKey,
} from "../src/shortcuts/keys.ts";
import {
  SHORTCUT_STORAGE_KEY,
  loadShortcuts,
  saveShortcuts,
} from "../src/shortcuts/storage.ts";
import type { ShortcutCommand, ShortcutKeyEvent, ShortcutMap } from "../src/shortcuts/types.ts";
import { handleShortcutEvent } from "../src/shortcuts/useShortcuts.ts";

class MemoryStorage {
  private readonly items = new Map<string, string>();

  getItem(key: string): string | null {
    return this.items.get(key) ?? null;
  }

  setItem(key: string, value: string): void {
    this.items.set(key, value);
  }
}

function keyEvent(
  key: string,
  modifiers: Partial<Omit<ShortcutKeyEvent, "key">> = {},
): ShortcutKeyEvent {
  return {
    key,
    ctrlKey: false,
    metaKey: false,
    shiftKey: false,
    altKey: false,
    ...modifiers,
  };
}

const EDITABLE_TARGET = { tagName: "INPUT" } as unknown as EventTarget;

function editableEvent(
  key: string,
  modifiers: Partial<Omit<ShortcutKeyEvent, "key">> = {},
): ShortcutKeyEvent {
  return keyEvent(key, { ...modifiers, target: EDITABLE_TARGET });
}

function preventableEvent(
  event: ShortcutKeyEvent,
  calls: string[],
): ShortcutKeyEvent & { preventDefault(): void } {
  return { ...event, preventDefault: () => calls.push("preventDefault") };
}

test("defaults cover every command", () => {
  assert.equal(SHORTCUT_COMMANDS.length, 16);
  for (const command of SHORTCUT_COMMANDS) {
    assert.ok(DEFAULT_SHORTCUTS[command], `missing default for ${command}`);
    assert.equal(DEFAULT_SHORTCUTS[command].command, command);
    assert.notEqual(COMMAND_LABELS[command], "");
  }
});

test("default bindings match the documented table", () => {
  assert.deepEqual(DEFAULT_SHORTCUTS.newInvestigation, {
    command: "newInvestigation",
    key: "n",
    ctrlOrMeta: true,
    shift: false,
    alt: false,
  });
  assert.equal(DEFAULT_SHORTCUTS.addEntity.key, "a");
  assert.equal(DEFAULT_SHORTCUTS.addEntity.shift, true);
  assert.equal(DEFAULT_SHORTCUTS.deleteSelection.key, "delete");
  assert.equal(DEFAULT_SHORTCUTS.runTransform.key, "enter");
  assert.equal(DEFAULT_SHORTCUTS.openSettings.key, ",");
  assert.equal(DEFAULT_SHORTCUTS.layoutBreadthfirst.key, "3");
});

test("left and right panes bind to ctrl+b and ctrl+i", () => {
  assert.deepEqual(DEFAULT_SHORTCUTS.toggleLeftPane, {
    command: "toggleLeftPane",
    key: "b",
    ctrlOrMeta: true,
    shift: false,
    alt: false,
  });
  assert.deepEqual(DEFAULT_SHORTCUTS.toggleRightPane, {
    command: "toggleRightPane",
    key: "i",
    ctrlOrMeta: true,
    shift: false,
    alt: false,
  });
});

test("defaultShortcutMap returns independent copies", () => {
  const first = defaultShortcutMap();
  first.newInvestigation.key = "x";
  assert.equal(defaultShortcutMap().newInvestigation.key, "n");
});

test("normalizeKey produces stable tokens", () => {
  assert.equal(normalizeKey("A"), "a");
  assert.equal(normalizeKey("a"), "a");
  assert.equal(normalizeKey("Delete"), "delete");
  assert.equal(normalizeKey("Enter"), "enter");
  assert.equal(normalizeKey(" "), "space");
  assert.equal(normalizeKey("ArrowUp"), "arrowup");
  assert.equal(normalizeKey(","), ",");
  assert.equal(normalizeKey("F5"), "f5");
});

test("normalizeKey falls back to the physical key when no character is reported", () => {
  assert.equal(normalizeKey("Unidentified", "KeyA"), "a");
  assert.equal(normalizeKey("", "Digit1"), "1");
  assert.equal(normalizeKey("Dead", "Comma"), ",");
});

test("formatBinding renders modifiers and keys", () => {
  assert.equal(formatBinding(DEFAULT_SHORTCUTS.newInvestigation, "other"), "Ctrl+N");
  assert.equal(formatBinding(DEFAULT_SHORTCUTS.newInvestigation, "mac"), "Cmd+N");
  assert.equal(formatBinding(DEFAULT_SHORTCUTS.addEntity, "other"), "Ctrl+Shift+A");
  assert.equal(formatBinding(DEFAULT_SHORTCUTS.deleteSelection, "other"), "Delete");
  assert.equal(formatBinding(DEFAULT_SHORTCUTS.runTransform, "other"), "Ctrl+Enter");
  assert.equal(formatBinding(DEFAULT_SHORTCUTS.openSettings, "other"), "Ctrl+,");
});

test("ariaKeyShortcuts uses ARIA modifier tokens", () => {
  assert.equal(ariaKeyShortcuts(DEFAULT_SHORTCUTS.newInvestigation, "other"), "Control+N");
  assert.equal(ariaKeyShortcuts(DEFAULT_SHORTCUTS.newInvestigation, "mac"), "Meta+N");
  assert.equal(ariaKeyShortcuts(DEFAULT_SHORTCUTS.addEntity, "other"), "Control+Shift+A");
  assert.equal(ariaKeyShortcuts(DEFAULT_SHORTCUTS.deleteSelection, "other"), "Delete");
});

test("visible shortcut hints convert to ARIA key tokens", () => {
  assert.equal(ariaKeyShortcutsFromLabel("Ctrl+N"), "Control+N");
  assert.equal(ariaKeyShortcutsFromLabel("Cmd+Shift+P"), "Meta+Shift+P");
  assert.equal(ariaKeyShortcutsFromLabel("Delete"), "Delete");
  assert.equal(ariaKeyShortcutsFromLabel("Ctrl+,"), "Control+,");
});

test("bindingFromEvent captures modifiers and normalized key", () => {
  const binding = bindingFromEvent(keyEvent("A", { ctrlKey: true, shiftKey: true }), "addEntity");
  assert.deepEqual(binding, {
    command: "addEntity",
    key: "a",
    ctrlOrMeta: true,
    shift: true,
    alt: false,
  });
});

test("matchCommand resolves bound commands", () => {
  const map = defaultShortcutMap();
  assert.equal(matchCommand(keyEvent("n", { ctrlKey: true }), map), "newInvestigation");
  assert.equal(matchCommand(keyEvent("n", { metaKey: true }), map), "newInvestigation");
  assert.equal(matchCommand(keyEvent("a", { ctrlKey: true, shiftKey: true }), map), "addEntity");
  assert.equal(matchCommand(keyEvent("Delete"), map), "deleteSelection");
  assert.equal(matchCommand(keyEvent("Enter", { ctrlKey: true }), map), "runTransform");
});

test("matchCommand rejects different modifier combinations", () => {
  const map = defaultShortcutMap();
  assert.equal(matchCommand(keyEvent("n", { ctrlKey: true, shiftKey: true }), map), null);
  assert.equal(matchCommand(keyEvent("n", { ctrlKey: true, altKey: true }), map), null);
  assert.equal(matchCommand(keyEvent("n"), map), null);
  assert.equal(matchCommand(keyEvent("q", { ctrlKey: true }), map), null);
});

test("editable targets are ignored while typing", () => {
  assert.equal(isEditableTarget({ tagName: "INPUT" } as unknown as EventTarget), true);
  assert.equal(isEditableTarget({ tagName: "textarea" } as unknown as EventTarget), true);
  assert.equal(
    isEditableTarget({ tagName: "DIV", isContentEditable: true } as unknown as EventTarget),
    true,
  );
  assert.equal(isEditableTarget({ tagName: "DIV" } as unknown as EventTarget), false);
});

test("events inside a dialog never trigger global shortcuts", () => {
  const insideDialog = {
    closest: (selector: string) => (selector === '[role="dialog"]' ? {} : null),
  } as unknown as EventTarget;
  const outsideDialog = {
    closest: () => null,
  } as unknown as EventTarget;

  assert.equal(isDialogTarget(insideDialog), true);
  assert.equal(isDialogTarget(outsideDialog), false);
  assert.equal(isDialogTarget(null), false);
  assert.equal(isDialogTarget({} as unknown as EventTarget), false);

  const decision = decideShortcutEvent(
    keyEvent("n", { ctrlKey: true, target: insideDialog }),
    defaultShortcutMap(),
  );
  assert.equal(decision.command, "newInvestigation");
  assert.equal(decision.preventDefault, false);
  assert.equal(decision.runCommand, false);
});
test("an open dialog suppresses global commands even when focus sits outside it", () => {
  const outsideDialog = {
    closest: () => null,
    ownerDocument: {
      querySelector: (selector: string) => (selector === '[role="dialog"]' ? {} : null),
    },
  } as unknown as EventTarget;

  const decision = decideShortcutEvent(
    keyEvent("n", { ctrlKey: true, target: outsideDialog }),
    defaultShortcutMap(),
  );
  assert.equal(decision.command, "newInvestigation");
  assert.equal(decision.preventDefault, false);
  assert.equal(decision.runCommand, false);
});

test("no open dialog leaves global commands running", () => {
  const outsideDialog = {
    closest: () => null,
    ownerDocument: {
      querySelector: () => null,
    },
  } as unknown as EventTarget;

  const decision = decideShortcutEvent(
    keyEvent("n", { ctrlKey: true, target: outsideDialog }),
    defaultShortcutMap(),
  );
  assert.equal(decision.runCommand, true);
});

test("findConflict reports the command holding a combination", () => {
  const map = defaultShortcutMap();
  const candidate = { key: "n", ctrlOrMeta: true, shift: false, alt: false };
  assert.equal(findConflict(candidate, map), "newInvestigation");
  assert.equal(findConflict(candidate, map, "newInvestigation"), null);
  assert.equal(
    findConflict({ key: "n", ctrlOrMeta: true, shift: true, alt: false }, map),
    null,
  );
});

test("saved shortcuts survive a reload", () => {
  const storage = new MemoryStorage();
  const changed = defaultShortcutMap();
  changed.newInvestigation = {
    command: "newInvestigation",
    key: "k",
    ctrlOrMeta: true,
    shift: false,
    alt: false,
  };
  assert.equal(saveShortcuts(changed, storage), true);

  const raw = storage.getItem(SHORTCUT_STORAGE_KEY);
  assert.ok(raw !== null);
  assert.equal(JSON.parse(raw).version, 1);

  const loaded = loadShortcuts(defaultShortcutMap(), storage);
  assert.equal(loaded.newInvestigation.key, "k");
  assert.equal(loaded.openInvestigation.key, "o");
});

test("unreadable stored data falls back to defaults", () => {
  const storage = new MemoryStorage();
  storage.setItem(SHORTCUT_STORAGE_KEY, "{not json");
  assert.deepEqual(loadShortcuts(defaultShortcutMap(), storage), defaultShortcutMap());

  storage.setItem(SHORTCUT_STORAGE_KEY, JSON.stringify({ version: 2, bindings: {} }));
  assert.deepEqual(loadShortcuts(defaultShortcutMap(), storage), defaultShortcutMap());

  storage.setItem(SHORTCUT_STORAGE_KEY, JSON.stringify({ version: 1 }));
  assert.deepEqual(loadShortcuts(defaultShortcutMap(), storage), defaultShortcutMap());
});

test("invalid stored bindings fall back per command", () => {
  const storage = new MemoryStorage();
  storage.setItem(
    SHORTCUT_STORAGE_KEY,
    JSON.stringify({
      version: 1,
      bindings: {
        newInvestigation: { key: "k", ctrlOrMeta: true, shift: false, alt: false },
        openInvestigation: { key: 7, ctrlOrMeta: true, shift: false, alt: false },
      },
    }),
  );
  const loaded = loadShortcuts(defaultShortcutMap(), storage);
  assert.equal(loaded.newInvestigation.key, "k");
  assert.equal(loaded.openInvestigation.key, "o");
});

test("saved defaults replace earlier overrides", () => {
  const storage = new MemoryStorage();
  const changed = defaultShortcutMap();
  changed.newInvestigation = {
    command: "newInvestigation",
    key: "k",
    ctrlOrMeta: true,
    shift: false,
    alt: false,
  };
  saveShortcuts(changed, storage);
  saveShortcuts(defaultShortcutMap(), storage);

  const loaded = loadShortcuts(defaultShortcutMap(), storage);
  assert.equal(loaded.newInvestigation.key, "n");
});

test("undo and redo ship with history defaults", () => {
  assert.deepEqual(DEFAULT_SHORTCUTS.undo, {
    command: "undo",
    key: "z",
    ctrlOrMeta: true,
    shift: false,
    alt: false,
  });
  assert.deepEqual(DEFAULT_SHORTCUTS.redo, {
    command: "redo",
    key: "y",
    ctrlOrMeta: true,
    shift: false,
    alt: false,
  });
  assert.equal(COMMAND_LABELS.undo, "Undo");
  assert.equal(COMMAND_LABELS.redo, "Redo");
});

test("existing defaults stay unchanged", () => {
  const expected: Record<string, unknown> = {
    newInvestigation: {
      command: "newInvestigation",
      key: "n",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
    openInvestigation: {
      command: "openInvestigation",
      key: "o",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
    addEntity: {
      command: "addEntity",
      key: "a",
      ctrlOrMeta: true,
      shift: true,
      alt: false,
    },
    addLink: {
      command: "addLink",
      key: "l",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
    deleteSelection: {
      command: "deleteSelection",
      key: "delete",
      ctrlOrMeta: false,
      shift: false,
      alt: false,
    },
    runTransform: {
      command: "runTransform",
      key: "enter",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
    openFilters: {
      command: "openFilters",
      key: "f",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
    toggleLogs: {
      command: "toggleLogs",
      key: "j",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
    toggleLeftPane: {
      command: "toggleLeftPane",
      key: "b",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
    toggleRightPane: {
      command: "toggleRightPane",
      key: "i",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
    openSettings: {
      command: "openSettings",
      key: ",",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
    layoutGrid: {
      command: "layoutGrid",
      key: "1",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
    layoutConcentric: {
      command: "layoutConcentric",
      key: "2",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
    layoutBreadthfirst: {
      command: "layoutBreadthfirst",
      key: "3",
      ctrlOrMeta: true,
      shift: false,
      alt: false,
    },
  };
  for (const [command, binding] of Object.entries(expected)) {
    assert.deepEqual(DEFAULT_SHORTCUTS[command as ShortcutCommand], binding);
  }
});

test("unmatched events do nothing", () => {
  const decision = decideShortcutEvent(keyEvent("q", { ctrlKey: true }), defaultShortcutMap());
  assert.deepEqual(decision, { command: null, preventDefault: false, runCommand: false });
});

test("matched chords outside editable targets run commands", () => {
  const map = defaultShortcutMap();
  assert.deepEqual(decideShortcutEvent(keyEvent("z", { ctrlKey: true }), map), {
    command: "undo",
    preventDefault: true,
    runCommand: true,
  });
  assert.deepEqual(decideShortcutEvent(keyEvent("y", { metaKey: true }), map), {
    command: "redo",
    preventDefault: true,
    runCommand: true,
  });
});

test("editable targets keep native undo and redo", () => {
  const map = defaultShortcutMap();
  const undo = decideShortcutEvent(editableEvent("z", { ctrlKey: true }), map);
  assert.equal(undo.preventDefault, false);
  assert.equal(undo.runCommand, false);
  assert.deepEqual(decideShortcutEvent(editableEvent("z", { ctrlKey: true, shiftKey: true }), map), {
    command: null,
    preventDefault: false,
    runCommand: false,
  });
});

test("editable targets block browser history redo but never run app commands", () => {
  const decision = decideShortcutEvent(editableEvent("y", { ctrlKey: true }), defaultShortcutMap());
  assert.equal(decision.command, "redo");
  assert.equal(decision.preventDefault, true);
  assert.equal(decision.runCommand, false);
});

test("editable targets keep native delete", () => {
  const decision = decideShortcutEvent(editableEvent("Delete"), defaultShortcutMap());
  assert.equal(decision.preventDefault, false);
  assert.equal(decision.runCommand, false);
});

test("editable targets block browser-reserved chords", () => {
  const decision = decideShortcutEvent(editableEvent("n", { ctrlKey: true }), defaultShortcutMap());
  assert.equal(decision.command, "newInvestigation");
  assert.equal(decision.preventDefault, true);
  assert.equal(decision.runCommand, false);
});

test("editable targets keep native redo when undo is rebound to it", () => {
  const map = defaultShortcutMap();
  map.undo = { command: "undo", key: "z", ctrlOrMeta: true, shift: true, alt: false };
  const decision = decideShortcutEvent(editableEvent("z", { ctrlKey: true, shiftKey: true }), map);
  assert.equal(decision.command, "undo");
  assert.equal(decision.preventDefault, false);
  assert.equal(decision.runCommand, false);
});

test("matched chords prevent default before the handler runs", () => {
  const calls: string[] = [];
  const event = preventableEvent(keyEvent("z", { ctrlKey: true }), calls);
  handleShortcutEvent(event, defaultShortcutMap(), { undo: () => calls.push("undo") });
  assert.deepEqual(calls, ["preventDefault", "undo"]);
});

test("editable targets never run app commands", () => {
  const calls: string[] = [];
  const event = preventableEvent(editableEvent("z", { ctrlKey: true }), calls);
  handleShortcutEvent(event, defaultShortcutMap(), { undo: () => calls.push("undo") });
  assert.deepEqual(calls, []);
});
