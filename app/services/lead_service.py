from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.timezone import parse_workspace_datetime
from app.schemas.overview import Overview


def count_lead(view: Overview, row: dict, month_start: datetime, now: datetime) -> None:
    stage = row.get("status", "new")
    pipeline = view.pipeline
    if stage == "won":
        won = parse_workspace_datetime(
            row.get("won_at") or row.get("updated_at"), ZoneInfo(view.timezone)
        )
        if won and month_start <= won <= now:
            pipeline.won_this_month += 1
        return
    if stage == "lost":
        return
    view.metrics.open_opportunities += 1
    if row.get("priority") in ("urgent", "high") or stage == "callback_required":
        view.metrics.need_attention += 1
    if stage in ("quotation_sent", "proposal", "negotiation"):
        pipeline.proposal_or_negotiation += 1
    elif stage == "qualified":
        pipeline.qualified += 1
    else:
        pipeline.new_or_callback += 1
