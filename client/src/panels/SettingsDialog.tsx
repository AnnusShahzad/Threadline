import { useState } from "react";
import type { PluginDescriptor, SettingDescriptor } from "../api/types";
import { Dialog } from "../app/Dialog";

export type SettingsDialogProps = {
  open: boolean;
  plugins: PluginDescriptor[];
  settings: SettingDescriptor[];
  available: boolean;
  error: string | null;
  onClose(): void;
  onPut(settingId: string, value: string): Promise<boolean>;
  onDelete(settingId: string): void;
  onRefresh(): void;
};

/** Settings grouped per plugin; secret values are never read back. */
export function SettingsDialog(props: SettingsDialogProps): React.ReactElement | null {
  if (!props.open) {
    return null;
  }
  return <SettingsDialogContent {...props} />;
}

function SettingsDialogContent({
  plugins,
  settings,
  available,
  error,
  onClose,
  onPut,
  onDelete,
  onRefresh,
}: Omit<SettingsDialogProps, "open">): React.ReactElement {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [saveError, setSaveError] = useState<string | null>(null);
  const [savingId, setSavingId] = useState<string | null>(null);

  const grouped = plugins
    .map((plugin) => ({
      plugin,
      items: settings.filter((setting) => setting.setting_id.startsWith(`${plugin.id}.`)),
    }))
    .filter((group) => group.items.length > 0);

  const saveSetting = async (setting: SettingDescriptor, value: string): Promise<void> => {
    setSaveError(null);
    setSavingId(setting.setting_id);
    try {
      const saved = await onPut(setting.setting_id, value);
      if (!saved) {
        setSaveError(`Could not store ${setting.label}. Value was kept.`);
        return;
      }
      setDrafts((current) => {
        if (current[setting.setting_id] !== value) {
          return current;
        }
        const next = { ...current };
        delete next[setting.setting_id];
        return next;
      });
    } catch {
      setSaveError(`Could not store ${setting.label}. Value was kept.`);
    } finally {
      setSavingId(null);
    }
  };

  return (
    <Dialog
      title="Settings"
      onClose={onClose}
      banner={
        <>
          {available === false ? (
            <p className="dialog__error" role="alert">
              Credential storage unavailable: {error ?? "unknown error"}. Keyed transforms stay disabled.
            </p>
          ) : null}
          {saveError === null ? null : (
            <p className="dialog__error" role="alert">
              {saveError}
            </p>
          )}
        </>
      }
      footer={
        <>
          <button type="button" className="button" onClick={onRefresh}>
            Reload
          </button>
          <button type="button" className="button" onClick={onClose}>
            Close
          </button>
        </>
      }
    >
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
              const saving = savingId === setting.setting_id;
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
                      if (draft.trim() === "" || saving) {
                        return;
                      }
                      void saveSetting(setting, draft);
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
                    <button type="submit" className="button button--primary" disabled={saving}>
                      {saving ? "Saving" : "Save"}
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
    </Dialog>
  );
}
