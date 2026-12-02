"""Graph use cases for analyst entities, manual links, and snapshots.

Analyst properties live on the canonical row; properties a transform observed
live in the observation table and never overwrite them.
"""

from __future__ import annotations

from collections.abc import Mapping

from threadline.domain import Edge, Entity, GraphSnapshot, ValidationError
from threadline.entities.builtin import normalize_value
from threadline.plugins.registry import PluginRegistryStore
from threadline.storage.database import Database
from threadline.storage.graph_repository import GraphRepository
from threadline_sdk import JSONValue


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
        return await self._graph.add_entity(
            investigation_id, entity_type, normalize_value(entity_type, value), properties
        )

    async def list_entities(self, investigation_id: str) -> list[Entity]:
        """List the entities of one investigation."""
        return await self._graph.list_entities(investigation_id)

    async def rename_entity(self, entity_id: str, value: str) -> Entity:
        """Rename one entity with a value normalized for its type."""
        entity = await self._graph.get_entity(entity_id)
        return await self._graph.rename_entity(entity_id, normalize_value(entity.type, value))

    async def update_entity(
        self,
        entity_id: str,
        *,
        value: str | None = None,
        properties: Mapping[str, JSONValue] | None = None,
    ) -> Entity:
        """Change one entity's value and/or analyst properties."""
        if value is None:
            return await self._graph.update_entity(entity_id, properties=properties)
        entity = await self._graph.get_entity(entity_id)
        return await self._graph.update_entity(
            entity_id,
            value=normalize_value(entity.type, value),
            properties=properties,
        )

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
