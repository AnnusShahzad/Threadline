"""Run one transform in an isolated child process.

The child receives the requested transform and one entity as JSON on stdin:

    {"transform_id": "domain_to_record",
     "entity": {"ref": "input", "type_id": "domain", "value": "example.com"}}

and must answer with exactly one JSON object on stdout:

    {"entities": [{"ref": "e1", "type_id": "domain", "value": "example.com"}],
     "edges": [{"source_ref": "e1", "target_ref": "input", "label": "found"}]}

Declared settings arrive as ``THREADLINE_SETTING_<KEY>`` environment
variables, upper-cased. The plugin dispatcher reads them and passes the
values to ``Transform.run(request, settings)``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from threadline.plugins.process import (
    ProcessLimitError,
    ProcessTimeoutError,
    capture_output,
    close_process_transport,
    spawn_kwargs,
    terminate_process_tree,
)
from threadline.plugins.rate_limit import SourceRateLimiter
from threadline.plugins.registry import PluginRecord, PluginRegistryStore
from threadline_sdk import EdgeDraft, EntityDraft, EntitySnapshot, TransformResult

MAX_OUTPUT_BYTES = 1024 * 1024
MAX_ENTITIES = 500
MAX_EDGES = 2000
MAX_TIMEOUT_SECONDS = 30
GLOBAL_CONCURRENCY = 4
SETTING_ENV_PREFIX = "THREADLINE_SETTING_"
INPUT_REF = "input"
ENTITY_KEYS = frozenset({"ref", "type_id", "value", "properties"})
EDGE_KEYS = frozenset({"source_ref", "target_ref", "label", "properties"})


class TransformExecutionError(Exception):
    """A transform failed before it could write anything to the graph."""

    def __init__(self, code: str, message: str, log: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.log = log


@dataclass(frozen=True)
class TransformRunRequest:
    """Everything one transform run needs."""

    plugin: PluginRecord
    transform_id: str
    source_id: str
    timeout_seconds: int
    entity: EntitySnapshot
    settings: Mapping[str, str]


class TransformRunner:
    """Start plugin processes under the shared limits and read their results."""

    def __init__(
        self,
        registry: PluginRegistryStore,
        limiter: SourceRateLimiter | None = None,
        concurrency: int = GLOBAL_CONCURRENCY,
    ) -> None:
        self._registry = registry
        self._limiter = limiter if limiter is not None else SourceRateLimiter()
        self._semaphore = asyncio.Semaphore(concurrency)
        self._active: set[asyncio.subprocess.Process] = set()

    async def run(self, request: TransformRunRequest) -> TransformResult:
        """Run one transform and return its validated result."""
        await self._limiter.acquire(request.source_id)
        async with self._semaphore:
            return await self._execute(request)

    async def shutdown(self) -> None:
        """Kill every running child process."""
        processes = list(self._active)
        if processes:
            await asyncio.gather(
                *(terminate_process_tree(process) for process in processes),
                return_exceptions=True,
            )

    async def _execute(self, request: TransformRunRequest) -> TransformResult:
        timeout = min(request.timeout_seconds, MAX_TIMEOUT_SECONDS)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        process = await asyncio.create_subprocess_exec(
            *request.plugin.command,
            cwd=request.plugin.directory,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=build_environment(request.settings),
            **spawn_kwargs(),
        )
        self._active.add(process)
        capture_task = asyncio.create_task(self._capture(process, deadline))
        try:
            await self._send_entity(process, request, deadline)
            stdout, stderr = await capture_task
        except asyncio.CancelledError:
            capture_task.cancel()
            await asyncio.gather(capture_task, return_exceptions=True)
            with contextlib.suppress(Exception):
                await terminate_process_tree(process)
            raise
        except TransformExecutionError as error:
            await terminate_process_tree(process)
            stderr = await _captured_stderr(capture_task)
            raise TransformExecutionError(error.code, error.message, stderr) from None
        except ProcessTimeoutError as error:
            raise TransformExecutionError(
                "timeout",
                f"transform timed out after {timeout} seconds",
                redact(error.stderr, request.settings.values()),
            ) from None
        except ProcessLimitError:
            raise TransformExecutionError(
                "output_limit", f"transform wrote more than {MAX_OUTPUT_BYTES} bytes to stdout"
            ) from None
        finally:
            if not capture_task.done():
                capture_task.cancel()
                await asyncio.gather(capture_task, return_exceptions=True)
            if process.stdin is not None:
                process.stdin.close()
                with contextlib.suppress(TimeoutError, BrokenPipeError, ConnectionResetError):
                    await asyncio.wait_for(process.stdin.wait_closed(), timeout=0.5)
            # Close pipes before the event loop is torn down.
            await close_process_transport(process)
            self._active.discard(process)

        diagnostic = redact(stderr, request.settings.values())
        if process.returncode != 0:
            raise TransformExecutionError(
                "plugin_failed",
                f"plugin exited with code {process.returncode}",
                diagnostic,
            )
        return self._parse_result(stdout, request)

    async def _send_entity(
        self,
        process: asyncio.subprocess.Process,
        request: TransformRunRequest,
        deadline: float,
    ) -> None:
        payload = json.dumps(
            {
                "transform_id": request.transform_id,
                "entity": {
                    "ref": request.entity.ref,
                    "type_id": request.entity.type_id,
                    "value": request.entity.value,
                    "properties": dict(request.entity.properties),
                },
            },
            allow_nan=False,
        )
        if process.stdin is None:
            return
        try:
            process.stdin.write(payload.encode("utf-8"))
            # A plugin that never reads its input leaves the pipe buffer full;
            # the write must not outlive the run deadline.
            remaining = max(deadline - asyncio.get_running_loop().time(), 0.0)
            await asyncio.wait_for(process.stdin.drain(), timeout=remaining)
        except (BrokenPipeError, ConnectionResetError):
            # The plugin may exit before reading its input; the exit code reports it.
            return
        except TimeoutError:
            raise TransformExecutionError(
                "timeout", "plugin did not read its input before the deadline"
            ) from None
        finally:
            process.stdin.close()

    async def _capture(
        self,
        process: asyncio.subprocess.Process,
        deadline: float,
    ) -> tuple[bytes, str]:
        remaining = max(deadline - asyncio.get_running_loop().time(), 0.0)
        return await capture_output(
            process,
            stdout_limit=MAX_OUTPUT_BYTES,
            stderr_limit=64 * 1024,
            timeout=remaining,
        )

    def _parse_result(self, stdout: bytes, request: TransformRunRequest) -> TransformResult:
        try:
            document = json.loads(stdout.decode("utf-8"), parse_constant=_reject_constant)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            raise TransformExecutionError(
                "invalid_result", f"transform output is not valid JSON: {error}"
            ) from None
        if not isinstance(document, dict):
            raise TransformExecutionError(
                "invalid_result", "transform output must be a JSON object"
            )
        unknown = set(document) - {"entities", "edges"}
        if unknown:
            raise TransformExecutionError(
                "invalid_result", f"transform output has unknown keys: {sorted(unknown)}"
            )
        entities = self._parse_entities(document.get("entities", []), request)
        edges = self._parse_edges(document.get("edges", []), entities, request)
        result = TransformResult(entities=entities, edges=edges)
        self._reject_secret_echo(result, request)
        return result

    def _reject_secret_echo(self, result: TransformResult, request: TransformRunRequest) -> None:
        """Fail the run when the plugin echoed a configured secret into its output.

        The output never reaches the graph, so a secret cannot be read back through
        the API or the canvas.
        """
        secret_values = tuple(
            request.settings[setting.key]
            for setting in request.plugin.settings
            if setting.secret and setting.key in request.settings
        )
        for secret in secret_values:
            if not secret:
                continue
            for entity in result.entities:
                if secret in entity.value or _contains_secret(entity.properties, secret):
                    raise TransformExecutionError(
                        "secret_exposed",
                        "transform output contains a configured secret value",
                    )
            for edge in result.edges:
                if secret in edge.label or _contains_secret(edge.properties, secret):
                    raise TransformExecutionError(
                        "secret_exposed",
                        "transform output contains a configured secret value",
                    )

    def _parse_entities(
        self,
        raw: Any,
        request: TransformRunRequest,
    ) -> tuple[EntityDraft, ...]:
        if not isinstance(raw, list):
            raise TransformExecutionError("invalid_result", "entities must be a JSON array")
        if len(raw) > MAX_ENTITIES:
            raise TransformExecutionError(
                "limit_exceeded", f"transform returned more than {MAX_ENTITIES} entities"
            )
        drafts: list[EntityDraft] = []
        refs: set[str] = set()
        for item in raw:
            if not isinstance(item, dict):
                raise TransformExecutionError("invalid_result", "every entity must be an object")
            unknown = set(item) - ENTITY_KEYS
            if unknown:
                raise TransformExecutionError(
                    "invalid_result", f"entity has unknown keys: {sorted(unknown)}"
                )
            ref = _require_text(item.get("ref"), "entity ref")
            if ref == INPUT_REF:
                raise TransformExecutionError("invalid_result", "entity ref 'input' is reserved")
            if ref in refs:
                raise TransformExecutionError("invalid_result", f"duplicate entity ref: {ref}")
            refs.add(ref)
            type_id = _require_text(item.get("type_id"), f"entity {ref} type_id")
            value = _require_text(item.get("value"), f"entity {ref} value")
            properties = item.get("properties", {})
            if not isinstance(properties, dict):
                raise TransformExecutionError(
                    "invalid_result", f"entity {ref} properties must be a JSON object"
                )
            _require_json_value(properties, f"entity {ref} properties")
            self._validate_type(type_id, request)
            self._validate_properties(type_id, properties)
            drafts.append(EntityDraft(ref=ref, type_id=type_id, value=value, properties=properties))
        return tuple(drafts)

    def _parse_edges(
        self,
        raw: Any,
        entities: tuple[EntityDraft, ...],
        request: TransformRunRequest,
    ) -> tuple[EdgeDraft, ...]:
        if not isinstance(raw, list):
            raise TransformExecutionError("invalid_result", "edges must be a JSON array")
        if len(raw) > MAX_EDGES:
            raise TransformExecutionError(
                "limit_exceeded", f"transform returned more than {MAX_EDGES} edges"
            )
        refs = {draft.ref for draft in entities} | {INPUT_REF}
        drafts: list[EdgeDraft] = []
        for item in raw:
            if not isinstance(item, dict):
                raise TransformExecutionError("invalid_result", "every edge must be an object")
            unknown = set(item) - EDGE_KEYS
            if unknown:
                raise TransformExecutionError(
                    "invalid_result", f"edge has unknown keys: {sorted(unknown)}"
                )
            source_ref = _require_text(item.get("source_ref"), "edge source_ref")
            target_ref = _require_text(item.get("target_ref"), "edge target_ref")
            label = _require_text(item.get("label"), "edge label")
            properties = item.get("properties", {})
            if not isinstance(properties, dict):
                raise TransformExecutionError(
                    "invalid_result", "edge properties must be a JSON object"
                )
            _require_json_value(properties, "edge properties")
            for ref in (source_ref, target_ref):
                if ref not in refs:
                    raise TransformExecutionError(
                        "invalid_result", f"edge references unknown entity ref: {ref}"
                    )
            drafts.append(
                EdgeDraft(
                    source_ref=source_ref,
                    target_ref=target_ref,
                    label=label,
                    properties=properties,
                )
            )
        return tuple(drafts)

    def _validate_type(self, type_id: str, request: TransformRunRequest) -> None:
        registry = self._registry.registry
        entity_type = registry.find_entity_type(type_id)
        if entity_type is None:
            raise TransformExecutionError(
                "invalid_result", f"transform returned unknown entity type: {type_id}"
            )
        transform = registry.require_transform(request.transform_id)
        if transform.output_type_ids and type_id not in transform.output_type_ids:
            raise TransformExecutionError(
                "invalid_result",
                f"transform returned entity type {type_id} that it does not declare",
            )

    def _validate_properties(self, type_id: str, properties: Mapping[str, Any]) -> None:
        """Check the properties of one entity against its type.

        A type that declares no property specs accepts dynamic properties, because
        sources add properties the core cannot know in advance. Those properties
        must still be JSON the graph can store faithfully. A type that declares
        specs accepts only those keys, and every value must match its data type.
        """
        entity_type = self._registry.registry.find_entity_type(type_id)
        if entity_type is None:
            return
        specs = {spec.key: spec for spec in entity_type.property_specs}
        if not specs:
            return
        for key, value in properties.items():
            spec = specs.get(key)
            if spec is None:
                raise TransformExecutionError(
                    "invalid_result", f"entity type {type_id} has no property {key}"
                )
            if not _matches_data_type(value, spec.data_type):
                raise TransformExecutionError(
                    "invalid_result",
                    f"property {key} of entity type {type_id} must be a {spec.data_type}",
                )


def build_environment(settings: Mapping[str, str]) -> dict[str, str]:
    """Return the child environment with only the declared settings added."""
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith(SETTING_ENV_PREFIX)
    }
    for key, value in settings.items():
        environment[f"{SETTING_ENV_PREFIX}{key.upper()}"] = value
    return environment


async def _captured_stderr(task: asyncio.Task[tuple[bytes, str]]) -> str:
    """Return stderr captured before an input deadline stopped the child."""
    try:
        _, stderr = await task
    except ProcessTimeoutError as error:
        return error.stderr
    except (ProcessLimitError, asyncio.CancelledError):
        return ""
    return stderr


def redact(text: str, secrets: Iterable[str]) -> str:
    """Remove secret values from text that will be stored in a run log."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
    return text


def _require_json_value(value: Any, name: str) -> None:
    """Reject property values that JSON cannot carry faithfully."""
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise TransformExecutionError("invalid_result", f"{name} must hold finite numbers")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _require_json_value(item, f"{name}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TransformExecutionError("invalid_result", f"{name} keys must be strings")
            _require_json_value(item, f"{name}.{key}")
        return
    raise TransformExecutionError("invalid_result", f"{name} must be JSON-compatible")


def _matches_data_type(value: Any, data_type: str) -> bool:
    if data_type == "string":
        return isinstance(value, str)
    if data_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if data_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if data_type == "boolean":
        return isinstance(value, bool)
    return False


def _require_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TransformExecutionError("invalid_result", f"{name} must be a non-empty string")
    return value.strip()


def _contains_secret(value: Any, secret: str) -> bool:
    """Report whether parsed JSON data carries the secret at any depth."""
    if isinstance(value, str):
        return secret in value
    if isinstance(value, Mapping):
        return any(
            _contains_secret(key, secret) or _contains_secret(item, secret)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_secret(item, secret) for item in value)
    return False


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant {value}")
