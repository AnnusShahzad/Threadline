"""SQLite persistence for transform run lifecycle and bounded logs."""

from __future__ import annotations

import uuid

import aiosqlite

from threadline.domain import (
    ConflictError,
    NotFoundError,
    RunStatus,
    TransformRun,
    ValidationError,
)
from threadline.storage.database import Database
from threadline.storage.graph_rows import require_input_entity
from threadline.storage.values import require_text, utc_now

MAX_LOG_BYTES = 64 * 1024


class RunRepository:
    """Store transform state transitions and safe diagnostic text."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def create_queued(
        self,
        investigation_id: str,
        plugin_id: str,
        plugin_version: str,
        transform_id: str,
        input_entity_id: str,
    ) -> TransformRun:
        """Create one queued run for an existing investigation entity."""
        clean_plugin_id = require_text(plugin_id, "plugin id")
        clean_plugin_version = require_text(plugin_version, "plugin version")
        clean_transform_id = require_text(transform_id, "transform id")
        async with self._database.transaction():
            await self._require_input_entity(investigation_id, input_entity_id)
            run = TransformRun(
                id=str(uuid.uuid4()),
                investigation_id=investigation_id,
                plugin_id=clean_plugin_id,
                plugin_version=clean_plugin_version,
                transform_id=clean_transform_id,
                input_entity_id=input_entity_id,
                status=RunStatus.QUEUED,
                error_code=None,
                error_message=None,
                log="",
                created_at=utc_now(),
                started_at=None,
                completed_at=None,
            )
            await self._database.connection.execute(
                """
                INSERT INTO transform_runs (
                    id, investigation_id, plugin_id, plugin_version, transform_id,
                    input_entity_id, status, error_code, error_message, log,
                    created_at, started_at, completed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.id,
                    run.investigation_id,
                    run.plugin_id,
                    run.plugin_version,
                    run.transform_id,
                    run.input_entity_id,
                    run.status.value,
                    run.error_code,
                    run.error_message,
                    run.log,
                    run.created_at,
                    run.started_at,
                    run.completed_at,
                ),
            )
        return run

    async def mark_running(self, run_id: str) -> TransformRun:
        """Move one queued run to running."""
        return await self._transition(
            run_id, RunStatus.QUEUED, RunStatus.RUNNING, started_at=utc_now()
        )

    async def append_log(self, run_id: str, message: str) -> TransformRun:
        """Append safe diagnostic text, retaining at most 64 KiB."""
        if not message:
            raise ValidationError("transform run log message must not be empty")
        async with self._database.transaction():
            run = await self._get(run_id)
            if run.status in {RunStatus.SUCCEEDED, RunStatus.FAILED}:
                raise ConflictError(
                    f"transform run {run_id} cannot append log while {run.status.value}"
                )
            bounded = _bounded_log(run.log + message)
            changed = await self._database.execute_write(
                "UPDATE transform_runs SET log = ? WHERE id = ?", (bounded, run_id)
            )
            if changed == 0:
                raise NotFoundError(f"transform run {run_id} does not exist")
            return await self._get(run_id)

    async def mark_succeeded(self, run_id: str) -> TransformRun:
        """Move one running run to succeeded."""
        return await self._transition(
            run_id, RunStatus.RUNNING, RunStatus.SUCCEEDED, completed_at=utc_now()
        )

    async def mark_failed(self, run_id: str, error_code: str, error_message: str) -> TransformRun:
        """Move one queued or running run to failed."""
        clean_code = require_text(error_code, "error code")
        clean_message = require_text(error_message, "error message")
        async with self._database.transaction():
            run = await self._get(run_id)
            if run.status not in {RunStatus.QUEUED, RunStatus.RUNNING}:
                raise ConflictError(
                    f"transform run {run_id} cannot move from {run.status.value} to failed"
                )
            changed = await self._database.execute_write(
                """
                UPDATE transform_runs
                SET status = ?, error_code = ?, error_message = ?, completed_at = ?
                WHERE id = ? AND status = ?
                """,
                (
                    RunStatus.FAILED.value,
                    clean_code,
                    clean_message,
                    utc_now(),
                    run_id,
                    run.status.value,
                ),
            )
            if changed == 0:
                raise ConflictError(f"transform run {run_id} status changed before failing")
            return await self._get(run_id)

    async def get(self, run_id: str) -> TransformRun:
        """Return one transform run."""
        async with self._database.read():
            return await self._get(run_id)

    async def observation_counts(self, run_id: str) -> tuple[int, int]:
        """Return how many entities and edges one run observed."""
        async with self._database.read():
            row = await self._database.fetch_one(
                """
                SELECT
                    SUM(CASE WHEN entity_id IS NOT NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN edge_id IS NOT NULL THEN 1 ELSE 0 END)
                FROM transform_observations
                WHERE run_id = ?
                """,
                (run_id,),
            )
        if row is None or row[0] is None:
            return (0, 0)
        return (int(row[0]), int(row[1]))

    async def fail_unfinished(self, error_code: str, error_message: str) -> int:
        """Fail every queued or running run, returning how many were changed."""
        clean_code = require_text(error_code, "error code")
        clean_message = require_text(error_message, "error message")
        async with self._database.transaction():
            return await self._database.execute_write(
                """
                UPDATE transform_runs
                SET status = ?, error_code = ?, error_message = ?, completed_at = ?
                WHERE status IN ('queued', 'running')
                """,
                (RunStatus.FAILED.value, clean_code, clean_message, utc_now()),
            )

    async def _transition(
        self,
        run_id: str,
        expected: RunStatus,
        new_status: RunStatus,
        *,
        started_at: str | None = None,
        completed_at: str | None = None,
    ) -> TransformRun:
        """Move one run to a new status under its write lock."""
        async with self._database.transaction():
            run = await self._get(run_id)
            if run.status is not expected:
                raise ConflictError(
                    f"transform run {run_id} cannot move from {run.status.value} to "
                    f"{new_status.value}"
                )
            changed = await self._update_status(
                run_id, expected, new_status, started_at=started_at, completed_at=completed_at
            )
            if changed == 0:
                raise ConflictError(
                    f"transform run {run_id} status changed before {new_status.value}"
                )
            return await self._get(run_id)

    async def _get(self, run_id: str) -> TransformRun:
        row = await self._database.fetch_one(
            """
            SELECT id, investigation_id, plugin_id, plugin_version, transform_id,
                   input_entity_id, status, error_code, error_message, log,
                   created_at, started_at, completed_at
            FROM transform_runs
            WHERE id = ?
            """,
            (run_id,),
        )
        if row is None:
            raise NotFoundError(f"transform run {run_id} does not exist")
        return _run_from_row(row)

    async def _update_status(
        self,
        run_id: str,
        expected: RunStatus,
        new_status: RunStatus,
        *,
        started_at: str | None = None,
        completed_at: str | None = None,
    ) -> int:
        return await self._database.execute_write(
            """
            UPDATE transform_runs
            SET status = ?,
                started_at = COALESCE(?, started_at),
                completed_at = COALESCE(?, completed_at)
            WHERE id = ? AND status = ?
            """,
            (new_status.value, started_at, completed_at, run_id, expected.value),
        )

    async def _require_input_entity(self, investigation_id: str, input_entity_id: str) -> None:
        await require_input_entity(self._database, investigation_id, input_entity_id)


def _bounded_log(log: str) -> str:
    encoded = log.encode("utf-8")
    if len(encoded) <= MAX_LOG_BYTES:
        return log
    return encoded[-MAX_LOG_BYTES:].decode("utf-8", errors="ignore")


def _run_from_row(row: aiosqlite.Row) -> TransformRun:
    return TransformRun(
        id=str(row[0]),
        investigation_id=str(row[1]),
        plugin_id=str(row[2]),
        plugin_version=str(row[3]),
        transform_id=str(row[4]),
        input_entity_id=None if row[5] is None else str(row[5]),
        status=RunStatus(str(row[6])),
        error_code=None if row[7] is None else str(row[7]),
        error_message=None if row[8] is None else str(row[8]),
        log=str(row[9]),
        created_at=str(row[10]),
        started_at=None if row[11] is None else str(row[11]),
        completed_at=None if row[12] is None else str(row[12]),
    )
