from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.timezone import parse_workspace_datetime
from app.schemas.overview import Overview


def count_case(view: Overview, row: dict, now: datetime) -> None:
    if row.get("status") in ("resolved", "closed"):
        return
    view.metrics.open_cases += 1
    deadline = parse_workspace_datetime(row.get("sla_due_at"), ZoneInfo(view.timezone))
    if deadline and now <= deadline <= now + timedelta(hours=24):
        view.metrics.approaching_sla += 1
