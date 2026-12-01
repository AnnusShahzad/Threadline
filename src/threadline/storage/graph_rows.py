"""Map SQLite graph rows to domain values and share the row-level checks.

Repositories own their own SQL; the checks that every repository needs
the same way - a row read, a row deleted, an ownership test - live here
so one wording and one transaction shape serve them all.
"""

from __future__ import annotations

import json

import aiosqlite

from threadline.domain import Edge, Entity, NotFoundError, PropertyObservation, ValidationError
from threadline.storage.database import Database
from threadline_sdk import JSONValue

ENTITY_COLUMNS = "id, investigation_id, type, value, properties, created_at"
EDGE_COLUMNS = (
    "id, investigation_id, source_id, target_id, label, properties, transform, created_at"
)


def encode_properties(properties: dict[str, JSONValue]) -> str:
    """Encode finite JSON properties deterministically."""
    try:
        return json.dumps(properties, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValidationError(f"graph properties must be finite JSON values: {error}") from error


def decode_properties(value: str) -> dict[str, JSONValue]:
    """Decode a stored JSON object and reject non-finite constants."""
    try:
        decoded = json.loads(value, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, ValueError) as error:
        raise ValidationError(f"stored graph properties are not valid JSON: {error}") from error
    if not isinstance(decoded, dict):
        raise ValidationError("stored graph properties must be a JSON object")
    return decoded


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant {value}")


async def canonical_entities(database: Database, investigation_id: str) -> list[Entity]:
    """Return one investigation's canonical entities in stable order."""
    rows = await database.fetch_all(
        f"""
        SELECT {ENTITY_COLUMNS}
        FROM entities
        WHERE investigation_id = ?
        ORDER BY created_at, id
        """,
        (investigation_id,),
    )
    return [entity_from_row(row) for row in rows]


async def canonical_edges(database: Database, investigation_id: str) -> list[Edge]:
    """Return one investigation's canonical edges in stable order."""
    rows = await database.fetch_all(
        f"""
        SELECT {EDGE_COLUMNS}
        FROM edges
        WHERE investigation_id = ?
        ORDER BY created_at, id
        """,
        (investigation_id,),
    )
    return [edge_from_row(row) for row in rows]


async def require_input_entity(database: Database, investigation_id: str, entity_id: str) -> None:
    """Fail unless the entity a run operates on exists in that investigation."""
    row = await database.fetch_one(
        "SELECT 1 FROM entities WHERE id = ? AND investigation_id = ?",
        (entity_id, investigation_id),
    )
    if row is None:
        raise NotFoundError(
            f"entity {entity_id} does not exist in investigation {investigation_id}"
        )


async def delete_by_id(database: Database, statement: str, record_id: str, noun: str) -> None:
    """Delete one row by id, failing when no row matched.

    The failure is raised inside the write transaction so a no-match delete
    commits nothing.
    """
    async with database.transaction():
        changed = await database.execute_write(statement, (record_id,))
        if changed == 0:
            raise NotFoundError(f"{noun} {record_id} does not exist")


def require_owned_investigation(
    row: aiosqlite.Row, record_id: str, investigation_id: str, noun: str
) -> None:
    """Fail when a stored row belongs to a different investigation than the caller names."""
    if str(row[0]) != investigation_id:
        raise ValidationError(
            f"{noun} {record_id} does not belong to investigation {investigation_id}"
        )


def entity_from_row(row: aiosqlite.Row) -> Entity:
    """Build an entity from one SQLite row."""
    return Entity(
        id=str(row[0]),
        investigation_id=str(row[1]),
        type=str(row[2]),
        value=str(row[3]),
        properties=decode_properties(str(row[4])),
        created_at=str(row[5]),
    )


def edge_from_row(row: aiosqlite.Row) -> Edge:
    """Build an edge from one SQLite row."""
    return Edge(
        id=str(row[0]),
        investigation_id=str(row[1]),
        source_id=str(row[2]),
        target_id=str(row[3]),
        label=str(row[4]),
        properties=decode_properties(str(row[5])),
        transform=None if row[6] is None else str(row[6]),
        created_at=str(row[7]),
    )


def observation_from_row(row: aiosqlite.Row) -> PropertyObservation:
    """Build a property observation from one SQLite row."""
    return PropertyObservation(
        id=str(row[0]),
        run_id=str(row[1]),
        entity_id=None if row[2] is None else str(row[2]),
        edge_id=None if row[3] is None else str(row[3]),
        properties=decode_properties(str(row[4])),
    )
