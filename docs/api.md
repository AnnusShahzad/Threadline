# The Threadline HTTP API

One local process serves the built client, the landing page, and the JSON API. Every
endpoint lives under `/api/`. The listener binds to `127.0.0.1`, there is no
authentication, and no CORS is configured because the client is served from the same
origin. Treat every endpoint as reachable by any process on the machine.

The API surface is defined by the routers in `src/threadline/api/`: `health`,
`investigations`, `graph`, `plugins`, `runs`, and `settings`. Response bodies use snake_case
field names, and request bodies are JSON.

## Errors

`src/threadline/main.py` maps expected failures to one JSON shape:

```json
{"code": "not_found", "message": "investigation x does not exist", "details": {}}
```

| HTTP | `code` | Raised when |
| --- | --- | --- |
| 404 | `not_found` | an investigation, entity, edge, run, or setting does not exist |
| 409 | `conflict` | a rename would collide with an existing entity, a required setting is missing, or the plugin is disabled |
| 422 | `invalid` | the request body or path fails validation |
| 422 | `plugin_contract` | plugin metadata could not be read |
| 503 | `credentials_unavailable` | the OS credential service cannot store or read a value |
| 503 | `database_unavailable` | SQLite is busy or unavailable |

Request bodies that fail Pydantic validation also answer 422 with `code` `invalid` and the
individual messages under `details.errors`. A missing client build answers 503 with a plain
text hint at `/app/`, not JSON.

## Health

`GET /api/health` answers 200 with `{"status": "ok", "database": "ok"}` when a `SELECT 1`
succeeds, and 503 with `{"status": "degraded", "database": "unavailable"}` when SQLite
cannot be queried.

## Investigations

Prefix: `/api/investigations`.

| Method | Path | Body | Success |
| --- | --- | --- | --- |
| POST | (prefix) | `{"title": "..."}` | 201, one investigation |
| GET | (prefix) | | 200, every investigation |
| GET | `/{investigation_id}` | | 200, one investigation |
| PUT, PATCH | `/{investigation_id}` | `{"title": "..."}` | 200, the renamed investigation |
| DELETE | `/{investigation_id}` | | 204 |

An investigation carries `id`, `title`, `created_at`, and `updated_at` as ISO-8601 UTC text.
Deleting one cascades to its entities, edges, runs, and observations.

## Entities and edges

Prefix: `/api`.

| Method | Path | Body | Success |
| --- | --- | --- | --- |
| POST | `/investigations/{id}/entities` | `{"type": "domain", "value": "example.com", "properties": {}}` | 201, the canonical entity |
| GET | `/investigations/{id}/entities` | | 200, the investigation's entities |
| PATCH | `/entities/{entity_id}` | `{"value": "example.org"}` | 200, the renamed entity |
| DELETE | `/entities/{entity_id}` | | 204 |
| POST | `/investigations/{id}/edges` | `{"source_id": "...", "target_id": "...", "label": "resolved to", "properties": {}}` | 201, the canonical edge |
| GET | `/investigations/{id}/edges` | | 200, the investigation's edges |
| DELETE | `/edges/{edge_id}` | | 204 |
| GET | `/investigations/{id}/graph` | | 200, the graph snapshot |

Canonical entity identity is `(investigation, type, value)`, and canonical edge identity is
`(investigation, source_id, target_id, label)`, so a repeated POST returns the existing row
rather than adding a second one. An edge carries a `transform` field that is null for links the
analyst drew by hand.

The graph snapshot returns `entities`, `edges`, and `observations`. Every observation names
its `run_id` and either `entity_id` or `edge_id`, which is how the inspector separates an
observed property set from an analyst property.

`GET /api/entity-types` returns every entity type the canvas can draw: the built-in types
plus the types plugins contribute, each with `type_id`, `label`, `category`, `icon`, and
`property_specs`.

## Plugins

| Method | Path | Body | Success |
| --- | --- | --- | --- |
| GET | `/api/plugins` | | 200, registry |
| POST | `/api/plugins/refresh` | | 200, registry |

The registry carries two lists: `plugins` and `entity_types`. Each plugin reports `id`,
`name`, `version`, `enabled`, `reason`, `command`, its `entities` and `transforms`, its
declared `settings` with a `configured` flag, and the `missing_settings` that are required
but not stored. A stored setting value is never part of any response. `POST /api/plugins/refresh`
rediscovers the folders under `plugins/` and replaces the registry in one step.

## Transform runs

| Method | Path | Body | Success |
| --- | --- | --- | --- |
| POST | `/api/transform-runs` | `{"investigation_id": "...", "entity_id": "...", "transform_id": "domain_to_dns_records"}` | 202, `{"run_id": "...", "status": "queued"}` |
| GET | `/api/transform-runs/{run_id}` | | 200, one run |

A queued run keeps executing after the 202 is sent, so the client polls `GET` until the
status reaches `succeeded` or `failed`. One run reports `plugin_id`, `transform_id`,
`status`, `entity_count`, `edge_count`, `error_code`, `error_message`, a bounded `log`, and
its `created_at`, `started_at`, and `completed_at` timestamps. A failed run has written
nothing to the graph.

Validation happens before the run is queued: an unknown transform, a disabled plugin, an
entity from another investigation, an entity type the transform does not accept, and a
missing required setting each fail the request with 404, 409, or 422 instead of queueing work.

## Settings

Prefix: `/api/settings`. A setting id is `<plugin_id>.<setting_key>`, for example
`shodan.api_key`.

| Method | Path | Body | Success |
| --- | --- | --- | --- |
| GET | (prefix) | | 200, `{"settings": [...], "available": true, "error": null}` |
| PUT | `/{setting_id}` | `{"value": "..."}` | 204 |
| DELETE | `/{setting_id}` | | 204 |

`GET` lists the settings every discovered plugin declares, each with `setting_id`, `label`,
`required`, `secret`, and `configured`. When the credential service is unavailable the
answer still returns 200 with `available` false and an `error` message, because a
listing must not depend on the credential store answering. `PUT` and `DELETE` answer 404
for a setting no plugin declares, and 503 with `credentials_unavailable` when the credential
service cannot be used.