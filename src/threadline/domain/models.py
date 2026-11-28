"""Domain values for investigations, canonical graph rows, and provenance."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from threadline_sdk import JSONValue

JSONProperties = dict[str, JSONValue]


@dataclass(frozen=True)
class Investigation:
    """One analyst-owned investigation."""

    id: str
    title: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class Entity:
    """Canonical entity identity within an investigation."""

    id: str
    investigation_id: str
    type: str
    value: str
    properties: JSONProperties
    created_at: str


@dataclass(frozen=True)
class Edge:
    """Canonical directed edge between two canonical entities."""

    id: str
    investigation_id: str
    source_id: str
    target_id: str
    label: str
    properties: JSONProperties
    transform: str | None
    created_at: str


@dataclass(frozen=True)
class PropertyObservation:
    """Properties observed on one canonical entity or edge during one run."""

    id: str
    run_id: str
    entity_id: str | None
    edge_id: str | None
    properties: JSONProperties


class RunStatus(StrEnum):
    """Lifecycle states for one transform execution."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True)
class TransformRun:
    """Persisted transform execution and bounded diagnostic log."""

    id: str
    investigation_id: str
    plugin_id: str
    plugin_version: str
    transform_id: str
    input_entity_id: str | None
    status: RunStatus
    error_code: str | None
    error_message: str | None
    log: str
    created_at: str
    started_at: str | None
    completed_at: str | None


@dataclass(frozen=True)
class TransformResultPersistence:
    """Canonical IDs resolved from plugin-local entity refs."""

    entity_ids: Mapping[str, str]
    edge_ids: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class GraphSnapshot:
    """Canonical graph and all source observations for one investigation."""

    investigation_id: str
    entities: tuple[Entity, ...]
    edges: tuple[Edge, ...]
    observations: tuple[PropertyObservation, ...]
