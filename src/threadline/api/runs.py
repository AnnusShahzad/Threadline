"""Transform run routes: start a run and read its state."""

from __future__ import annotations

from fastapi import APIRouter, status

from threadline.api.dependencies import Transforms
from threadline.api.schemas import TransformRunAccepted, TransformRunCreate, TransformRunResponse
from threadline.services.transform_service import TransformRunResult

router = APIRouter(prefix="/api/transform-runs", tags=["transform-runs"])


def _response(result: TransformRunResult) -> TransformRunResponse:
    run = result.run
    return TransformRunResponse(
        id=run.id,
        investigation_id=run.investigation_id,
        plugin_id=run.plugin_id,
        transform_id=run.transform_id,
        status=run.status.value,
        entity_count=result.entity_count,
        edge_count=result.edge_count,
        error_code=run.error_code,
        error_message=run.error_message,
        log=run.log,
        created_at=run.created_at,
        started_at=run.started_at,
        completed_at=run.completed_at,
    )


@router.post("", response_model=TransformRunAccepted, status_code=status.HTTP_202_ACCEPTED)
async def start_transform_run(
    body: TransformRunCreate, transforms: Transforms
) -> TransformRunAccepted:
    """Queue one transform run against one entity."""
    run = await transforms.start_run(body.investigation_id, body.entity_id, body.transform_id)
    return TransformRunAccepted(run_id=run.id, status=run.status.value)


@router.get("/{run_id}", response_model=TransformRunResponse)
async def get_transform_run(run_id: str, transforms: Transforms) -> TransformRunResponse:
    """Return one transform run with its counts, error, and bounded log."""
    return _response(await transforms.get_run(run_id))
