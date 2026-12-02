import { memo, useMemo, useRef, useState } from "react";
import type { EntityType } from "../api/types";
import {
  ENTITY_DRAG_MIME,
  parseEntityPayload,
  serializeEntityPayload,
} from "../graph/entityDrag";
import { colourForCategory, iconDataUrl } from "../graph/icons";
import { EntityEditorDialog } from "./EntityEditorDialog";

export type EntityPaletteProps = {
  entityTypes: EntityType[];
};

function categoryLabel(category: string): string {
  const trimmed = category.trim();
  const normalized = trimmed.toLowerCase();
  return normalized === "" ? "Other" : normalized.charAt(0).toUpperCase() + normalized.slice(1);
}

/** Searchable grid of entity types; double-click or drag one onto the graph. */
export const EntityPalette = memo(function EntityPalette({
  entityTypes,
}: EntityPaletteProps): React.ReactElement {
  const [search, setSearch] = useState("");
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
        <p className="palette__hint">Double-click a type to add it, or drag it onto the graph.</p>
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
                    tabIndex={0}
                    title="Double-click to add, or drag onto the graph"
                    onDoubleClick={() => setEditorTypeId(type.type_id)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") {
                        event.preventDefault();
                        setEditorTypeId(type.type_id);
                      }
                    }}
                    onDragStart={(event) => startDrag(event, type)}
                    onDragEnd={endDrag}
                  >
                    <img
                      className="palette__icon"
                      src={iconDataUrl(type.type_id, type.icon, colourForCategory(type.category))}
                      alt=""
                    />
                    <span className="palette__label">{type.label}</span>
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
          onCreated={() => setEditorTypeId(null)}
        />
      )}
    </section>
  );
});
