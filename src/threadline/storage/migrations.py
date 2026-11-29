"""Apply numbered SQL migrations, tracked in SQLite's own ``user_version``.

Every migration runs inside one transaction that also carries the version
bump, so an interrupted migration leaves the database on its previous version
and the next start resumes from there.
"""

from __future__ import annotations

import re
from pathlib import Path

import aiosqlite

MIGRATION_FILE_PATTERN = re.compile(r"^(\d+)_[a-z0-9_]+\.sql$")


class MigrationError(RuntimeError):
    """A migration folder or file could not be applied."""


async def apply_migrations(connection: aiosqlite.Connection, migrations_dir: Path) -> int:
    """Apply every migration newer than the database reports, returning the new version."""
    if not migrations_dir.is_dir():
        raise MigrationError(f"migration directory {migrations_dir} does not exist")

    current_version = await _schema_version(connection)
    for version, migration_file in _numbered_migrations(migrations_dir):
        if version <= current_version:
            continue
        await _apply_one(connection, version, migration_file)
        current_version = version
    return current_version


async def _schema_version(connection: aiosqlite.Connection) -> int:
    cursor = await connection.execute("PRAGMA user_version")
    try:
        row = await cursor.fetchone()
    finally:
        await cursor.close()
    if row is None:
        raise MigrationError("SQLite did not report a user_version")
    return int(row[0])


async def _apply_one(connection: aiosqlite.Connection, version: int, migration_file: Path) -> None:
    """Apply one migration atomically.

    ``PRAGMA foreign_keys`` is ignored inside a transaction, so it is switched
    off before the transaction opens and restored after it closes. The version
    bump rides inside the same transaction as the schema change.
    """
    script = migration_file.read_text(encoding="utf-8")
    try:
        await connection.commit()
        await connection.execute("PRAGMA foreign_keys = OFF")
        try:
            # ``executescript`` commits any open transaction before it runs, so the
            # transaction has to live in the script text itself.
            await connection.executescript(
                f"BEGIN IMMEDIATE;\n{script}\nPRAGMA user_version = {version};\nCOMMIT;"
            )
        except BaseException:
            await connection.rollback()
            raise
        finally:
            await connection.execute("PRAGMA foreign_keys = ON")
    except aiosqlite.Error as error:
        raise MigrationError(f"migration {migration_file.name} failed: {error}") from error


def _numbered_migrations(migrations_dir: Path) -> list[tuple[int, Path]]:
    migrations: list[tuple[int, Path]] = []
    for migration_file in migrations_dir.glob("*.sql"):
        match = MIGRATION_FILE_PATTERN.match(migration_file.name)
        if match is None:
            raise MigrationError(
                f"migration {migration_file.name} is not named NNNN_description.sql"
            )
        migrations.append((int(match.group(1)), migration_file))
    return sorted(migrations)
