"""SQLite persistence for analyst-owned investigations."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import aiosqlite

from threadline.domain import Investigation, NotFoundError, ValidationError


class InvestigationRepository:
    """Store investigation metadata independently from graph rows."""

    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._connection = connection

    async def create(self, title: str) -> Investigation:
        """Create an investigation with a UUID4 and UTC timestamps."""
        clean_title = _require_title(title)
        now = _utc_now()
        investigation = Investigation(
            id=str(uuid.uuid4()),
            title=clean_title,
            created_at=now,
            updated_at=now,
        )
        await self._connection.execute(
            """
            INSERT INTO investigations (id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                investigation.id,
                investigation.title,
                investigation.created_at,
                investigation.updated_at,
            ),
        )
        await self._connection.commit()
        return investigation

    async def list(self) -> list[Investigation]:
        """List investigations in stable creation order."""
        cursor = await self._connection.execute(
            """
            SELECT id, title, created_at, updated_at
            FROM investigations
            ORDER BY created_at, id
            """
        )
        try:
            rows = await cursor.fetchall()
        finally:
            await cursor.close()
        return [_investigation_from_row(row) for row in rows]

    async def get(self, investigation_id: str) -> Investigation:
        """Return one investigation or fail with its identifier."""
        cursor = await self._connection.execute(
            """
            SELECT id, title, created_at, updated_at
            FROM investigations
            WHERE id = ?
            """,
            (investigation_id,),
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        if row is None:
            raise NotFoundError(f"investigation {investigation_id} does not exist")
        return _investigation_from_row(row)

    async def rename(self, investigation_id: str, title: str) -> Investigation:
        """Rename one investigation."""
        clean_title = _require_title(title)
        now = _utc_now()
        cursor = await self._connection.execute(
            """
            UPDATE investigations
            SET title = ?, updated_at = ?
            WHERE id = ?
            """,
            (clean_title, now, investigation_id),
        )
        try:
            changed = cursor.rowcount
        finally:
            await cursor.close()
        if changed == 0:
            raise NotFoundError(f"investigation {investigation_id} does not exist")
        await self._connection.commit()
        return await self.get(investigation_id)

    async def delete(self, investigation_id: str) -> None:
        """Delete one investigation and its cascaded graph data."""
        cursor = await self._connection.execute(
            "DELETE FROM investigations WHERE id = ?", (investigation_id,)
        )
        try:
            changed = cursor.rowcount
        finally:
            await cursor.close()
        if changed == 0:
            raise NotFoundError(f"investigation {investigation_id} does not exist")
        await self._connection.commit()


def _require_title(title: str) -> str:
    clean_title = title.strip()
    if not clean_title:
        raise ValidationError("investigation title must not be empty")
    return clean_title


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _investigation_from_row(row: aiosqlite.Row) -> Investigation:
    return Investigation(
        id=str(row[0]),
        title=str(row[1]),
        created_at=str(row[2]),
        updated_at=str(row[3]),
    )
