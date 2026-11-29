"""Startup repairs run state left behind by a previous process."""

from __future__ import annotations

from fastapi.testclient import TestClient

from threadline.config import Paths
from threadline.main import create_app
from threadline.storage.database import open_database
from threadline.storage.graph_repository import GraphRepository
from threadline.storage.investigation_repository import InvestigationRepository
from threadline.storage.run_repository import RunRepository


async def test_startup_reconciles_stale_queued_and_running_runs(paths: Paths) -> None:
    paths.ensure_directories()
    database = await open_database(paths.database_file)
    investigation = await InvestigationRepository(database).create("Stale runs")
    entity = await GraphRepository(database).add_entity(investigation.id, "domain", "seed.example")
    runs = RunRepository(database)
    queued = await runs.create_queued(
        investigation.id, "fake", "1.0.0", "domain_to_record", entity.id
    )
    running = await runs.create_queued(
        investigation.id, "fake", "1.0.0", "domain_to_record", entity.id
    )
    await runs.mark_running(running.id)
    await database.close()

    with TestClient(create_app(paths)) as client:
        queued_response = client.get(f"/api/transform-runs/{queued.id}")
        running_response = client.get(f"/api/transform-runs/{running.id}")

    assert queued_response.json()["status"] == "failed"
    assert queued_response.json()["error_code"] == "interrupted"
    assert running_response.json()["status"] == "failed"
    assert running_response.json()["error_code"] == "interrupted"
