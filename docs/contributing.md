# Contributing to Threadline

This repository is developed by one maintainer on a local machine, so the conventions that
matter are the ones a single person can keep: small commits, checks that run in under a
minute, and no change that reaches main without them. The agent instruction file
`AGENTS.md` is local and excluded from version control, so the rules below are the
committed copy of them.

## Set up

From the repository root:

```bash
uv sync
cd client && npm install && cd ..
```

`uv sync` installs the backend and its development tools, and installs the project in
editable mode so that plugins can import the public `threadline_sdk` package.

## Run the checks

Run the backend checks from the repository root and the client checks from `client/`.

| Changed | Run |
| --- | --- |
| Backend | `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`, `uv run pytest` |
| Plugin contract | `uv run pytest tests/test_plugin_contract.py -q` |
| A plugin | `python plugins/<name>/plugin.py --describe`, `python -m compileall plugins` |
| Client | `cd client && npm test`, then `cd client && npm run build` |

`npm run build` type-checks first (`tsc --noEmit`) and then bundles, so a client change
passes both steps in one command. `uv run mypy src` runs in strict mode over
`src/threadline` and `src/threadline_sdk`.

A manual browser check still belongs to any client change: `uv run uvicorn
threadline.main:app --port 8000` with `cd client && npm run dev`, then
`http://127.0.0.1:5173/app/`.

Tests are added where failure can corrupt data, leak secrets, break plugin isolation, or
block the core workflow. Plugin sources get no network-dependent tests.

## Commits

One commit per task, small enough to revert alone. A module of substance lands with its
tests in the same commit.

Kernel-style messages, not Conventional Commits: an imperative subject of 50 characters or
fewer with no `feat:` or `fix:` prefix, a blank line, then a body wrapped at 72 columns that
explains why the change is needed. ASCII only, in the message as in every file.

Author and committer on every commit:

```text
Annus Shahzad <shahzadannus8@gmail.com>
```

Never attribute a commit to an automation identity.

## What is tracked

Tracked: `src/`, `tests/`, `client/`, `plugins/`, `docs/`, `README.md`, and the project
metadata (`pyproject.toml`, `uv.lock`, `.gitignore`, `.python-version`). Of `data/` and
`plugins/`, only `plugins/` is tracked; `data/` holds the SQLite database and is ignored.

Local working documents stay out of the repository through `.git/info/exclude`: the
proposal and its exports, agent instruction files, `PLAN.md`, `DECISIONS.md`, and the
CodeGraph index. Keep that list current when you add another local-only artifact.

## Documentation

Docs describe only what the code does. When a change adds or removes a behaviour, update
the doc that covers it in the same commit:

| Doc | Covers |
| --- | --- |
| `README.md` | the public summary |
| `docs/architecture.md` | the backend, the plugin boundary, and the data model |
| `docs/api.md` | the HTTP surface |
| `docs/client.md` | the client, its state, and its graph rendering |
| `docs/plugin-development.md` | writing a plugin against `threadline_sdk` |
| `docs/running.md` | setup, build, startup, and troubleshooting |
| `docs/demo.md` | the end-to-end walkthrough |
| `docs/security-analysis.md` | what the shipped transforms can and cannot support |