"""Atomic persistence for transform results and source observations."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import aiosqlite

from threadline.domain import (
    Edge,
    Entity,
    GraphSnapshot,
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


class TransformResultRepository:
    """Persist canonical transform output and observations atomically."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def persist_transform_result(
        self,
        investigation_id: str,
        entities: Sequence[Entity],
        edges: Sequence[Edge],
        observations: Sequence[PropertyObservation],
    ) -> GraphSnapshot:
        """Upsert canonical graph rows and observations in one transaction."""
        try:
            async with self._database.transaction():
                entity_rows = await self._upsert_entities(investigation_id, entities)
                entities_by_id = {entity.id: entity for entity in entity_rows}
                entities_by_identity = {
                    _entity_identity(entity.investigation_id, entity.type, entity.value): entity
                    for entity in entity_rows
                }
                entity_ids: dict[str, str] = {}
                for entity_candidate in entities:
                    key = _entity_identity(
                        entity_candidate.investigation_id,
                        entity_candidate.type.strip(),
                        entity_candidate.value.strip(),
                    )
                    entity_canonical = entities_by_identity.get(key)
                    if entity_canonical is None:
                        raise ValidationError(
                            f"could not resolve canonical entity {entity_candidate.id} "
                            f"for {key[1]} {key[2]}"
                        )
                    entity_ids[entity_candidate.id] = entity_canonical.id
                edge_rows = await self._upsert_edges(
                    investigation_id, edges, entity_ids, entities_by_id
                )
                edges_by_id = {edge.id: edge for edge in edge_rows}
                edges_by_identity = {
                    _edge_identity(edge.source_id, edge.target_id, edge.label): edge
                    for edge in edge_rows
                }
                edge_ids: dict[str, str] = {}
                for edge_candidate in edges:
                    key = _edge_identity(
                        entity_ids.get(edge_candidate.source_id, edge_candidate.source_id),
                        entity_ids.get(edge_candidate.target_id, edge_candidate.target_id),
                        edge_candidate.label.strip(),
                    )
                    edge_canonical = edges_by_identity.get(key)
                    if edge_canonical is None:
                        raise ValidationError(
                            f"could not resolve canonical edge {edge_candidate.id} for {key[2]}"
                        )
                    edge_ids[edge_candidate.id] = edge_canonical.id
                observation_rows = await self._insert_observations(
                    investigation_id,
                    observations,
                    entity_ids,
                    edge_ids,
                    entities_by_id,
                    edges_by_id,
                )
                return GraphSnapshot(
                    investigation_id=investigation_id,
                    entities=tuple(entity_rows),
                    edges=tuple(edge_rows),
                    observations=tuple(observation_rows),
                )
        except aiosqlite.IntegrityError as error:
            raise ValidationError(f"could not persist graph result: {error}") from error

    async def _upsert_entities(
        self, investigation_id: str, candidates: Sequence[Entity]
    ) -> list[Entity]:
        values = []
        for candidate in candidates:
            if candidate.investigation_id != investigation_id:
                raise ValidationError(
                    f"entity {candidate.id} belongs to investigation "
                    f"{candidate.investigation_id}, not {investigation_id}"
                )
            values.append(
                (
                    candidate.id,
                    investigation_id,
                    require_text(candidate.type, "entity type"),
                    require_text(candidate.value, "entity value"),
                    "{}",
                    candidate.created_at or utc_now(),
                )
            )
        if values:
            await self._database.connection.executemany(
                """
                INSERT OR IGNORE INTO entities
                    (id, investigation_id, type, value, properties, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                values,
            )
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

    async def _upsert_edges(
        self,
        investigation_id: str,
        candidates: Sequence[Edge],
        entity_ids: Mapping[str, str],
        entities_by_id: Mapping[str, Entity],
    ) -> list[Edge]:
        values = []
        for candidate in candidates:
            if candidate.investigation_id != investigation_id:
                raise ValidationError(
                    f"edge {candidate.id} belongs to investigation "
                    f"{candidate.investigation_id}, not {investigation_id}"
                )
            source_id = entity_ids.get(candidate.source_id, candidate.source_id)
            target_id = entity_ids.get(candidate.target_id, candidate.target_id)
            source = entities_by_id.get(source_id)
            target = entities_by_id.get(target_id)
            if source is None or source.investigation_id != investigation_id:
                raise ValidationError(
                    f"edge {candidate.id} source entity {source_id} does not exist "
                    f"in investigation {investigation_id}"
                )
            if target is None or target.investigation_id != investigation_id:
                raise ValidationError(
                    f"edge {candidate.id} target entity {target_id} does not exist "
                    f"in investigation {investigation_id}"
                )
            values.append(
                (
                    candidate.id,
                    investigation_id,
                    source_id,
                    target_id,
                    require_text(candidate.label, "edge label"),
                    "{}",
                    candidate.transform,
                    candidate.created_at or utc_now(),
                )
            )
        if values:
            await self._database.connection.executemany(
                """
                INSERT OR IGNORE INTO edges
                    (id, investigation_id, source_id, target_id, label,
                     properties, transform, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )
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

    async def _insert_observations(
        self,
        investigation_id: str,
        candidates: Sequence[PropertyObservation],
        entity_ids: Mapping[str, str],
        edge_ids: Mapping[str, str],
        entities_by_id: Mapping[str, Entity],
        edges_by_id: Mapping[str, Edge],
    ) -> list[PropertyObservation]:
        run_ids = await self._list_run_ids(investigation_id)
        values = []
        for candidate in candidates:
            if candidate.run_id not in run_ids:
                raise ValidationError(
                    f"observation {candidate.id} run {candidate.run_id} does not belong "
                    f"to investigation {investigation_id}"
                )
            entity_id = (
                entity_ids.get(candidate.entity_id, candidate.entity_id)
                if candidate.entity_id is not None
                else None
            )
            edge_id = (
                edge_ids.get(candidate.edge_id, candidate.edge_id)
                if candidate.edge_id is not None
                else None
            )
            if (entity_id is None) == (edge_id is None):
                raise ValidationError(
                    f"observation {candidate.id} must reference exactly one entity or edge"
                )
            if entity_id is not None and entity_id not in entities_by_id:
                raise ValidationError(
                    f"observation {candidate.id} entity {entity_id} does not belong "
                    f"to investigation {investigation_id}"
                )
            if edge_id is not None and edge_id not in edges_by_id:
                raise ValidationError(
                    f"observation {candidate.id} edge {edge_id} does not belong "
                    f"to investigation {investigation_id}"
                )
            values.append(
                (
                    candidate.id,
                    candidate.run_id,
                    entity_id,
                    edge_id,
                    encode_properties(candidate.properties),
                )
            )
        if values:
            await self._database.connection.executemany(
                """
                INSERT OR IGNORE INTO transform_observations
                    (id, run_id, entity_id, edge_id, properties_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                values,
            )
        return await self._list_observations(investigation_id)

    async def _list_observations(self, investigation_id: str) -> list[PropertyObservation]:
        cursor = await self._database.connection.execute(
            """
            SELECT observations.id, observations.run_id, observations.entity_id,
                   observations.edge_id, observations.properties_json
            FROM transform_observations AS observations
            JOIN transform_runs AS runs ON runs.id = observations.run_id
            WHERE runs.investigation_id = ?
            ORDER BY observations.id
            """,
            (investigation_id,),
        )
        try:
            rows = await cursor.fetchall()
        finally:
            await cursor.close()
        return [observation_from_row(row) for row in rows]

    async def _list_run_ids(self, investigation_id: str) -> set[str]:
        cursor = await self._database.connection.execute(
            "SELECT id FROM transform_runs WHERE investigation_id = ?", (investigation_id,)
        )
        try:
            rows = await cursor.fetchall()
        finally:
            await cursor.close()
        return {str(row[0]) for row in rows}


def _entity_identity(investigation_id: str, entity_type: str, value: str) -> tuple[str, str, str]:
    return investigation_id, entity_type, value


def _edge_identity(source_id: str, target_id: str, label: str) -> tuple[str, str, str]:
    return source_id, target_id, label
