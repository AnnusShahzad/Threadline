"""The migration stepper is the only thing allowed to shape a database."""

from __future__ import annotations

import asyncio
from pathlib import Path

import aiosqlite
import pytest

from threadline.config import Paths
from threadline.storage.database import MIGRATIONS_DIR, NestedTransactionError, open_database
from threadline.storage.migrations import MigrationError, apply_migrations

# The transform_runs definition shipped with migration 0002, before 0003 made the
# input entity optional. Databases created by that release still carry this schema.
LEGACY_VERSION_2_SCHEMA = """
ALTER TABLE edges ADD COLUMN properties TEXT NOT NULL DEFAULT '{}';

CREATE TABLE transform_runs (
    id TEXT PRIMARY KEY,
    investigation_id TEXT NOT NULL REFERENCES investigations (id) ON DELETE CASCADE,
    plugin_id TEXT NOT NULL,
    plugin_version TEXT NOT NULL,
    transform_id TEXT NOT NULL,
    input_entity_id TEXT NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    error_code TEXT,
    error_message TEXT,
    log TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT
);

CREATE TABLE transform_observations (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES transform_runs (id) ON DELETE CASCADE,
    entity_id TEXT REFERENCES entities (id) ON DELETE CASCADE,
    edge_id TEXT REFERENCES edges (id) ON DELETE CASCADE,
    properties_json TEXT NOT NULL DEFAULT '{}',
    CHECK (
        (entity_id IS NOT NULL AND edge_id IS NULL) OR
        (entity_id IS NULL AND edge_id IS NOT NULL)
    ),
    UNIQUE (run_id, entity_id),
    UNIQUE (run_id, edge_id)
);

CREATE INDEX transform_runs_by_investigation
    ON transform_runs (investigation_id, created_at);

CREATE INDEX transform_observations_by_entity
    ON transform_observations (entity_id);

CREATE INDEX transform_observations_by_edge
    ON transform_observations (edge_id);
"""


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
        assert await _pragma_value(connection, "PRAGMA user_version") == 3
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
        assert await apply_migrations(connection, MIGRATIONS_DIR) == 3
        assert await _pragma_value(connection, "PRAGMA user_version") == 3
    finally:
        await connection.close()


async def test_version_two_database_keeps_runs_when_seed_entity_is_deleted(
    tmp_path: Path,
) -> None:
    database_file = tmp_path / "legacy.db"
    connection = await aiosqlite.connect(database_file)
    try:
        await connection.execute("PRAGMA foreign_keys = ON")
        await connection.executescript(
            (MIGRATIONS_DIR / "0001_initial.sql").read_text(encoding="utf-8")
        )
        await connection.executescript(LEGACY_VERSION_2_SCHEMA)
        await connection.execute("PRAGMA user_version = 2")
        await connection.execute(
            "INSERT INTO investigations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            ("investigation", "Legacy", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
        )
        await connection.execute(
            """
            INSERT INTO entities (id, investigation_id, type, value, properties, created_at)
            VALUES (?, ?, ?, ?, '{}', ?)
            """,
            ("entity", "investigation", "domain", "legacy.example", "2026-01-01T00:00:00+00:00"),
        )
        await connection.execute(
            """
            INSERT INTO entities (id, investigation_id, type, value, properties, created_at)
            VALUES (?, ?, ?, ?, '{}', ?)
            """,
            (
                "observed",
                "investigation",
                "ipv4_address",
                "192.0.2.1",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        await connection.execute(
            """
            INSERT INTO transform_runs (
                id, investigation_id, plugin_id, plugin_version, transform_id,
                input_entity_id, status, log, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, '', ?)
            """,
            (
                "run",
                "investigation",
                "legacy",
                "1.0.0",
                "domain_to_ip",
                "entity",
                "succeeded",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        await connection.execute(
            """
            INSERT INTO transform_observations (id, run_id, entity_id, properties_json)
            VALUES (?, ?, ?, '{}')
            """,
            ("observation", "run", "observed"),
        )
        await connection.commit()

        assert await apply_migrations(connection, MIGRATIONS_DIR) == 3

        cursor = await connection.execute(
            "SELECT input_entity_id FROM transform_runs WHERE id = 'run'"
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        assert row == ("entity",)

        await connection.execute("DELETE FROM entities WHERE id = 'entity'")
        await connection.commit()

        cursor = await connection.execute(
            "SELECT input_entity_id FROM transform_runs WHERE id = 'run'"
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        assert row == (None,), "deleting the seed entity must keep the run"
        cursor = await connection.execute(
            "SELECT entity_id FROM transform_observations WHERE run_id = 'run'"
        )
        try:
            observations = await cursor.fetchall()
        finally:
            await cursor.close()
        assert observations == [("observed",)], "deleting the seed entity must keep observations"
        assert await _pragma_value(connection, "PRAGMA foreign_keys") == 1
        cursor = await connection.execute("PRAGMA foreign_key_check")
        try:
            violations = await cursor.fetchall()
        finally:
            await cursor.close()
        assert violations == []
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


async def test_nested_read_inside_read_fails_without_hanging(paths: Paths) -> None:
    paths.ensure_directories()
    database = await open_database(paths.database_file)

    async def nested_read() -> None:
        async with database.read(), database.read():
            pass

    try:
        with pytest.raises(NestedTransactionError, match="same task"):
            await asyncio.wait_for(nested_read(), timeout=5)
    finally:
        await database.close()


async def test_failed_migration_rolls_back_schema_and_version(tmp_path: Path) -> None:
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    migration_file = migrations_dir / "0001_broken.sql"
    migration_file.write_text(
        "CREATE TABLE sample (id TEXT PRIMARY KEY);\n"
        "INSERT INTO missing_table (id) VALUES ('x');\n",
        encoding="utf-8",
    )
    connection = await aiosqlite.connect(tmp_path / "threadline.db")
    try:
        with pytest.raises(MigrationError, match="failed"):
            await apply_migrations(connection, migrations_dir)

        assert await _pragma_value(connection, "PRAGMA user_version") == 0
        assert await _table_names(connection) == set()

        migration_file.write_text(
            "CREATE TABLE sample (id TEXT PRIMARY KEY);\n",
            encoding="utf-8",
        )
        assert await apply_migrations(connection, migrations_dir) == 1
        assert await _pragma_value(connection, "PRAGMA user_version") == 1
        assert "sample" in await _table_names(connection)
    finally:
        await connection.close()


async def test_partial_version_three_migration_resumes_without_losing_runs(
    tmp_path: Path,
) -> None:
    database_file = tmp_path / "partial.db"
    connection = await aiosqlite.connect(database_file)
    try:
        await connection.executescript(
            (MIGRATIONS_DIR / "0001_initial.sql").read_text(encoding="utf-8")
        )
        await connection.executescript(LEGACY_VERSION_2_SCHEMA)
        await connection.execute("PRAGMA user_version = 2")
        await connection.execute(
            "INSERT INTO investigations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            ("investigation", "Partial", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
        )
        await connection.execute(
            """
            INSERT INTO entities (id, investigation_id, type, value, properties, created_at)
            VALUES (?, ?, ?, ?, '{}', ?)
            """,
            ("entity", "investigation", "domain", "partial.example", "2026-01-01T00:00:00+00:00"),
        )
        await connection.execute(
            """
            INSERT INTO transform_runs (
                id, investigation_id, plugin_id, plugin_version, transform_id,
                input_entity_id, status, log, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, '', ?)
            """,
            (
                "run",
                "investigation",
                "partial",
                "1.0.0",
                "domain_to_ip",
                "entity",
                "succeeded",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        await connection.execute(
            """
            INSERT INTO transform_observations (id, run_id, entity_id, properties_json)
            VALUES (?, ?, ?, '{}')
            """,
            ("observation", "run", "entity"),
        )
        await connection.executescript(
            """
            CREATE TABLE transform_runs_rebuilt (
                id TEXT PRIMARY KEY,
                investigation_id TEXT NOT NULL REFERENCES investigations (id) ON DELETE CASCADE,
                plugin_id TEXT NOT NULL,
                plugin_version TEXT NOT NULL,
                transform_id TEXT NOT NULL,
                input_entity_id TEXT REFERENCES entities (id) ON DELETE SET NULL,
                status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
                error_code TEXT,
                error_message TEXT,
                log TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT
            );
            INSERT INTO transform_runs_rebuilt SELECT * FROM transform_runs;
            DROP TABLE transform_runs;
            """
        )
        await connection.commit()

        assert await apply_migrations(connection, MIGRATIONS_DIR) == 3

        cursor = await connection.execute(
            "SELECT input_entity_id FROM transform_runs WHERE id = 'run'"
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
        assert row == ("entity",)
        cursor = await connection.execute(
            "SELECT entity_id FROM transform_observations WHERE run_id = 'run'"
        )
        try:
            observations = await cursor.fetchall()
        finally:
            await cursor.close()
        assert observations == [("entity",)]
        assert await _pragma_value(connection, "PRAGMA user_version") == 3
    finally:
        await connection.close()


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
