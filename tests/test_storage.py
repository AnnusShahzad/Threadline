"""The migration stepper is the only thing allowed to shape a database."""

from __future__ import annotations

import asyncio
from pathlib import Path

import aiosqlite
import pytest

from threadline.config import Paths
from threadline.storage.database import MIGRATIONS_DIR, NestedTransactionError, open_database
from threadline.storage.migrations import MigrationError, apply_migrations


async def _pragma_value(connection: aiosqlite.Connection, pragma: str) -> object:
    cursor = await connection.execute(pragma)
    try:
        row = await cursor.fetchone()
    finally:
        await cursor.close()
    assert row is not None, f"{pragma} returned no row"
    return row[0]


async def _table_names(connection: aiosqlite.Connection) -> set[str]:
    cursor = await connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    try:
        rows = await cursor.fetchall()
    finally:
        await cursor.close()
    return {str(row[0]) for row in rows}


async def test_migrations_create_schema(paths: Paths) -> None:
    paths.ensure_directories()

    database = await open_database(paths.database_file)
    connection = database.connection
    try:
        assert await _pragma_value(connection, "PRAGMA user_version") == 2
        assert {
            "investigations",
            "entities",
            "edges",
            "transform_runs",
            "transform_observations",
        } <= await _table_names(connection)
        assert await _pragma_value(connection, "PRAGMA journal_mode") == "wal"
        assert await _pragma_value(connection, "PRAGMA foreign_keys") == 1
    finally:
        await connection.close()


async def test_reapplying_migrations_leaves_the_version_alone(paths: Paths) -> None:
    paths.ensure_directories()
    database = await open_database(paths.database_file)
    connection = database.connection
    try:
        assert await apply_migrations(connection, MIGRATIONS_DIR) == 2
        assert await _pragma_value(connection, "PRAGMA user_version") == 2
    finally:
        await connection.close()


async def test_nested_read_inside_transaction_fails_without_hanging(paths: Paths) -> None:
    paths.ensure_directories()
    database = await open_database(paths.database_file)

    async def nested_read() -> None:
        async with database.transaction(), database.read():
            pass

    try:
        with pytest.raises(NestedTransactionError, match="same task"):
            await asyncio.wait_for(nested_read(), timeout=5)
    finally:
        await database.close()


async def test_misnamed_migration_is_rejected(tmp_path: Path) -> None:
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    (migrations_dir / "initial.sql").write_text("SELECT 1;", encoding="utf-8")

    connection = await aiosqlite.connect(tmp_path / "threadline.db")
    try:
        with pytest.raises(MigrationError, match="NNNN_description"):
            await apply_migrations(connection, migrations_dir)
    finally:
        await connection.close()


async def test_missing_migration_directory_is_reported(tmp_path: Path) -> None:
    connection = await aiosqlite.connect(tmp_path / "threadline.db")
    try:
        with pytest.raises(MigrationError, match="does not exist"):
            await apply_migrations(connection, tmp_path / "absent")
    finally:
        await connection.close()
