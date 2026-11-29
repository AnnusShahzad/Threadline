import { memo, useMemo, useState } from "react";
import type { EntityType } from "../api/types";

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
  const [search, setSearch] = useState("");
  const [value, setValue] = useState("");
  const [openTypeId, setOpenTypeId] = useState<string | null>(null);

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
                  <li key={type.type_id}>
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
    </section>
  );
});
