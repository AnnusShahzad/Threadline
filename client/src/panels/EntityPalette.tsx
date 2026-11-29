import { memo, useMemo, useRef, useState } from "react";
import type { EntityType } from "../api/types";
import {
  ENTITY_DRAG_MIME,
  parseEntityPayload,
  serializeEntityPayload,
} from "../graph/entityDrag";
import { colourForCategory, iconDataUrl } from "../graph/icons";
import { useApp } from "../state/AppContext";
import { EntityEditorDialog } from "./EntityEditorDialog";

export type EntityPaletteProps = {
  entityTypes: EntityType[];
  onAdd(typeId: string, value: string): void;
};

function categoryLabel(category: string): string {
  const trimmed = category.trim();
  const normalized = trimmed.toLowerCase();
  return normalized === "" ? "Other" : normalized.charAt(0).toUpperCase() + normalized.slice(1);
}

/** Searchable entity palette grouped by category. */
export const EntityPalette = memo(function EntityPalette({
  entityTypes,
  onAdd,
}: EntityPaletteProps): React.ReactElement {
  const { commands } = useApp();
  const [search, setSearch] = useState("");
  const [value, setValue] = useState("");
  const [openTypeId, setOpenTypeId] = useState<string | null>(null);
  const [editorTypeId, setEditorTypeId] = useState<string | null>(null);
  const ghostRef = useRef<HTMLElement | null>(null);

  const groups = useMemo(() => {
    const text = search.trim().toLowerCase();
    const matching = entityTypes.filter(
      (type) =>
        text === "" ||
        type.label.toLowerCase().includes(text) ||
        type.type_id.toLowerCase().includes(text) ||
        type.category.toLowerCase().includes(text),
    );
    const byCategory = new Map<string, EntityType[]>();
    for (const type of matching) {
      const bucket = byCategory.get(type.category) ?? [];
      bucket.push(type);
      byCategory.set(type.category, bucket);
    }
    return [...byCategory.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [entityTypes, search]);

  const submit = (typeId: string): void => {
    const trimmed = value.trim();
    if (trimmed === "") {
      return;
    }
    onAdd(typeId, trimmed);
    setValue("");
    setOpenTypeId(null);
  };

  /** Write the drag payload and show the icon of the dragged type. */
  const startDrag = (event: React.DragEvent<HTMLLIElement>, type: EntityType): void => {
    const text = serializeEntityPayload(type.type_id);
    const payload = parseEntityPayload(text);
    if (payload === null) {
      event.preventDefault();
      return;
    }
    event.dataTransfer.setData(ENTITY_DRAG_MIME, JSON.stringify(payload));
    event.dataTransfer.setData("text/plain", type.label);
    event.dataTransfer.effectAllowed = "copy";

    const ghost = document.createElement("div");
    ghost.className = "palette__drag-ghost";
    const icon = document.createElement("img");
    icon.src = iconDataUrl(type.type_id, type.icon, colourForCategory(type.category));
    icon.alt = "";
    const label = document.createElement("span");
    label.textContent = type.label;
    ghost.append(icon, label);
    document.body.append(ghost);
    ghostRef.current = ghost;
    event.dataTransfer.setDragImage(ghost, 12, 12);
  };

  const endDrag = (): void => {
    ghostRef.current?.remove();
    ghostRef.current = null;
  };

  return (
    <section className="panel" aria-label="Entity palette">
      <header className="panel__header">
        <h2 className="panel__title">Entities</h2>
      </header>
      <div className="panel__body">
        <label className="field">
          Search types
          <input
            type="search"
            value={search}
            placeholder="Domain, email, person…"
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
        {groups.length === 0 ? (
          <p className="panel__empty">No entity types match.</p>
        ) : (
          groups.map(([category, types]) => (
            <div className="palette__group" key={category}>
              <h3 className="palette__category">{categoryLabel(category)}</h3>
              <ul className="palette__list">
                {types.map((type) => (
                  <li
                    key={type.type_id}
                    className="palette__row"
                    draggable
                    onDragStart={(event) => startDrag(event, type)}
                    onDragEnd={endDrag}
                  >
                    <button
                      type="button"
                      className="palette__type"
                      aria-expanded={openTypeId === type.type_id}
                      onClick={() => {
                        setOpenTypeId(openTypeId === type.type_id ? null : type.type_id);
                      }}
                    >
                      {type.label}
                    </button>
                    <button
                      type="button"
                      className="palette__add-button"
                      aria-label={`Add ${type.label} to graph`}
                      onClick={() => setEditorTypeId(type.type_id)}
                    >
                      Add to graph
                    </button>
                    {openTypeId === type.type_id ? (
                      <form
                        className="palette__add"
                        onSubmit={(event) => {
                          event.preventDefault();
                          submit(type.type_id);
                        }}
                      >
                        <label className="field">
                          {type.label} value
                          <input
                            type="text"
                            value={value}
                            onChange={(event) => setValue(event.target.value)}
                            autoFocus
                          />
                        </label>
                        <button type="submit" className="button button--primary">
                          Add
                        </button>
                      </form>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          ))
        )}
      </div>
      {editorTypeId === null ? null : (
        <EntityEditorDialog
          target={{ mode: "create", typeId: editorTypeId }}
          onClose={() => setEditorTypeId(null)}
          onCreated={(entity) => {
            setEditorTypeId(null);
            commands.select([entity.id], []);
            void commands.refreshGraph();
          }}
        />
      )}
    </section>
  );
});
