"""Map SQLite graph rows to domain values and encode property JSON."""

from __future__ import annotations

import json

import aiosqlite

from threadline.domain import Edge, Entity, PropertyObservation, ValidationError
from threadline_sdk import JSONValue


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
