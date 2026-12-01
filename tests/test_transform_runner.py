"""A failed transform must never touch the graph, and never leak a secret."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest

from threadline.config import Paths
from threadline.domain import ConflictError, RunStatus, TransformRun
from threadline.plugins.discovery import discover_plugins
from threadline.plugins.rate_limit import SourceRateLimiter
from threadline.plugins.registry import PluginRegistryStore, build_registry
from threadline.plugins.runner import (
    TransformExecutionError,
    TransformRunner,
    TransformRunRequest,
)
from threadline.services.graph_service import GraphService
from threadline.services.transform_service import TransformService
from threadline.storage.database import Database, open_database
from threadline.storage.graph_repository import GraphRepository
from threadline.storage.investigation_repository import InvestigationRepository
from threadline.storage.run_repository import RunRepository
from threadline.storage.secret_store import MemorySecretStore
from threadline_sdk import EntitySnapshot

PLUGIN_SOURCE = """
import json
import os
import sys
import time

if "--describe" in sys.argv:
    print(json.dumps({
        "plugin_id": "fake",
        "version": "1.0.0",
        "entities": [{
            "type_id": "host",
            "label": "Host",
            "category": "Network",
            "icon": "server",
            "property_specs": [
                {"key": "hostname", "label": "Hostname", "data_type": "string"},
                {"key": "port", "label": "Port", "data_type": "integer"},
                {"key": "score", "label": "Score", "data_type": "number"},
                {"key": "reachable", "label": "Reachable", "data_type": "boolean"},
            ],
        }],
        "transforms": [{
            "transform_id": "domain_to_record",
            "label": "Domain to Record",
            "source_id": "fake_source",
            "input_type_ids": ["domain"],
            "output_type_ids": ["domain"],
            "timeout_seconds": 5,
            "settings": ["api_key"],
        }, {
            "transform_id": "domain_to_host",
            "label": "Domain to Host",
            "source_id": "fake_source",
            "input_type_ids": ["domain"],
            "output_type_ids": ["host"],
            "timeout_seconds": 5,
            "settings": ["api_key"],
        }, {
            "transform_id": "domain_to_dns",
            "label": "Domain to DNS",
            "source_id": "fake_source",
            "input_type_ids": ["domain"],
            "output_type_ids": ["dns_record"],
            "timeout_seconds": 5,
            "settings": ["api_key"],
        }, {
            "transform_id": "domain_to_username",
            "label": "Domain to Username",
            "source_id": "fake_source",
            "input_type_ids": ["domain"],
            "output_type_ids": ["username"],
            "timeout_seconds": 5,
            "settings": [],
        }],
        "settings": [{"key": "api_key", "label": "API Key", "required": True, "secret": True}],
    }))
    raise SystemExit(0)

mode = os.environ.get("FAKE_MODE", "ok")

request = json.load(sys.stdin)
entity = request["entity"]
transform_id = request["transform_id"]

if mode == "timeout":
    time.sleep(30)
elif mode == "malformed":
    print("not json at all")
elif mode == "oversized":
    sys.stdout.write("x" * (2 * 1024 * 1024))
elif mode == "leak":
    sys.stderr.write("failed with key " + os.environ.get("THREADLINE_SETTING_API_KEY", ""))
    raise SystemExit(1)
elif mode == "secret_value":
    print(json.dumps({
        "entities": [{
            "ref": "e1",
            "type_id": "domain",
            "value": os.environ["THREADLINE_SETTING_API_KEY"],
        }],
        "edges": [],
    }))
elif mode == "secret_unknown_key":
    print(json.dumps({os.environ["THREADLINE_SETTING_API_KEY"]: "value"}))
elif mode == "secret_unknown_ref":
    print(json.dumps({
        "entities": [{"ref": "e1", "type_id": "domain", "value": "safe.example"}],
        "edges": [{
            "source_ref": "e1",
            "target_ref": os.environ["THREADLINE_SETTING_API_KEY"],
            "label": "linked",
        }],
    }))
elif mode == "secret_property":
    print(json.dumps({
        "entities": [{
            "ref": "e1",
            "type_id": "domain",
            "value": "safe.example",
            "properties": {"nested": [["safe", os.environ["THREADLINE_SETTING_API_KEY"]]]},
        }],
        "edges": [],
    }))
elif mode == "secret_edge_label":
    print(json.dumps({
        "entities": [{"ref": "e1", "type_id": "domain", "value": "safe.example"}],
        "edges": [{
            "source_ref": "e1",
            "target_ref": "input",
            "label": os.environ["THREADLINE_SETTING_API_KEY"],
        }],
    }))
elif mode == "secret_edge_property":
    print(json.dumps({
        "entities": [{"ref": "e1", "type_id": "domain", "value": "safe.example"}],
        "edges": [{
            "source_ref": "e1",
            "target_ref": "input",
            "label": "linked",
            "properties": {"nested": [["safe", os.environ["THREADLINE_SETTING_API_KEY"]]]},
        }],
    }))
elif mode == "same_domain":
    print(json.dumps({
        "entities": [{"ref": "e1", "type_id": "domain", "value": entity["value"].upper()}],
        "edges": [],
    }))
elif mode == "bad_ref":
    print(json.dumps({
        "entities": [{"ref": "e1", "type_id": "domain", "value": "out.example"}],
        "edges": [{"source_ref": "e1", "target_ref": "ghost", "label": "link"}],
    }))
elif mode == "ghost_type":
    print(json.dumps({
        "entities": [{"ref": "e1", "type_id": "ghost_type", "value": "out.example"}],
        "edges": [],
    }))
elif mode == "dynamic_property":
    print(json.dumps({
        "entities": [{
            "ref": "e1",
            "type_id": "domain",
            "value": "out.example",
            "properties": {"observed": {"nested": [1, 2, {"deep": True}]}},
        }],
        "edges": [],
    }))
elif mode == "infinite_property":
    sys.stdout.write(
        '{"entities": [{"ref": "e1", "type_id": "domain", "value": "out.example",'
        ' "properties": {"score": 1e400}}], "edges": []}'
    )
elif mode == "declared_property":
    print(json.dumps({
        "entities": [{
            "ref": "e1",
            "type_id": "dns_record",
            "value": "out.example",
            "properties": {"record_type": "A", "value": "192.0.2.1"},
        }],
        "edges": [],
    }))
elif mode == "undeclared_property":
    print(json.dumps({
        "entities": [{
            "ref": "e1",
            "type_id": "dns_record",
            "value": "out.example",
            "properties": {"surprise": "value"},
        }],
        "edges": [],
    }))
elif mode == "username_property":
    print(json.dumps({
        "entities": [{
            "ref": "e1",
            "type_id": "username",
            "value": "handle",
            "properties": {
                "platform": "github",
                "profile_url": "https://example.test/handle",
                "followers": 42,
            },
        }],
        "edges": [],
    }))
elif mode == "host_property":
    print(json.dumps({
        "entities": [{
            "ref": "e1",
            "type_id": "host",
            "value": "out.example",
            "properties": json.loads(os.environ["HOST_PROPERTIES"]),
        }],
        "edges": [],
    }))
elif mode == "entities_not_array":
    print(json.dumps({"entities": "not a list", "edges": []}))
elif mode == "edge_not_object":
    print(json.dumps({"entities": [], "edges": ["not an object"]}))
else:
    print(json.dumps({
        "entities": [{
            "ref": "e1",
            "type_id": "domain",
            "value": "result.example",
            "properties": {"observed": "yes"},
        }],
        "edges": [{"source_ref": "e1", "target_ref": "input", "label": "found"}],
    }))
"""

MANIFEST = {
    "id": "fake",
    "name": "Fake Plugin",
    "version": "1.0.0",
    "command": ["{python}", "plugin.py"],
}


def _write_plugin(folder: Path, *, timeout_seconds: int = 5) -> None:
    folder.mkdir(parents=True)
    (folder / "plugin.json").write_text(json.dumps(MANIFEST), encoding="utf-8")
    source = PLUGIN_SOURCE.replace('"timeout_seconds": 5', f'"timeout_seconds": {timeout_seconds}')
    (folder / "plugin.py").write_text(source, encoding="utf-8")


async def _registry(plugins_dir: Path) -> PluginRegistryStore:
    return PluginRegistryStore(build_registry(await discover_plugins(plugins_dir)))


async def _database(paths: Paths) -> Database:
    paths.ensure_directories()
    return await open_database(paths.database_file)


async def _service(
    database: Database,
    registry: PluginRegistryStore,
    secret_store: MemorySecretStore,
    runner: TransformRunner,
) -> TransformService:
    return TransformService(database, registry, secret_store, runner)


async def _wait_for_run(runs: RunRepository, run_id: str) -> TransformRun:
    for _ in range(200):
        run = await runs.get(run_id)
        if run.status in {RunStatus.SUCCEEDED, RunStatus.FAILED}:
            return run
        await asyncio.sleep(0.05)
    raise AssertionError("transform run did not finish")


async def test_successful_run_commits_entities_and_observations(
    paths: Paths, tmp_path: Path
) -> None:
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Runner test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)

        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.SUCCEEDED
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {
            "seed.example",
            "result.example",
        }
        assert len(snapshot.observations) == 2
    finally:
        await database.close()


async def test_timeout_leaves_the_graph_unchanged(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FAKE_MODE", "timeout")
    _write_plugin(tmp_path / "fake", timeout_seconds=1)
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Timeout test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)

        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.FAILED
        assert finished.error_code == "timeout"
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {"seed.example"}
        assert snapshot.observations == ()
    finally:
        await database.close()


async def test_malformed_output_leaves_the_graph_unchanged(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FAKE_MODE", "malformed")
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Malformed test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)

        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.FAILED
        assert finished.error_code == "invalid_result"
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {"seed.example"}
        assert snapshot.observations == ()
    finally:
        await database.close()


async def test_oversized_output_is_rejected(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FAKE_MODE", "oversized")
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Oversized test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)

        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.FAILED
        assert finished.error_code == "output_limit"
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {"seed.example"}
    finally:
        await database.close()


async def test_secret_values_are_redacted_from_the_run_log(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Redaction test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "super-secret")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)

        monkeypatch.setenv("FAKE_MODE", "leak")
        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.FAILED
        assert "super-secret" not in finished.log
        assert "[redacted]" in finished.log
    finally:
        await database.close()


@pytest.mark.parametrize(
    "mode",
    [
        "secret_value",
        "secret_property",
        "secret_edge_label",
        "secret_edge_property",
        "secret_unknown_key",
        "secret_unknown_ref",
    ],
)
async def test_secret_in_parsed_output_is_rejected_without_touching_graph(
    paths: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Secret output test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "super-secret")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)
        monkeypatch.setenv("FAKE_MODE", mode)

        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.FAILED
        assert finished.error_code == "secret_exposed"
        assert "super-secret" not in finished.log
        assert "super-secret" not in (finished.error_message or "")
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {"seed.example"}
        assert snapshot.observations == ()
    finally:
        await database.close()


async def test_transform_output_uses_analyst_entity_normalization(
    paths: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Normalization test")
        source = await GraphService(database, registry).add_entity(
            investigation.id, "domain", "Example.COM"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)
        monkeypatch.setenv("FAKE_MODE", "same_domain")

        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.SUCCEEDED
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {"example.com"}
    finally:
        await database.close()


async def test_edges_must_resolve_known_refs(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FAKE_MODE", "bad_ref")
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Ref test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)

        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.FAILED
        assert finished.error_code == "invalid_result"
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {"seed.example"}
    finally:
        await database.close()


async def test_missing_required_setting_disables_the_transform(
    paths: Paths, tmp_path: Path
) -> None:

    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Setting test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, MemorySecretStore(), runner)

        with pytest.raises(ConflictError, match="fake.api_key"):
            await service.start_run(investigation.id, source.id, "domain_to_record")
    finally:
        await database.close()


async def test_dynamic_properties_are_kept_when_the_type_declares_none(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Dynamic test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)
        monkeypatch.setenv("FAKE_MODE", "dynamic_property")

        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.SUCCEEDED
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        observed = next(
            observation for observation in snapshot.observations if observation.entity_id
        )
        assert observed.properties == {"observed": {"nested": [1, 2, {"deep": True}]}}
    finally:
        await database.close()


async def test_a_property_that_json_cannot_carry_is_rejected(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Invalid JSON test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)
        monkeypatch.setenv("FAKE_MODE", "infinite_property")

        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.FAILED
        assert finished.error_code == "invalid_result"
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {"seed.example"}
        assert snapshot.observations == ()
    finally:
        await database.close()


async def test_declared_property_specs_stay_strict(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Declared test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)
        monkeypatch.setenv("FAKE_MODE", "declared_property")

        run = await service.start_run(investigation.id, source.id, "domain_to_dns")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.SUCCEEDED
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        observed = next(
            observation for observation in snapshot.observations if observation.entity_id
        )
        assert observed.properties == {"record_type": "A", "value": "192.0.2.1"}

        monkeypatch.setenv("FAKE_MODE", "undeclared_property")
        second = await service.start_run(investigation.id, source.id, "domain_to_dns")
        rejected = await _wait_for_run(RunRepository(database), second.id)

        assert rejected.status is RunStatus.FAILED
        assert rejected.error_code == "invalid_result"
    finally:
        await database.close()


async def test_username_results_keep_dynamic_properties(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Username test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)
        monkeypatch.setenv("FAKE_MODE", "username_property")

        run = await service.start_run(investigation.id, source.id, "domain_to_username")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.SUCCEEDED
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        observed = next(
            observation for observation in snapshot.observations if observation.entity_id
        )
        assert observed.properties == {
            "platform": "github",
            "profile_url": "https://example.test/handle",
            "followers": 42,
        }
    finally:
        await database.close()


@pytest.mark.parametrize(
    ("properties", "expected"),
    [
        ({"hostname": "a", "port": 443, "score": 1.5, "reachable": True}, "accepted"),
        ({"port": "443"}, "invalid_result"),
        ({"port": True}, "invalid_result"),
        ({"port": 1.5}, "invalid_result"),
        ({"score": "1.5"}, "invalid_result"),
        ({"score": True}, "invalid_result"),
        ({"reachable": "yes"}, "invalid_result"),
        ({"reachable": 1}, "invalid_result"),
    ],
)
async def test_declared_property_data_types_are_enforced(
    paths: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    properties: dict[str, object],
    expected: str,
) -> None:
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Data type test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)
        monkeypatch.setenv("FAKE_MODE", "host_property")
        monkeypatch.setenv("HOST_PROPERTIES", json.dumps(properties))

        run = await service.start_run(investigation.id, source.id, "domain_to_host")
        finished = await _wait_for_run(RunRepository(database), run.id)

        if expected == "accepted":
            assert finished.status is RunStatus.SUCCEEDED
            snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
            observed = next(
                observation for observation in snapshot.observations if observation.entity_id
            )
            assert observed.properties == properties
            return

        assert finished.status is RunStatus.FAILED
        assert finished.error_code == "invalid_result"
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {"seed.example"}
        assert snapshot.observations == ()
    finally:
        await database.close()


@pytest.mark.parametrize("mode", ["entities_not_array", "edge_not_object"])
async def test_wrong_json_shape_leaves_the_graph_unchanged(
    paths: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Shape test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)
        monkeypatch.setenv("FAKE_MODE", mode)

        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        finished = await _wait_for_run(RunRepository(database), run.id)

        assert finished.status is RunStatus.FAILED
        assert finished.error_code == "invalid_result"
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {"seed.example"}
        assert snapshot.observations == ()
    finally:
        await database.close()


async def test_shutdown_marks_unfinished_runs_failed(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_plugin(tmp_path / "fake", timeout_seconds=30)
    registry = await _registry(tmp_path)
    database = await _database(paths)
    try:
        investigation = await InvestigationRepository(database).create("Shutdown test")
        source = await GraphRepository(database).add_entity(
            investigation.id, "domain", "seed.example"
        )
        secret_store = MemorySecretStore()
        secret_store.set("fake.api_key", "secret-value")
        runner = TransformRunner(registry, SourceRateLimiter(0.0))
        service = await _service(database, registry, secret_store, runner)
        monkeypatch.setenv("FAKE_MODE", "timeout")

        run = await service.start_run(investigation.id, source.id, "domain_to_record")
        await _wait_for_status(RunRepository(database), run.id, RunStatus.RUNNING)

        await service.shutdown()

        finished = await RunRepository(database).get(run.id)
        assert finished.status is RunStatus.FAILED
        snapshot = await GraphRepository(database).load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {"seed.example"}
    finally:
        await database.close()


async def _wait_for_status(
    runs: RunRepository,
    run_id: str,
    status: RunStatus,
) -> TransformRun:
    for _ in range(200):
        run = await runs.get(run_id)
        if run.status is status:
            return run
        await asyncio.sleep(0.05)
    raise AssertionError(f"transform run did not reach {status}")


async def test_source_rate_limiter_spaces_runs_of_one_source() -> None:
    limiter = SourceRateLimiter(0.2)

    started = time.monotonic()
    await limiter.acquire("source_a")
    await limiter.acquire("source_a")

    assert time.monotonic() - started >= 0.2


async def test_runner_rejects_an_unknown_entity_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_plugin(tmp_path / "fake")
    registry = await _registry(tmp_path)
    runner = TransformRunner(registry, SourceRateLimiter(0.0))
    plugin = registry.registry.find_plugin("fake")
    assert plugin is not None
    monkeypatch.setenv("FAKE_MODE", "ghost_type")

    with pytest.raises(TransformExecutionError, match="unknown entity type"):
        await runner.run(
            TransformRunRequest(
                plugin=plugin,
                transform_id="domain_to_record",
                source_id="fake_source",
                timeout_seconds=5,
                entity=EntitySnapshot(ref="input", type_id="domain", value="seed.example"),
                settings={},
            )
        )
