import { memo, useState } from "react";
import { Pencil, Trash2 } from "lucide-react";
import type { Investigation } from "../api/types";

export type InvestigationPickerProps = {
  investigations: Investigation[];
  activeId: string | null;
  onOpen(id: string): void;
  onCreate(title: string): void;
  onRename(id: string, title: string): void;
  onDelete(id: string): void;
};

/** Investigation lifecycle: create, open, rename, and delete with confirmation. */
export const InvestigationPicker = memo(function InvestigationPicker({
  investigations,
  activeId,
  onOpen,
  onCreate,
  onRename,
  onDelete,
}: InvestigationPickerProps): React.ReactElement {
  const [title, setTitle] = useState("");
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameTitle, setRenameTitle] = useState("");

  return (
    <section className="panel" aria-label="Investigations">
      <header className="panel__header">
        <h2 className="panel__title">Investigations</h2>
      </header>
      <div className="panel__body">
        <form
          className="picker__create"
          onSubmit={(event) => {
            event.preventDefault();
            const trimmed = title.trim();
            if (trimmed === "") {
              return;
            }
            onCreate(trimmed);
            setTitle("");
          }}
        >
          <label className="field">
            New investigation
            <input
              type="text"
              value={title}
              placeholder="Untitled investigation"
              onChange={(event) => setTitle(event.target.value)}
            />
          </label>
          <button type="submit" className="button button--primary">
            Create
          </button>
        </form>

        {investigations.length === 0 ? (
          <p className="panel__empty">No investigations yet.</p>
        ) : (
          <ul className="picker__list">
            {investigations.map((investigation) => (
              <li
                key={investigation.id}
                className="picker__item"
                data-active={investigation.id === activeId}
              >
                {renamingId === investigation.id ? (
                  <form
                    className="picker__rename"
                    onSubmit={(event) => {
                      event.preventDefault();
                      const trimmed = renameTitle.trim();
                      if (trimmed !== "") {
                        onRename(investigation.id, trimmed);
                      }
                      setRenamingId(null);
                    }}
                  >
                    <label className="field">
                      Rename investigation
                      <input
                        type="text"
                        value={renameTitle}
                        onChange={(event) => setRenameTitle(event.target.value)}
                        autoFocus
                      />
                    </label>
                    <button type="submit" className="button button--primary">
                      Save
                    </button>
                    <button type="button" className="button" onClick={() => setRenamingId(null)}>
                      Cancel
                    </button>
                  </form>
                ) : (
                  <>
                    <button
                      type="button"
                      className="picker__title"
                      title={investigation.title}
                      onClick={() => onOpen(investigation.id)}
                    >
                      {investigation.title}
                    </button>
                    <button
                      type="button"
                      className="picker__action picker__action--icon"
                      aria-label={`Rename ${investigation.title}`}
                      title="Rename investigation"
                      onClick={() => {
                        setRenamingId(investigation.id);
                        setRenameTitle(investigation.title);
                      }}
                    >
                      <Pencil size={14} aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className="picker__action picker__action--icon picker__action--danger"
                      aria-label={`Delete ${investigation.title}`}
                      title="Delete investigation"
                      onClick={() => {
                        const confirmed = window.confirm(
                          `Delete investigation "${investigation.title}" and its whole graph?`,
                        );
                        if (confirmed) {
                          onDelete(investigation.id);
                        }
                      }}
                    >
                      <Trash2 size={14} aria-hidden="true" />
                    </button>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
});
