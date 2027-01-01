from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def parse_workspace_datetime(value: str | None, zone: ZoneInfo) -> datetime | None:
    """Interpret legacy naive timestamps as UTC and convert them to workspace time."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(zone)
