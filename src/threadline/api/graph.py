"""Graph routes: analyst entities, manual links, and graph snapshots."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from threadline.api.dependencies import Graph
from threadline.api.schemas import (
    EdgeCreate,
    EdgeResponse,
    EntityCreate,
    EntityResponse,
    EntityUpdate,
    GraphResponse,
    ObservationResponse,
)
from threadline.domain import Edge, Entity, GraphSnapshot

router = APIRouter(prefix="/api", tags=["graph"])


def _entity_response(entity: Entity) -> EntityResponse:
    return EntityResponse(
        id=entity.id,
        investigation_id=entity.investigation_id,
        type=entity.type,
        value=entity.value,
        properties=entity.properties,
        created_at=entity.created_at,
    )


def _edge_response(edge: Edge) -> EdgeResponse:
    return EdgeResponse(
        id=edge.id,
        investigation_id=edge.investigation_id,
        source_id=edge.source_id,
        target_id=edge.target_id,
        label=edge.label,
        properties=edge.properties,
        transform=edge.transform,
        created_at=edge.created_at,
    )


def _graph_response(snapshot: GraphSnapshot) -> GraphResponse:
    return GraphResponse(
        investigation_id=snapshot.investigation_id,
        entities=[_entity_response(entity) for entity in snapshot.entities],
        edges=[_edge_response(edge) for edge in snapshot.edges],
        observations=[
            ObservationResponse(
                id=observation.id,
                run_id=observation.run_id,
                entity_id=observation.entity_id,
                edge_id=observation.edge_id,
                properties=observation.properties,
            )
            for observation in snapshot.observations
        ],
    )


@router.post(
    "/investigations/{investigation_id}/entities",
    response_model=EntityResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_entity(investigation_id: str, body: EntityCreate, graph: Graph) -> EntityResponse:
    """Add one analyst entity."""
    entity = await graph.add_entity(investigation_id, body.type, body.value, body.properties)
    return _entity_response(entity)


@router.get("/investigations/{investigation_id}/entities", response_model=list[EntityResponse])
async def list_entities(investigation_id: str, graph: Graph) -> list[EntityResponse]:
    """List the entities of one investigation."""
    return [_entity_response(entity) for entity in await graph.list_entities(investigation_id)]


@router.patch("/entities/{entity_id}", response_model=EntityResponse)
async def update_entity(entity_id: str, body: EntityUpdate, graph: Graph) -> EntityResponse:
    """Edit one canonical entity's value and/or analyst properties."""
    return _entity_response(
        await graph.update_entity(entity_id, value=body.value, properties=body.properties)
    )


@router.delete("/entities/{entity_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_entity(entity_id: str, graph: Graph) -> Response:
    """Delete one entity and everything attached to it."""
    await graph.delete_entity(entity_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/investigations/{investigation_id}/edges",
    response_model=EdgeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_edge(investigation_id: str, body: EdgeCreate, graph: Graph) -> EdgeResponse:
    """Add one manual link."""
    edge = await graph.add_edge(
        investigation_id,
        body.source_id,
        body.target_id,
        body.label,
        body.properties,
    )
    return _edge_response(edge)


@router.get("/investigations/{investigation_id}/edges", response_model=list[EdgeResponse])
async def list_edges(investigation_id: str, graph: Graph) -> list[EdgeResponse]:
    """List the links of one investigation."""
    return [_edge_response(edge) for edge in await graph.list_edges(investigation_id)]


@router.delete("/edges/{edge_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_edge(edge_id: str, graph: Graph) -> Response:
    """Delete one link."""
    await graph.delete_edge(edge_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/investigations/{investigation_id}/graph", response_model=GraphResponse)
async def get_graph(investigation_id: str, graph: Graph) -> GraphResponse:
    """Return the canonical graph with its observations."""
    return _graph_response(await graph.snapshot(investigation_id))
