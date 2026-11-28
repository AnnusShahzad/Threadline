"""Index discovered plugins, entity types, and transforms.

The registry is immutable. A refresh builds a new registry and swaps it in, so
a half-discovered folder can never be observed by the API or the runner.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from threadline.domain import NotFoundError
from threadline.entities.builtin import BUILTIN_ENTITY_TYPES
from threadline.plugins.discovery import (
    EntityTypeMetadata,
    PluginCandidate,
    PluginManifest,
    TransformMetadata,
)
from threadline_sdk import EntityDefinition, SettingSpec


@dataclass(frozen=True)
class PluginRecord:
    """One plugin folder as the application sees it."""

    plugin_id: str
    name: str
    version: str
    command: tuple[str, ...]
    directory: Path
    entities: tuple[EntityTypeMetadata, ...]
    transforms: tuple[TransformMetadata, ...]
    settings: tuple[SettingSpec, ...]
    enabled: bool
    reason: str | None

    def to_dict(self) -> dict[str, object]:
        """Return the API-facing view of this plugin."""
        return {
            "id": self.plugin_id,
            "name": self.name,
            "version": self.version,
            "enabled": self.enabled,
            "reason": self.reason,
            "command": list(self.command),
            "entities": [entity.to_dict() for entity in self.entities],
            "transforms": [transform.to_dict() for transform in self.transforms],
            "settings": [setting.to_dict() for setting in self.settings],
        }


class PluginRegistry:
    """Look up plugins, entity types, and transforms by their stable identifiers."""

    def __init__(
        self,
        records: Sequence[PluginRecord],
        entity_types: Mapping[str, EntityTypeMetadata],
        transforms: Mapping[str, TransformMetadata],
    ) -> None:
        self._records = tuple(records)
        self._entity_types = dict(entity_types)
        self._transforms = dict(transforms)

    @property
    def plugins(self) -> tuple[PluginRecord, ...]:
        """Return every known plugin folder, enabled or not."""
        return self._records

    @property
    def entity_types(self) -> tuple[EntityTypeMetadata, ...]:
        """Return every known entity type, built-in or plugin provided."""
        return tuple(self._entity_types.values())

    @property
    def transforms(self) -> tuple[TransformMetadata, ...]:
        """Return every enabled transform."""
        return tuple(self._transforms.values())

    def find_plugin(self, plugin_id: str) -> PluginRecord | None:
        """Return one plugin folder or None."""
        for record in self._records:
            if record.plugin_id == plugin_id:
                return record
        return None

    def require_plugin(self, plugin_id: str) -> PluginRecord:
        """Return one plugin folder or fail with its identifier."""
        record = self.find_plugin(plugin_id)
        if record is None:
            raise NotFoundError(f"plugin {plugin_id} does not exist")
        return record

    def find_entity_type(self, type_id: str) -> EntityTypeMetadata | None:
        """Return one entity type or None."""
        return self._entity_types.get(type_id)

    def find_transform(self, transform_id: str) -> TransformMetadata | None:
        """Return one transform or None."""
        return self._transforms.get(transform_id)

    def require_transform(self, transform_id: str) -> TransformMetadata:
        """Return one transform or fail with its identifier."""
        transform = self.find_transform(transform_id)
        if transform is None:
            raise NotFoundError(f"transform {transform_id} does not exist")
        return transform

    def plugin_of_transform(self, transform_id: str) -> PluginRecord:
        """Return the plugin that owns one transform."""
        self.require_transform(transform_id)
        for record in self._records:
            if any(item.transform_id == transform_id for item in record.transforms):
                return record
        raise NotFoundError(f"transform {transform_id} has no plugin")


class PluginRegistryStore:
    """Hold the current registry and replace it in one step on refresh."""

    def __init__(self, registry: PluginRegistry) -> None:
        self._registry = registry

    @property
    def registry(self) -> PluginRegistry:
        """Return the registry currently in force."""
        return self._registry

    def replace(self, registry: PluginRegistry) -> None:
        """Swap in a fully built registry."""
        self._registry = registry


def build_registry(candidates: Sequence[PluginCandidate]) -> PluginRegistry:
    """Resolve discovered folders into an index of usable plugins and types."""
    records = [_record_for(candidate) for candidate in candidates]
    records = _disable_duplicate_plugin_ids(records)
    records = _disable_duplicate_entity_types(records)
    records = _disable_duplicate_transform_ids(records)
    records = _disable_unknown_type_references(records)

    entity_types = {entity.type_id: entity for entity in builtin_entity_types()}
    transforms: dict[str, TransformMetadata] = {}
    for record in records:
        if not record.enabled:
            continue
        for entity in record.entities:
            entity_types[entity.type_id] = entity
        for transform in record.transforms:
            transforms[transform.transform_id] = transform
    return PluginRegistry(records, entity_types, transforms)


def builtin_entity_types() -> tuple[EntityTypeMetadata, ...]:
    """Return the built-in entity types as registry metadata."""
    return tuple(_entity_metadata(definition) for definition in BUILTIN_ENTITY_TYPES)


def _entity_metadata(definition: EntityDefinition) -> EntityTypeMetadata:
    return EntityTypeMetadata(
        type_id=definition.type_id,
        label=definition.label,
        category=definition.category,
        icon=definition.icon,
        property_specs=tuple(definition.property_specs),
    )


def _record_for(candidate: PluginCandidate) -> PluginRecord:
    manifest = candidate.manifest
    description = candidate.description
    if manifest is None:
        return _disabled_record(candidate.directory, candidate.directory.name, candidate.error)
    if description is None:
        return _disabled_record(
            candidate.directory,
            manifest.plugin_id,
            candidate.error,
            manifest=manifest,
        )
    return PluginRecord(
        plugin_id=manifest.plugin_id,
        name=manifest.name,
        version=manifest.version,
        command=manifest.command,
        directory=candidate.directory,
        entities=description.entities,
        transforms=description.transforms,
        settings=description.settings,
        enabled=True,
        reason=None,
    )


def _disabled_record(
    directory: Path,
    plugin_id: str,
    reason: str | None,
    manifest: PluginManifest | None = None,
) -> PluginRecord:
    return PluginRecord(
        plugin_id=plugin_id,
        name=manifest.name if manifest else directory.name,
        version=manifest.version if manifest else "0.0.0",
        command=manifest.command if manifest else (),
        directory=directory,
        entities=(),
        transforms=(),
        settings=(),
        enabled=False,
        reason=reason or "plugin folder could not be read",
    )


def _disable_duplicate_plugin_ids(records: list[PluginRecord]) -> list[PluginRecord]:
    counts: dict[str, int] = {}
    for record in records:
        if record.enabled:
            counts[record.plugin_id] = counts.get(record.plugin_id, 0) + 1
    duplicates = {plugin_id for plugin_id, count in counts.items() if count > 1}
    return [
        _disable(record, f"duplicate plugin id {record.plugin_id}")
        if record.plugin_id in duplicates and record.enabled
        else record
        for record in records
    ]


def _disable_duplicate_entity_types(records: list[PluginRecord]) -> list[PluginRecord]:
    counts: dict[str, int] = {}
    for record in records:
        if not record.enabled:
            continue
        for entity in record.entities:
            counts[entity.type_id] = counts.get(entity.type_id, 0) + 1
    duplicates = {type_id for type_id, count in counts.items() if count > 1}
    builtins = {definition.type_id for definition in BUILTIN_ENTITY_TYPES}
    disabled: list[PluginRecord] = []
    for record in records:
        if not record.enabled:
            disabled.append(record)
            continue
        clashes = [
            entity.type_id
            for entity in record.entities
            if entity.type_id in duplicates or entity.type_id in builtins
        ]
        if clashes:
            reason = f"entity type {clashes[0]} is already registered by the core or another plugin"
            disabled.append(_disable(record, reason))
        else:
            disabled.append(record)
    return disabled


def _disable_duplicate_transform_ids(records: list[PluginRecord]) -> list[PluginRecord]:
    counts: dict[str, int] = {}
    for record in records:
        if not record.enabled:
            continue
        for transform in record.transforms:
            counts[transform.transform_id] = counts.get(transform.transform_id, 0) + 1
    duplicates = {transform_id for transform_id, count in counts.items() if count > 1}
    disabled: list[PluginRecord] = []
    for record in records:
        if not record.enabled:
            disabled.append(record)
            continue
        clashes = [
            transform.transform_id
            for transform in record.transforms
            if transform.transform_id in duplicates
        ]
        if clashes:
            disabled.append(_disable(record, f"duplicate transform id {clashes[0]}"))
        else:
            disabled.append(record)
    return disabled


def _disable_unknown_type_references(records: list[PluginRecord]) -> list[PluginRecord]:
    known = {definition.type_id for definition in BUILTIN_ENTITY_TYPES}
    for record in records:
        if record.enabled:
            known.update(entity.type_id for entity in record.entities)
    disabled: list[PluginRecord] = []
    for record in records:
        if not record.enabled:
            disabled.append(record)
            continue
        unknown: str | None = None
        for transform in record.transforms:
            for type_id in (*transform.input_type_ids, *transform.output_type_ids):
                if type_id not in known:
                    unknown = type_id
                    break
            if unknown is not None:
                break
        if unknown is not None:
            disabled.append(_disable(record, f"transform references unknown entity type {unknown}"))
        else:
            disabled.append(record)
    return disabled


def _disable(record: PluginRecord, reason: str) -> PluginRecord:
    return PluginRecord(
        plugin_id=record.plugin_id,
        name=record.name,
        version=record.version,
        command=record.command,
        directory=record.directory,
        entities=record.entities,
        transforms=record.transforms,
        settings=record.settings,
        enabled=False,
        reason=reason,
    )
