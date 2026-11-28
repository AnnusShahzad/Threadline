"""Investigation routes: create, list, read, rename, and delete."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from threadline.api.dependencies import Investigations
from threadline.api.schemas import (
    InvestigationCreate,
    InvestigationRename,
    InvestigationResponse,
)
from threadline.domain import Investigation

router = APIRouter(prefix="/api/investigations", tags=["investigations"])


def _response(investigation: Investigation) -> InvestigationResponse:
    return InvestigationResponse(
        id=investigation.id,
        title=investigation.title,
        created_at=investigation.created_at,
        updated_at=investigation.updated_at,
    )


@router.post("", response_model=InvestigationResponse, status_code=status.HTTP_201_CREATED)
async def create_investigation(
    body: InvestigationCreate, investigations: Investigations
) -> InvestigationResponse:
    """Create one investigation."""
    return _response(await investigations.create(body.title))


@router.get("", response_model=list[InvestigationResponse])
async def list_investigations(investigations: Investigations) -> list[InvestigationResponse]:
    """List every investigation."""
    return [_response(item) for item in await investigations.list()]


@router.get("/{investigation_id}", response_model=InvestigationResponse)
async def get_investigation(
    investigation_id: str, investigations: Investigations
) -> InvestigationResponse:
    """Return one investigation."""
    return _response(await investigations.get(investigation_id))


@router.put("/{investigation_id}", response_model=InvestigationResponse)
@router.patch("/{investigation_id}", response_model=InvestigationResponse)
async def rename_investigation(
    investigation_id: str, body: InvestigationRename, investigations: Investigations
) -> InvestigationResponse:
    """Rename one investigation."""
    return _response(await investigations.rename(investigation_id, body.title))


@router.delete("/{investigation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_investigation(investigation_id: str, investigations: Investigations) -> Response:
    """Delete one investigation and its graph."""
    await investigations.delete(investigation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
