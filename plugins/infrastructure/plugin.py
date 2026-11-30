"""Entry point for the infrastructure plugin.

``--describe`` prints deterministic metadata. ``--run`` reads one transform
request from stdin, runs the requested transform, and prints one result object.
Only JSON crosses this boundary, so Threadline never imports plugin code.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from typing import Any

from transforms import ENTITIES, TRANSFORMS

from threadline_sdk import (
    EdgeDraft,
    EntityDraft,
    EntitySnapshot,
    PluginDefinition,
    PluginExecutionError,
    Transform,
    TransformRequest,
    TransformResult,
)

PLUGIN = PluginDefinition(
    plugin_id="infrastructure",
    version="0.1.0",
    entities=ENTITIES,
    transforms=TRANSFORMS,
)
SETTING_ENV_PREFIX = "THREADLINE_SETTING_"
INPUT_REF = "input"
MAX_ERROR_CHARS = 200


def main(argv: list[str]) -> int:
    """Run one plugin mode and return its exit code."""

    if len(argv) == 1 and argv[0] == "--describe":
        sys.stdout.write(PLUGIN.to_metadata().to_json())
        sys.stdout.write("\n")
        return 0
    if not argv or (argv[0] == "--run" and len(argv) <= 2):
        return run(argv[1] if len(argv) == 2 else None)
    sys.stderr.write("usage: plugin.py --describe | --run <transform_id>\n")
    return 2


def run(transform_id: str | None) -> int:
    """Run one transform and print its result."""

    secrets: list[str] = []
    try:
        request, requested_id = read_request(sys.stdin)
        transform = find_transform(transform_id or requested_id)
        secrets = declared_secret_values(transform)
        result = transform.run(request, read_settings(transform))
        payload = json.dumps(encode_result(result), allow_nan=False)
    except PluginExecutionError as error:
        sys.stderr.write(f"{one_line(redact(str(error), secrets))}\n")
        return 1
    except Exception as error:
        detail = redact(f"{type(error).__name__}: {error}", secrets)
        sys.stderr.write(f"plugin failed: {one_line(detail)}\n")
        return 1
    sys.stdout.write(payload)
    sys.stdout.write("\n")
    return 0


def one_line(text: str) -> str:
    """Return text as one line, capped, so a diagnostic stays readable."""

    collapsed = " ".join(text.split())
    if len(collapsed) > MAX_ERROR_CHARS:
        collapsed = collapsed[: MAX_ERROR_CHARS - 1] + "…"
    return collapsed


def find_transform(transform_id: str | None) -> Transform:
    """Return the transform with the requested identifier."""

    if transform_id:
        for transform in TRANSFORMS:
            if transform.transform_id == transform_id:
                return transform
        raise PluginExecutionError(f"unknown transform id {transform_id}")
    if len(TRANSFORMS) == 1:
        return TRANSFORMS[0]
    raise PluginExecutionError("no transform id was requested")


def read_request(stream: Any) -> tuple[TransformRequest, str | None]:
    """Return the request read from stdin and the transform id it names."""

    try:
        payload = json.load(stream)
    except json.JSONDecodeError:
        raise PluginExecutionError("request is not valid JSON") from None
    if not isinstance(payload, dict):
        raise PluginExecutionError("request must be a JSON object")
    entity_payload = payload.get("entity", payload)
    if not isinstance(entity_payload, dict):
        raise PluginExecutionError("request entity must be a JSON object")
    properties = entity_payload.get("properties", {})
    if not isinstance(properties, dict):
        raise PluginExecutionError("request entity properties must be a JSON object")
    type_id = entity_payload.get("type_id")
    value = entity_payload.get("value")
    if not isinstance(type_id, str) or not type_id.strip():
        raise PluginExecutionError("request entity needs a type id")
    if not isinstance(value, str) or not value.strip():
        raise PluginExecutionError("request entity needs a string value")
    requested_id = payload.get("transform_id")
    entity = EntitySnapshot(
        ref=INPUT_REF,
        type_id=type_id.strip(),
        value=value.strip(),
        properties=properties,
    )
    return TransformRequest(entity=entity), requested_id if isinstance(requested_id, str) else None


def read_settings(transform: Transform) -> Mapping[str, str]:
    """Return the declared settings this transform received."""

    settings: dict[str, str] = {}
    for setting in transform.settings:
        value = os.environ.get(f"{SETTING_ENV_PREFIX}{setting.key.upper()}", "")
        if value:
            settings[setting.key] = value
    return settings


def declared_secret_values(transform: Transform) -> list[str]:
    """Return the secret values this transform may hold, for redaction."""

    values: list[str] = []
    for setting in transform.settings:
        if not setting.secret:
            continue
        value = os.environ.get(f"{SETTING_ENV_PREFIX}{setting.key.upper()}", "")
        if value:
            values.append(value)
    return values


def redact(text: str, secrets: list[str]) -> str:
    """Remove secret values from text that leaves the plugin."""

    for secret in secrets:
        text = text.replace(secret, "[redacted]")
    return text


def encode_result(result: TransformResult) -> dict[str, Any]:
    """Return one JSON object the runner can validate.

    The SDK holds no serializer for the wire shape, and a plugin folder must
    stay self-contained, so each plugin keeps its own copy of this encoding.
    """

    return {
        "entities": [encode_entity(entity) for entity in result.entities],
        "edges": [encode_edge(edge) for edge in result.edges],
    }


def encode_entity(entity: EntityDraft) -> dict[str, Any]:
    """Return one entity in the wire shape."""

    return {
        "ref": entity.ref,
        "type_id": entity.type_id,
        "value": entity.value,
        "properties": dict(entity.properties),
    }


def encode_edge(edge: EdgeDraft) -> dict[str, Any]:
    """Return one edge in the wire shape."""

    return {
        "source_ref": edge.source_ref,
        "target_ref": edge.target_ref,
        "label": edge.label,
        "properties": dict(edge.properties),
    }


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
