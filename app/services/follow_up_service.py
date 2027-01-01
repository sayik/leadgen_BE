from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from app.constants.enum import UserRole
from app.core.timezone import parse_workspace_datetime
from app.exceptions import FollowUpConflict
from app.repositories.follow_up_repository import save_follow_up
from app.schemas.overview import AttentionItem, FollowUpEdit, Overview
from app.services.access_service import Viewer


def count_follow_up(view: Overview, row: dict, now: datetime) -> None:
    due = parse_workspace_datetime(row.get("due_at"), ZoneInfo(view.timezone))
    if not due:
        return
    state = row.get("status", "pending")
    if state == "cancelled" or due.date() > now.date():
        return
    if due.date() == now.date():
        view.pulse.scheduled_today += 1
        if state == "completed":
            view.pulse.completed_today += 1
    if state not in ("pending", "overdue"):
        return
    view.metrics.follow_ups_due += 1
    if due < now:
        view.metrics.overdue += 1


def attention_item(row: dict, zone: ZoneInfo, tomorrow: datetime) -> AttentionItem | None:
    due = parse_workspace_datetime(row.get("due_at"), zone)
    if not due or due >= tomorrow or row.get("status", "pending") not in ("pending", "overdue"):
        return None
    return AttentionItem(
        id=row["SK"].split("#", 1)[1],
        customer_id=row["PK"].removeprefix("CUSTOMER#"),
        customer="",
        title=row.get("title") or "Follow up",
        due_at=due,
        status=row.get("progress") or "Pending",
        note=row.get("notes") or "",
        priority=str(row.get("priority") or "normal").title(),
        kind="Call" if row.get("channel", "phone") == "phone" else row["channel"].title(),
    )


async def update_follow_up(
    db, customer_id: UUID, follow_up_id: UUID, payload: FollowUpEdit, viewer: Viewer
) -> None:
    field = None
    allowed = []
    if viewer.role == UserRole.sales:
        field = "assigned_employee_id"
        allowed = [str(viewer.employee_id)]
    elif viewer.role == UserRole.manager:
        if not viewer.team_ids:
            raise FollowUpConflict
        field = "assigned_team_id"
        allowed = sorted(viewer.team_ids)
    await save_follow_up(
        db, customer_id, follow_up_id, payload, viewer.organization_id, field, allowed
    )
