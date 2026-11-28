"""One complete pivot over HTTP: investigation, entity, transform, graph."""

from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from threadline.config import Paths
from threadline.main import create_app

PLUGIN_SOURCE = """
import json
import sys

if "--describe" in sys.argv:
    print(json.dumps({
        "plugin_id": "fake",
        "version": "1.0.0",
        "entities": [],
        "transforms": [{
            "transform_id": "domain_to_domain",
            "label": "Domain to Domain",
            "source_id": "fake_source",
            "input_type_ids": ["domain"],
            "output_type_ids": ["domain"],
            "timeout_seconds": 5,
            "settings": [],
        }],
        "settings": [],
    }))
    raise SystemExit(0)

request = json.load(sys.stdin)
entity = request["entity"]
print(json.dumps({
    "entities": [{
        "ref": "e1",
        "type_id": "domain",
        "value": "found.example",
        "properties": {"observed_from": entity["value"]},
    }],
    "edges": [{"source_ref": "e1", "target_ref": "input", "label": "resolves_to"}],
}))
"""

MANIFEST = {
    "id": "fake",
    "name": "Fake Plugin",
    "version": "1.0.0",
    "command": ["{python}", "plugin.py"],
}


def _write_plugin(plugins_dir: Path) -> None:
    folder = plugins_dir / "fake"
    folder.mkdir(parents=True)
    (folder / "plugin.json").write_text(json.dumps(MANIFEST), encoding="utf-8")
    (folder / "plugin.py").write_text(PLUGIN_SOURCE, encoding="utf-8")


def test_http_pivot_creates_a_graph_with_provenance(paths: Paths) -> None:
    _write_plugin(paths.plugins_dir)

    with TestClient(create_app(paths)) as client:
        created = client.post("/api/investigations", json={"title": "Pivot test"})
        assert created.status_code == 201, created.text
        investigation_id = created.json()["id"]

        entity = client.post(
            f"/api/investigations/{investigation_id}/entities",
            json={"type": "domain", "value": "  Seed.Example  "},
        )
        assert entity.status_code == 201, entity.text
        assert entity.json()["value"] == "seed.example"
        entity_id = entity.json()["id"]

        started = client.post(
            "/api/transform-runs",
            json={
                "investigation_id": investigation_id,
                "entity_id": entity_id,
                "transform_id": "domain_to_domain",
            },
        )
        assert started.status_code == 202, started.text
        run_id = started.json()["run_id"]

        run = _wait_for_run(client, run_id)
        assert run["status"] == "succeeded", run
        assert run["entity_count"] == 1
        assert run["edge_count"] == 1

        graph = client.get(f"/api/investigations/{investigation_id}/graph")
        assert graph.status_code == 200, graph.text
        body = graph.json()
        assert {item["value"] for item in body["entities"]} == {"seed.example", "found.example"}
        assert body["edges"][0]["transform"] == "domain_to_domain"
        assert body["observations"], "the run must leave provenance on the graph"

        plugins = client.get("/api/plugins")
        assert plugins.status_code == 200
        assert [item["id"] for item in plugins.json()["plugins"]] == ["fake"]
        assert plugins.json()["plugins"][0]["enabled"] is True


def _wait_for_run(client: TestClient, run_id: str) -> dict[str, object]:
    for _ in range(200):
        response = client.get(f"/api/transform-runs/{run_id}")
        assert response.status_code == 200, response.text
        run = response.json()
        if run["status"] in {"succeeded", "failed"}:
            return run
        time.sleep(0.05)
    raise AssertionError("transform run did not finish")


def test_missing_resources_answer_with_one_error_shape(paths: Paths) -> None:
    with TestClient(create_app(paths)) as client:
        response = client.get("/api/investigations/missing")
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"
        assert "message" in response.json()
        assert response.json()["details"] == {}
