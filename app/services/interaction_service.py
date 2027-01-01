from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.timezone import parse_workspace_datetime
from app.schemas.overview import Enquiry, Overview


def count_interaction(view: Overview, row: dict, now: datetime) -> Enquiry | None:
    event = parse_workspace_datetime(row.get("occurred_at"), ZoneInfo(view.timezone))
    if not event or event > now:
        return None
    if event.date() == now.date():
        view.pulse.interactions_today += 1
    elif event.date() == now.date() - timedelta(days=1):
        view.pulse.interactions_yesterday += 1
    if row.get("direction") != "inbound":
        return None
    return Enquiry(
        customer_id=row["PK"].removeprefix("CUSTOMER#"),
        name="",
        detail=row.get("summary") or row.get("channel") or "Enquiry",
        occurred_at=event,
    )
