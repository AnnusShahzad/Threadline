# Demo investigation: example.com

This walkthrough expands one benign public domain into a small graph. It uses
`example.com`, a domain reserved for documentation, so the target is safe and
the run needs no permission.

Public sources change. Certificate logs gain entries, DNS records move, and
registrar details change, so the numbers below are a shape, not a promise. Run
the steps and compare against your own results.

## Prerequisites

- Python 3.12 and [uv](https://docs.astral.sh/uv/), installed.
- The project dependencies installed with `uv sync`.
- A browser, for the client.

[docs/running.md](running.md) covers the same setup, build, and startup in more
detail.

The plugin sources call `dnspython` and `httpx` at runtime, so both must be
declared as runtime dependencies of the project. With them declared, one
command installs everything the plugins need:

```bash
uv sync
```

Start the backend and the client:

```bash
uv run uvicorn threadline.main:app --port 8000
cd client && npm install && npm run dev
```

The Vite dev server serves the canvas at `http://127.0.0.1:5173/app/`. The
built client is served by the backend at `http://127.0.0.1:8000/app/`, and the
landing page stays at `http://127.0.0.1:8000/`.

## 1. Create an investigation

Open the investigation picker and create one named `example.com demo`. The
investigation owns the graph, its runs, and its provenance.

## 2. Add the seed entity

Use the entity palette to add a `Domain` entity with the value `example.com`.
The client selects the new node so the transform menu can act on it immediately.

## 3. Run the five keyless pivots

Right-click the node, open the transform menu, and run each of these in turn.
The menu only offers transforms that accept the selected entity type.

| Transform | Source | What it adds |
| --- | --- | --- |
| Domain to Subdomains | DNSdumpster | `Domain` nodes for host names in DNSdumpster records, joined by `has_subdomain` |
| Domain to DNS Records | system resolver | `DNSRecord` nodes for MX, NS, and TXT records, joined by `has_dns_record` |
| Domain to IP Addresses | system resolver | `IPv4Address` and `IPv6Address` nodes, joined by `resolves_to` |
| Domain to RDAP Registration | public RDAP | A `RegistrationRecord` node with registrar, handle, status, and nameservers |
| IP to Reverse DNS | system resolver | A PTR `DNSRecord` node, joined by `reverse_resolves_to` |

Run the reverse DNS pivot on an IP node, not on the domain. Select one of the
addresses the previous pivot produced and run the transform from there.

The domain itself resolves to addresses that other sites also use, so a
subdomain is usually a better seed for a deeper look. Certificate logs often
name hosts that no longer resolve, and the reverse DNS pivot shows why.

## 4. Optional: Shodan services

Shodan needs an API key. In the client, open Settings, find the Shodan plugin,
and store your key. The key goes to the operating system credential store; the
application never shows it again and never writes it to the database.

The IP to Shodan Services transform stays disabled until a key exists. With a
key stored, select an IP node and run the transform. It adds `NetworkService`
nodes for the open ports Shodan reports, joined by `exposes_service`.

A Shodan account has a request budget. Run this transform on the one or two
addresses that matter rather than on every address in the graph.

## 5. Inspect the graph

Use the toolbar to fit the canvas and switch between the grid, concentric, and
breadth-first layouts. Use the type filter to show only the entity types you
are interested in.

Select any node to open the inspector. It shows the canonical type and value,
the analyst properties, and every observed property set, with the plugin,
transform, and run time that produced it. The same fact found by two transforms
appears as two observations on one node, which is how you tell a stable fact
from a single-source claim.

## 6. Check what you found

- Each edge names the relation it stands for, such as `has_subdomain` or
  `resolves_to`. Which transform produced a finding is recorded separately as
  provenance in the inspector.
- A subdomain that has no address is a certificate-log artefact, not a live
  host. The IP pivot, not the certificate log, tells you which hosts answer.
- The RDAP record names the registrar and the registry handle. Nameservers in
  that record often match the NS records the DNS pivot returned.
- The database keeps every run, including the failed ones, and a failed run
  leaves the graph unchanged. The status panel shows the runs of the current
  client session: the runs that are active now and the ones this session has
  watched finish.

## 7. Verify without the client

The plugins run on their own, so you can reproduce the same answers from a
terminal:

```bash
echo '{"transform_id": "domain_to_dns_records", "entity": {"ref": "input", "type_id": "domain", "value": "example.com", "properties": {}}}' \
  | uv run python plugins/infrastructure/plugin.py --run
```

The output is one JSON object with an `entities` array and an `edges` array.
Swap the transform id to run the other transforms. `uv run` matters here: the
plugin imports `threadline_sdk`, which is installed in the project environment.
The Shodan transform also needs `THREADLINE_SETTING_API_KEY` set in the
environment.

## Source variability

Certificate transparency logs, DNS, RDAP, and Shodan each answer differently over
time and each hides something. Certificate logs show names that were valid at
issue time. DNS answers depend on the resolver and on anycast. RDAP registries
publish what they are required to publish. Shodan sees what its scanners saw.

Treat the graph as a snapshot of one moment, and re-run a pivot when a fact
matters. The run history keeps each snapshot, so an earlier answer is never
lost.
