import { useState } from "react";
import { ApiError } from "../api/client";
import type { Entity, JsonProperties } from "../api/types";
import { Dialog } from "../app/Dialog";
import { useApp } from "../state/AppContext";
import type { UsernamePlatformSelection } from "../platforms";
import { UsernamePlatformPicker } from "./UsernamePlatformPicker";

export type EntityEditorTarget =
  | { mode: "create"; typeId: string; position?: { x: number; y: number } }
  | { mode: "rename"; entity: Entity };

export type EntityEditorDialogProps = {
  target: EntityEditorTarget;
  onClose(): void;
  onCreated(entity: Entity): void;
  onRenamed?(entity: Entity): void;
};

/** Analyst properties a username carries with its platform identity. */
function platformProperties(platform: UsernamePlatformSelection | null): JsonProperties {
  if (platform === null) {
    return {};
  }
  const properties: JsonProperties = { platform: platform.platform };
  if (platform.profileUrl !== null) {
    properties.profile_url = platform.profileUrl;
  }
  return properties;
}

function failureMessage(cause: unknown): string {
  if (cause instanceof ApiError) {
    return cause.message;
  }
  return cause instanceof Error ? cause.message : String(cause);
}

/** Focus target for when the dialog closes: the opener, else the graph surface. */
function focusAfterClose(opener: HTMLElement | null): void {
  const target =
    opener !== null && opener.isConnected
      ? opener
      : document.querySelector<HTMLElement>(".graph-canvas__surface");
  target?.focus();
}

/**
 * Create or rename one entity.
 *
 * The dialog owns the write so a dropped entity and a keyboard-added entity
 * travel the same path, platform properties included.
 */
export function EntityEditorDialog({
  target,
  onClose,
  onCreated,
  onRenamed,
}: EntityEditorDialogProps): React.ReactElement {
  const { state, commands } = useApp();
  const typeId = target.mode === "create" ? target.typeId : target.entity.type;
  const type = state.entityTypes.find((item) => item.type_id === typeId);
  const [value, setValue] = useState(target.mode === "rename" ? target.entity.value : "");
  const [platform, setPlatform] = useState<UsernamePlatformSelection | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [opener] = useState<HTMLElement | null>(() => {
    if (typeof document === "undefined") {
      return null;
    }
    const active = document.activeElement;
    return active instanceof HTMLElement && active !== document.body ? active : null;
  });

  const showPlatform = target.mode === "create" && typeId === "username";

  const close = (): void => {
    focusAfterClose(opener);
    onClose();
  };

  const submit = async (event: React.FormEvent): Promise<void> => {
    event.preventDefault();
    const trimmed = value.trim();
    if (trimmed === "") {
      setError("Value must not be empty.");
      return;
    }
    const investigationId = state.activeInvestigationId;
    if (investigationId === null) {
      setError("Open an investigation before editing entities.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      if (target.mode === "create") {
        const entity = await commands.addEntity(
          target.typeId,
          trimmed,
          platformProperties(platform),
        );
        if (entity === undefined) {
          setError("Adding the entity failed.");
          return;
        }
        focusAfterClose(opener);
        onCreated(entity);
        return;
      }
      const entity = await commands.renameEntity(target.entity.id, trimmed);
      if (entity === undefined) {
        setError("Renaming the entity failed.");
        return;
      }
      focusAfterClose(opener);
      onRenamed?.(entity);
    } catch (cause) {
      setError(failureMessage(cause));
    } finally {
      setSaving(false);
    }
  };

  const title = target.mode === "create" ? "Add entity" : "Rename entity";

  return (
    <Dialog
      title={title}
      onClose={close}
      banner={
        error === null ? null : (
          <p className="dialog__error" role="alert">
            {error}
          </p>
        )
      }
      footer={
        <>
          <button type="button" className="button" onClick={close} disabled={saving}>
            Cancel
          </button>
          <button type="submit" form="entity-editor-form" className="button" disabled={saving}>
            {saving ? "Saving" : target.mode === "create" ? "Add entity" : "Rename"}
          </button>
        </>
      }
    >
      <form
        id="entity-editor-form"
        className="entity-editor"
        onSubmit={(event) => {
          void submit(event);
        }}
      >
        <p className="entity-editor__type">{type?.label ?? typeId}</p>
        <label className="field">
          Value
          <input
            type="text"
            value={value}
            onChange={(event) => setValue(event.target.value)}
            autoComplete="off"
            autoFocus
          />
        </label>
        {showPlatform ? (
          <UsernamePlatformPicker
            value={platform}
            onChange={(selection) => setPlatform(selection)}
          />
        ) : null}
      </form>
    </Dialog>
  );
}
