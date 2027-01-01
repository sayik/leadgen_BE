from datetime import datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from app.configure.config import settings
from app.constants.enum import UserRole
from app.repositories import overview_repository as repository
from app.repositories.records import Row, customer_assignments
from app.schemas.overview import Overview
from app.services import (
    case_service,
    customer_service,
    follow_up_service,
    interaction_service,
    lead_service,
)
from app.services.access_service import Viewer
from app.services.overview_index import DATES, RANK, Kind, Priority


async def _visible(db, rows: list[Row], viewer: Viewer) -> list[Row]:
    owners = {}
    if viewer.role != UserRole.admin:
        pks = [
            r["PK"]
            for r in rows
            if r["SK"] != "COMMUNICATION" and not r["SK"].startswith("FOLLOWUP#")
        ]
        owners = await customer_assignments(db, pks)
    return [r for r in rows if viewer.permits(r, owners)]


async def indexed_records(
    db,
    viewer: Viewer,
    kind: Kind,
    priority: Priority | None = None,
    limit: int = 10,
    before: datetime | None = None,
) -> list[Row]:
    """The keys-only GSI has no permissions. Check current base rows before limiting results."""
    results = []
    with repository.read_errors():
        async for hits in repository.index_pages(db, kind, priority, limit, before):
            results.extend(await _visible(db, hits, viewer))
            if len(results) >= limit:
                break
    return results[:limit]


async def list_items(
    db, viewer: Viewer, kind: Kind, priority: Priority | None, limit: int
) -> list[dict[str, str]]:
    rows = await indexed_records(db, viewer, kind, priority, limit)
    levels = {rank: level for level, rank in RANK.items()}
    return [
        {"PK": row["PK"], "SK": row["SK"], "priority": levels[row["OverviewSK"][0]]} for row in rows
    ]


async def item_details(db, viewer: Viewer, pk: str, sk: str) -> Row | None:
    try:
        UUID(pk.removeprefix("CUSTOMER#"))
    except ValueError:
        return None
    if sk.partition("#")[0] not in DATES:
        return None
    with repository.read_errors():
        row = await repository.item_details(db, pk, sk)
        if not row or not await _visible(db, [row], viewer):
            return None
        row.pop("organization_id", None)
        return row


async def load_overview(db, viewer: Viewer, *, now: datetime | None = None) -> Overview:
    zone = ZoneInfo(settings.default_timezone)
    now = (now or datetime.now(timezone.utc)).astimezone(zone)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    view = Overview(timezone=zone.key)
    names = {}
    with repository.read_errors():
        async for page in repository.summary_pages(db):
            for row in await _visible(db, page, viewer):
                pk = row["PK"].removeprefix("CUSTOMER#")
                if "#" in pk:
                    continue
                event = None
                match row["SK"].partition("#")[0]:
                    case "PROFILE":
                        names[pk] = row.get("name") or "Unknown caller"
                        event = customer_service.count_customer(view, row, now)
                    case "ACTIVITY":
                        event = interaction_service.count_interaction(view, row, now)
                    case "LEAD":
                        lead_service.count_lead(view, row, start, now)
                    case "CASE":
                        case_service.count_case(view, row, now)
                    case "FOLLOWUP":
                        follow_up_service.count_follow_up(view, row, now)
                if event:
                    view.enquiries.append(event)
                    view.enquiries.sort(key=lambda e: e.occurred_at, reverse=True)
                    del view.enquiries[3:]
        if view.metrics.follow_ups_due:
            tomorrow = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
            rows = await indexed_records(
                db, viewer, "FOLLOWUP", limit=min(3, view.metrics.follow_ups_due), before=tomorrow
            )
            for row in rows:
                task = follow_up_service.attention_item(row, zone, tomorrow)
                if task:
                    task.customer = names.get(str(task.customer_id), "Unknown caller")
                    view.tasks.append(task)
    for enquiry in view.enquiries:
        enquiry.name = names.get(str(enquiry.customer_id), "Unknown caller")
    return view
