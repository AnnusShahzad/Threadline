# Threadline architecture

Threadline is one local application in four parts: a storage layer over SQLite, a
transform engine that runs plugins as child processes, a FastAPI backend, and a
React client. Every part runs on the investigator's machine, and every part talks
to the others through narrow, explicit contracts.

```mermaid
flowchart LR
    subgraph Client["Client (React + Cytoscape.js)"]
        UI[Menus, toolbar, panels]
        GRAPH[Graph canvas]
    end
    subgraph Backend["Backend (FastAPI, asyncio)"]
        API[HTTP API]
        REG[Plugin registry]
        RUN[Transform runner]
        SVC[Graph and run services]
    end
    subgraph Storage["Storage (SQLite, WAL)"]
        DB[(investigations, entities, edges, runs, observations)]
    end
    subgraph Plugins["Plugin folders (drop-in)"]
        P1[infrastructure]
        P2[shodan]
    end
    subgraph OS["Operating system"]
        KEY[Credential store]
    end
    UI --> API
    GRAPH --> API
    API --> SVC
    API --> REG
    SVC --> RUN
    RUN -->|stdin JSON / stdout JSON| P1
    RUN -->|stdin JSON / stdout JSON| P2
    SVC --> DB
    RUN --> KEY
```

## Boundaries

| Part | Owns | Never does |
| --- | --- | --- |
| Storage | Rows, transactions, identity | Source calls, HTTP shapes |
| Services | Use-case transactions and lifecycle | SQL strings, plugin imports |
| Plugin registry | Metadata of discovered folders | Import plugin code |
| Transform runner | Process limits, rate limits, output validation | Decide what a source means |
| Plugin | One source, one bounded answer | Write to the database, log secrets |
| Client | Graph rendering and interaction | Persist findings itself |

Two rules keep the boundaries real. Core never imports plugin code, so a plugin
cannot reach into application state. A plugin never imports core, so it cannot
depend on internal helpers that change between releases. The only shared surface
is `threadline_sdk`, which holds value objects and abstract bases.

## Request and transform sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Backend API
    participant S as Transform service
    participant R as Runner
    participant P as Plugin process
    participant D as SQLite

    C->>A: POST /api/transform-runs (investigation, entity, transform)
    A->>S: start_run
    S->>S: validate transform, entity type, required settings
    S->>D: insert queued run
    S-->>A: 202 + run id
    A-->>C: run id
    S->>R: run(transform_id, entity snapshot, settings)
    R->>R: acquire per-source rate limit slot
    R->>P: spawn plugin, send request JSON on stdin
    P->>P: call source, build entities and edges
    P-->>R: one result JSON object on stdout
    R->>R: validate refs, types, properties, limits
    R-->>S: TransformResult
    S->>D: one transaction: upsert graph, write observations
    S->>D: after commit, mark run succeeded
    C->>A: poll run state
    A-->>C: succeeded or failed with counts
```

The run is asynchronous. The client receives a run id immediately and polls for
the terminal state, so a browser disconnect never cancels a run.

## Transactions and atomicity

A transform result becomes graph data in exactly one transaction. The service
upserts canonical entities and edges and writes the run observations in the same
transaction, so graph rows and observations always agree. The run's success
status is updated after that transaction commits. If any step inside the
transaction fails, it rolls back and the run is marked failed. A failed,
timed-out, oversized, or malformed transform therefore writes nothing at all.

Canonical identity is `(investigation, type, value)` for entities and
`(source, target, label)` for edges. Re-running the same transform on the same
node reuses the existing node and adds a new observation instead of duplicating
the node.

## Plugin process boundary

A plugin is a folder with a `plugin.json` manifest and an executable. Discovery
runs `plugin.py --describe` in that folder, reads one metadata object, and
validates it. Execution sends one request object on stdin and reads one result
object from stdout.

```mermaid
flowchart TD
    A[manifest plugin.json] --> B[spawn: plugin.py --describe]
    B --> C{one JSON object?}
    C -- no --> D[folder disabled with reason]
    C -- yes --> E[validate ids, types, settings, timeout]
    E --> F[registry indexes plugin, entities, transforms]
    F --> G[analyst starts a run]
    G --> H[spawn: plugin.py --run]
    H --> I[request JSON on stdin]
    I --> J[one result JSON object on stdout]
    J --> K{valid?}
    K -- no --> L[run failed, nothing written]
    K -- yes --> M[one transaction commits the graph]
```

The runner owns process limits: four concurrent runs, a 30 second ceiling, one
MiB of stdout, 500 entities, and 2000 edges. The plugin owns only its source.
Output that breaks a limit kills the child before anything is committed.

## Provenance

Each run stores the plugin, version, transform, timestamps, status, and a
bounded log. Each observation stores the properties a source reported for one
entity or edge during that run. Observations stay separate from canonical rows,
so an analyst can see what changed between two pivots and when the same fact
arrived from two different sources.

## Secrets

API keys never enter the database, the API responses, the logs, or the graph.
The backend stores them in the operating system credential store and injects
only the values a transform declares, as `THREADLINE_SETTING_<KEY>` environment
variables in the child process. The runner removes those variables from captured
output before the text is stored. A plugin that misuses a key can still leak it
into its own stderr, so plugins must never echo a setting value.

## Scale

The target is one investigation with 3,000 entities and 6,000 edges on one
workstation. The graph load is two bounded queries plus observations, and the
client patches the canvas incrementally rather than rebuilding it. Client-side
filtering and three layouts keep a large graph navigable. Work above a few
thousand nodes is out of scope; the backend does not page the graph and the
client does not virtualise it.

## Future seams

- One documented GraphML dialect for import and export, mapped onto the same
  entity model.
- A public registry and transform distribution, behind the same metadata
  contract this document already describes.
- Runtime entity-schema editing, once the built-in types stop changing.
- Multi-user collaboration, which needs its own threat model and storage design.
