# Threadline architecture

## What Threadline is

Threadline is a local OSINT link-analysis application. It stores typed entities and relationships in SQLite, runs source-specific transforms, and shows the result as an interactive Cytoscape.js graph. One analyst uses one investigation at a time on one computer. The backend, client, database, credential store, and plugin processes all run on that computer.

## Main parts

| Part | Job |
| --- | --- |
| React client | Shows investigations, the graph, inspectors, run status, plugins, and settings. |
| FastAPI API and services | Checks requests, manages investigations, starts transforms, and returns results. |
| SQLite | Stores investigations, entities, edges, transform runs, and observations. |
| Transform runner | Starts plugin processes, applies limits, checks output, and returns valid results. |
| Plugins | Query one source and return candidate entities and edges as JSON. |
| Credential store | Keeps API keys in the operating system service, outside SQLite and the graph. |

The backend never imports plugin code. Plugins use the public `threadline_sdk` package. This keeps each plugin from reading or changing application memory. The client stores only view state. SQLite owns durable findings and provenance.

API routers handle HTTP details. Services own use-case checks and run lifecycles. Repositories own SQL and transaction boundaries. The runner owns process limits and output checks. Each part has one reason to change.

## System context

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontSize": "16px", "background": "#ffffff"}}}%%
flowchart TB
    Client["React client"]
    API["FastAPI API and services"]
    Database[("SQLite")]
    Runner["Transform runner"]
    Plugin["Plugin process"]
    Sources["External OSINT sources"]
    Keyring[("Operating system credential store")]

    Client -->|"HTTP/JSON on 127.0.0.1"| API
    API -->|"reads and writes"| Database
    API -->|"reads declared settings"| Keyring
    API -->|"queues runs with settings"| Runner
    Runner <-->|"request out / result in"| Plugin
    Plugin <-->|"request out / response in"| Sources
```

The client talks to the API over loopback HTTP. The API and services read and write SQLite. The service reads the declared settings of a transform from the credential store and hands them to the runner, which injects them into the plugin environment as `THREADLINE_SETTING_<KEY>` variables. The plugin talks to its public source. Threadline does not store investigation data with a third-party service.

## How a transform runs

1. The client posts an investigation, entity, and transform ID to the API.
2. The service checks that the transform exists, the entity belongs to the investigation, the entity type fits, and required settings exist.
3. The service inserts a queued run and returns its run ID to the API.
4. The API returns HTTP 202 with the run ID to the client.
5. The runner starts the plugin process, writes one request JSON object to stdin, and reads one result JSON object from stdout.
6. The runner checks refs, types, properties, limits, and secrets. It sends the validated result to the service.
7. The service rechecks the run and investigation, then writes entities, edges, and observations in one transaction. It marks the run succeeded or failed. The client polls the run until it reaches a final state.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontSize": "16px", "background": "#ffffff"}}}%%
sequenceDiagram
    participant C as Client
    participant A as API
    participant S as Service
    participant R as Runner
    participant P as Plugin
    participant D as SQLite

    C->>A: POST transform run
    A->>S: Validate and queue
    S->>D: Insert queued run
    S-->>A: Return run id
    A-->>C: HTTP 202 and run id
    S->>R: Execute transform
    R->>P: Request JSON
    P-->>R: Result JSON
    R-->>S: Validated result
    S->>D: Commit one transaction
    C->>A: GET run status
    A-->>C: Run status
```

The run continues in the background after the API returns. A browser disconnect does not stop it. The client polls every 500 ms for up to 120 seconds. If the client changes investigations, old graph responses cannot replace the current graph.

## Data and provenance

SQLite keeps the current graph and the history of each run. Canonical entity identity is `(investigation, type, value)`. Canonical edge identity is `(investigation, source, target, label)`. A repeated transform reuses matching rows instead of copying them.

An observation stores the properties one source reported for one entity or edge during one run. Run rows store the plugin, version, transform, status, timestamps, error code, message, and a bounded log. This lets the inspector show where a fact came from and lets the client show earlier runs. Relations and provenance stay separate. An edge names the relationship between two nodes. An observation records what a source said about that node or edge.

The service persists a transform result in one transaction. The transaction upserts entities and edges and writes their observations. If any write fails, SQLite rolls back the whole transaction. A failed, timed-out, oversized, or malformed transform commits nothing to the graph.

SQLite runs in WAL mode with foreign keys and a busy timeout. One `aiosqlite` connection serves the process. A shared lock serializes reads and write transactions. Numbered SQL migrations update the schema and record `PRAGMA user_version`.

## Plugin boundary

A plugin is a local folder under `plugins/`. It contains `plugin.json` and an executable.
Discovery runs the manifest command with `--describe` appended. A run starts the command as
the manifest declares it, writes one request JSON object carrying the transform id to stdin,
and reads one result JSON object from stdout, so the executable must accept a bare
invocation. The subprocess boundary keeps plugin failures out of application memory.

The runner starts plugins without a shell. It applies these current limits:

- 30 seconds maximum per run.
- 4 concurrent runs across all plugins.
- 1 MiB maximum stdout.
- 64 KiB captured stderr.
- 500 entities per result.
- 2,000 edges per result.

The runner rejects unknown JSON keys, invalid refs, unknown types, invalid properties, non-finite numbers, and exposed secrets.

| Boundary | Rule | Failure result |
| --- | --- | --- |
| Plugin process | Runs in a child process and exchanges JSON only. | A source error marks the run failed. |
| Runner | Enforces time, output, ref, type, property, and secret checks. | Timeout or bad output writes nothing. |
| Service and SQLite | Write graph rows and observations in one transaction. | A write failure rolls back the transaction. |
| Credential store | Hands declared values to the runner, which injects them into the child environment. | Exposed secret values reject the result. |

Plugin folders are trusted local code. They run with the analyst's permissions. The runner limits damage from broken plugins, but it does not sandbox hostile code.

Threadline currently ships 6 transforms in 2 plugins. The `infrastructure` plugin has 5 keyless transforms for certificate transparency, DNS, reverse DNS, and RDAP. The `shodan` plugin has 1 keyed transform for IP services. A keyed transform stays unavailable until its API key exists in the credential store.

## Client and local storage

The React client keeps investigation selection, graph data, selection, filters, panels, layout, run state, and logs in one reducer, plus the undo and redo stacks of analyst graph edits. Cytoscape.js owns graph rendering. The graph adapter applies snapshots incrementally, so it adds, updates, or removes only changed nodes and edges. [docs/client.md](client.md) describes the client in detail.

The backend serves the built client and API from one local process. Development uses Vite on port 5173 with API proxying to port 8000. The production path serves `client/dist` from FastAPI. The application creates `data/` and `plugins/` at startup. SQLite lives in `data/threadline.db`. API keys live in the operating system credential store.

The MVP has no authentication or multi-user support. Every listener must bind to `127.0.0.1`. The target is smooth use with a few thousand nodes and edges. The client does not page or virtualize the graph.

## Build and run

See [docs/running.md](running.md) for setup, build, startup, checks, and plugin commands.
[docs/api.md](api.md) lists the HTTP surface, and
[docs/contributing.md](contributing.md) lists the checks a change must pass.

## Limits and extension points

- Target a few thousand nodes, not tens of thousands.
- Add a source as a local plugin folder with a manifest and JSON protocol.
- Add entity types and settings through plugin metadata.
- Add schema fields through numbered SQLite migrations.
- Keep Python as the only transform SDK in this release.
- Do not add a remote registry, remote transform server, or remote plugin distribution.
- Do not add multi-user access, authentication, or shared investigations yet.
- Add GraphML or MTGX import and export later without changing the entity model.
