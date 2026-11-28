"""SQLite persistence for analyst-owned investigations."""

from __future__ import annotations

import uuid

import aiosqlite

from threadline.domain import Investigation, NotFoundError
from threadline.storage.database import Database
from threadline.storage.values import require_text, utc_now


class InvestigationRepository:
    """Store investigation metadata independently from graph rows."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def create(self, title: str) -> Investigation:
        """Create an investigation with a UUID4 and UTC timestamps."""
        clean_title = require_text(title, "investigation title")
        now = utc_now()
        investigation = Investigation(
            id=str(uuid.uuid4()),
            title=clean_title,
            created_at=now,
            updated_at=now,
        )
        async with self._database.transaction():
            await self._database.connection.execute(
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
        return investigation

    async def list(self) -> list[Investigation]:
        """List investigations in stable creation order."""
        async with self._database.read():
            cursor = await self._database.connection.execute(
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
        async with self._database.read():
            cursor = await self._database.connection.execute(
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
        clean_title = require_text(title, "investigation title")
        now = utc_now()
        async with self._database.transaction():
            cursor = await self._database.connection.execute(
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
        return await self.get(investigation_id)

    async def delete(self, investigation_id: str) -> None:
        """Delete one investigation and its cascaded graph data."""
        async with self._database.transaction():
            cursor = await self._database.connection.execute(
                "DELETE FROM investigations WHERE id = ?", (investigation_id,)
            )
            try:
                changed = cursor.rowcount
            finally:
                await cursor.close()
            if changed == 0:
                raise NotFoundError(f"investigation {investigation_id} does not exist")


def _investigation_from_row(row: aiosqlite.Row) -> Investigation:
    return Investigation(
        id=str(row[0]),
        title=str(row[1]),
        created_at=str(row[2]),
        updated_at=str(row[3]),
    )
