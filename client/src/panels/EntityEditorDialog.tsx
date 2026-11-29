import { useState } from "react";
import { ApiError, addEntity, renameEntity } from "../api/client";
import type { Entity, JsonProperties } from "../api/types";
import { Dialog } from "../app/Dialog";
import { useApp } from "../state/AppContext";
import type { UsernamePlatformSelection } from "../platforms";
import "../styles/entityEditor.css";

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
  if (platform === null || platform.platform.trim() === "") {
    return {};
  }
  const properties: JsonProperties = { platform: platform.platform.trim() };
  const profileUrl = platform.profileUrl?.trim() ?? "";
  if (profileUrl !== "") {
    properties.profile_url = profileUrl;
  }
  return properties;
}

function failureMessage(cause: unknown): string {
  if (cause instanceof ApiError) {
    return cause.message;
  }
  return cause instanceof Error ? cause.message : String(cause);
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
  const { state } = useApp();
  const typeId = target.mode === "create" ? target.typeId : target.entity.type;
  const type = state.entityTypes.find((item) => item.type_id === typeId);
  const [value, setValue] = useState(target.mode === "rename" ? target.entity.value : "");
  const [platform, setPlatform] = useState<UsernamePlatformSelection | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const showPlatform = target.mode === "create" && typeId === "username";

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
        const entity = await addEntity(investigationId, {
          type: target.typeId,
          value: trimmed,
          properties: platformProperties(platform),
        });
        onCreated(entity);
        return;
      }
      onRenamed?.(await renameEntity(target.entity.id, trimmed));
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
      onClose={onClose}
      banner={
        error === null ? null : (
          <p className="dialog__error" role="alert">
            {error}
          </p>
        )
      }
      footer={
        <>
          <button type="button" className="button" onClick={onClose} disabled={saving}>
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
          <fieldset className="entity-editor__platform">
            <legend>Platform identity</legend>
            <label className="field">
              Platform
              <input
                type="text"
                value={platform?.platform ?? ""}
                placeholder="github"
                autoComplete="off"
                onChange={(event) =>
                  setPlatform({
                    platform: event.target.value,
                    profileUrl: platform?.profileUrl ?? "",
                  })
                }
              />
            </label>
            <label className="field">
              Profile URL
              <input
                type="url"
                value={platform?.profileUrl ?? ""}
                placeholder="https://github.com/handle"
                autoComplete="off"
                onChange={(event) =>
                  setPlatform({
                    platform: platform?.platform ?? "",
                    profileUrl: event.target.value,
                  })
                }
              />
            </label>
          </fieldset>
        ) : null}
      </form>
    </Dialog>
  );
}
