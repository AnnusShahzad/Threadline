"""Atomic persistence for transform results and source observations."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import aiosqlite

from threadline.domain import (
    ConflictError,
    Edge,
    Entity,
    NotFoundError,
    TransformResultPersistence,
    ValidationError,
)
from threadline.entities.builtin import normalize_value
from threadline.storage.database import Database
from threadline.storage.graph_rows import edge_from_row, encode_properties, entity_from_row
from threadline.storage.values import require_text, utc_now
from threadline_sdk import EdgeDraft, EntityDraft

INPUT_REF = "input"
SQLITE_CONSTRAINT_UNIQUE = "SQLITE_CONSTRAINT_UNIQUE"


def edge_key(source_ref: str, target_ref: str, label: str) -> str:
    """Return the stable key one persisted edge is reported under."""
    return f"{source_ref}->{target_ref}:{label}"


class TransformResultRepository:
    """Resolve plugin refs and persist canonical output with observations."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def persist_transform_result(
        self,
        investigation_id: str,
        run_id: str,
        input_entity_id: str,
        entities: Sequence[EntityDraft],
        edges: Sequence[EdgeDraft],
    ) -> TransformResultPersistence:
        """Persist one transform result and return local-ref to canonical-ID mapping."""
        try:
            async with self._database.transaction():
                transform_id = await self._require_run(investigation_id, run_id)
                await self._require_input_entity(investigation_id, input_entity_id)
                entity_candidates = _entity_candidates(entities)
                edge_candidates = _edge_candidates(edges)
                entity_ids = await self._persist_entities(investigation_id, entity_candidates)
                refs: dict[str, str] = {INPUT_REF: input_entity_id, **entity_ids}
                edge_ids = await self._persist_edges(
                    investigation_id,
                    run_id,
                    transform_id,
                    edge_candidates,
                    refs,
                )
                await self._insert_observations(
                    run_id,
                    entity_candidates,
                    edge_candidates,
                    entity_ids,
                    edge_ids,
                )
                return TransformResultPersistence(
                    entity_ids=refs,
                    edge_ids={
                        edge_key(
                            candidate.source_ref, candidate.target_ref, candidate.label
                        ): canonical_id
                        for candidate, canonical_id in zip(edge_candidates, edge_ids, strict=True)
                    },
                )
        except aiosqlite.IntegrityError as error:
            if error.sqlite_errorname == SQLITE_CONSTRAINT_UNIQUE:
                raise ConflictError(
                    f"transform run {run_id} already has this observation: {error}"
                ) from error
            raise ValidationError(f"could not persist transform result: {error}") from error

    async def _persist_entities(
        self,
        investigation_id: str,
        candidates: Sequence[_EntityCandidate],
    ) -> dict[str, str]:
        identities: set[tuple[str, str]] = set()
        for candidate in candidates:
            identity = (candidate.entity_type, candidate.value)
            if identity in identities:
                raise ConflictError(
                    f"transform result contains duplicate entity observation for "
                    f"{candidate.entity_type} {candidate.value}"
                )
            identities.add(identity)
        if candidates:
            await self._database.connection.executemany(
                """
                INSERT OR IGNORE INTO entities
                    (id, investigation_id, type, value, properties, created_at)
                VALUES (?, ?, ?, ?, '{}', ?)
                """,
                [
                    (
                        str(uuid.uuid4()),
                        investigation_id,
                        candidate.entity_type,
                        candidate.value,
                        candidate.created_at,
                    )
                    for candidate in candidates
                ],
            )
        canonical = await self._fetch_entities(investigation_id)
        by_identity = {(entity.type, entity.value): entity.id for entity in canonical}
        entity_ids: dict[str, str] = {}
        for candidate in candidates:
            canonical_id = by_identity.get((candidate.entity_type, candidate.value))
            if canonical_id is None:
                raise ValidationError(
                    f"could not resolve canonical entity for {candidate.ref} "
                    f"{candidate.entity_type} {candidate.value}"
                )
            entity_ids[candidate.ref] = canonical_id
        return entity_ids

    async def _persist_edges(
        self,
        investigation_id: str,
        run_id: str,
        transform_id: str,
        candidates: Sequence[_EdgeCandidate],
        refs: Mapping[str, str],
    ) -> list[str]:
        resolved: list[tuple[_EdgeCandidate, str, str]] = []
        identities: set[tuple[str, str, str]] = set()
        for candidate in candidates:
            source_id = refs.get(candidate.source_ref)
            target_id = refs.get(candidate.target_ref)
            if source_id is None:
                raise ValidationError(
                    f"edge source ref {candidate.source_ref} does not identify an entity"
                )
            if target_id is None:
                raise ValidationError(
                    f"edge target ref {candidate.target_ref} does not identify an entity"
                )
            identity = (source_id, target_id, candidate.label)
            if identity in identities:
                raise ConflictError(
                    f"transform run {run_id} contains duplicate edge observation for "
                    f"{candidate.label}"
                )
            identities.add(identity)
            resolved.append((candidate, source_id, target_id))
        if resolved:
            await self._database.connection.executemany(
                """
                INSERT OR IGNORE INTO edges
                    (id, investigation_id, source_id, target_id, label,
                     properties, transform, created_at)
                VALUES (?, ?, ?, ?, ?, '{}', ?, ?)
                """,
                [
                    (
                        str(uuid.uuid4()),
                        investigation_id,
                        source_id,
                        target_id,
                        candidate.label,
                        transform_id,
                        candidate.created_at,
                    )
                    for candidate, source_id, target_id in resolved
                ],
            )
        canonical = await self._fetch_edges(investigation_id)
        by_identity = {(edge.source_id, edge.target_id, edge.label): edge.id for edge in canonical}
        edge_ids: list[str] = []
        for candidate, source_id, target_id in resolved:
            canonical_id = by_identity.get((source_id, target_id, candidate.label))
            if canonical_id is None:
                raise ValidationError(f"could not resolve canonical edge for {candidate.label}")
            edge_ids.append(canonical_id)
        return edge_ids

    async def _insert_observations(
        self,
        run_id: str,
        entity_candidates: Sequence[_EntityCandidate],
        edge_candidates: Sequence[_EdgeCandidate],
        entity_ids: Mapping[str, str],
        edge_ids: Sequence[str],
    ) -> None:
        values: list[tuple[str, str, str | None, str | None, str]] = []
        targets: set[tuple[str, str]] = set()
        for candidate in entity_candidates:
            canonical_id = entity_ids[candidate.ref]
            target = ("entity", canonical_id)
            if target in targets:
                raise ConflictError(
                    f"transform run {run_id} contains duplicate entity observation "
                    f"for {canonical_id}"
                )
            targets.add(target)
            values.append(
                (
                    str(uuid.uuid4()),
                    run_id,
                    canonical_id,
                    None,
                    candidate.properties_json,
                )
            )
        for edge_candidate, canonical_id in zip(edge_candidates, edge_ids, strict=True):
            target = ("edge", canonical_id)
            if target in targets:
                raise ConflictError(
                    f"transform run {run_id} contains duplicate edge observation for {canonical_id}"
                )
            targets.add(target)
            values.append(
                (
                    str(uuid.uuid4()),
                    run_id,
                    None,
                    canonical_id,
                    edge_candidate.properties_json,
                )
            )
        if values:
            await self._database.connection.executemany(
                """
                INSERT INTO transform_observations
                    (id, run_id, entity_id, edge_id, properties_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                values,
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

    async def _require_run(self, investigation_id: str, run_id: str) -> str:
        cursor = await self._database.connection.execute(
            "SELECT investigation_id, transform_id FROM transform_runs WHERE id = ?",
            (run_id,),
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        if row is None:
            raise NotFoundError(f"transform run {run_id} does not exist")
        if str(row[0]) != investigation_id:
            raise ValidationError(
                f"transform run {run_id} does not belong to investigation {investigation_id}"
            )
        return str(row[1])

    async def _require_input_entity(self, investigation_id: str, input_entity_id: str) -> None:
        cursor = await self._database.connection.execute(
            """
            SELECT 1 FROM entities
            WHERE id = ? AND investigation_id = ?
            """,
            (input_entity_id, investigation_id),
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        if row is None:
            raise NotFoundError(
                f"entity {input_entity_id} does not exist in investigation {investigation_id}"
            )


@dataclass(frozen=True)
class _EntityCandidate:
    ref: str
    entity_type: str
    value: str
    properties_json: str
    created_at: str


@dataclass(frozen=True)
class _EdgeCandidate:
    source_ref: str
    target_ref: str
    label: str
    properties_json: str
    created_at: str


def _entity_candidates(entities: Sequence[EntityDraft]) -> tuple[_EntityCandidate, ...]:
    refs: set[str] = set()
    candidates = []
    for entity in entities:
        ref = require_text(entity.ref, "entity ref")
        if ref == INPUT_REF:
            raise ValidationError(f"entity ref {INPUT_REF} is reserved")
        if ref in refs:
            raise ConflictError(f"transform result contains duplicate entity ref {ref}")
        refs.add(ref)
        entity_type = require_text(entity.type_id, "entity type")
        candidates.append(
            _EntityCandidate(
                ref=ref,
                entity_type=entity_type,
                # Transform output joins the same canonical rows as analyst input,
                # so both paths apply the same normalizer.
                value=normalize_value(entity_type, require_text(entity.value, "entity value")),
                properties_json=encode_properties(dict(entity.properties)),
                created_at=utc_now(),
            )
        )
    return tuple(candidates)


def _edge_candidates(edges: Sequence[EdgeDraft]) -> tuple[_EdgeCandidate, ...]:
    candidates = []
    for edge in edges:
        candidates.append(
            _EdgeCandidate(
                source_ref=require_text(edge.source_ref, "edge source ref"),
                target_ref=require_text(edge.target_ref, "edge target ref"),
                label=require_text(edge.label, "edge label"),
                properties_json=encode_properties(dict(edge.properties)),
                created_at=utc_now(),
            )
        )
    return tuple(candidates)
