# Threadline

An open-source, Maltego-style link-analysis framework for OSINT investigations. Start from one
entity (a domain, IP address, email or username), run transforms on it, and explore the graph
that comes back.

Maltego popularised this workflow but is proprietary and built around a closed transform
ecosystem. Open-source alternatives such as SpiderFoot, theHarvester and Recon-ng automate
collection without centring on interactive graph pivoting. Threadline fills that gap: local,
inspectable, and extensible through a transform format anyone can implement.

## Status

The MVP runs on one machine. An investigator creates an investigation, adds entities, runs
transforms from a context menu, and reads a graph that keeps the provenance of every finding.
Plugins run as separate processes, so a failing source cannot corrupt a graph, and API keys stay
in the operating system credential store instead of the database.

Still ahead: Maltego GraphML and MTGX interoperability, a public plugin registry, multi-user
collaboration, and graphs far beyond a few thousand nodes.

## Running it locally

Requires Python 3.12, [uv](https://docs.astral.sh/uv/) and Node.js 20 or newer.

    uv sync
    uv run uvicorn threadline.main:app --port 8000

The client is served from `client/dist`, which is a build artifact:

    cd client
    npm install
    npm run build

While working on the client, `npm run dev` serves it on port 5173 and proxies `/api` to the
backend. Backend checks are `uv run pytest`, `uv run ruff check .` and `uv run mypy src`.
[docs/running.md](docs/running.md) covers setup and troubleshooting;
[docs/contributing.md](docs/contributing.md) lists the checks a change must pass.

## What the MVP covers

- Typed entities and edges in SQLite, with Maltego-style type names where practical.
- A desktop-style client: full menu bar, compact icon toolbar, graph canvas, inspector, status
  bar, and a logs drawer. Every node shows one icon above its value.
- Analyst graph edits with undo and redo, plus manual links between findings that stay
  separate from transform results.
- A workspace that adapts: rebindable keyboard shortcuts, resizable and collapsible panes, and
  a palette row dragged straight onto the canvas.
- Drop-folder plugins discovered from a local `plugins/` folder, each a manifest plus an
  executable that speaks JSON over stdin and stdout.
- An isolated runner with timeouts, concurrency limits, per-source rate limiting, and strict
  output validation. A failed or malformed transform commits nothing.
- Six starter transforms: five keyless ones over certificate transparency, DNS, and RDAP,
  plus one keyed source (Shodan).
- API keys entered, changed, and removed inside the application. Keyed transforms stay disabled
  until a key exists, and key values never reach the browser, the database, or the logs.
- A reproducible demonstration investigation, documented end to end in [docs/demo.md](docs/demo.md).

## Using Threadline

1. Create an investigation: a graph plus the metadata describing it, stored on your machine.
2. Add the entity you already know: a domain, IP address, email or username.
3. Run a transform on it. The context menu offers the transforms that accept that entity type;
   those needing an API key stay disabled until the key is set in Settings.
4. Read the graph. New entities land beside the seed, joined by edges that name the relation
   between them, such as `has_subdomain` or `resolves_to`. Which transform produced a finding
   is recorded separately as provenance, so relation and provenance never get confused.
5. Pivot. Any result can be transformed in turn, which is how one domain becomes subdomains,
   addresses, DNS records, and a registration record.
6. Inspect or prune. Select a node to see its properties and where they came from; delete an
   expansion you do not want without disturbing the rest of the graph. Analyst edits (adding,
   renaming, and deleting entities and links) are undoable, and a link you draw by hand is
   recorded as manual rather than as a transform finding.

## Architecture

Four components, all on the investigator's machine, so investigation data never depends on a
third-party service:

| Component | Responsibility |
| --- | --- |
| Storage | entities, edges, runs, and observations in SQLite |
| Transform engine | discovers, validates, and runs plugins in child processes |
| Backend | FastAPI + asyncio API for investigations, entities, transforms, and settings |
| Client | React shell with a Cytoscape.js graph canvas |

Transform execution is a subprocess boundary: one request arrives as JSON on stdin, one result
object leaves on stdout. Only JSON crosses it, so the format stays language-agnostic even though
Python is the only implementation shipped this milestone. [docs/api.md](docs/api.md) lists the
HTTP surface and [docs/client.md](docs/client.md) describes the client.

A plugin is a folder:

    plugins/
      infrastructure/
        plugin.json
        plugin.py
        transforms.py

with a manifest naming the plugin and its executable:

```json
{
  "id": "infrastructure",
  "name": "Infrastructure Intelligence",
  "version": "0.1.0",
  "command": ["{python}", "plugin.py"]
}
```

Plugin authors subclass `EntityDefinition` and `Transform` from the `threadline_sdk` package
and assemble them in a `PluginDefinition`.
[docs/plugin-development.md](docs/plugin-development.md) has the complete drop-folder
example.

## Starter transforms

| Transform | Source | Key required |
| --- | --- | --- |
| Domain to Subdomains | DNSdumpster | no |
| Domain to DNS Records | system resolver | no |
| Domain to IP Addresses | system resolver | no |
| IP to Reverse DNS | system resolver | no |
| Domain to RDAP Registration | public RDAP | no |
| IP to Shodan Services | Shodan | yes |

Runtime dependencies for the plugin sources are `dnspython` and `httpx`.

## Security notes

- Plugin folders are trusted local code. They run with the analyst's permissions; the process
  boundary limits damage rather than preventing it.
- API keys live in the operating system credential store. The application never returns a stored
  value, and the runner redacts declared secrets from captured output.
- All network listeners bind to `127.0.0.1`. There is no authentication in the local MVP.
- Plugins run without a shell, under timeouts and output limits, and their results are validated
  before anything reaches the database.

[docs/security-analysis.md](docs/security-analysis.md) maps these limits onto concrete
investigation use cases.

## Not in this milestone

- Maltego compatibility: neither acting as a remote transform server nor importing or exporting
  Maltego GraphML graphs. Native `.mtgx` needs a public format specification first.
- A hosted transform registry, seed URL, or any remote transform distribution.
- Multi-user collaboration, authentication, and shared investigations.
- Very large graphs (tens of thousands of nodes) and GPU-accelerated rendering.
- Automated reporting, machine-learning entity resolution, and scheduled monitoring.
- Transform SDKs for languages other than Python, and AI-assisted investigation.

## Intended use

Lawful investigation only, using public information or sources the investigator is licensed or
authorized to use.
