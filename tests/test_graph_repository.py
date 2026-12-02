"""Integration tests for canonical graph identity and transform provenance."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast

import pytest

from threadline.config import Paths
from threadline.domain import (
    GraphSnapshot,
    RunStatus,
    TransformResultPersistence,
    TransformRun,
)
from threadline.domain.errors import ConflictError, NotFoundError, ValidationError
from threadline.entities.builtin import normalize_value
from threadline.plugins.registry import PluginRegistry, PluginRegistryStore
from threadline.services.graph_service import GraphService
from threadline.storage.database import Database, open_database
from threadline.storage.graph_repository import GraphRepository
from threadline.storage.investigation_repository import InvestigationRepository
from threadline.storage.run_repository import RunRepository
from threadline.storage.transform_result_repository import TransformResultRepository
from threadline_sdk import EdgeDraft, EntityDraft


async def _database(paths: Paths) -> Database:
    paths.ensure_directories()
    return await open_database(paths.database_file)


async def test_investigation_crud_validates_title(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        repository = InvestigationRepository(connection)

        investigation = await repository.create("  Primary target  ")
        assert investigation.title == "Primary target"
        assert uuid.UUID(investigation.id)
        assert [item.id for item in await repository.list()] == [investigation.id]

        renamed = await repository.rename(investigation.id, "Renamed target")
        assert renamed.title == "Renamed target"
        assert (await repository.get(investigation.id)).title == "Renamed target"

        with pytest.raises(ValidationError, match="title"):
            await repository.create("   ")
        with pytest.raises(NotFoundError, match="missing-investigation"):
            await repository.get("missing-investigation")

        await repository.delete(investigation.id)
        with pytest.raises(NotFoundError, match=investigation.id):
            await repository.get(investigation.id)
    finally:
        await connection.close()


async def test_canonical_graph_deduplicates_and_preserves_run_observations(
    paths: Paths,
) -> None:
    connection = await _database(paths)
    try:
        investigations = InvestigationRepository(connection)
        graph = GraphRepository(connection)
        results = TransformResultRepository(connection)
        runs = RunRepository(connection)
        investigation = await investigations.create("Provenance test")
        source = await graph.add_entity(investigation.id, "domain", "example.com")
        target = await graph.add_entity(investigation.id, "ipv4_address", "192.0.2.1")
        duplicate = await graph.add_entity(
            investigation.id, "domain", "example.com", {"analyst": "kept"}
        )
        edge = await graph.add_edge(
            investigation.id,
            source.id,
            target.id,
            "resolves_to",
            {"analyst": "kept"},
        )
        duplicate_edge = await graph.add_edge(investigation.id, source.id, target.id, "resolves_to")

        assert duplicate.id == source.id
        assert duplicate.properties == {"analyst": "kept"}
        assert duplicate_edge.id == edge.id
        assert duplicate_edge.properties == {"analyst": "kept"}

        first_run = await runs.create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )
        second_run = await runs.create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )
        async with connection.transaction():
            await connection.connection.executemany(
                "UPDATE transform_runs SET created_at = ? WHERE id = ?",
                [
                    ("2026-01-01T00:00:00+00:00", first_run.id),
                    ("2026-01-02T00:00:00+00:00", second_run.id),
                ],
            )
        first = _transform_candidates("first")
        second = _transform_candidates("second")

        first_result = await results.persist_transform_result(
            investigation.id,
            first_run.id,
            source.id,
            entities=first[0],
            edges=first[1],
        )
        second_result = await results.persist_transform_result(
            investigation.id,
            second_run.id,
            source.id,
            entities=second[0],
            edges=second[1],
        )

        statements: list[str] = []
        await connection.connection.set_trace_callback(statements.append)
        snapshot = await graph.load_graph_snapshot(investigation.id)
        await connection.connection.set_trace_callback(None)

        assert isinstance(snapshot, GraphSnapshot)
        assert first_result.entity_ids["e1"] == source.id
        assert second_result.entity_ids["e2"] == target.id
        assert len(snapshot.entities) == 2
        assert len(snapshot.edges) == 1
        assert len(snapshot.observations) == 6
        assert [observation.run_id for observation in snapshot.observations] == [
            first_run.id,
            first_run.id,
            first_run.id,
            second_run.id,
            second_run.id,
            second_run.id,
        ]
        assert {
            observation.properties["source_marker"] for observation in snapshot.observations
        } == {"first", "second"}
        select_statements = [
            statement for statement in statements if statement.lstrip().upper().startswith("SELECT")
        ]
        assert len(select_statements) == 4
    finally:
        await connection.close()


async def test_transform_result_uses_uuid_and_keeps_observed_properties_separate(
    paths: Paths,
) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Observation test")
        graph = GraphRepository(connection)
        results = TransformResultRepository(connection)
        source = await graph.add_entity(investigation.id, "domain", "input.example")
        run = await RunRepository(connection).create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )
        candidate = EntityDraft(
            ref="e1",
            type_id="ipv4_address",
            value="192.0.2.2",
            properties={"observed": "from-plugin"},
        )

        result = await results.persist_transform_result(
            investigation.id,
            run.id,
            source.id,
            entities=(candidate,),
            edges=(),
        )

        canonical_id = result.entity_ids["e1"]
        assert uuid.UUID(canonical_id)
        assert canonical_id != candidate.ref
        snapshot = await graph.load_graph_snapshot(investigation.id)
        observed_entity = next(entity for entity in snapshot.entities if entity.id == canonical_id)
        assert observed_entity.properties == {}
        assert datetime.fromisoformat(observed_entity.created_at).tzinfo == UTC
        assert snapshot.observations[0].properties == {"observed": "from-plugin"}
    finally:
        await connection.close()


async def test_observed_properties_are_revalidated_with_strict_json(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Strict JSON")
        source = await GraphRepository(connection).add_entity(
            investigation.id, "domain", "input.example"
        )
        run = await RunRepository(connection).create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )
        invalid = cast(
            EntityDraft,
            SimpleNamespace(
                ref="e1",
                type_id="domain",
                value="output.example",
                properties={"invalid": float("nan")},
            ),
        )

        with pytest.raises(ValidationError, match="finite JSON"):
            await TransformResultRepository(connection).persist_transform_result(
                investigation.id,
                run.id,
                source.id,
                entities=(invalid,),
                edges=(),
            )
    finally:
        await connection.close()


async def test_atomic_persistence_rejects_cross_investigation_run(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigations = InvestigationRepository(connection)
        graph = GraphRepository(connection)
        results = TransformResultRepository(connection)
        first = await investigations.create("First investigation")
        second = await investigations.create("Second investigation")
        second_source = await graph.add_entity(second.id, "domain", "second.example")
        second_run = await RunRepository(connection).create_queued(
            second.id, "demo", "1.0.0", "domain_to_ip", second_source.id
        )

        with pytest.raises(ValidationError, match="investigation"):
            await results.persist_transform_result(
                first.id,
                second_run.id,
                second_source.id,
                entities=(EntityDraft("e1", "domain", "first.example"),),
                edges=(),
            )

        snapshot = await graph.load_graph_snapshot(first.id)
        assert snapshot.entities == ()
        assert snapshot.observations == ()
    finally:
        await connection.close()


async def test_persisted_result_maps_edge_refs_to_canonical_ids(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Edge mapping")
        graph = GraphRepository(connection)
        source = await graph.add_entity(investigation.id, "domain", "input.example")
        run = await RunRepository(connection).create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )

        result = await TransformResultRepository(connection).persist_transform_result(
            investigation.id,
            run.id,
            source.id,
            entities=(EntityDraft("e1", "ipv4_address", "192.0.2.4"),),
            edges=(EdgeDraft("e1", "input", "resolves_to"),),
        )

        snapshot = await graph.load_graph_snapshot(investigation.id)
        canonical_edge = snapshot.edges[0]
        assert result.edge_ids == {"e1->input:resolves_to": canonical_edge.id}
        assert set(result.edge_ids.values()) == {canonical_edge.id}
    finally:
        await connection.close()


async def test_duplicate_observations_fail_loudly(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Duplicate test")
        source = await GraphRepository(connection).add_entity(
            investigation.id, "domain", "input.example"
        )
        run = await RunRepository(connection).create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )

        results = TransformResultRepository(connection)
        await results.persist_transform_result(
            investigation.id,
            run.id,
            source.id,
            entities=(EntityDraft("e1", "domain", "same.example"),),
            edges=(),
        )

        with pytest.raises(ConflictError, match="already has this observation"):
            await results.persist_transform_result(
                investigation.id,
                run.id,
                source.id,
                entities=(EntityDraft("e2", "domain", "same.example"),),
                edges=(),
            )

        snapshot = await GraphRepository(connection).load_graph_snapshot(investigation.id)
        assert "same.example" in {entity.value for entity in snapshot.entities}
        assert len(snapshot.observations) == 1
    finally:
        await connection.close()


async def test_entity_deletion_cascades_incident_edges_and_observations(
    paths: Paths,
) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Cascade test")
        graph = GraphRepository(connection)
        source = await graph.add_entity(investigation.id, "domain", "source.example")
        target = await graph.add_entity(investigation.id, "ipv4_address", "192.0.2.3")
        edge = await graph.add_edge(investigation.id, source.id, target.id, "resolves_to")
        run = await RunRepository(connection).create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )

        result = await TransformResultRepository(connection).persist_transform_result(
            investigation.id,
            run.id,
            source.id,
            entities=(EntityDraft("e1", target.type, target.value),),
            edges=(EdgeDraft("e1", "input", edge.label),),
        )
        await graph.delete_entity(target.id)

        snapshot = await graph.load_graph_snapshot(investigation.id)
        assert [entity.id for entity in snapshot.entities] == [source.id]
        assert snapshot.edges == ()
        assert snapshot.observations == ()
        assert (await RunRepository(connection).get(run.id)).id == run.id
        assert result.entity_ids["e1"] == target.id
    finally:
        await connection.close()


async def test_deleting_seed_entity_preserves_run_and_other_observations(
    paths: Paths,
) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Seed test")
        graph = GraphRepository(connection)
        runs = RunRepository(connection)
        seed = await graph.add_entity(investigation.id, "domain", "seed.example")
        run = await runs.create_queued(investigation.id, "demo", "1.0.0", "domain_to_ip", seed.id)
        await TransformResultRepository(connection).persist_transform_result(
            investigation.id,
            run.id,
            seed.id,
            entities=(EntityDraft("e1", "domain", "output.example"),),
            edges=(),
        )

        await graph.delete_entity(seed.id)

        preserved = await runs.get(run.id)
        assert preserved.id == run.id
        assert preserved.input_entity_id is None
        snapshot = await graph.load_graph_snapshot(investigation.id)
        assert len(snapshot.observations) == 1
        assert snapshot.observations[0].properties == {}
    finally:
        await connection.close()


async def test_concurrent_candidate_ref_collision_preserves_both_results(
    paths: Paths,
) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Concurrent test")
        graph = GraphRepository(connection)
        results = TransformResultRepository(connection)
        source = await graph.add_entity(investigation.id, "domain", "source.example")
        runs = RunRepository(connection)
        first_run = await runs.create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )
        second_run = await runs.create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )

        first_result, second_result = await asyncio.gather(
            results.persist_transform_result(
                investigation.id,
                first_run.id,
                source.id,
                entities=(EntityDraft("e1", "domain", "first.example"),),
                edges=(),
            ),
            results.persist_transform_result(
                investigation.id,
                second_run.id,
                source.id,
                entities=(EntityDraft("e1", "domain", "second.example"),),
                edges=(),
            ),
        )

        assert first_result.entity_ids["e1"] != second_result.entity_ids["e1"]
        assert uuid.UUID(first_result.entity_ids["e1"])
        assert uuid.UUID(second_result.entity_ids["e1"])
        snapshot = await graph.load_graph_snapshot(investigation.id)
        assert {entity.value for entity in snapshot.entities} == {
            "source.example",
            "first.example",
            "second.example",
        }
    finally:
        await connection.close()


async def test_concurrent_failed_write_does_not_erase_committed_data(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Failure isolation")
        graph = GraphRepository(connection)
        results = TransformResultRepository(connection)
        source = await graph.add_entity(investigation.id, "domain", "source.example")
        run = await RunRepository(connection).create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )

        outcomes = await asyncio.gather(
            results.persist_transform_result(
                investigation.id,
                run.id,
                source.id,
                entities=(EntityDraft("e1", "domain", "valid.example"),),
                edges=(),
            ),
            results.persist_transform_result(
                investigation.id,
                "missing-run",
                source.id,
                entities=(EntityDraft("e2", "domain", "invalid.example"),),
                edges=(),
            ),
            return_exceptions=True,
        )

        assert sum(isinstance(outcome, TransformResultPersistence) for outcome in outcomes) == 1
        assert sum(isinstance(outcome, NotFoundError) for outcome in outcomes) == 1
        snapshot = await graph.load_graph_snapshot(investigation.id)
        assert "valid.example" in {entity.value for entity in snapshot.entities}
        assert "invalid.example" not in {entity.value for entity in snapshot.entities}
    finally:
        await connection.close()


async def test_atomic_persistence_rolls_back_all_graph_writes(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Rollback test")
        source = await GraphRepository(connection).add_entity(
            investigation.id, "domain", "input.example"
        )
        run = await RunRepository(connection).create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )

        with pytest.raises(ValidationError, match="does not identify"):
            await TransformResultRepository(connection).persist_transform_result(
                investigation.id,
                run.id,
                source.id,
                entities=(EntityDraft("e1", "domain", "rollback.example"),),
                edges=(EdgeDraft("missing", "input", "resolves_to"),),
            )

        snapshot = await GraphRepository(connection).load_graph_snapshot(investigation.id)
        assert "rollback.example" not in {entity.value for entity in snapshot.entities}
        assert snapshot.observations == ()
    finally:
        await connection.close()


async def test_strict_json_read_rejects_non_finite_constants(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Strict read")
        graph = GraphRepository(connection)
        entity = await graph.add_entity(investigation.id, "domain", "input.example")
        await connection.connection.execute(
            "UPDATE entities SET properties = ? WHERE id = ?", ("NaN", entity.id)
        )

        with pytest.raises(ValidationError, match="non-finite JSON constant"):
            await graph.get_entity(entity.id)
    finally:
        await connection.close()


async def test_run_repository_enforces_terminal_state_and_bounds_log(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Run test")
        source = await GraphRepository(connection).add_entity(
            investigation.id, "domain", "runs.example"
        )
        repository = RunRepository(connection)

        run = await repository.create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )
        assert isinstance(run, TransformRun)
        assert run.status is RunStatus.QUEUED

        running = await repository.mark_running(run.id)
        assert running.status is RunStatus.RUNNING
        assert running.started_at is not None

        logged = await repository.append_log(run.id, "x" * 70_000)
        assert len(logged.log.encode("utf-8")) <= 64 * 1024

        succeeded = await repository.mark_succeeded(run.id)
        assert succeeded.status is RunStatus.SUCCEEDED
        assert succeeded.completed_at is not None

        with pytest.raises(ConflictError, match="succeeded"):
            await repository.mark_running(run.id)
        with pytest.raises(ConflictError, match="succeeded"):
            await repository.mark_failed(run.id, "late_failure", "must not replace success")

        failed_run = await repository.create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )
        failed = await repository.mark_failed(failed_run.id, "source_error", "request failed")
        assert failed.status is RunStatus.FAILED
        assert failed.error_code == "source_error"
        assert failed.completed_at is not None
        with pytest.raises(ConflictError, match="failed"):
            await repository.mark_running(failed_run.id)
    finally:
        await connection.close()


async def test_entity_rename_updates_value_and_keeps_properties(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Rename test")
        graph = GraphRepository(connection)
        entity = await graph.add_entity(
            investigation.id, "domain", "before.example", {"analyst": "kept"}
        )

        renamed = await graph.rename_entity(entity.id, "after.example")

        assert renamed.id == entity.id
        assert renamed.value == "after.example"
        assert renamed.properties == {"analyst": "kept"}
        assert renamed.created_at == entity.created_at
        stored = await graph.get_entity(entity.id)
        assert stored.value == "after.example"
        assert stored.properties == {"analyst": "kept"}
    finally:
        await connection.close()


async def test_entity_update_changes_value_and_properties(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Update test")
        graph = GraphRepository(connection)
        entity = await graph.add_entity(
            investigation.id, "person", "Ada", {"handle": "ada", "keep": "yes"}
        )

        updated = await graph.update_entity(
            entity.id,
            value="Ada Lovelace",
            properties={"handle": "ada-l", "photo": "data:image/png,x"},
        )

        assert updated.value == "Ada Lovelace"
        assert updated.properties == {"handle": "ada-l", "photo": "data:image/png,x"}
        stored = await graph.get_entity(entity.id)
        assert stored.value == "Ada Lovelace"
        assert stored.properties == updated.properties
    finally:
        await connection.close()


async def test_entity_update_without_value_keeps_identity(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Property update")
        graph = GraphRepository(connection)
        entity = await graph.add_entity(investigation.id, "domain", "keep.example")

        updated = await graph.update_entity(entity.id, properties={"note": "checked"})

        assert updated.value == "keep.example"
        assert updated.properties == {"note": "checked"}
    finally:
        await connection.close()


async def test_entity_rename_rejects_duplicate_canonical_entity(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Duplicate rename")
        graph = GraphRepository(connection)
        first = await graph.add_entity(investigation.id, "domain", "first.example")
        second = await graph.add_entity(investigation.id, "domain", "second.example")

        with pytest.raises(ConflictError, match="first.example"):
            await graph.rename_entity(second.id, "first.example")

        assert (await graph.get_entity(first.id)).value == "first.example"
        assert (await graph.get_entity(second.id)).value == "second.example"
    finally:
        await connection.close()


async def test_entity_rename_rejects_missing_entity(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        graph = GraphRepository(connection)
        with pytest.raises(NotFoundError, match="missing-entity"):
            await graph.rename_entity("missing-entity", "anything.example")
    finally:
        await connection.close()


async def test_entity_rename_rejects_blank_value(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Blank rename")
        graph = GraphRepository(connection)
        entity = await graph.add_entity(investigation.id, "domain", "kept.example")

        with pytest.raises(ValidationError, match="entity value"):
            await graph.rename_entity(entity.id, "   ")

        assert (await graph.get_entity(entity.id)).value == "kept.example"
    finally:
        await connection.close()


async def test_graph_service_rename_normalizes_value(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Service rename")
        graph = GraphRepository(connection)
        domain = await graph.add_entity(investigation.id, "domain", "before.example")
        service = GraphService(connection, PluginRegistryStore(PluginRegistry((), {}, {})))

        renamed = await service.rename_entity(domain.id, "  EXAMPLE.COM  ")

        assert renamed.value == "example.com"
        with pytest.raises(ValidationError, match="entity value"):
            await service.rename_entity(domain.id, "   ")
        with pytest.raises(NotFoundError, match="missing-entity"):
            await service.rename_entity("missing-entity", "anything.example")
    finally:
        await connection.close()


async def test_graph_service_update_normalizes_value_and_sets_properties(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Service update")
        graph = GraphRepository(connection)
        person = await graph.add_entity(investigation.id, "person", "Ada")
        service = GraphService(connection, PluginRegistryStore(PluginRegistry((), {}, {})))

        updated = await service.update_entity(
            person.id, value="  Ada Lovelace  ", properties={"photo": "data:image/png,x"}
        )

        assert updated.value == "Ada Lovelace"
        assert updated.properties == {"photo": "data:image/png,x"}
        only_properties = await service.update_entity(person.id, properties={"note": "seen"})
        assert only_properties.value == updated.value
        assert only_properties.properties == {"note": "seen"}
    finally:
        await connection.close()


@pytest.mark.parametrize(
    ("type_id", "value", "expected"),
    [
        ("domain", "  Example.COM  ", "example.com"),
        ("email_address", "  USER@Example.COM ", "user@example.com"),
        # Only the scheme and host fold case; a path keeps what the analyst typed.
        ("url", "https://EXAMPLE.com/Path?q=A#Frag", "https://example.com/Path?q=A#Frag"),
        ("url", "  https://example.com  ", "https://example.com"),
        ("url", "not a url", "not a url"),
        # An unparseable address keeps its text rather than being rewritten.
        ("ipv4_address", "  192.168.01.1 ", "192.168.01.1"),
        ("ipv4_address", "999.1.1.1", "999.1.1.1"),
        ("ipv6_address", "  2001:0DB8::1 ", "2001:db8::1"),
        ("ipv6_address", "::zzzz", "::zzzz"),
        ("person", "  Ada   Lovelace ", "Ada Lovelace"),
        ("username", "  handle  ", "handle"),
        ("plugin_declared", "  Mixed Case  ", "Mixed Case"),
    ],
)
def test_builtin_normalizers_canonicalise_values(type_id: str, value: str, expected: str) -> None:
    assert normalize_value(type_id, value) == expected


def _transform_candidates(
    marker: str,
) -> tuple[tuple[EntityDraft, ...], tuple[EdgeDraft, ...]]:
    entities = (
        EntityDraft("e1", "domain", "example.com", {"source_marker": marker}),
        EntityDraft("e2", "ipv4_address", "192.0.2.1", {"source_marker": marker}),
    )
    edges = (EdgeDraft("e1", "e2", "resolves_to", {"source_marker": marker}),)
    return entities, edges
