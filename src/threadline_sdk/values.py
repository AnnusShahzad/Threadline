"""Immutable value objects exchanged between Threadline and plugin processes.

Every value carried across the plugin boundary is JSON-compatible: strings,
finite numbers, booleans, null, and nested lists, tuples, or string-keyed
mappings. Mappings are copied on construction, so later caller mutation cannot
smuggle unchecked values across the boundary.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field

type JSONValue = (
    str
    | int
    | float
    | bool
    | None
    | list[JSONValue]
    | tuple[JSONValue, ...]
    | Mapping[str, JSONValue]
)


def require_text(value: str, name: str) -> None:
    """Reject blank identifiers so bad metadata never reaches the graph."""

    if not value.strip():
        raise ValueError(f"{name} must not be blank")


def require_json(value: object, name: str) -> JSONValue:
    """Return a JSON-safe copy of value, rejecting anything JSON cannot carry."""

    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number")
        return value
    if isinstance(value, Mapping):
        copied: dict[str, JSONValue] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{name} keys must be strings")
            copied[key] = require_json(item, f"{name}.{key}")
        return copied
    if isinstance(value, (list, tuple)):
        return [require_json(item, f"{name}[{index}]") for index, item in enumerate(value)]
    raise ValueError(f"{name} must be JSON-compatible")


def copy_json_object(payload: Mapping[str, JSONValue], name: str) -> dict[str, JSONValue]:
    """Return a validated deep copy of a JSON object."""

    copied: dict[str, JSONValue] = {}
    for key, value in payload.items():
        if not isinstance(key, str):
            raise ValueError(f"{name} keys must be strings")
        copied[key] = require_json(value, f"{name}.{key}")
    return copied


@dataclass(frozen=True)
class PropertySpec:
    """Schema for one property of an entity type."""

    key: str
    label: str
    data_type: str = "string"

    def __post_init__(self) -> None:
        require_text(self.key, "property key")
        require_text(self.label, "property label")
        require_text(self.data_type, "property data_type")

    def to_dict(self) -> dict[str, JSONValue]:
        return {"key": self.key, "label": self.label, "data_type": self.data_type}


@dataclass(frozen=True)
class SettingSpec:
    """One setting a transform needs before it can run."""

    key: str
    label: str
    required: bool = True
    secret: bool = False

    def __post_init__(self) -> None:
        require_text(self.key, "setting key")
        require_text(self.label, "setting label")

    def to_dict(self) -> dict[str, JSONValue]:
        return {
            "key": self.key,
            "label": self.label,
            "required": self.required,
            "secret": self.secret,
        }


@dataclass(frozen=True)
class EntitySnapshot:
    """State of one canonical entity handed to a transform."""

    ref: str
    type_id: str
    value: str
    properties: Mapping[str, JSONValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        require_text(self.ref, "entity ref")
        require_text(self.type_id, "entity type_id")
        require_text(self.value, "entity value")
        object.__setattr__(
            self, "properties", copy_json_object(self.properties, "entity properties")
        )


@dataclass(frozen=True)
class EntityDraft:
    """Entity a transform proposes to add to the graph."""

    ref: str
    type_id: str
    value: str
    properties: Mapping[str, JSONValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        require_text(self.ref, "entity ref")
        require_text(self.type_id, "entity type_id")
        require_text(self.value, "entity value")
        object.__setattr__(
            self, "properties", copy_json_object(self.properties, "entity properties")
        )


@dataclass(frozen=True)
class EdgeDraft:
    """Directed edge a transform proposes between two entity refs."""

    source_ref: str
    target_ref: str
    label: str
    properties: Mapping[str, JSONValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        require_text(self.source_ref, "edge source_ref")
        require_text(self.target_ref, "edge target_ref")
        require_text(self.label, "edge label")
        object.__setattr__(self, "properties", copy_json_object(self.properties, "edge properties"))


@dataclass(frozen=True)
class TransformRequest:
    """Input of one transform run."""

    entity: EntitySnapshot


@dataclass(frozen=True)
class TransformResult:
    """Entities and edges a transform produced."""

    entities: tuple[EntityDraft, ...] = ()
    edges: tuple[EdgeDraft, ...] = ()
