"""SQLite persistence for canonical graph rows and snapshot reads."""

from __future__ import annotations

import uuid
from collections.abc import Mapping

import aiosqlite

from threadline.domain import (
    ConflictError,
    Edge,
    Entity,
    GraphSnapshot,
    NotFoundError,
    PropertyObservation,
    ValidationError,
)
from threadline.storage.database import Database
from threadline.storage.graph_rows import (
    edge_from_row,
    encode_properties,
    entity_from_row,
    observation_from_row,
)
from threadline.storage.values import require_text, utc_now
from threadline_sdk import JSONValue

SQLITE_CONSTRAINT_UNIQUE = "SQLITE_CONSTRAINT_UNIQUE"


class GraphRepository:
    """Store canonical entity and edge identity."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def add_entity(
        self,
        investigation_id: str,
        entity_type: str,
        value: str,
        properties: Mapping[str, JSONValue] | None = None,
    ) -> Entity:
        """Add or return the canonical entity for one investigation identity."""
        clean_type = require_text(entity_type, "entity type")
        clean_value = require_text(value, "entity value")
        analyst_properties = dict(properties or {})
        async with self._database.transaction():
            await self._require_investigation(investigation_id)
            entity = Entity(
                id=str(uuid.uuid4()),
                investigation_id=investigation_id,
                type=clean_type,
                value=clean_value,
                properties=analyst_properties,
                created_at=utc_now(),
            )
            await self._database.connection.execute(
                """
                INSERT OR IGNORE INTO entities
                    (id, investigation_id, type, value, properties, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    entity.id,
                    entity.investigation_id,
                    entity.type,
                    entity.value,
                    encode_properties(entity.properties),
                    entity.created_at,
                ),
            )
            canonical = await self._find_entity_by_identity(
                investigation_id, clean_type, clean_value
            )
            if analyst_properties:
                merged = {**canonical.properties, **analyst_properties}
                if merged != canonical.properties:
                    await self._database.connection.execute(
                        "UPDATE entities SET properties = ? WHERE id = ?",
                        (encode_properties(merged), canonical.id),
                    )
                    canonical = Entity(
                        id=canonical.id,
                        investigation_id=canonical.investigation_id,
                        type=canonical.type,
                        value=canonical.value,
                        properties=merged,
                        created_at=canonical.created_at,
                    )
            return canonical

    async def get_entity(self, entity_id: str) -> Entity:
        """Return one canonical entity."""
        async with self._database.read():
            cursor = await self._database.connection.execute(
                """
                SELECT id, investigation_id, type, value, properties, created_at
                FROM entities
                WHERE id = ?
                """,
                (entity_id,),
            )
            try:
                row = await cursor.fetchone()
            finally:
                await cursor.close()
        if row is None:
            raise NotFoundError(f"entity {entity_id} does not exist")
        return entity_from_row(row)

    async def list_entities(self, investigation_id: str) -> list[Entity]:
        """List canonical entities for one investigation."""
        async with self._database.read():
            await self._require_investigation(investigation_id)
            return await self._fetch_entities(investigation_id)

    async def rename_entity(self, entity_id: str, value: str) -> Entity:
        """Rename one canonical entity and keep its analyst properties."""
        clean_value = require_text(value, "entity value")
        async with self._database.transaction():
            cursor = await self._database.connection.execute(
                """
                SELECT id, investigation_id, type, value, properties, created_at
                FROM entities
                WHERE id = ?
                """,
                (entity_id,),
            )
            try:
                row = await cursor.fetchone()
            finally:
                await cursor.close()
            if row is None:
                raise NotFoundError(f"entity {entity_id} does not exist")
            entity = entity_from_row(row)
            existing_id = await self._entity_id_by_identity(
                entity.investigation_id, entity.type, clean_value
            )
            if existing_id is not None and existing_id != entity.id:
                raise ConflictError(
                    f"entity {entity.type} {clean_value} already exists in this investigation"
                )
            try:
                await self._database.connection.execute(
                    "UPDATE entities SET value = ? WHERE id = ?", (clean_value, entity.id)
                )
            except aiosqlite.IntegrityError as error:
                if error.sqlite_errorname == SQLITE_CONSTRAINT_UNIQUE:
                    raise ConflictError(
                        f"entity {entity.type} {clean_value} already exists in this investigation"
                    ) from error
                raise
            return Entity(
                id=entity.id,
                investigation_id=entity.investigation_id,
                type=entity.type,
                value=clean_value,
                properties=entity.properties,
                created_at=entity.created_at,
            )

    async def delete_entity(self, entity_id: str) -> None:
        """Delete one entity; schema cascades incident edges and observations."""
        async with self._database.transaction():
            cursor = await self._database.connection.execute(
                "DELETE FROM entities WHERE id = ?", (entity_id,)
            )
            try:
                changed = cursor.rowcount
            finally:
                await cursor.close()
            if changed == 0:
                raise NotFoundError(f"entity {entity_id} does not exist")

    async def add_edge(
        self,
        investigation_id: str,
        source_id: str,
        target_id: str,
        label: str,
        properties: Mapping[str, JSONValue] | None = None,
        transform: str | None = None,
    ) -> Edge:
        """Add or return the canonical edge for its source, target, and label."""
        clean_label = require_text(label, "edge label")
        analyst_properties = dict(properties or {})
        async with self._database.transaction():
            await self._require_investigation(investigation_id)
            await self._require_entity_in_investigation(source_id, investigation_id)
            await self._require_entity_in_investigation(target_id, investigation_id)
            edge = Edge(
                id=str(uuid.uuid4()),
                investigation_id=investigation_id,
                source_id=source_id,
                target_id=target_id,
                label=clean_label,
                properties=analyst_properties,
                transform=transform,
                created_at=utc_now(),
            )
            await self._database.connection.execute(
                """
                INSERT OR IGNORE INTO edges
                    (id, investigation_id, source_id, target_id, label,
                     properties, transform, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    edge.id,
                    edge.investigation_id,
                    edge.source_id,
                    edge.target_id,
                    edge.label,
                    encode_properties(edge.properties),
                    edge.transform,
                    edge.created_at,
                ),
            )
            canonical = await self._find_edge_by_identity(source_id, target_id, clean_label)
            if analyst_properties:
                merged = {**canonical.properties, **analyst_properties}
                if merged != canonical.properties:
                    await self._database.connection.execute(
                        "UPDATE edges SET properties = ? WHERE id = ?",
                        (encode_properties(merged), canonical.id),
                    )
                    canonical = Edge(
                        id=canonical.id,
                        investigation_id=canonical.investigation_id,
                        source_id=canonical.source_id,
                        target_id=canonical.target_id,
                        label=canonical.label,
                        properties=merged,
                        transform=canonical.transform,
                        created_at=canonical.created_at,
                    )
            return canonical

    async def get_edge(self, edge_id: str) -> Edge:
        """Return one canonical edge."""
        async with self._database.read():
            cursor = await self._database.connection.execute(
                """
                SELECT id, investigation_id, source_id, target_id, label,
                       properties, transform, created_at
                FROM edges
                WHERE id = ?
                """,
                (edge_id,),
            )
            try:
                row = await cursor.fetchone()
            finally:
                await cursor.close()
        if row is None:
            raise NotFoundError(f"edge {edge_id} does not exist")
        return edge_from_row(row)

    async def list_edges(self, investigation_id: str) -> list[Edge]:
        """List canonical edges for one investigation."""
        async with self._database.read():
            await self._require_investigation(investigation_id)
            return await self._fetch_edges(investigation_id)

    async def delete_edge(self, edge_id: str) -> None:
        """Delete one edge and its attached observations."""
        async with self._database.transaction():
            cursor = await self._database.connection.execute(
                "DELETE FROM edges WHERE id = ?", (edge_id,)
            )
            try:
                changed = cursor.rowcount
            finally:
                await cursor.close()
            if changed == 0:
                raise NotFoundError(f"edge {edge_id} does not exist")

    async def load_graph_snapshot(self, investigation_id: str) -> GraphSnapshot:
        """Load canonical rows and observations with a fixed query count."""
        async with self._database.read():
            await self._require_investigation(investigation_id)
            entities = await self._fetch_entities(investigation_id)
            edges = await self._fetch_edges(investigation_id)
            observations = await self._list_observations(investigation_id)
            return GraphSnapshot(
                investigation_id=investigation_id,
                entities=tuple(entities),
                edges=tuple(edges),
                observations=tuple(observations),
            )

    async def _fetch_entities(self, investigation_id: str) -> list[Entity]:
        cursor = await self._database.connection.execute(
            """
            SELECT id, investigation_id, type, value, properties, created_at
            FROM entities
            WHERE investigation_id = ?
            ORDER BY created_at, id
            """,
            (investigation_id,),
        )
        try:
            rows = await cursor.fetchall()
        finally:
            await cursor.close()
        return [entity_from_row(row) for row in rows]

    async def _fetch_edges(self, investigation_id: str) -> list[Edge]:
        cursor = await self._database.connection.execute(
            """
            SELECT id, investigation_id, source_id, target_id, label,
                   properties, transform, created_at
            FROM edges
            WHERE investigation_id = ?
            ORDER BY created_at, id
            """,
            (investigation_id,),
        )
        try:
            rows = await cursor.fetchall()
        finally:
            await cursor.close()
        return [edge_from_row(row) for row in rows]

    async def _list_observations(self, investigation_id: str) -> list[PropertyObservation]:
        cursor = await self._database.connection.execute(
            """
            SELECT observations.id, observations.run_id, observations.entity_id,
                   observations.edge_id, observations.properties_json
            FROM transform_observations AS observations
            JOIN transform_runs AS runs ON runs.id = observations.run_id
            WHERE runs.investigation_id = ?
            ORDER BY runs.created_at, observations.id
            """,
            (investigation_id,),
        )
        try:
            rows = await cursor.fetchall()
        finally:
            await cursor.close()
        return [observation_from_row(row) for row in rows]

    async def _entity_id_by_identity(
        self, investigation_id: str, entity_type: str, value: str
    ) -> str | None:
        cursor = await self._database.connection.execute(
            """
            SELECT id FROM entities
            WHERE investigation_id = ? AND type = ? AND value = ?
            """,
            (investigation_id, entity_type, value),
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        if row is None:
            return None
        return str(row[0])

    async def _find_entity_by_identity(
        self, investigation_id: str, entity_type: str, value: str
    ) -> Entity:
        cursor = await self._database.connection.execute(
            """
            SELECT id, investigation_id, type, value, properties, created_at
            FROM entities
            WHERE investigation_id = ? AND type = ? AND value = ?
            """,
            (investigation_id, entity_type, value),
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        if row is None:
            raise ValidationError(
                f"canonical entity {entity_type} {value} does not exist "
                f"in investigation {investigation_id}"
            )
        return entity_from_row(row)

    async def _find_edge_by_identity(self, source_id: str, target_id: str, label: str) -> Edge:
        cursor = await self._database.connection.execute(
            """
            SELECT id, investigation_id, source_id, target_id, label,
                   properties, transform, created_at
            FROM edges
            WHERE source_id = ? AND target_id = ? AND label = ?
            """,
            (source_id, target_id, label),
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        if row is None:
            raise ValidationError(
                f"canonical edge {source_id} -> {target_id} ({label}) does not exist"
            )
        return edge_from_row(row)

    async def _require_investigation(self, investigation_id: str) -> None:
        cursor = await self._database.connection.execute(
            "SELECT 1 FROM investigations WHERE id = ?", (investigation_id,)
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        if row is None:
            raise NotFoundError(f"investigation {investigation_id} does not exist")

    async def _require_entity_in_investigation(self, entity_id: str, investigation_id: str) -> None:
        cursor = await self._database.connection.execute(
            "SELECT investigation_id FROM entities WHERE id = ?", (entity_id,)
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        if row is None:
            raise NotFoundError(f"entity {entity_id} does not exist")
        if str(row[0]) != investigation_id:
            raise ValidationError(
                f"entity {entity_id} does not belong to investigation {investigation_id}"
            )
