# Writing a Threadline plugin

A plugin is a folder that Threadline discovers at startup. It contributes entity
types and transforms, runs in its own process, and exchanges only JSON with the
application. Plugins are trusted local code: they run with the analyst's
permissions and are not sandboxed.

Drop a folder into `plugins/` and refresh the plugin registry. No core change
and no rebuild is needed.

## Folder layout

```text
plugins/
  my_source/
    plugin.json
    plugin.py
    transforms.py
```

`plugin.json` names the plugin and points at its executable. `{python}` is
replaced with the interpreter Threadline itself runs, so the plugin can import
the installed `threadline_sdk`.

```json
{
  "id": "my_source",
  "name": "My Source",
  "version": "0.1.0",
  "command": ["{python}", "plugin.py"]
}
```

The plugin id must match `^[a-z][a-z0-9_.-]{1,63}$` and the version must be a
semantic version. The command runs without a shell, so it must be an argument
array.

## What discovery checks

Discovery runs `plugin.json` and `--describe` through the same validation, so a
folder that breaks a rule appears in the plugin list with `enabled` false and a
`reason` instead of failing the server. The rules:

- `{python}` resolves to the interpreter Threadline itself runs, and a command
  entry that names a shell (`sh`, `bash`, `cmd`, `powershell`, and the rest) is
  rejected.
- Entity `type_id`, `transform_id`, and `source_id` must match the same
  identifier pattern as the plugin id.
- Each entity `icon` must be a Lucide icon name: `^[a-z][a-z0-9-]*$`.
- Each `timeout_seconds` must be an integer between 1 and 30.
- Each property `data_type` must be one of `string`, `integer`, `number`, or
  `boolean`.
- Each setting `key` must start with a letter and hold letters, digits, and
  underscores, and a transform may only reference settings the plugin declares.
- A plugin that registers an entity type or transform id the core or another
  plugin already owns is disabled, and so is every copy of a duplicated plugin
  id.
- A transform whose input or output type is not a built-in type and not a type
  an enabled plugin contributes disables the plugin.
- The SDK rejects blank or duplicated identifiers, two declarations of the same
  setting key that disagree, and a `timeout_seconds` that is not a positive
  integer, at metadata time.

## The complete example

This plugin adds one entity type and one transform that reads a public source.

### `transforms.py`

```python
"""My source transform."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from threadline_sdk import (
    EdgeDraft,
    EntityDefinition,
    EntityDraft,
    PluginExecutionError,
    PropertySpec,
    Transform,
    TransformRequest,
    TransformResult,
)


class Host(EntityDefinition):
    """One host the source reports."""

    type_id = "host"
    label = "Host"
    category = "Network"
    icon = "server"
    property_specs = (PropertySpec(key="asn", label="ASN", data_type="integer"),)

    def normalize(self, value: str) -> str:
        return value.strip().lower()


class HostToBanners(Transform):
    """Read the banners of one host."""

    transform_id = "host_to_banners"
    label = "Host to Banners"
    input_type_ids = ("domain",)
    output_type_ids = ("host",)
    source_id = "my_source"
    timeout_seconds = 20

    def run(self, request: TransformRequest, settings: Mapping[str, str]) -> TransformResult:
        """Return one host entity per banner the source reports."""

        host = request.entity.value.strip().lower()
        banners = self._fetch(host)
        entities: list[EntityDraft] = []
        edges: list[EdgeDraft] = []
        for index, banner in enumerate(banners):
            ref = f"host:{host}:{index}"
            entities.append(
                EntityDraft(
                    ref=ref,
                    type_id="host",
                    value=f"{host}:{index}",
                    properties={"asn": 64500},
                )
            )
            edges.append(
                EdgeDraft(
                    source_ref=request.entity.ref,
                    target_ref=ref,
                    label="has_banner",
                )
            )
        return TransformResult(entities=tuple(entities), edges=tuple(edges))

    def _fetch(self, host: str) -> list[str]:
        """Return the banners this host exposes."""

        try:
            import httpx
        except ModuleNotFoundError as error:
            raise PluginExecutionError("httpx is required for this transform") from error
        try:
            with httpx.Client(timeout=20.0, follow_redirects=True) as client:
                response = client.get(f"https://example.invalid/{host}/banners")
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPStatusError as error:
            raise PluginExecutionError(
                f"the source answered with HTTP {error.response.status_code}"
            ) from None
        except httpx.HTTPError:
            raise PluginExecutionError("the source could not be reached") from None
        except ValueError:
            raise PluginExecutionError("the source returned malformed JSON") from None
        if not isinstance(payload, list):
            raise PluginExecutionError("the source returned an unexpected payload")
        return [str(item) for item in payload][:50]


ENTITIES = (Host(),)
TRANSFORMS = (HostToBanners(),)
```

### `plugin.py`

```python
"""Entry point for my_source."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from typing import Any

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

from transforms import ENTITIES, TRANSFORMS

PLUGIN = PluginDefinition(
    plugin_id="my_source",
    version="0.1.0",
    entities=ENTITIES,
    transforms=TRANSFORMS,
)
SETTING_ENV_PREFIX = "THREADLINE_SETTING_"
MAX_ERROR_CHARS = 200


def main(argv: list[str]) -> int:
    if len(argv) == 1 and argv[0] == "--describe":
        sys.stdout.write(PLUGIN.to_metadata().to_json())
        sys.stdout.write("\n")
        return 0
    if not argv or (argv[0] == "--run" and len(argv) <= 2):
        return run(argv[1] if len(argv) == 2 else None)
    sys.stderr.write("usage: plugin.py --describe | --run <transform_id>\n")
    return 2


def run(transform_id: str | None) -> int:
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
        collapsed = collapsed[: MAX_ERROR_CHARS - 1] + "..."
    return collapsed


def redact(text: str, secrets: list[str]) -> str:
    """Remove secret values from text that leaves the plugin."""

    for secret in secrets:
        text = text.replace(secret, "[redacted]")
    return text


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


def find_transform(transform_id: str | None) -> Transform:
    if transform_id:
        for transform in TRANSFORMS:
            if transform.transform_id == transform_id:
                return transform
        raise PluginExecutionError(f"unknown transform id {transform_id}")
    if len(TRANSFORMS) == 1:
        return TRANSFORMS[0]
    raise PluginExecutionError("no transform id was requested")


def read_request(stream: Any) -> tuple[TransformRequest, str | None]:
    payload = json.load(stream)
    entity_payload = payload.get("entity", payload)
    properties = entity_payload.get("properties", {})
    type_id = entity_payload.get("type_id")
    value = entity_payload.get("value")
    if not isinstance(type_id, str) or not type_id.strip():
        raise PluginExecutionError("request entity needs a type id")
    if not isinstance(value, str) or not value.strip():
        raise PluginExecutionError("request entity needs a string value")
    entity = EntitySnapshot(
        ref="input",
        type_id=type_id.strip(),
        value=value.strip(),
        properties=properties,
    )
    requested_id = payload.get("transform_id")
    return TransformRequest(entity=entity), requested_id if isinstance(requested_id, str) else None


def read_settings(transform: Transform) -> Mapping[str, str]:
    settings: dict[str, str] = {}
    for setting in transform.settings:
        value = os.environ.get(f"{SETTING_ENV_PREFIX}{setting.key.upper()}", "")
        if value:
            settings[setting.key] = value
    return settings


def encode_result(result: TransformResult) -> dict[str, Any]:
    """Return one JSON object the runner can validate.

    The SDK holds no serializer for the wire shape, and a plugin folder must
    stay self-contained, so each plugin keeps its own copy of this encoding.
    """
    return {
        "entities": [
            {
                "ref": entity.ref,
                "type_id": entity.type_id,
                "value": entity.value,
                "properties": dict(entity.properties),
            }
            for entity in result.entities
        ],
        "edges": [
            {
                "source_ref": edge.source_ref,
                "target_ref": edge.target_ref,
                "label": edge.label,
                "properties": dict(edge.properties),
            }
            for edge in result.edges
        ],
    }


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

## Dispatch contract

`plugin.py` supports two modes.

`--describe` writes one deterministic metadata object to stdout and exits. It
makes no network calls, so discovery never depends on a source being reachable.
The metadata names the plugin, its entity types, its transforms, and the settings
it needs.

`--run` reads one request object from stdin and writes one result object to
stdout:

```json
{"transform_id": "host_to_banners", "entity": {"ref": "input", "type_id": "domain", "value": "example.com", "properties": {}}}
```

Threadline itself starts the manifest command with no extra argument, so the
dispatcher must treat a bare invocation exactly like `--run` and read the
transform id from the envelope.

The transform id arrives in the request envelope. A plugin that exposes exactly
one transform may also be invoked without one, and the transform id may be passed
as the argument after `--run`. A plugin that exposes several transforms must
receive the id in the envelope; without it, the dispatcher refuses the request
rather than guessing.

The result object carries the entities and edges the transform found:

```json
{
  "entities": [{"ref": "host:example.com:0", "type_id": "host", "value": "example.com:0", "properties": {"asn": 64500}}],
  "edges": [{"source_ref": "input", "target_ref": "host:example.com:0", "label": "has_banner", "properties": {}}]
}
```

## Refs and edges

Each returned entity carries a `ref` that is unique inside one result. The
reserved ref `input` refers to the entity the transform ran on. Edges point at
`input` or at a ref returned in the same result, so the runner can check that
every edge resolves without guessing.

Refs are local to one run. The application maps them onto canonical entities by
type and value, so two runs that find the same host converge on one node.

## Properties

An entity type declares the properties it accepts. A type with declared
property specs accepts only those keys, and every value must match the declared
data type. A type with no declared specs accepts any property, which is how a
source can add facts the core cannot know in advance.

So a plugin that reports a property on a built-in type must first check that the
core declares it. Reporting an undeclared property fails the whole run, because
the runner validates the result before anything reaches the graph.

## Typed settings

A transform declares the settings it needs. A secret setting is masked in the
settings screen and never returned by the API.

```python
settings = (SettingSpec(key="api_key", label="Source API key", required=True, secret=True),)
```

The backend stores the value under `<plugin_id>.<setting_key>`, for example
`my_source.api_key`, and injects it into the child process as
`THREADLINE_SETTING_API_KEY`. A required setting that is missing keeps the
transform disabled, so the analyst is never asked to supply a key mid-run.

A plugin reads its settings from that environment variable and never asks the
analyst for one again:

```python
api_key = settings.get("api_key", "").strip()
if not api_key:
    raise PluginExecutionError("the api_key setting is not configured")
```

Never echo a setting value into an error message, a log line, or a persisted
property. The backend redacts known secrets from captured output, but a plugin
that writes a key into a graph property defeats that protection. A dispatcher
that reports a failure should also redact the declared secrets from its own
message and keep it on one line, so a captured log never carries a key or a
stack of noise.

A keyed source also deserves a slow request budget. Shodan, for example, allows
one request per second, so its transform reports the source id `shodan` and the
backend spaces those runs apart.

## Failure behaviour

A transform signals a source failure by raising `PluginExecutionError` with a
short, actionable message. The dispatcher writes that message to stderr and
exits with code 1. The runner then fails the run and commits nothing.

The plugin writes one complete JSON object to stdout or nothing at all. A
partial result is a failed run, not a smaller graph. Do not print progress
lines to stdout; stderr is captured as the run log.

Every source call needs a timeout, and every answer needs a bound. The runner
kills a child that exceeds 30 seconds, writes more than one MiB, returns more
than 500 entities, or returns more than 2000 edges.

A transform that makes several calls in one run must share one deadline. Give
the transform a budget below its declared timeout, then let each call take the
time that is left, so a slow source fails inside the plugin instead of being
killed by the runner.

Read a response body through a byte cap as well. Streaming the body and
counting the bytes keeps one oversized answer from filling memory, and the
plugin rejects it with a short message.

## Rate limits

The `source_id` on a transform groups runs against the same provider. The runner
spaces those runs apart, so two transforms that hit one service share its
pacing. Give a transform the source id of the service it calls, not of the
folder it lives in. A plugin that makes several calls in one run should pace
those calls itself.

A retry belongs inside that budget too. Retry an overloaded source only when
the wait still fits in the remaining time, and honour a `Retry-After` header
without letting it grow past the budget. A source that stays overloaded ends
the run with a short message.

## Trust boundary

Plugins are trusted local code, exactly like the scripts an analyst runs by
hand. They execute with the analyst's permissions, so a plugin can read local
files and reach the network. The process boundary limits damage rather than
preventing it: a runaway plugin is killed, its output is bounded, and its
results are discarded if they do not validate.

Keep plugins to one source each, read only, and side-effect free. Do not write
to the database, do not start other processes, and do not depend on files
outside the plugin folder.

## Testing a plugin

`--describe` needs no network and no credentials, so it is the fastest check:

```bash
uv run python plugins/my_source/plugin.py --describe
uv run python -m compileall plugins
```

To exercise a transform, feed it a request object on stdin:

```bash
echo '{"transform_id": "host_to_banners", "entity": {"ref": "input", "type_id": "domain", "value": "example.com", "properties": {}}}' \
  | uv run python plugins/my_source/plugin.py --run
```

A source that needs a key also needs the environment variable the runner would
inject. The assignment has to cover the plugin command, not just the `echo`
that feeds it, so write the request to a file first:

```bash
echo '{"transform_id": "host_to_banners", "entity": {"ref": "input", "type_id": "domain", "value": "example.com", "properties": {}}}' > request.json
THREADLINE_SETTING_API_KEY='your-key' \
  uv run python plugins/my_source/plugin.py --run < request.json
```
