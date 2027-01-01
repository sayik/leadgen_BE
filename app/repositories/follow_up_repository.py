import logging
from datetime import datetime, timezone
from uuid import UUID

from botocore.exceptions import BotoCoreError, ClientError

from app.configure.config import settings
from app.exceptions import FollowUpConflict, OverviewError
from app.schemas.overview import FollowUpEdit

logger = logging.getLogger(__name__)


async def save_follow_up(
    db,
    customer_id: UUID,
    follow_up_id: UUID,
    payload: FollowUpEdit,
    organization_id: str,
    assignment_field: str | None,
    allowed: list[str],
) -> None:
    condition = "attribute_exists(PK) AND (#status IN (:pending, :overdue) OR attribute_not_exists(#status))"
    names = {"#progress": "progress", "#notes": "notes", "#status": "status"}
    values = {":org": organization_id}
    if organization_id == "default":
        condition += " AND (organization_id = :org OR attribute_not_exists(organization_id))"
    else:
        condition += " AND organization_id = :org"
    if assignment_field:
        names["#" + assignment_field] = assignment_field
        tokens = {f":owner{i}": owner for i, owner in enumerate(allowed)}
        # Each DynamoDB IN expression accepts at most 100 values.
        keys = list(tokens)
        clauses = [
            f"#{assignment_field} IN ({', '.join(keys[i : i + 100])})"
            for i in range(0, len(keys), 100)
        ]
        condition += " AND (" + " OR ".join(clauses) + ")"
        values.update(tokens)
    values.update(
        {
            ":progress": payload.status,
            ":note": payload.note,
            ":now": datetime.now(timezone.utc).isoformat(),
            ":pending": "pending",
            ":overdue": "overdue",
        }
    )
    update = "SET #progress = :progress, #notes = :note, updated_at = :now"
    if payload.complete:
        update += ", #status = :done, completed_at = :now REMOVE OverviewPK, OverviewSK"
        values[":done"] = "completed"
    try:
        table = await db.Table(settings.DYNAMODB_TABLE_CUSTOMER)
        await table.update_item(
            Key={"PK": str(customer_id), "SK": f"FOLLOWUP#{follow_up_id}"},
            UpdateExpression=update,
            ConditionExpression=condition,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            raise FollowUpConflict from exc
        logger.error("follow_up_write_failed", extra={"error_type": type(exc).__name__})
        raise OverviewError from exc
    except (BotoCoreError, TimeoutError) as exc:
        logger.error("follow_up_write_failed", extra={"error_type": type(exc).__name__})
        raise OverviewError from exc
