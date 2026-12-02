import { useState } from "react";
import { ApiError } from "../api/client";
import type { Entity, JsonProperties, JsonValue } from "../api/types";
import { Dialog } from "../app/Dialog";
import { useApp } from "../state/AppContext";
import type { UsernamePlatformSelection } from "../platforms";
import { UsernamePlatformPicker } from "./UsernamePlatformPicker";

export type EntityEditorTarget =
  | { mode: "create"; typeId: string; position?: { x: number; y: number } }
  | { mode: "edit"; entity: Entity };

export type EntityEditorDialogProps = {
  target: EntityEditorTarget;
  onClose(): void;
  onCreated(entity: Entity): void;
  onUpdated?(entity: Entity): void;
};

type PropertyRow = { key: string; value: string };

const IMAGE_PROPERTY = "image";
const MAX_IMAGE_BYTES = 1024 * 1024;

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

function propertyRows(properties: JsonProperties): PropertyRow[] {
  return Object.entries(properties).map(([key, value]) => ({
    key,
    value: typeof value === "string" ? value : JSON.stringify(value),
  }));
}

/** Keep the declared type of an existing property when its text is edited. */
function coerceValue(raw: string, original: JsonValue | undefined): JsonValue {
  if (original === true || original === false) {
    return raw.trim().toLowerCase() === "true";
  }
  if (typeof original === "number") {
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? parsed : raw;
  }
  return raw;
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
 * Create an entity or edit an existing one.
 *
 * The dialog owns the write so a dropped entity and a keyboard-added entity
 * travel the same path, platform properties included.
 */
export function EntityEditorDialog({
  target,
  onClose,
  onCreated,
  onUpdated,
}: EntityEditorDialogProps): React.ReactElement {
  const { state, commands } = useApp();
  const typeId = target.mode === "create" ? target.typeId : target.entity.type;
  const type = state.entityTypes.find((item) => item.type_id === typeId);
  const [value, setValue] = useState(target.mode === "create" ? "" : target.entity.value);
  const [rows, setRows] = useState<PropertyRow[]>(() =>
    target.mode === "create" ? [] : propertyRows(target.entity.properties),
  );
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
  const showImage = target.mode === "edit" && typeId === "person";

  const close = (): void => {
    focusAfterClose(opener);
    onClose();
  };

  const setImage = async (file: File | undefined): Promise<void> => {
    if (file === undefined) {
      return;
    }
    if (!file.type.startsWith("image/")) {
      setError("Choose an image file.");
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setError("The image must be 1 MB or smaller.");
      return;
    }
    const dataUrl = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(reader.error ?? new Error("Could not read the image"));
      reader.readAsDataURL(file);
    });
    setRows((current) => [
      ...current.filter((row) => row.key !== IMAGE_PROPERTY),
      { key: IMAGE_PROPERTY, value: dataUrl },
    ]);
    setError(null);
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
      const properties: JsonProperties = {};
      for (const row of rows) {
        const key = row.key.trim();
        if (key !== "") {
          properties[key] = coerceValue(
            row.value,
            target.mode === "edit" ? target.entity.properties[key] : undefined,
          );
        }
      }
      const entity = await commands.updateEntity(target.entity.id, {
        value: trimmed,
        properties,
      });
      if (entity === undefined) {
        setError("Saving the entity failed.");
        return;
      }
      focusAfterClose(opener);
      onUpdated?.(entity);
    } catch (cause) {
      setError(failureMessage(cause));
    } finally {
      setSaving(false);
    }
  };

  const title = target.mode === "create" ? "Add entity" : "Edit entity";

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
            {saving ? "Saving" : target.mode === "create" ? "Add entity" : "Save changes"}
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
        {target.mode === "edit" ? (
          <fieldset className="entity-editor__properties">
            <legend>Properties</legend>
            {rows.map((row, index) => (
              <div className="entity-editor__property" key={`${index}-${row.key}`}>
                <input
                  type="text"
                  aria-label="Property name"
                  value={row.key}
                  onChange={(event) =>
                    setRows((current) =>
                      current.map((item, at) =>
                        at === index ? { ...item, key: event.target.value } : item,
                      ),
                    )
                  }
                />
                <input
                  type="text"
                  aria-label={`Value of ${row.key || "property"}`}
                  value={row.key === IMAGE_PROPERTY ? "[image]" : row.value}
                  disabled={row.key === IMAGE_PROPERTY}
                  onChange={(event) =>
                    setRows((current) =>
                      current.map((item, at) =>
                        at === index ? { ...item, value: event.target.value } : item,
                      ),
                    )
                  }
                />
                <button
                  type="button"
                  className="button button--danger"
                  onClick={() => setRows((current) => current.filter((_, at) => at !== index))}
                >
                  Remove
                </button>
              </div>
            ))}
            <button
              type="button"
              className="button"
              onClick={() => setRows((current) => [...current, { key: "", value: "" }])}
            >
              Add property
            </button>
          </fieldset>
        ) : null}
        {showImage ? (
          <div className="entity-editor__image">
            <label className="field">
              Photo (optional, 1 MB max)
              <input
                type="file"
                accept="image/*"
                onChange={(event) => {
                  void setImage(event.target.files?.[0]);
                }}
              />
            </label>
          </div>
        ) : null}
      </form>
    </Dialog>
  );
}
