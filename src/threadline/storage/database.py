"""Own the SQLite connection, write lock, and transaction boundary."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

from threadline.storage.migrations import apply_migrations

MIGRATIONS_DIR = Path(__file__).with_name("migrations")

# WAL lets the canvas read while a transform writes; cascades keep a deleted investigation
# from stranding its entities; the busy timeout absorbs a second connection during tests.
PRAGMAS = (
    "PRAGMA journal_mode = WAL",
    "PRAGMA foreign_keys = ON",
    "PRAGMA busy_timeout = 5000",
)


class NestedTransactionError(RuntimeError):
    """A repository tried to nest a read or transaction inside an open transaction."""


class Database:
    """Hold one connection and serialize every write transaction."""

    def __init__(self, connection: aiosqlite.Connection) -> None:
        self.connection = connection
        self.write_lock = asyncio.Lock()
        self._lock_owner: asyncio.Task[object] | None = None

    @asynccontextmanager
    async def read(self) -> AsyncIterator[aiosqlite.Connection]:
        """Wait for any write transaction, then yield the connection.

        The same task that owns the lock cannot read again: the lock is not
        reentrant, so the read would wait forever instead of failing.
        """
        self._reject_nested("read")
        async with self.write_lock:
            self._lock_owner = asyncio.current_task()
            try:
                yield self.connection
            finally:
                self._lock_owner = None

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """Own one immediate transaction under the shared write lock.

        The same task that owns an open transaction cannot open another one: the write
        lock is not reentrant, so the nested call would wait forever. The nested call
        fails immediately instead.
        """
        self._reject_nested("transaction")
        async with self.write_lock:
            self._lock_owner = asyncio.current_task()
            try:
                await self.connection.execute("BEGIN IMMEDIATE")
                yield self.connection
                await self.connection.commit()
            except BaseException:
                await self.connection.rollback()
                raise
            finally:
                self._lock_owner = None

    def _reject_nested(self, operation: str) -> None:
        owner = self._lock_owner
        if owner is not None and owner is asyncio.current_task():
            raise NestedTransactionError(
                f"{operation}() cannot run inside an open read or transaction on the same task; "
                "use the connection of the active read or transaction instead"
            )

    async def close(self) -> None:
        """Close the underlying connection."""
        await self.connection.close()

    async def fetch_one(
        self, statement: str, parameters: tuple[object, ...] = ()
    ) -> aiosqlite.Row | None:
        """Return the first row of one query, closing the cursor either way."""
        cursor = await self.connection.execute(statement, parameters)
        try:
            return await cursor.fetchone()
        finally:
            await cursor.close()

    async def fetch_all(
        self, statement: str, parameters: tuple[object, ...] = ()
    ) -> list[aiosqlite.Row]:
        """Return every row of one query, closing the cursor either way."""
        cursor = await self.connection.execute(statement, parameters)
        try:
            return list(await cursor.fetchall())
        finally:
            await cursor.close()

    async def execute_write(self, statement: str, parameters: tuple[object, ...] = ()) -> int:
        """Run one write and return how many rows it changed."""
        cursor = await self.connection.execute(statement, parameters)
        try:
            return cursor.rowcount
        finally:
            await cursor.close()


async def open_database(database_file: Path) -> Database:
    """Return an open database whose schema is at the latest migration."""
    database_file.parent.mkdir(parents=True, exist_ok=True)
    connection = await aiosqlite.connect(database_file)
    try:
        for pragma in PRAGMAS:
            await connection.execute(pragma)
        await connection.commit()
        await apply_migrations(connection, MIGRATIONS_DIR)
    except BaseException:
        # A half-initialised connection must not escape, including on cancellation, or the
        # file stays locked for the lifetime of the process.
        await connection.close()
        raise
    return Database(connection)
