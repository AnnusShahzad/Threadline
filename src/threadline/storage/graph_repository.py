"""SQLite persistence for canonical graph rows and transform observations."""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

import aiosqlite

from threadline.domain import (
    Edge,
    Entity,
    GraphSnapshot,
    NotFoundError,
    PropertyObservation,
    ValidationError,
)
from threadline_sdk import JSONValue


class GraphRepository:
    """Store canonical graph identity separately from run observations."""

    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._connection = connection

    async def add_entity(
        self,
        investigation_id: str,
        entity_type: str,
        value: str,
        properties: Mapping[str, JSONValue] | None = None,
    ) -> Entity:
        """Add or return the canonical entity for one investigation identity."""
        clean_type = _require_text(entity_type, "entity type")
        clean_value = _require_text(value, "entity value")
        await self._require_investigation(investigation_id)
        analyst_properties = _copy_properties(properties)
        entity = Entity(
            id=str(uuid.uuid4()),
            investigation_id=investigation_id,
            type=clean_type,
            value=clean_value,
            properties=analyst_properties,
            created_at=_utc_now(),
        )
        await self._connection.execute(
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
                _encode_properties(entity.properties),
                entity.created_at,
            ),
        )
        canonical = await self._find_entity_by_identity(investigation_id, clean_type, clean_value)
        if analyst_properties:
            merged_properties = {**canonical.properties, **analyst_properties}
            if merged_properties != canonical.properties:
                await self._connection.execute(
                    "UPDATE entities SET properties = ? WHERE id = ?",
                    (_encode_properties(merged_properties), canonical.id),
                )
                canonical = Entity(
                    id=canonical.id,
                    investigation_id=canonical.investigation_id,
                    type=canonical.type,
                    value=canonical.value,
                    properties=merged_properties,
                    created_at=canonical.created_at,
                )
        await self._connection.commit()
        return canonical

    async def get_entity(self, entity_id: str) -> Entity:
        """Return one canonical entity."""
        entity = await self._find_entity(entity_id)
        if entity is None:
            raise NotFoundError(f"entity {entity_id} does not exist")
        return entity

    async def list_entities(self, investigation_id: str) -> list[Entity]:
        """List canonical entities for one investigation."""
        await self._require_investigation(investigation_id)
        return await self._fetch_entities(investigation_id)

    async def delete_entity(self, entity_id: str) -> None:
        """Delete one entity; schema cascades incident edges and observations."""
        cursor = await self._connection.execute("DELETE FROM entities WHERE id = ?", (entity_id,))
        try:
            changed = cursor.rowcount
        finally:
            await cursor.close()
        if changed == 0:
            raise NotFoundError(f"entity {entity_id} does not exist")
        await self._connection.commit()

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
        clean_label = _require_text(label, "edge label")
        await self._require_investigation(investigation_id)
        await self._require_entity_in_investigation(source_id, investigation_id)
        await self._require_entity_in_investigation(target_id, investigation_id)
        analyst_properties = _copy_properties(properties)
        edge = Edge(
            id=str(uuid.uuid4()),
            investigation_id=investigation_id,
            source_id=source_id,
            target_id=target_id,
            label=clean_label,
            properties=analyst_properties,
            transform=transform,
            created_at=_utc_now(),
        )
        await self._connection.execute(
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
                _encode_properties(edge.properties),
                edge.transform,
                edge.created_at,
            ),
        )
        canonical = await self._find_edge_by_identity(source_id, target_id, clean_label)
        if analyst_properties:
            merged_properties = {**canonical.properties, **analyst_properties}
            if merged_properties != canonical.properties:
                await self._connection.execute(
                    "UPDATE edges SET properties = ? WHERE id = ?",
                    (_encode_properties(merged_properties), canonical.id),
                )
                canonical = Edge(
                    id=canonical.id,
                    investigation_id=canonical.investigation_id,
                    source_id=canonical.source_id,
                    target_id=canonical.target_id,
                    label=canonical.label,
                    properties=merged_properties,
                    transform=canonical.transform,
                    created_at=canonical.created_at,
                )
        await self._connection.commit()
        return canonical

    async def get_edge(self, edge_id: str) -> Edge:
        """Return one canonical edge."""
        edge = await self._find_edge(edge_id)
        if edge is None:
            raise NotFoundError(f"edge {edge_id} does not exist")
        return edge

    async def list_edges(self, investigation_id: str) -> list[Edge]:
        """List canonical edges for one investigation."""
        await self._require_investigation(investigation_id)
        return await self._fetch_edges(investigation_id)

    async def delete_edge(self, edge_id: str) -> None:
        """Delete one edge and its attached observations."""
        cursor = await self._connection.execute("DELETE FROM edges WHERE id = ?", (edge_id,))
        try:
            changed = cursor.rowcount
        finally:
            await cursor.close()
        if changed == 0:
            raise NotFoundError(f"edge {edge_id} does not exist")
        await self._connection.commit()

    async def load_graph_snapshot(self, investigation_id: str) -> GraphSnapshot:
        """Load canonical rows and observations with a fixed query count."""
        await self._require_investigation(investigation_id)
        return await self._load_snapshot(investigation_id)

    async def persist_transform_result(
        self,
        investigation_id: str,
        entities: Sequence[Entity],
        edges: Sequence[Edge],
        observations: Sequence[PropertyObservation],
    ) -> GraphSnapshot:
        """Upsert canonical identity and observations in one transaction.

        Candidate properties stay observation-only; canonical JSON holds analyst data.
        """
        await self._require_investigation(investigation_id)
        try:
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
            snapshot = GraphSnapshot(
                investigation_id=investigation_id,
                entities=tuple(entity_rows),
                edges=tuple(edge_rows),
                observations=tuple(observation_rows),
            )
            await self._connection.commit()
        except aiosqlite.IntegrityError as error:
            await self._connection.rollback()
            raise ValidationError(f"could not persist graph result: {error}") from error
        except BaseException:
            await self._connection.rollback()
            raise
        return snapshot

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
                    _require_text(candidate.type, "entity type"),
                    _require_text(candidate.value, "entity value"),
                    "{}",
                    candidate.created_at or _utc_now(),
                )
            )
        if values:
            await self._connection.executemany(
                """
                INSERT OR IGNORE INTO entities
                    (id, investigation_id, type, value, properties, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                values,
            )
        cursor = await self._connection.execute(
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
        return [_entity_from_row(row) for row in rows]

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
                    _require_text(candidate.label, "edge label"),
                    "{}",
                    candidate.transform,
                    candidate.created_at or _utc_now(),
                )
            )
        if values:
            await self._connection.executemany(
                """
                INSERT OR IGNORE INTO edges
                    (id, investigation_id, source_id, target_id, label,
                 properties, transform, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )
        cursor = await self._connection.execute(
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
        return [_edge_from_row(row) for row in rows]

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
                    _encode_properties(candidate.properties),
                )
            )
        if values:
            await self._connection.executemany(
                """
                INSERT OR IGNORE INTO transform_observations
                    (id, run_id, entity_id, edge_id, properties_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                values,
            )
        return await self._list_observations(investigation_id)

    async def _list_run_ids(self, investigation_id: str) -> set[str]:
        cursor = await self._connection.execute(
            "SELECT id FROM transform_runs WHERE investigation_id = ?", (investigation_id,)
        )
        try:
            rows = await cursor.fetchall()
        finally:
            await cursor.close()
        return {str(row[0]) for row in rows}

    async def _load_snapshot(self, investigation_id: str) -> GraphSnapshot:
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
        cursor = await self._connection.execute(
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
        return [_entity_from_row(row) for row in rows]

    async def _fetch_edges(self, investigation_id: str) -> list[Edge]:
        cursor = await self._connection.execute(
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
        return [_edge_from_row(row) for row in rows]

    async def _list_observations(self, investigation_id: str) -> list[PropertyObservation]:
        cursor = await self._connection.execute(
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
        return [_observation_from_row(row) for row in rows]

    async def _find_entity(self, entity_id: str) -> Entity | None:
        cursor = await self._connection.execute(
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
        return None if row is None else _entity_from_row(row)

    async def _find_entity_by_identity(
        self, investigation_id: str, entity_type: str, value: str
    ) -> Entity:
        cursor = await self._connection.execute(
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
        return _entity_from_row(row)

    async def _find_edge(self, edge_id: str) -> Edge | None:
        cursor = await self._connection.execute(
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
        return None if row is None else _edge_from_row(row)

    async def _find_edge_by_identity(self, source_id: str, target_id: str, label: str) -> Edge:
        cursor = await self._connection.execute(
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
        return _edge_from_row(row)

    async def _require_investigation(self, investigation_id: str) -> None:
        cursor = await self._connection.execute(
            "SELECT 1 FROM investigations WHERE id = ?", (investigation_id,)
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        if row is None:
            raise NotFoundError(f"investigation {investigation_id} does not exist")

    async def _require_entity_in_investigation(self, entity_id: str, investigation_id: str) -> None:
        cursor = await self._connection.execute(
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


def _require_text(value: str, name: str) -> str:
    clean_value = value.strip()
    if not clean_value:
        raise ValidationError(f"{name} must not be empty")
    return clean_value


def _copy_properties(
    properties: Mapping[str, JSONValue] | None,
) -> dict[str, JSONValue]:
    copied = dict(properties or {})
    _encode_properties(copied)
    return copied


def _encode_properties(properties: Mapping[str, JSONValue]) -> str:
    try:
        return json.dumps(properties, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValidationError(f"graph properties must be finite JSON values: {error}") from error


def _decode_properties(value: str) -> dict[str, JSONValue]:
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError as error:
        raise ValidationError(f"stored graph properties are not valid JSON: {error}") from error
    if not isinstance(decoded, dict):
        raise ValidationError("stored graph properties must be a JSON object")
    return decoded


def _entity_from_row(row: aiosqlite.Row) -> Entity:
    return Entity(
        id=str(row[0]),
        investigation_id=str(row[1]),
        type=str(row[2]),
        value=str(row[3]),
        properties=_decode_properties(str(row[4])),
        created_at=str(row[5]),
    )


def _edge_from_row(row: aiosqlite.Row) -> Edge:
    return Edge(
        id=str(row[0]),
        investigation_id=str(row[1]),
        source_id=str(row[2]),
        target_id=str(row[3]),
        label=str(row[4]),
        properties=_decode_properties(str(row[5])),
        transform=None if row[6] is None else str(row[6]),
        created_at=str(row[7]),
    )


def _observation_from_row(row: aiosqlite.Row) -> PropertyObservation:
    return PropertyObservation(
        id=str(row[0]),
        run_id=str(row[1]),
        entity_id=None if row[2] is None else str(row[2]),
        edge_id=None if row[3] is None else str(row[3]),
        properties=_decode_properties(str(row[4])),
    )


def _entity_identity(investigation_id: str, entity_type: str, value: str) -> tuple[str, str, str]:
    return investigation_id, entity_type, value


def _edge_identity(source_id: str, target_id: str, label: str) -> tuple[str, str, str]:
    return source_id, target_id, label


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()
