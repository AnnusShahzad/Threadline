# Running Threadline

Threadline runs on one local machine. It uses a FastAPI backend, a React client, SQLite storage, and Python plugins that run as child processes. The application has no authentication, remote registry, or hosted service. Keep it bound to `127.0.0.1` and use it only with sources you are authorized to query.

## Requirements

Install these tools before starting:

- Python 3.12 or newer.
- `uv` for Python dependency management and command execution.
- Node.js 20.19 or newer, or Node.js 22.12 or newer: the range the installed
  Vite supports.
- npm, included with Node.js.
- A desktop or laptop browser.

Confirm the tools before installing project dependencies:

```bash
python3 --version
uv --version
node --version
npm --version
```

## Install dependencies

Run all backend commands from the repository root:

```bash
uv sync
```

This creates the Python environment, installs the backend and development tools, and installs the project in editable mode. It also makes the `threadline_sdk` package available to plugins.

Install client dependencies:

```bash
cd client
npm install
cd ..
```

The backend creates `data/`, `transforms/`, and `plugins/` when it starts. SQLite data remains in `data/threadline.db`. Do not put API keys in the repository, SQLite database, entity properties, or command files.

## Build the client

Build the production client from the repository root:

```bash
cd client
npm run build
cd ..
```

The build runs the TypeScript compiler and Vite. It writes static assets to `client/dist/`. The backend serves those assets under `/app/`.

## Run the application

### Development mode

Use two terminals for the client development workflow.

Start the backend in the first terminal from the repository root:

```bash
uv run uvicorn threadline.main:app --port 8000
```

Start the client in the second terminal:

```bash
cd client
npm run dev
```

Open `http://127.0.0.1:5173/app/`. Vite proxies `/api` requests to `http://127.0.0.1:8000`, so the client and API use the same browser origin.

Stop each process with `Ctrl+C`.

### Production bundle

Build the client first, then start the backend from the repository root:

```bash
cd client
npm run build
cd ..
uv run uvicorn threadline.main:app --port 8000
```

Open `http://127.0.0.1:8000/app/`. The landing page remains available at `http://127.0.0.1:8000/`.

Uvicorn binds to `127.0.0.1` by default. Do not add `--host 0.0.0.0`; the local application has no authentication.

## First use

1. Open the application and create an investigation.
2. Add a known entity, such as `example.com`, from the entity palette.
3. Select the entity and open its transform menu.
4. Run a keyless transform, such as `Domain to Subdomains`.
5. Inspect the new nodes and edges in the graph and inspector panels.

The built-in plugins expose these transforms:

| Transform | Source | API key |
| --- | --- | --- |
| Domain to Subdomains | DNSdumpster | No |
| Domain to DNS Records | system resolver | No |
| Domain to IP Addresses | system resolver | No |
| Domain to RDAP Registration | public RDAP | No |
| IP to Reverse DNS | system resolver | No |
| IP to Shodan Services | Shodan | Yes |

The `docs/demo.md` walkthrough uses `example.com`, a domain reserved for documentation. Public source data changes, so the graph is a snapshot rather than a fixed expected result.

## Configure API keys

Only the Shodan transform requires a key in the current plugin set.

1. Open Settings in the client.
2. Find the Shodan plugin and its `Shodan API key` field.
3. Enter the key and save it.

Threadline stores the value in the operating system credential store under the service name `threadline`. The application does not return the stored value to the browser, save it in SQLite, or write it to logs. The transform remains disabled until its key exists.

The credential service is not probed at startup; it answers each read and write
as it happens. If the desktop credential service is locked or unavailable, the
client Settings panel shows the error that `GET /api/settings` reports, keyed
transforms stay disabled, and storing a key answers 503. Unlock the operating
system credential manager for the current desktop session, then use the Settings
refresh action; no backend restart is needed.

For direct plugin testing only, pass the key through the setting environment
variable. Write the request to a file first, so the assignment covers the plugin
command and stdin carries one request object:

```bash
echo '{"transform_id": "ip_to_shodan_services", "entity": {"ref": "input", "type_id": "ipv4_address", "value": "1.1.1.1", "properties": {}}}' > request.json
THREADLINE_SETTING_API_KEY='your-key' \
  uv run python plugins/shodan/plugin.py --run < request.json
```

Do not put that value in a tracked script, shell history, or repository file.

## Run plugins directly

Plugin metadata mode makes no network requests and prints one JSON object:

```bash
uv run python plugins/infrastructure/plugin.py --describe
uv run python plugins/shodan/plugin.py --describe
```

Compile every plugin source without running network transforms:

```bash
uv run python -m compileall plugins
```

Run one transform from a terminal by sending one JSON request on stdin. This example resolves DNS records for `example.com`:

```bash
echo '{"transform_id": "domain_to_dns_records", "entity": {"ref": "input", "type_id": "domain", "value": "example.com", "properties": {}}}' \
  | uv run python plugins/infrastructure/plugin.py --run
```

A successful run prints one JSON object with `entities` and `edges` arrays. The plugin process must exit with status 0. A failed transform writes a concise error to stderr and exits nonzero without emitting partial JSON.

The backend discovers plugin folders under `plugins/` at startup. Use the client's plugin refresh action after adding or changing a local plugin folder.

## Run checks

Run backend tests, linting, formatting checks, and type checks from the repository root:

```bash
uv run pytest
uv run pytest tests/test_plugin_contract.py -q
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

Run the client tests and production build from `client/`:

```bash
cd client
npm test
npm run build
cd ..
```

The backend test suite may use temporary databases and test plugin fixtures. The checked-in plugin sources do not require network-dependent tests.

[docs/contributing.md](contributing.md) lists the same checks with the commit
conventions, [docs/api.md](api.md) documents every endpoint the checks cover,
and [docs/client.md](client.md) describes what the client build produces.

## Optional environment variables

Threadline resolves paths when the backend starts. These variables are optional:

| Variable | Default |
| --- | --- |
| `THREADLINE_DATA_DIR` | `data` |
| `THREADLINE_TRANSFORMS_DIR` | `transforms` |
| `THREADLINE_PLUGINS_DIR` | `plugins` |
| `THREADLINE_CLIENT_DIST` | `client/dist` |
| `THREADLINE_CLIENT_LANDING` | `client/landing` |

Run the backend from the repository root unless you override every relative path. For example:

```bash
THREADLINE_DATA_DIR=/path/to/threadline-data \
  uv run uvicorn threadline.main:app --port 8000
```

## Troubleshooting

### The client returns "Client bundle missing"

Build the client from the repository root:

```bash
cd client
npm run build
cd ..
```

Restart the backend after building if it was already running. The backend reports the same error when `client/dist/index.html` is missing.

### The backend cannot find the landing page

Run `uv run uvicorn threadline.main:app --port 8000` from the repository root. Alternatively, set `THREADLINE_CLIENT_LANDING` to the built landing directory.

### Port 8000 is already in use

Find and stop the process using the port, or choose another backend port:

```bash
uv run uvicorn threadline.main:app --port 8001
```

When using a different backend port, update the Vite proxy target in `client/vite.config.ts` before running `npm run dev`. The production client uses the same origin as the backend and needs no proxy change.

### The client cannot reach the backend

Confirm the backend is running and check its health endpoint:

```bash
curl http://127.0.0.1:8000/api/health
```

A healthy response reports `status` and `database` as `ok`. In development mode, also confirm that the backend uses port 8000 because the checked-in Vite proxy targets that port.

### The operating system credential service is unavailable

Threadline has no plaintext fallback for API keys. Make the desktop credential service available, then save the key again from Settings. If keyring remains locked, unlock it using the operating system credential manager for the current desktop session.

### A keyed transform stays disabled

Open Settings and confirm that the required key shows as configured. Rescan plugins after changing a plugin manifest or transform definition. Restart the backend if the plugin registry does not update.

### A transform fails because a public source is unavailable

Check network access, DNS resolution, and the source URL in the plugin code. Public certificate, DNS, RDAP, and Shodan data can change or rate-limit requests. A failed, timed-out, oversized, or malformed transform leaves the graph unchanged and remains recorded as a failed run.

### A plugin does not appear

Confirm that `plugins/<plugin-id>/plugin.json` exists and contains `id`, `name`, `version`, and `command`. Confirm that the executable exists and that `{python}` resolves to the running Python environment. Run the plugin with `--describe` to inspect its metadata and error output.

### Plugin dependencies are missing

Install them into the same environment used by the application, then describe and compile the plugin:

```bash
uv sync
uv run python plugins/infrastructure/plugin.py --describe
uv run python -m compileall plugins
```

Starter plugins use `dnspython` and `httpx`, which `uv sync` installs.

