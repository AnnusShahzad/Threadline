"""Transform contract for plugin authors."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import ClassVar

from threadline_sdk.values import SettingSpec, TransformRequest, TransformResult


class PluginExecutionError(Exception):
    """Raised when a plugin source fails during a transform."""


class Transform(ABC):
    """Contract every plugin transform implements.

    Subclasses set the class attributes below and implement `run`.
    Metadata serialization rejects blank identifiers.
    """

    transform_id: ClassVar[str] = ""
    label: ClassVar[str] = ""
    input_type_ids: ClassVar[tuple[str, ...]] = ()
    output_type_ids: ClassVar[tuple[str, ...]] = ()
    source_id: ClassVar[str] = ""
    settings: ClassVar[tuple[SettingSpec, ...]] = ()
    timeout_seconds: ClassVar[int] = 30

    @abstractmethod
    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        """Return entities and edges found for the request."""
