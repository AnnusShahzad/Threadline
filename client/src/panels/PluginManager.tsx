import type { PluginDescriptor } from "../api/types";

export type PluginManagerProps = {
  open: boolean;
  plugins: PluginDescriptor[];
  onClose(): void;
  onRefresh(): void;
};

/** Lists plugin folders, their state, and the transforms each one offers. */
export function PluginManager({
  open,
  plugins,
  onClose,
  onRefresh,
}: PluginManagerProps): React.ReactElement | null {
  if (!open) {
    return null;
  }

  return (
    <div className="dialog-backdrop" role="presentation" onClick={onClose}>
      <div
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="plugin-manager-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="dialog__header">
          <h2 id="plugin-manager-title" className="dialog__title">
            Plugin manager
          </h2>
          <button
            type="button"
            className="dialog__close"
            onClick={onClose}
            aria-label="Close plugin manager"
          >
            ×
          </button>
        </header>

        <div className="dialog__body">
          {plugins.length === 0 ? (
            <p className="panel__empty">No plugin folder was discovered.</p>
          ) : (
            plugins.map((plugin) => (
              <section className="settings__group" key={plugin.id}>
                <h3 className="settings__plugin">
                  {plugin.name} <span className="settings__version">{plugin.version}</span>
                </h3>
                <p className="run-status__source">
                  {plugin.enabled ? "enabled" : `disabled: ${plugin.reason ?? "unknown reason"}`}
                </p>
                {plugin.missing_settings.length === 0 ? null : (
                  <p className="transform-menu__warning">
                    Missing {plugin.missing_settings.join(", ")}
                  </p>
                )}
                {plugin.transforms.length === 0 ? (
                  <p className="panel__empty">No transform.</p>
                ) : (
                  <ul className="run-status">
                    {plugin.transforms.map((transform) => (
                      <li className="run-status__item" key={transform.transform_id}>
                        <span className="run-status__transform">{transform.label}</span>
                        <span className="run-status__state">{transform.source_id}</span>
                        <span className="run-status__counts">
                          {transform.input_type_ids.join(", ")} → {transform.output_type_ids.join(", ") || "no output"}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ))
          )}
        </div>

        <footer className="dialog__footer">
          <button type="button" className="button" onClick={onRefresh}>
            Rescan folders
          </button>
          <button type="button" className="button" onClick={onClose}>
            Close
          </button>
        </footer>
      </div>
    </div>
  );
}
