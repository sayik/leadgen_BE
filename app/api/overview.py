from uuid import UUID

from fastapi import APIRouter, Query, Request

from app import exceptions as errors
from app.api.access import CurrentViewer
from app.schemas.overview import FollowUpEdit, Overview
from app.services import follow_up_service, overview_service
from app.services.overview_index import Kind, Priority

router = APIRouter(tags=["Overview"])


@router.get("/overview/summary")
async def summary(request: Request, viewer: CurrentViewer) -> Overview:
    """Return workspace totals, the three highest-priority due follow-ups and three latest enquiries."""
    try:
        return await overview_service.load_overview(request.state.dynamodb, viewer)
    except errors.OverviewError as exc:
        raise errors.overview_unavailable() from exc


@router.get("/overview/items")
async def overview_items(
    request: Request,
    viewer: CurrentViewer,
    kind: Kind,
    priority: Priority | None = None,
    limit: int = Query(10, ge=1, le=10),
) -> list[dict[str, str]]:
    """Return exact table keys, highest priority first, then earliest timestamp."""
    try:
        return await overview_service.list_items(
            request.state.dynamodb, viewer, kind, priority, limit
        )
    except errors.OverviewError as exc:
        raise errors.overview_unavailable() from exc


@router.get("/overview/item")
async def overview_item(
    request: Request,
    viewer: CurrentViewer,
    pk: str = Query(alias="PK", min_length=1, max_length=64),
    sk: str = Query(alias="SK", min_length=1, max_length=256),
) -> dict:
    """Look up an Overview record using the exact PK and SK from /overview/items."""
    try:
        item = await overview_service.item_details(request.state.dynamodb, viewer, pk, sk)
    except errors.OverviewError as exc:
        raise errors.overview_unavailable() from exc
    if item is None:
        raise errors.customer_not_found()
    return item


@router.patch("/customers/{customer_id}/follow-ups/{follow_up_id}", status_code=204)
async def update_follow_up(
    customer_id: UUID,
    follow_up_id: UUID,
    payload: FollowUpEdit,
    request: Request,
    viewer: CurrentViewer,
) -> None:
    try:
        await follow_up_service.update_follow_up(
            request.state.dynamodb, customer_id, follow_up_id, payload, viewer
        )
    except errors.FollowUpConflict as exc:
        raise errors.follow_up_conflict() from exc
    except errors.OverviewError as exc:
        raise errors.overview_unavailable() from exc
