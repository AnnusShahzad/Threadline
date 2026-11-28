"""Graph use cases for analyst entities, manual links, and snapshots.

Analyst properties live on the canonical row; properties a transform observed
live in the observation table and never overwrite them.
"""

from __future__ import annotations

from collections.abc import Mapping

from threadline.domain import Edge, Entity, GraphSnapshot, ValidationError
from threadline.entities.builtin import BUILTIN_ENTITY_TYPES
from threadline.plugins.registry import PluginRegistryStore
from threadline.storage.database import Database
from threadline.storage.graph_repository import GraphRepository
from threadline_sdk import JSONValue

BUILTIN_NORMALIZERS = {
    definition.type_id: definition.normalize for definition in BUILTIN_ENTITY_TYPES
}


def _strip(value: str) -> str:
    """Normalize a plugin type the core cannot interpret."""
    return value.strip()


class GraphService:
    """Give the API one place to read and edit the graph."""

    def __init__(self, database: Database, registry: PluginRegistryStore) -> None:
        self._graph = GraphRepository(database)
        self._registry = registry

    async def add_entity(
        self,
        investigation_id: str,
        entity_type: str,
        value: str,
        properties: Mapping[str, JSONValue] | None = None,
    ) -> Entity:
        """Add one analyst entity with a normalized value."""
        if self._registry.registry.find_entity_type(entity_type) is None:
            raise ValidationError(f"entity type {entity_type} is not registered")
        normalizer = BUILTIN_NORMALIZERS.get(entity_type, _strip)
        return await self._graph.add_entity(
            investigation_id, entity_type, normalizer(value), properties
        )

    async def list_entities(self, investigation_id: str) -> list[Entity]:
        """List the entities of one investigation."""
        return await self._graph.list_entities(investigation_id)

    async def delete_entity(self, entity_id: str) -> None:
        """Delete one entity and everything attached to it."""
        await self._graph.delete_entity(entity_id)

    async def add_edge(
        self,
        investigation_id: str,
        source_id: str,
        target_id: str,
        label: str,
        properties: Mapping[str, JSONValue] | None = None,
    ) -> Edge:
        """Add one manual link between two entities."""
        return await self._graph.add_edge(investigation_id, source_id, target_id, label, properties)

    async def list_edges(self, investigation_id: str) -> list[Edge]:
        """List the links of one investigation."""
        return await self._graph.list_edges(investigation_id)

    async def delete_edge(self, edge_id: str) -> None:
        """Delete one link."""
        await self._graph.delete_edge(edge_id)

    async def snapshot(self, investigation_id: str) -> GraphSnapshot:
        """Return the canonical graph with its observations."""
        return await self._graph.load_graph_snapshot(investigation_id)
