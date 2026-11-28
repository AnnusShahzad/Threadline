"""Entity type contract for plugin authors."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from threadline_sdk.values import PropertySpec


class EntityDefinition(ABC):
    """Contract every plugin entity type implements.

    Subclasses set the class attributes below and implement `normalize`.
    Metadata serialization rejects blank identifiers.
    """

    type_id: ClassVar[str] = ""
    label: ClassVar[str] = ""
    category: ClassVar[str] = ""
    icon: ClassVar[str] = ""
    property_specs: ClassVar[tuple[PropertySpec, ...]] = ()

    @abstractmethod
    def normalize(self, value: str) -> str:
        """Return canonical representation of an entity value."""
