import type { PluginDescriptor } from "../api/types";
import { Dialog } from "../app/Dialog";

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
    <Dialog
      title="Plugin manager"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="button" onClick={onRefresh}>
            Rescan folders
          </button>
          <button type="button" className="button" onClick={onClose}>
            Close
          </button>
        </>
      }
    >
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
              <p className="panel__empty">No transforms declared.</p>
            ) : (
              <ul className="run-status">
                {plugin.transforms.map((transform) => (
                  <li className="run-status__item" key={transform.transform_id}>
                    <span className="run-status__transform">{transform.label}</span>
                    <span className="run-status__state">{transform.source_id}</span>
                    <span className="run-status__counts">
                      {transform.input_type_ids.join(", ")} →{" "}
                      {transform.output_type_ids.join(", ") || "no output"}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        ))
      )}
    </Dialog>
  );
}
