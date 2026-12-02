"""Request and response bodies of the local HTTP surface."""

from __future__ import annotations

from pydantic import BaseModel, Field

from threadline_sdk import JSONValue


class ErrorResponse(BaseModel):
    """The shape of every failed request."""

    code: str
    message: str
    details: dict[str, JSONValue] = Field(default_factory=dict)


class InvestigationCreate(BaseModel):
    """Body of an investigation creation."""

    title: str


class InvestigationRename(BaseModel):
    """Body of an investigation rename."""

    title: str


class InvestigationResponse(BaseModel):
    """One investigation."""

    id: str
    title: str
    created_at: str
    updated_at: str


class EntityCreate(BaseModel):
    """Body of an analyst entity."""

    type: str
    value: str
    properties: dict[str, JSONValue] = Field(default_factory=dict)


class EntityUpdate(BaseModel):
    """Body of an entity value and property edit."""

    value: str | None = None
    properties: dict[str, JSONValue] | None = None


class EntityResponse(BaseModel):
    """One canonical entity with its analyst properties."""

    id: str
    investigation_id: str
    type: str
    value: str
    properties: dict[str, JSONValue]
    created_at: str


class EdgeCreate(BaseModel):
    """Body of a manual link."""

    source_id: str
    target_id: str
    label: str
    properties: dict[str, JSONValue] = Field(default_factory=dict)


class EdgeResponse(BaseModel):
    """One canonical link."""

    id: str
    investigation_id: str
    source_id: str
    target_id: str
    label: str
    properties: dict[str, JSONValue]
    transform: str | None
    created_at: str


class ObservationResponse(BaseModel):
    """One property set a transform observed."""

    id: str
    run_id: str
    entity_id: str | None
    edge_id: str | None
    properties: dict[str, JSONValue]


class GraphResponse(BaseModel):
    """The canonical graph of one investigation."""

    investigation_id: str
    entities: list[EntityResponse]
    edges: list[EdgeResponse]
    observations: list[ObservationResponse]


class EntityTypeResponse(BaseModel):
    """One entity type the canvas can draw."""

    type_id: str
    label: str
    category: str
    icon: str
    property_specs: list[dict[str, JSONValue]]


class TransformResponse(BaseModel):
    """One transform a plugin offers."""

    transform_id: str
    label: str
    source_id: str
    input_type_ids: list[str]
    output_type_ids: list[str]
    timeout_seconds: int
    settings: list[str]


class SettingResponse(BaseModel):
    """One setting, without its value."""

    setting_id: str
    label: str
    required: bool
    secret: bool
    configured: bool


class PluginResponse(BaseModel):
    """One plugin folder and why it is usable."""

    id: str
    name: str
    version: str
    enabled: bool
    reason: str | None
    command: list[str]
    entities: list[EntityTypeResponse]
    transforms: list[TransformResponse]
    settings: list[SettingResponse]
    missing_settings: list[str]


class PluginListResponse(BaseModel):
    """Every known plugin folder and every known entity type."""

    plugins: list[PluginResponse]
    entity_types: list[EntityTypeResponse]


class TransformRunCreate(BaseModel):
    """Body of a transform run request."""

    investigation_id: str
    entity_id: str
    transform_id: str


class TransformRunAccepted(BaseModel):
    """Answer to a queued transform run."""

    run_id: str
    status: str


class TransformRunResponse(BaseModel):
    """The state of one transform run."""

    id: str
    investigation_id: str
    plugin_id: str
    transform_id: str
    status: str
    entity_count: int
    edge_count: int
    error_code: str | None
    error_message: str | None
    log: str
    created_at: str
    started_at: str | None
    completed_at: str | None


class SettingsResponse(BaseModel):
    """Every setting a plugin declared, without any value."""

    settings: list[SettingResponse]
    available: bool
    error: str | None
