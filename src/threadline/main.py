"""Application factory, error mapping, and the static surface the canvas uses."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import aiosqlite
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from threadline.api import graph, health, investigations, plugins, runs, settings
from threadline.config import Paths
from threadline.domain import (
    ConflictError,
    NotFoundError,
    PluginContractError,
    SecretStoreError,
    ValidationError,
)
from threadline.plugins.discovery import discover_plugins
from threadline.plugins.registry import PluginRegistryStore, build_registry
from threadline.plugins.runner import TransformRunner
from threadline.services.graph_service import GraphService
from threadline.services.investigation_service import InvestigationService
from threadline.services.transform_service import TransformService
from threadline.storage.database import open_database
from threadline.storage.secret_store import KeyringSecretStore

CLIENT_BUILD_HINT = "Client bundle missing: run `npm run build` in client/"
LANDING_MISSING_HINT = (
    "Landing page missing: run Threadline from the repository root, "
    "or point THREADLINE_CLIENT_LANDING at the built landing page."
)

logger = logging.getLogger(__name__)


def create_app(paths: Paths) -> FastAPI:
    """Build the application; tests pass their own paths so no real database is touched."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        paths.ensure_directories()
        app.state.paths = paths
        database = await open_database(paths.database_file)
        app.state.database = database
        registry = PluginRegistryStore(build_registry([]))
        app.state.registry = registry
        await _discover_plugins(app, paths.plugins_dir)
        secret_store = KeyringSecretStore()
        app.state.secret_store = secret_store
        runner = TransformRunner(registry)
        app.state.runner = runner
        app.state.investigation_service = InvestigationService(database)
        app.state.graph_service = GraphService(database, registry)
        app.state.transform_service = TransformService(database, registry, secret_store, runner)
        # Runs left queued or running belong to a process that no longer exists.
        interrupted = await app.state.transform_service.reconcile_interrupted_runs()
        if interrupted:
            logger.warning("marked %s interrupted transform run(s) failed", interrupted)
        try:
            yield
        finally:
            await app.state.transform_service.shutdown()
            await database.close()

    app = FastAPI(title="Threadline", lifespan=lifespan)
    app.include_router(health.router)
    app.include_router(investigations.router)
    app.include_router(graph.router)
    app.include_router(plugins.router)
    app.include_router(runs.router)
    app.include_router(settings.router)
    _add_error_handlers(app)
    _serve_client(app, paths.client_dist_dir, paths.client_landing_dir)
    return app


async def _discover_plugins(app: FastAPI, plugins_dir: Path) -> None:
    """Index local plugin folders; a broken folder must not stop the server."""
    try:
        candidates = await discover_plugins(plugins_dir)
    except Exception:
        logger.exception("plugin discovery failed; the server starts without plugins")
        return
    app.state.registry.replace(build_registry(candidates))


def _add_error_handlers(app: FastAPI) -> None:
    """Answer every expected failure with the same JSON shape."""

    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, error: NotFoundError) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, "not_found", str(error))

    @app.exception_handler(ConflictError)
    async def conflict(request: Request, error: ConflictError) -> JSONResponse:
        return _error_response(status.HTTP_409_CONFLICT, "conflict", str(error))

    @app.exception_handler(ValidationError)
    async def invalid(request: Request, error: ValidationError) -> JSONResponse:
        return _error_response(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid", str(error))

    @app.exception_handler(PluginContractError)
    async def plugin_contract(request: Request, error: PluginContractError) -> JSONResponse:
        return _error_response(status.HTTP_422_UNPROCESSABLE_ENTITY, "plugin_contract", str(error))

    @app.exception_handler(SecretStoreError)
    async def secret_store(request: Request, error: SecretStoreError) -> JSONResponse:
        return _error_response(
            status.HTTP_503_SERVICE_UNAVAILABLE, "credentials_unavailable", str(error)
        )

    @app.exception_handler(RequestValidationError)
    async def request_invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "invalid",
            "request body or parameters are invalid",
            {"errors": [str(item["msg"]) for item in error.errors()]},
        )

    @app.exception_handler(aiosqlite.Error)
    async def database_unavailable(request: Request, error: aiosqlite.Error) -> JSONResponse:
        logger.exception("database is unavailable")
        return _error_response(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "database_unavailable",
            "the database is busy or unavailable; retry the request",
        )


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"code": code, "message": message, "details": details or {}},
    )


def _serve_client(app: FastAPI, client_dist_dir: Path, client_landing_dir: Path) -> None:
    """Serve the landing at / and the built canvas at /app/.

    The landing is source and always present; the canvas is a build artifact, so a missing
    build becomes a readable 503 instead of a mount error at startup.
    """
    if (client_dist_dir / "index.html").is_file():
        app.mount("/app", StaticFiles(directory=client_dist_dir, html=True), name="client")
    else:

        @app.get("/app", response_class=PlainTextResponse, status_code=503)
        @app.get("/app/", response_class=PlainTextResponse, status_code=503)
        async def client_build_missing() -> str:
            return CLIENT_BUILD_HINT

    if client_landing_dir.is_dir():
        app.mount("/", StaticFiles(directory=client_landing_dir, html=True), name="landing")
    else:

        @app.get("/", response_class=PlainTextResponse, status_code=503)
        async def landing_missing() -> str:
            return LANDING_MISSING_HINT


app = create_app(Paths.from_environment())
