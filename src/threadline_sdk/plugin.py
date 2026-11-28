"""Plugin aggregate and the metadata envelope exchanged with Threadline."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from threadline_sdk.entities import EntityDefinition
from threadline_sdk.transforms import Transform
from threadline_sdk.values import JSONValue, SettingSpec, require_text


@dataclass(frozen=True)
class PluginMetadata:
    """Serializable description of one plugin.

    Field names are stable so discovery and execution share one contract.
    """

    plugin_id: str
    version: str
    entities: tuple[dict[str, JSONValue], ...]
    transforms: tuple[dict[str, JSONValue], ...]
    settings: tuple[dict[str, JSONValue], ...]

    def __post_init__(self) -> None:
        _require_id(self.plugin_id, "plugin_id")
        for entity in self.entities:
            _require_id(entity.get("type_id", ""), "entity type_id")
        for transform in self.transforms:
            _require_id(transform.get("transform_id", ""), "transform transform_id")
            _require_id(transform.get("source_id", ""), "transform source_id")

    def to_dict(self) -> dict[str, JSONValue]:
        """Return metadata with stable field names."""
        return {
            "plugin_id": self.plugin_id,
            "version": self.version,
            "entities": list(self.entities),
            "transforms": list(self.transforms),
            "settings": list(self.settings),
        }

    def to_json(self) -> str:
        """Return metadata as deterministic JSON."""
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class PluginDefinition:
    """Entities and transforms one plugin contributes."""

    plugin_id: str
    version: str
    entities: tuple[EntityDefinition, ...] = ()
    transforms: tuple[Transform, ...] = ()

    def to_metadata(self) -> PluginMetadata:
        """Build metadata, rejecting blank identifiers."""
        entities = sorted(self.entities, key=lambda entity: entity.type_id)
        transforms = sorted(self.transforms, key=lambda transform: transform.transform_id)
        return PluginMetadata(
            plugin_id=self.plugin_id,
            version=self.version,
            entities=tuple(_entity_metadata(entity) for entity in entities),
            transforms=tuple(_transform_metadata(transform) for transform in transforms),
            settings=_plugin_settings(transforms),
        )


def _require_id(value: JSONValue, name: str) -> None:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    require_text(value, name)


def _entity_metadata(entity: EntityDefinition) -> dict[str, JSONValue]:
    return {
        "type_id": entity.type_id,
        "label": entity.label,
        "category": entity.category,
        "icon": entity.icon,
        "property_specs": [spec.to_dict() for spec in entity.property_specs],
    }


def _transform_metadata(transform: Transform) -> dict[str, JSONValue]:
    return {
        "transform_id": transform.transform_id,
        "label": transform.label,
        "source_id": transform.source_id,
        "input_type_ids": list(transform.input_type_ids),
        "output_type_ids": list(transform.output_type_ids),
        "timeout_seconds": transform.timeout_seconds,
        "settings": [setting.key for setting in transform.settings],
    }


def _plugin_settings(transforms: Sequence[Transform]) -> tuple[dict[str, JSONValue], ...]:
    settings: dict[str, SettingSpec] = {}
    for transform in transforms:
        for setting in transform.settings:
            settings.setdefault(setting.key, setting)
    return tuple(settings[key].to_dict() for key in sorted(settings))
