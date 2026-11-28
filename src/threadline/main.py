"""Application factory and the static surface the canvas is served from."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from threadline.api import health
from threadline.config import Paths
from threadline.plugins.discovery import discover_plugins
from threadline.plugins.registry import PluginRegistryStore, build_registry
from threadline.storage.database import open_database

CLIENT_BUILD_HINT = "Client bundle missing: run `npm run build` in client/"

logger = logging.getLogger(__name__)


def create_app(paths: Paths) -> FastAPI:
    """Build the application; tests pass their own paths so no real database is touched."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        paths.ensure_directories()
        app.state.database = await open_database(paths.database_file)
        app.state.registry = PluginRegistryStore(build_registry([]))
        await _discover_plugins(app, paths.plugins_dir)
        try:
            yield
        finally:
            await app.state.database.close()

    app = FastAPI(title="Threadline", lifespan=lifespan)
    app.include_router(health.router)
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

    app.mount("/", StaticFiles(directory=client_landing_dir, html=True), name="landing")


app = create_app(Paths.from_environment())
