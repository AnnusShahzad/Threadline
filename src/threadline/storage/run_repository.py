"""SQLite persistence for transform run lifecycle and bounded logs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import aiosqlite

from threadline.domain import (
    ConflictError,
    NotFoundError,
    RunStatus,
    TransformRun,
    ValidationError,
)

MAX_LOG_BYTES = 64 * 1024


class RunRepository:
    """Store transform state transitions and safe diagnostic text."""

    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._connection = connection

    async def create_queued(
        self,
        investigation_id: str,
        plugin_id: str,
        plugin_version: str,
        transform_id: str,
        input_entity_id: str,
    ) -> TransformRun:
        """Create one queued run for an existing investigation entity."""
        clean_plugin_id = _require_text(plugin_id, "plugin id")
        clean_plugin_version = _require_text(plugin_version, "plugin version")
        clean_transform_id = _require_text(transform_id, "transform id")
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
            created_at=_utc_now(),
            started_at=None,
            completed_at=None,
        )
        await self._connection.execute(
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
        await self._connection.commit()
        return run

    async def mark_running(self, run_id: str) -> TransformRun:
        """Move one queued run to running."""
        run = await self.get(run_id)
        if run.status is not RunStatus.QUEUED:
            raise ConflictError(
                f"transform run {run_id} cannot move from {run.status.value} to running"
            )
        changed = await self._update_status(
            run_id, RunStatus.QUEUED, RunStatus.RUNNING, started_at=_utc_now()
        )
        if changed == 0:
            raise ConflictError(f"transform run {run_id} status changed before running")
        return await self.get(run_id)

    async def append_log(self, run_id: str, message: str) -> TransformRun:
        """Append safe diagnostic text, retaining at most 64 KiB."""
        if not message:
            raise ValidationError("transform run log message must not be empty")
        run = await self.get(run_id)
        if run.status in {RunStatus.SUCCEEDED, RunStatus.FAILED}:
            raise ConflictError(
                f"transform run {run_id} cannot append log while {run.status.value}"
            )
        bounded = _bounded_log(run.log + message)
        cursor = await self._connection.execute(
            "UPDATE transform_runs SET log = ? WHERE id = ?", (bounded, run_id)
        )
        try:
            changed = cursor.rowcount
        finally:
            await cursor.close()
        if changed == 0:
            raise NotFoundError(f"transform run {run_id} does not exist")
        await self._connection.commit()
        return await self.get(run_id)

    async def mark_succeeded(self, run_id: str) -> TransformRun:
        """Move one running run to succeeded."""
        run = await self.get(run_id)
        if run.status is not RunStatus.RUNNING:
            raise ConflictError(
                f"transform run {run_id} cannot move from {run.status.value} to succeeded"
            )
        changed = await self._update_status(
            run_id, RunStatus.RUNNING, RunStatus.SUCCEEDED, completed_at=_utc_now()
        )
        if changed == 0:
            raise ConflictError(f"transform run {run_id} status changed before succeeding")
        return await self.get(run_id)

    async def mark_failed(self, run_id: str, error_code: str, error_message: str) -> TransformRun:
        """Move one queued or running run to failed."""
        clean_code = _require_text(error_code, "error code")
        clean_message = _require_text(error_message, "error message")
        run = await self.get(run_id)
        if run.status not in {RunStatus.QUEUED, RunStatus.RUNNING}:
            raise ConflictError(
                f"transform run {run_id} cannot move from {run.status.value} to failed"
            )
        cursor = await self._connection.execute(
            """
            UPDATE transform_runs
            SET status = ?, error_code = ?, error_message = ?, completed_at = ?
            WHERE id = ? AND status = ?
            """,
            (
                RunStatus.FAILED.value,
                clean_code,
                clean_message,
                _utc_now(),
                run_id,
                run.status.value,
            ),
        )
        try:
            changed = cursor.rowcount
        finally:
            await cursor.close()
        if changed == 0:
            raise ConflictError(f"transform run {run_id} status changed before failing")
        await self._connection.commit()
        return await self.get(run_id)

    async def get(self, run_id: str) -> TransformRun:
        """Return one transform run."""
        cursor = await self._connection.execute(
            """
            SELECT id, investigation_id, plugin_id, plugin_version, transform_id,
                   input_entity_id, status, error_code, error_message, log,
                   created_at, started_at, completed_at
            FROM transform_runs
            WHERE id = ?
            """,
            (run_id,),
        )
        try:
            row = await cursor.fetchone()
        finally:
            await cursor.close()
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
        cursor = await self._connection.execute(
            """
            UPDATE transform_runs
            SET status = ?,
                started_at = COALESCE(?, started_at),
                completed_at = COALESCE(?, completed_at)
            WHERE id = ? AND status = ?
            """,
            (new_status.value, started_at, completed_at, run_id, expected.value),
        )
        try:
            changed = cursor.rowcount
        finally:
            await cursor.close()
        await self._connection.commit()
        return changed

    async def _require_input_entity(self, investigation_id: str, input_entity_id: str) -> None:
        cursor = await self._connection.execute(
            """
            SELECT entities.investigation_id
            FROM entities
            JOIN investigations ON investigations.id = entities.investigation_id
            WHERE entities.id = ? AND entities.investigation_id = ?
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


def _require_text(value: str, name: str) -> str:
    clean_value = value.strip()
    if not clean_value:
        raise ValidationError(f"{name} must not be empty")
    return clean_value


def _bounded_log(log: str) -> str:
    encoded = log.encode("utf-8")
    if len(encoded) <= MAX_LOG_BYTES:
        return log
    return encoded[-MAX_LOG_BYTES:].decode("utf-8", errors="ignore")


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _run_from_row(row: aiosqlite.Row) -> TransformRun:
    return TransformRun(
        id=str(row[0]),
        investigation_id=str(row[1]),
        plugin_id=str(row[2]),
        plugin_version=str(row[3]),
        transform_id=str(row[4]),
        input_entity_id=str(row[5]),
        status=RunStatus(str(row[6])),
        error_code=None if row[7] is None else str(row[7]),
        error_message=None if row[8] is None else str(row[8]),
        log=str(row[9]),
        created_at=str(row[10]),
        started_at=None if row[11] is None else str(row[11]),
        completed_at=None if row[12] is None else str(row[12]),
    )
