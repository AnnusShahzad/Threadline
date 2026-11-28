import { useState } from "react";
import type { PluginDescriptor, SettingDescriptor } from "../api/types";

export type SettingsDialogProps = {
  open: boolean;
  plugins: PluginDescriptor[];
  settings: SettingDescriptor[];
  available: boolean;
  error: string | null;
  onClose(): void;
  onPut(settingId: string, value: string): void;
  onDelete(settingId: string): void;
  onRefresh(): void;
};

/** Settings grouped per plugin; secret values are never read back. */
export function SettingsDialog({
  open,
  plugins,
  settings,
  available,
  error,
  onClose,
  onPut,
  onDelete,
  onRefresh,
}: SettingsDialogProps): React.ReactElement | null {
  const [drafts, setDrafts] = useState<Record<string, string>>({});

  if (!open) {
    return null;
  }

  const grouped = plugins
    .map((plugin) => ({
      plugin,
      items: settings.filter((setting) => setting.setting_id.startsWith(`${plugin.id}.`)),
    }))
    .filter((group) => group.items.length > 0);

  return (
    <div className="dialog-backdrop" role="presentation" onClick={onClose}>
      <div
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-dialog-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="dialog__header">
          <h2 id="settings-dialog-title" className="dialog__title">
            Settings
          </h2>
          <button type="button" className="dialog__close" onClick={onClose} aria-label="Close settings">
            ×
          </button>
        </header>

        {available === false ? (
          <p className="dialog__error" role="alert">
            Credential storage unavailable: {error ?? "unknown error"}. Keyed transforms stay disabled.
          </p>
        ) : null}

        <div className="dialog__body">
          {grouped.length === 0 ? (
            <p className="panel__empty">No plugin declares settings.</p>
          ) : (
            grouped.map(({ plugin, items }) => (
              <section className="settings__group" key={plugin.id}>
                <h3 className="settings__plugin">
                  {plugin.name} <span className="settings__version">{plugin.version}</span>
                </h3>
                {items.map((setting) => {
                  const draft = drafts[setting.setting_id] ?? "";
                  return (
                    <div className="settings__item" key={setting.setting_id}>
                      <div className="settings__meta">
                        <span className="settings__label">{setting.label}</span>
                        <span className="settings__state" data-configured={setting.configured}>
                          {setting.configured ? "configured" : "not configured"}
                        </span>
                        {setting.required ? <span className="settings__required">required</span> : null}
                      </div>
                      <form
                        className="settings__form"
                        onSubmit={(event) => {
                          event.preventDefault();
                          if (draft.trim() === "") {
                            return;
                          }
                          onPut(setting.setting_id, draft);
                          setDrafts((current) => ({ ...current, [setting.setting_id]: "" }));
                        }}
                      >
                        <label className="field">
                          {setting.label}
                          {setting.secret ? " (secret)" : ""}
                          <input
                            type={setting.secret ? "password" : "text"}
                            value={draft}
                            placeholder={setting.configured ? "Replace value" : "Enter value"}
                            autoComplete="off"
                            onChange={(event) =>
                              setDrafts((current) => ({
                                ...current,
                                [setting.setting_id]: event.target.value,
                              }))
                            }
                          />
                        </label>
                        <button type="submit" className="button">
                          Save
                        </button>
                        <button
                          type="button"
                          className="button"
                          disabled={!setting.configured}
                          onClick={() => onDelete(setting.setting_id)}
                        >
                          Remove
                        </button>
                      </form>
                    </div>
                  );
                })}
              </section>
            ))
          )}
        </div>

        <footer className="dialog__footer">
          <button type="button" className="button" onClick={onRefresh}>
            Reload
          </button>
          <button type="button" className="button" onClick={onClose}>
            Close
          </button>
        </footer>
      </div>
    </div>
  );
}
