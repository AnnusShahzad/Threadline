"""Orchestrate transform runs from validation to committed graph rows.

A run is created while the analyst gets an immediate answer, then executed in
the background. Nothing reaches the graph until the whole result has been
validated, so a failed pivot leaves the investigation untouched.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Mapping
from dataclasses import dataclass

from threadline.domain import (
    ConflictError,
    Entity,
    NotFoundError,
    TransformRun,
    ValidationError,
)
from threadline.plugins.discovery import TransformMetadata
from threadline.plugins.registry import PluginRecord, PluginRegistryStore
from threadline.plugins.runner import TransformExecutionError, TransformRunner, TransformRunRequest
from threadline.storage.database import Database
from threadline.storage.graph_repository import GraphRepository
from threadline.storage.run_repository import RunRepository
from threadline.storage.secret_store import SecretStore
from threadline.storage.transform_result_repository import TransformResultRepository
from threadline_sdk import EntitySnapshot

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TransformRunResult:
    """One transform run with the counts it produced."""

    run: TransformRun
    entity_count: int
    edge_count: int


class TransformService:
    """Validate, schedule, execute, and persist transform runs."""

    def __init__(
        self,
        database: Database,
        registry: PluginRegistryStore,
        secret_store: SecretStore,
        runner: TransformRunner,
    ) -> None:
        self._registry = registry
        self._secret_store = secret_store
        self._runner = runner
        self._runs = RunRepository(database)
        self._graph = GraphRepository(database)
        self._results = TransformResultRepository(database)
        self._tasks: set[asyncio.Task[None]] = set()

    async def start_run(
        self,
        investigation_id: str,
        entity_id: str,
        transform_id: str,
    ) -> TransformRun:
        """Validate one request, queue a run, and schedule its execution."""
        registry = self._registry.registry
        record = registry.find_transform_record(transform_id)
        if record is None:
            raise NotFoundError(f"transform {transform_id} does not exist")
        if not record.enabled:
            raise ConflictError(
                f"transform {transform_id} is unavailable: {record.reason or 'plugin is disabled'}"
            )
        transform = registry.require_transform(transform_id)
        plugin = record
        entity = await self._graph.get_entity(entity_id)
        if entity.investigation_id != investigation_id:
            raise ValidationError(
                f"entity {entity_id} does not belong to investigation {investigation_id}"
            )
        if transform.input_type_ids and entity.type not in transform.input_type_ids:
            raise ValidationError(
                f"transform {transform_id} does not accept entity type {entity.type}"
            )
        settings = self._read_settings(plugin, transform)
        run = await self._runs.create_queued(
            investigation_id,
            plugin.plugin_id,
            plugin.version,
            transform_id,
            entity_id,
        )
        task = asyncio.create_task(self._execute(run, plugin, transform, entity, settings))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return run

    async def get_run(self, run_id: str) -> TransformRunResult:
        """Return one transform run with the counts it produced."""
        run = await self._runs.get(run_id)
        entity_count, edge_count = await self._runs.observation_counts(run_id)
        return TransformRunResult(run=run, entity_count=entity_count, edge_count=edge_count)

    async def shutdown(self) -> None:
        """Stop running transforms and fail every unfinished run."""
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        await self._runner.shutdown()
        await self._runs.fail_unfinished(
            "cancelled", "transform run was cancelled when the application stopped"
        )

    async def reconcile_interrupted_runs(self) -> int:
        """Fail runs left queued or running by a previous process.

        A run cannot outlive the process that started it, so anything still
        queued or running at startup belongs to a process that is gone.
        """
        return await self._runs.fail_unfinished(
            "interrupted", "transform run was interrupted by a server restart"
        )

    def _read_settings(
        self,
        plugin: PluginRecord,
        transform: TransformMetadata,
    ) -> dict[str, str]:
        specs = {setting.key: setting for setting in plugin.settings}
        settings: dict[str, str] = {}
        for key in transform.settings:
            spec = specs.get(key)
            if spec is None:
                raise ValidationError(
                    f"transform {transform.transform_id} references unknown setting {key}"
                )
            value = self._secret_store.get(f"{plugin.plugin_id}.{key}")
            if value is None:
                if spec.required:
                    raise ConflictError(
                        f"transform {transform.transform_id} needs the setting "
                        f"{plugin.plugin_id}.{key}"
                    )
                continue
            settings[key] = value
        return settings

    async def _execute(
        self,
        run: TransformRun,
        plugin: PluginRecord,
        transform: TransformMetadata,
        entity: Entity,
        settings: Mapping[str, str],
    ) -> None:
        try:
            await self._runs.mark_running(run.id)
            result = await self._runner.run(
                TransformRunRequest(
                    plugin=plugin,
                    transform_id=transform.transform_id,
                    source_id=transform.source_id,
                    timeout_seconds=transform.timeout_seconds,
                    entity=EntitySnapshot(
                        ref="input",
                        type_id=entity.type,
                        value=entity.value,
                        properties=entity.properties,
                    ),
                    settings=settings,
                )
            )
            await self._results.persist_transform_result(
                run.investigation_id,
                run.id,
                entity.id,
                result.entities,
                result.edges,
            )
            await self._runs.mark_succeeded(run.id)
        except asyncio.CancelledError:
            raise
        except TransformExecutionError as error:
            await self._fail(run.id, error.code, error.message, error.log)
        except (NotFoundError, ConflictError, ValidationError) as error:
            await self._fail(run.id, "persistence_failed", str(error))
        except Exception:
            logger.exception("transform run %s failed unexpectedly", run.id)
            await self._fail(run.id, "internal_error", "transform run failed unexpectedly")

    async def _fail(self, run_id: str, code: str, message: str, log: str = "") -> None:
        if log:
            with contextlib.suppress(NotFoundError, ConflictError):
                await self._runs.append_log(run_id, log)
        with contextlib.suppress(NotFoundError, ConflictError):
            await self._runs.mark_failed(run_id, code, message)
            return
        logger.warning("transform run %s could not be marked failed", run_id)
