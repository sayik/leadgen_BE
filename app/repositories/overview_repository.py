import logging
from collections.abc import AsyncIterator
from contextlib import contextmanager
from datetime import datetime

from botocore.exceptions import BotoCoreError, ClientError

from app.configure.config import settings
from app.exceptions import OverviewError
from app.repositories.records import Row, batch_rows, projection, scan_pages
from app.services.overview_index import INDEX, RANK, Kind, Priority, timestamp

SUMMARY_FIELDS = "PK SK organization_id assigned_employee_id assigned_team_id name source status priority created_at updated_at occurred_at summary direction channel due_at sla_due_at won_at"
TASK_FIELDS = "PK SK organization_id assigned_employee_id assigned_team_id name title status priority channel notes progress due_at OverviewSK"
DETAIL_FIELDS = "PK SK organization_id priority status created_at updated_at name source title channel progress due_at occurred_at expected_close_at sla_due_at assigned_employee_id assigned_team_id"


async def summary_pages(db):
    async for page in scan_pages(db, ConsistentRead=True, **projection(SUMMARY_FIELDS)):
        yield page


async def index_pages(
    db, kind: Kind, priority: Priority | None, limit: int, before: datetime | None
) -> AsyncIterator[list[Row]]:
    table = await db.Table(settings.DYNAMODB_TABLE_CUSTOMER)
    tiers = [priority] if priority or not before else list(RANK)
    for tier in tiers:
        condition = "OverviewPK = :kind"
        values = {":kind": kind}
        if tier:
            values[":prefix"] = RANK[tier] + "#"
            if before:
                values[":end"] = values[":prefix"] + timestamp(before)
                condition += " AND OverviewSK BETWEEN :prefix AND :end"
            else:
                condition += " AND begins_with(OverviewSK, :prefix)"
        options: Row = {
            "IndexName": INDEX,
            "KeyConditionExpression": condition,
            "ExpressionAttributeValues": values,
            "Limit": limit,
        }
        while True:
            page = await table.query(**options)
            hits = page.get("Items", [])
            keys = [(hit["PK"], hit["SK"]) for hit in hits]
            rows = await batch_rows(db, keys, TASK_FIELDS)
            # A GSI can lag a reprioritization or completion. Ignore stale hits.
            yield [
                rows[key]
                for key, hit in zip(keys, hits)
                if key in rows
                and rows[key].get("OverviewSK")
                and rows[key]["OverviewSK"] == hit.get("OverviewSK")
            ]
            if not page.get("LastEvaluatedKey"):
                break
            options["ExclusiveStartKey"] = page["LastEvaluatedKey"]


async def item_details(db, pk: str, sk: str) -> Row | None:
    table = await db.Table(settings.DYNAMODB_TABLE_CUSTOMER)
    response = await table.get_item(
        Key={"PK": pk, "SK": sk}, ConsistentRead=True, **projection(DETAIL_FIELDS)
    )
    return response.get("Item")


logger = logging.getLogger(__name__)


@contextmanager
def read_errors():
    try:
        yield
    except (ClientError, BotoCoreError, TimeoutError) as exc:
        logger.error("overview_read_failed", extra={"error_type": type(exc).__name__})
        raise OverviewError from exc
