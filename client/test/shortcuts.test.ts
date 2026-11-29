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
  findConflict,
  formatBinding,
  isEditableTarget,
  matchCommand,
  normalizeKey,
  shouldIgnoreShortcutEvent,
} from "../src/shortcuts/keys.ts";
import {
  SHORTCUT_STORAGE_KEY,
  loadShortcuts,
  resetShortcuts,
  saveShortcuts,
} from "../src/shortcuts/storage.ts";
import type { ShortcutKeyEvent, ShortcutMap } from "../src/shortcuts/types.ts";

class MemoryStorage {
  private readonly items = new Map<string, string>();

  getItem(key: string): string | null {
    return this.items.get(key) ?? null;
  }

  setItem(key: string, value: string): void {
    this.items.set(key, value);
  }

  removeItem(key: string): void {
    this.items.delete(key);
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

test("defaults cover every command", () => {
  assert.equal(SHORTCUT_COMMANDS.length, 14);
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
  assert.equal(matchCommand(keyEvent("z", { ctrlKey: true }), map), null);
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

test("shortcut events skip typing targets but keep Escape", () => {
  const input = { tagName: "INPUT" } as unknown as EventTarget;
  assert.equal(shouldIgnoreShortcutEvent(keyEvent("n", { ctrlKey: true, target: input })), true);
  assert.equal(shouldIgnoreShortcutEvent(keyEvent("Escape", { target: input })), false);
  assert.equal(shouldIgnoreShortcutEvent(keyEvent("n", { ctrlKey: true })), false);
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

test("reset removes stored overrides", () => {
  const storage = new MemoryStorage();
  saveShortcuts(defaultShortcutMap(), storage);
  resetShortcuts(storage);
  assert.equal(storage.getItem(SHORTCUT_STORAGE_KEY), null);
  assert.deepEqual(loadShortcuts(defaultShortcutMap(), storage), defaultShortcutMap());
});
