"""Sparse overview index. Base PK/SK always identify the authoritative item."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

INDEX = "OverviewIndex"
Kind = Literal["COMMUNICATION", "FOLLOWUP", "PROFILE", "ACTIVITY", "LEAD", "CASE"]
Priority = Literal["urgent", "high", "normal", "low"]
RANK = {"urgent": "0", "high": "1", "normal": "2", "low": "3"}
DATES = {
    "FOLLOWUP": "due_at",
    "COMMUNICATION": "updated_at",
    "PROFILE": "created_at",
    "ACTIVITY": "occurred_at",
    "LEAD": "expected_close_at",
    "CASE": "sla_due_at",
}
CLOSED = {
    "FOLLOWUP": {"completed", "cancelled"},
    "LEAD": {"won", "lost"},
    "CASE": {"closed", "resolved"},
}
Row = dict[str, Any]


def timestamp(value: str | datetime) -> str:
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def overview_keys(item: Row) -> dict[str, str]:
    """Apply on creation, rescheduling or priority changes. Remove both keys on closure."""
    pk, sk = item["PK"], item["SK"]
    kind = sk.partition("#")[0]
    if kind not in DATES:
        return {}
    try:
        UUID(pk.removeprefix("CUSTOMER#"))
    except ValueError:
        return {}
    if kind in CLOSED and str(item.get("status", "")).lower() in CLOSED[kind]:
        return {}
    custom = item.get("custom_fields") or {}
    level = str(item.get("priority") or custom.get("priority", "normal")).lower()
    rank = RANK.get(level, RANK["normal"])
    when = item.get(DATES[kind])
    if kind == "FOLLOWUP" and not when:
        return {}
    when = when or item.get("created_at") or "9999-12-31T23:59:59Z"
    return {"OverviewPK": kind, "OverviewSK": f"{rank}#{timestamp(when)}#{pk}#{sk}"}
