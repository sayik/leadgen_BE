from collections.abc import AsyncIterator
from typing import Any

from app.configure.config import settings
from app.exceptions import OverviewError

Row = dict[str, Any]


def projection(fields: str) -> Row:
    names: dict[str, str] = {"#" + field: field for field in fields.split()}
    return {"ProjectionExpression": ", ".join(names), "ExpressionAttributeNames": names}


async def scan_pages(db, **options: Any) -> AsyncIterator[list[Row]]:
    table = await db.Table(settings.DYNAMODB_TABLE_CUSTOMER)
    while True:
        page = await table.scan(**options)
        yield page.get("Items", [])
        if not page.get("LastEvaluatedKey"):
            break
        options["ExclusiveStartKey"] = page["LastEvaluatedKey"]


async def batch_rows(db, keys: list[tuple[str, str]], fields: str) -> dict[tuple[str, str], Row]:
    name = settings.DYNAMODB_TABLE_CUSTOMER
    unique = list(dict.fromkeys(keys))
    rows = {}
    for i in range(0, len(unique), 100):
        request = {
            "Keys": [{"PK": pk, "SK": sk} for pk, sk in unique[i : i + 100]],
            "ConsistentRead": True,
            **projection(fields),
        }
        response = await db.batch_get_item(RequestItems={name: request})
        if response.get("UnprocessedKeys"):
            raise OverviewError
        for item in response.get("Responses", {}).get(name, []):
            rows[item["PK"], item["SK"]] = item
    return rows


async def customer_assignments(db, pks: list[str]) -> dict[str, Row]:
    rows = await batch_rows(
        db,
        [(pk, "COMMUNICATION") for pk in pks],
        "PK SK organization_id assigned_employee_id assigned_team_id",
    )
    return {pk: item for (pk, _), item in rows.items()}
