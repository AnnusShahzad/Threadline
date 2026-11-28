"""Public plugin SDK for Threadline.

Plugin authors import only this package. It holds extension contracts and
value objects, never dispatch or process mechanics.
"""

from __future__ import annotations

from threadline_sdk.entities import EntityDefinition
from threadline_sdk.plugin import PluginDefinition, PluginMetadata
from threadline_sdk.transforms import PluginExecutionError, Transform
from threadline_sdk.values import (
    EdgeDraft,
    EntityDraft,
    EntitySnapshot,
    JSONValue,
    PropertySpec,
    SettingSpec,
    TransformRequest,
    TransformResult,
)

__all__ = [
    "EdgeDraft",
    "EntityDefinition",
    "EntityDraft",
    "EntitySnapshot",
    "JSONValue",
    "PluginDefinition",
    "PluginExecutionError",
    "PluginMetadata",
    "PropertySpec",
    "SettingSpec",
    "Transform",
    "TransformRequest",
    "TransformResult",
]
