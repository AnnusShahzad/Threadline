import { memo } from "react";
import type { PluginDescriptor, TransformDescriptor } from "../api/types";

export type ApplicableTransform = {
  plugin: PluginDescriptor;
  transform: TransformDescriptor;
  missingSettings: string[];
};

export type TransformMenuProps = {
  plugins: PluginDescriptor[];
  entityTypeId: string | undefined;
  entityId: string | undefined;
  onRun(transformId: string, entityId: string): void;
  onOpenSettings(): void;
  disabled: boolean;
};

/** Transforms accepting the selected entity type, with missing-key state. */
export function applicableTransforms(
  plugins: PluginDescriptor[],
  entityTypeId: string | undefined,
): ApplicableTransform[] {
  if (entityTypeId === undefined) {
    return [];
  }
  const result: ApplicableTransform[] = [];
  for (const plugin of plugins) {
    for (const transform of plugin.transforms) {
      if (
        transform.input_type_ids.length > 0 &&
        !transform.input_type_ids.includes(entityTypeId)
      ) {
        continue;
      }
      const missingSettings = plugin.missing_settings.filter((settingId) =>
        transform.settings.some((key) => settingId === `${plugin.id}.${key}` || settingId === key),
      );
      result.push({ plugin, transform, missingSettings });
    }
  }
  return result;
}

export const TransformMenu = memo(function TransformMenu({
  plugins,
  entityTypeId,
  entityId,
  onRun,
  onOpenSettings,
  disabled,
}: TransformMenuProps): React.ReactElement {
  const transforms = applicableTransforms(plugins, entityTypeId);

  if (entityTypeId === undefined) {
    return <p className="panel__empty">Select a node to see transforms that accept it.</p>;
  }

  if (transforms.length === 0) {
    return <p className="panel__empty">No transforms accept this entity type.</p>;
  }

  return (
    <ul className="transform-menu">
      {transforms.map(({ plugin, transform, missingSettings }) => {
        const blocked = missingSettings.length > 0 || plugin.enabled === false;
        const reason =
          missingSettings.length > 0
            ? `Missing ${missingSettings.join(", ")}`
            : plugin.enabled === false
              ? (plugin.reason ?? "Plugin disabled")
              : null;
        return (
          <li key={`${plugin.id}.${transform.transform_id}`}>
            <button
              type="button"
              className="transform-menu__item"
              disabled={blocked || disabled || entityId === undefined}
              title={reason ?? undefined}
              onClick={() => {
                if (entityId !== undefined) {
                  onRun(transform.transform_id, entityId);
                }
              }}
            >
              <span className="transform-menu__label">{transform.label}</span>
              <span className="transform-menu__meta">Source: {transform.source_id}</span>
              <span className="transform-menu__meta">
                Output: {transform.output_type_ids.join(", ") || "no output"}
              </span>
              {reason === null ? null : <span className="transform-menu__warning">{reason}</span>}
            </button>
            {reason === null ? null : (
              <button type="button" className="transform-menu__settings" onClick={onOpenSettings}>
                Settings
              </button>
            )}
          </li>
        );
      })}
    </ul>
  );
});
