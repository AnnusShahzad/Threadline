import { useEffect, useId, useState } from "react";
import { Dialog } from "./Dialog";
import { COMMAND_LABELS, SHORTCUT_COMMANDS, defaultShortcutMap } from "../shortcuts/defaults";
import {
  bindingFromEvent,
  findConflict,
  formatBinding,
  isModifierKey,
  normalizeKey,
} from "../shortcuts/keys";
import type { ShortcutCommand, ShortcutMap } from "../shortcuts/types";
import "../styles/shortcuts.css";

export type ShortcutSettingsDialogProps = {
  /** Saved bindings shown when the dialog opens. */
  bindings: ShortcutMap;
  /** Receives the edited map; the caller persists it. */
  onSave(bindings: ShortcutMap): void;
  onClose(): void;
};

type ConflictMap = Partial<Record<ShortcutCommand, string>>;

/** Editor for analyst shortcuts: record a combination, reject conflicts, save. */
export function ShortcutSettingsDialog({
  bindings,
  onSave,
  onClose,
}: ShortcutSettingsDialogProps): React.ReactElement {
  const [draft, setDraft] = useState<ShortcutMap>(() => {
    const defaults = defaultShortcutMap();
    const copy = {} as ShortcutMap;
    for (const command of SHORTCUT_COMMANDS) {
      const binding = bindings[command];
      copy[command] = binding === undefined ? defaults[command] : { ...binding };
    }
    return copy;
  });
  const [recording, setRecording] = useState<ShortcutCommand | null>(null);
  const [conflicts, setConflicts] = useState<ConflictMap>({});
  const [status, setStatus] = useState("");
  const hintId = useId();
  const [returnFocusTarget] = useState<HTMLElement | null>(() => {
    if (typeof document === "undefined" || !(document.activeElement instanceof HTMLElement)) {
      return null;
    }
    return document.activeElement;
  });

  useEffect(() => {
    if (recording === null) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent): void => {
      event.preventDefault();
      event.stopPropagation();
      const token = normalizeKey(event.key, event.code);
      if (token === "escape") {
        setRecording(null);
        setStatus(`Recording cancelled for ${COMMAND_LABELS[recording]}.`);
        return;
      }
      if (isModifierKey(token)) {
        return;
      }
      const candidate = bindingFromEvent(event, recording);
      const conflicting = findConflict(candidate, draft, recording);
      if (conflicting !== null) {
        setConflicts((current) => ({
          ...current,
          [recording]: `Already used by ${COMMAND_LABELS[conflicting]}.`,
        }));
        setStatus(
          `${formatBinding(candidate)} conflicts with ${COMMAND_LABELS[conflicting]}. Binding not changed.`,
        );
        return;
      }
      setDraft((current) => ({ ...current, [recording]: candidate }));
      setConflicts((current) => {
        const next = { ...current };
        delete next[recording];
        return next;
      });
      setRecording(null);
      setStatus(`${COMMAND_LABELS[recording]} set to ${formatBinding(candidate)}.`);
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [draft, recording]);

  const resetToDefaults = (): void => {
    setDraft(defaultShortcutMap());
    setConflicts({});
    setStatus("Defaults loaded. Save to apply.");
  };

  /** Closes the dialog and returns focus to the control that opened it. */
  const close = (): void => {
    onClose();
    if (returnFocusTarget !== null && returnFocusTarget.isConnected) {
      returnFocusTarget.focus();
    }
  };

  const save = (): void => {
    onSave(draft);
    close();
  };

  return (
    <Dialog
      title="Keyboard shortcuts"
      onClose={close}
      footer={
        <>
          <button type="button" className="button" onClick={resetToDefaults}>
            Reset to defaults
          </button>
          <button type="button" className="button" onClick={close}>
            Cancel
          </button>
          <button type="button" className="button" onClick={save}>
            Save
          </button>
        </>
      }
    >
      <div className="shortcut-settings">
        <p className="shortcut-settings__hint" id={hintId}>
          Select a shortcut, then press the key combination. Escape cancels recording.
        </p>
        <ul className="shortcut-settings__list" aria-describedby={hintId}>
          {SHORTCUT_COMMANDS.map((command) => {
            const binding = draft[command];
            const conflict = conflicts[command];
            const isRecording = recording === command;
            const errorId = `${hintId}-${command}`;
            return (
              <li className="shortcut-settings__row" key={command}>
                <span className="shortcut-settings__command">{COMMAND_LABELS[command]}</span>
                <button
                  type="button"
                  className="shortcut-settings__binding"
                  data-recording={isRecording ? "true" : undefined}
                  aria-describedby={conflict === undefined ? undefined : errorId}
                  aria-label={
                    isRecording
                      ? `Press keys… Recording shortcut for ${COMMAND_LABELS[command]}. Press the key combination, or Escape to cancel.`
                      : `${COMMAND_LABELS[command]} shortcut: ${formatBinding(binding)}. Activate to record a new shortcut.`
                  }
                  onClick={() => {
                    setRecording(isRecording ? null : command);
                    setStatus(
                      isRecording
                        ? ""
                        : `Recording shortcut for ${COMMAND_LABELS[command]}. Press the key combination, or Escape to cancel.`,
                    );
                  }}
                >
                  {isRecording ? "Press keys…" : formatBinding(binding)}
                </button>
                {conflict === undefined ? null : (
                  <p className="shortcut-settings__error" role="alert" id={errorId}>
                    {conflict}
                  </p>
                )}
              </li>
            );
          })}
        </ul>
        <p className="shortcut-settings__status" role="status">
          {status}
        </p>
      </div>
    </Dialog>
  );
}
