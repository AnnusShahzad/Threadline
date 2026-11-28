"""Plugin aggregate and the metadata envelope exchanged with Threadline."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from threadline_sdk.entities import EntityDefinition
from threadline_sdk.transforms import Transform
from threadline_sdk.values import JSONValue, SettingSpec, require_text


@dataclass(frozen=True)
class PluginMetadata:
    """Serializable description of one plugin.

    Field names are stable so discovery and execution share one contract.
    Nested metadata is frozen, so no caller can alter serialized output.
    """

    plugin_id: str
    version: str
    entities: tuple[Mapping[str, JSONValue], ...]
    transforms: tuple[Mapping[str, JSONValue], ...]
    settings: tuple[Mapping[str, JSONValue], ...]

    def __post_init__(self) -> None:
        _require_id(self.plugin_id, "plugin_id")
        for entity in self.entities:
            _require_id(entity.get("type_id", ""), "entity type_id")
        _reject_duplicates(self.entities, "type_id", "entity type_id")
        for transform in self.transforms:
            transform_id = _require_id(transform.get("transform_id", ""), "transform transform_id")
            _require_id(transform.get("source_id", ""), "transform source_id")
            _require_timeout(transform.get("timeout_seconds"), transform_id)
        _reject_duplicates(self.transforms, "transform_id", "transform id")
        object.__setattr__(self, "entities", tuple(_freeze(entity) for entity in self.entities))
        object.__setattr__(self, "transforms", tuple(_freeze(t) for t in self.transforms))
        object.__setattr__(self, "settings", tuple(_freeze(s) for s in self.settings))

    def to_dict(self) -> dict[str, JSONValue]:
        """Return metadata with stable field names."""
        return {
            "plugin_id": self.plugin_id,
            "version": self.version,
            "entities": [_thaw(entity) for entity in self.entities],
            "transforms": [_thaw(transform) for transform in self.transforms],
            "settings": [_thaw(setting) for setting in self.settings],
        }

    def to_json(self) -> str:
        """Return metadata as deterministic JSON."""
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class PluginDefinition:
    """Entities and transforms one plugin contributes."""

    plugin_id: str
    version: str
    entities: tuple[EntityDefinition, ...] = ()
    transforms: tuple[Transform, ...] = ()

    def to_metadata(self) -> PluginMetadata:
        """Build metadata, rejecting blank or duplicated identifiers."""
        entities = sorted(self.entities, key=lambda entity: entity.type_id)
        transforms = sorted(self.transforms, key=lambda transform: transform.transform_id)
        return PluginMetadata(
            plugin_id=self.plugin_id,
            version=self.version,
            entities=tuple(_entity_metadata(entity) for entity in entities),
            transforms=tuple(_transform_metadata(transform) for transform in transforms),
            settings=_plugin_settings(transforms),
        )


def _require_id(value: JSONValue, name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    require_text(value, name)
    return value


def _require_timeout(value: JSONValue, transform_id: str) -> None:
    """Reject timeouts a runner cannot execute."""

    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"transform {transform_id} timeout_seconds must be a positive integer")


def _reject_duplicates(items: Sequence[Mapping[str, JSONValue]], key: str, kind: str) -> None:
    seen: set[str] = set()
    for item in items:
        value = item.get(key, "")
        if isinstance(value, str) and value in seen:
            raise ValueError(f"duplicate {kind}: {value}")
        seen.add(str(value))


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
            existing = settings.get(setting.key)
            if existing is not None and existing != setting:
                raise ValueError(f"conflicting settings for key {setting.key}")
            settings[setting.key] = setting
    return tuple(settings[key].to_dict() for key in sorted(settings))


def _freeze(value: JSONValue) -> JSONValue:
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value: JSONValue) -> JSONValue:
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_thaw(item) for item in value]
    return value
