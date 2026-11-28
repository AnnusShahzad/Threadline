"""Integration tests for canonical graph identity and transform provenance."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from threadline.config import Paths
from threadline.domain import (
    Edge,
    Entity,
    GraphSnapshot,
    PropertyObservation,
    RunStatus,
    TransformRun,
)
from threadline.domain.errors import ConflictError, NotFoundError, ValidationError
from threadline.storage.database import Database, open_database
from threadline.storage.graph_repository import GraphRepository
from threadline.storage.investigation_repository import InvestigationRepository
from threadline.storage.run_repository import RunRepository
from threadline.storage.transform_result_repository import TransformResultRepository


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
        first = _transform_candidate(source, target, first_run.id, "first")
        second = _transform_candidate(source, target, second_run.id, "second")

        await results.persist_transform_result(
            investigation.id,
            entities=first[0],
            edges=first[1],
            observations=first[2],
        )
        await results.persist_transform_result(
            investigation.id,
            entities=second[0],
            edges=second[1],
            observations=second[2],
        )

        statements: list[str] = []
        await connection.connection.set_trace_callback(statements.append)
        snapshot = await graph.load_graph_snapshot(investigation.id)
        await connection.connection.set_trace_callback(None)

        assert isinstance(snapshot, GraphSnapshot)
        assert len(snapshot.entities) == 2
        assert len(snapshot.edges) == 1
        assert len(snapshot.observations) == 4
        assert {observation.run_id for observation in snapshot.observations} == {
            first_run.id,
            second_run.id,
        }
        assert {
            observation.properties["source_marker"] for observation in snapshot.observations
        } == {"first", "second"}
        select_statements = [
            statement for statement in statements if statement.lstrip().upper().startswith("SELECT")
        ]
        assert len(select_statements) == 4
    finally:
        await connection.close()


async def test_transform_properties_stay_in_source_observations(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Observation test")
        graph = GraphRepository(connection)
        results = TransformResultRepository(connection)
        source = await graph.add_entity(investigation.id, "domain", "input.example")
        run = await RunRepository(connection).create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )
        candidate = Entity(
            id=str(uuid.uuid4()),
            investigation_id=investigation.id,
            type="ipv4_address",
            value="192.0.2.2",
            properties={"observed": "from-plugin"},
            created_at="2026-01-01T00:00:00+00:00",
        )
        observation = PropertyObservation(
            id=str(uuid.uuid4()),
            run_id=run.id,
            entity_id=candidate.id,
            edge_id=None,
            properties={"observed": "from-plugin"},
        )

        await results.persist_transform_result(
            investigation.id,
            entities=(candidate,),
            edges=(),
            observations=(observation,),
        )

        snapshot = await graph.load_graph_snapshot(investigation.id)
        observed_entity = next(entity for entity in snapshot.entities if entity.id == candidate.id)
        assert observed_entity.properties == {}
        assert snapshot.observations[0].properties == {"observed": "from-plugin"}
    finally:
        await connection.close()


async def test_atomic_persistence_rejects_cross_investigation_observations(
    paths: Paths,
) -> None:
    connection = await _database(paths)
    try:
        investigations = InvestigationRepository(connection)
        graph = GraphRepository(connection)
        results = TransformResultRepository(connection)
        runs = RunRepository(connection)
        first = await investigations.create("First investigation")
        second = await investigations.create("Second investigation")
        second_source = await graph.add_entity(second.id, "domain", "second.example")
        second_run = await runs.create_queued(
            second.id, "demo", "1.0.0", "domain_to_ip", second_source.id
        )
        candidate = Entity(
            id=str(uuid.uuid4()),
            investigation_id=first.id,
            type="domain",
            value="first.example",
            properties={},
            created_at="2026-01-01T00:00:00+00:00",
        )
        observation = PropertyObservation(
            id=str(uuid.uuid4()),
            run_id=second_run.id,
            entity_id=candidate.id,
            edge_id=None,
            properties={"value": "wrong-investigation"},
        )

        with pytest.raises(ValidationError, match="investigation"):
            await results.persist_transform_result(
                first.id,
                entities=(candidate,),
                edges=(),
                observations=(observation,),
            )

        snapshot = await graph.load_graph_snapshot(first.id)
        assert snapshot.entities == ()
        assert snapshot.observations == ()
    finally:
        await connection.close()


async def test_entity_deletion_cascades_incident_edges_and_observations(
    paths: Paths,
) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Cascade test")
        graph = GraphRepository(connection)
        results = TransformResultRepository(connection)
        source = await graph.add_entity(investigation.id, "domain", "source.example")
        target = await graph.add_entity(investigation.id, "ipv4_address", "192.0.2.3")
        edge = await graph.add_edge(investigation.id, source.id, target.id, "resolves_to")
        run = await RunRepository(connection).create_queued(
            investigation.id, "demo", "1.0.0", "domain_to_ip", source.id
        )
        entity_candidate = Entity(
            id=str(uuid.uuid4()),
            investigation_id=investigation.id,
            type=target.type,
            value=target.value,
            properties={},
            created_at=target.created_at,
        )
        edge_candidate = Edge(
            id=str(uuid.uuid4()),
            investigation_id=investigation.id,
            source_id=source.id,
            target_id=entity_candidate.id,
            label=edge.label,
            properties={},
            transform="domain_to_ip",
            created_at=edge.created_at,
        )
        observations = (
            PropertyObservation(
                id=str(uuid.uuid4()),
                run_id=run.id,
                entity_id=entity_candidate.id,
                edge_id=None,
                properties={},
            ),
            PropertyObservation(
                id=str(uuid.uuid4()),
                run_id=run.id,
                entity_id=None,
                edge_id=edge_candidate.id,
                properties={},
            ),
        )

        await results.persist_transform_result(
            investigation.id,
            entities=(entity_candidate,),
            edges=(edge_candidate,),
            observations=observations,
        )
        await graph.delete_entity(target.id)

        snapshot = await graph.load_graph_snapshot(investigation.id)
        assert [entity.id for entity in snapshot.entities] == [source.id]
        assert snapshot.edges == ()
        assert snapshot.observations == ()
        assert (await RunRepository(connection).get(run.id)).id == run.id
    finally:
        await connection.close()


def _transform_candidate(
    source: Entity,
    target: Entity,
    run_id: str,
    marker: str,
    *,
    candidate_value: str | None = None,
) -> tuple[tuple[Entity, ...], tuple[Edge, ...], tuple[PropertyObservation, ...]]:
    candidate_id = str(uuid.uuid4())
    candidate = Entity(
        id=candidate_id,
        investigation_id=source.investigation_id,
        type=source.type,
        value=candidate_value or source.value,
        properties={},
        created_at=source.created_at,
    )
    edge = Edge(
        id=str(uuid.uuid4()),
        investigation_id=source.investigation_id,
        source_id=candidate_id,
        target_id=target.id,
        label="resolves_to",
        properties={},
        transform="domain_to_ip",
        created_at=source.created_at,
    )
    observations = (
        PropertyObservation(
            id=str(uuid.uuid4()),
            run_id=run_id,
            entity_id=candidate_id,
            edge_id=None,
            properties={"source_marker": marker},
        ),
        PropertyObservation(
            id=str(uuid.uuid4()),
            run_id=run_id,
            entity_id=None,
            edge_id=edge.id,
            properties={"source_marker": marker},
        ),
    )
    return (candidate,), (edge,), observations


async def test_concurrent_atomic_writes_preserve_both_results(paths: Paths) -> None:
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
        first = _transform_candidate(
            source, source, first_run.id, "first", candidate_value="first.example"
        )
        second = _transform_candidate(
            source, source, second_run.id, "second", candidate_value="second.example"
        )

        await asyncio.gather(
            results.persist_transform_result(
                investigation.id,
                entities=first[0],
                edges=(),
                observations=first[2][:1],
            ),
            results.persist_transform_result(
                investigation.id,
                entities=second[0],
                edges=(),
                observations=second[2][:1],
            ),
        )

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
        valid = _transform_candidate(
            source, source, run.id, "valid", candidate_value="valid.example"
        )
        invalid = PropertyObservation(
            id=str(uuid.uuid4()),
            run_id="missing-run",
            entity_id=valid[0][0].id,
            edge_id=None,
            properties={},
        )

        outcomes = await asyncio.gather(
            results.persist_transform_result(
                investigation.id,
                entities=valid[0],
                edges=(),
                observations=valid[2][:1],
            ),
            results.persist_transform_result(
                investigation.id,
                entities=(),
                edges=(),
                observations=(invalid,),
            ),
            return_exceptions=True,
        )

        assert sum(isinstance(outcome, GraphSnapshot) for outcome in outcomes) == 1
        assert sum(isinstance(outcome, ValidationError) for outcome in outcomes) == 1
        snapshot = await graph.load_graph_snapshot(investigation.id)
        assert "valid.example" in {entity.value for entity in snapshot.entities}
    finally:
        await connection.close()


async def test_atomic_persistence_rolls_back_all_graph_writes(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Rollback test")
        graph = GraphRepository(connection)
        results = TransformResultRepository(connection)
        candidate = Entity(
            id=str(uuid.uuid4()),
            investigation_id=investigation.id,
            type="domain",
            value="rollback.example",
            properties={},
            created_at="2026-01-01T00:00:00+00:00",
        )
        invalid_observation = PropertyObservation(
            id=str(uuid.uuid4()),
            run_id="missing-run",
            entity_id=candidate.id,
            edge_id=None,
            properties={"value": "must not persist"},
        )

        with pytest.raises(ValidationError, match="missing-run"):
            await results.persist_transform_result(
                investigation.id,
                entities=(candidate,),
                edges=(),
                observations=(invalid_observation,),
            )

        snapshot = await graph.load_graph_snapshot(investigation.id)
        assert snapshot.entities == ()
        assert snapshot.edges == ()
        assert snapshot.observations == ()
    finally:
        await connection.close()


async def test_run_repository_enforces_terminal_state_and_bounds_log(paths: Paths) -> None:
    connection = await _database(paths)
    try:
        investigation = await InvestigationRepository(connection).create("Run test")
        graph = GraphRepository(connection)
        source = await graph.add_entity(investigation.id, "domain", "runs.example")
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
