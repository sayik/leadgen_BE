"""Run from the backend root with python -m scripts.setup_overview_index."""

import argparse
import asyncio
from datetime import datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from botocore.exceptions import ClientError

from app.configure.config import settings
from app.services.overview_index import INDEX, overview_keys

KEYS = [
    {"AttributeName": "OverviewPK", "KeyType": "HASH"},
    {"AttributeName": "OverviewSK", "KeyType": "RANGE"},
]
GSI = {"IndexName": INDEX, "KeySchema": KEYS, "Projection": {"ProjectionType": "KEYS_ONLY"}}
ATTRS = [{"AttributeName": key["AttributeName"], "AttributeType": "S"} for key in KEYS]


async def provision(db: Any, name: str) -> None:
    client = db.meta.client
    try:
        info = (await client.describe_table(TableName=name))["Table"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
        await client.create_table(
            TableName=name,
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=ATTRS
            + [{"AttributeName": k, "AttributeType": "S"} for k in ("PK", "SK")],
            GlobalSecondaryIndexes=[GSI],
        )
    else:
        if not any(i["IndexName"] == INDEX for i in info.get("GlobalSecondaryIndexes", [])):
            await client.update_table(
                TableName=name,
                AttributeDefinitions=ATTRS,
                GlobalSecondaryIndexUpdates=[{"Create": GSI}],
            )
    for _ in range(60):
        info = (await client.describe_table(TableName=name))["Table"]
        for index in info.get("GlobalSecondaryIndexes", []):
            if index["IndexName"] == INDEX and index["IndexStatus"] == "ACTIVE":
                if (
                    index["KeySchema"] != KEYS
                    or index["Projection"]["ProjectionType"] != "KEYS_ONLY"
                ):
                    raise RuntimeError("Existing OverviewIndex has incompatible keys or projection")
                return
        await asyncio.sleep(1)
    raise TimeoutError("Index is still building. Check table status before retrying.")


async def backfill(table: Any) -> int:
    options: dict[str, Any] = {}
    changed = 0
    while True:
        page = await table.scan(**options)
        for item in page.get("Items", []):
            attrs = overview_keys(item)
            if not attrs or all(item.get(k) == v for k, v in attrs.items()):
                continue
            # Skip records changed during the migration rather than restoring stale priority.
            names = {}
            values = {":p": attrs["OverviewPK"], ":s": attrs["OverviewSK"]}
            checks = ["attribute_exists(PK)"]
            for field in (
                "status",
                "priority",
                "updated_at",
                "due_at",
                "sla_due_at",
                "expected_close_at",
                "custom_fields",
                "OverviewPK",
                "OverviewSK",
            ):
                names["#" + field] = field
                if field in item:
                    values[":" + field] = item[field]
                    checks.append(f"#{field} = :{field}")
                else:
                    checks.append(f"attribute_not_exists(#{field})")
            await table.update_item(
                Key={"PK": item["PK"], "SK": item["SK"]},
                UpdateExpression="SET OverviewPK = :p, OverviewSK = :s",
                ConditionExpression=" AND ".join(checks),
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )
            changed += 1
        if not page.get("LastEvaluatedKey"):
            break
        options["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return changed


def sample_items(i: int, now: datetime) -> list[dict[str, Any]]:
    def uid(kind: str) -> str:
        return str(uuid5(NAMESPACE_URL, f"leadgen.local/overview/{i}/{kind}"))

    pk = uid("customer")
    priority = ("urgent", "high", "normal", "low")[i % 4]
    created = (now - timedelta(days=i + 1)).isoformat()
    due = now.replace(hour=9 + i % 8, minute=0, second=0, microsecond=0)
    if i == 0:
        due -= timedelta(days=1)
    if i == 8:
        due += timedelta(days=1)
    stage = ("new", "qualified", "negotiation", "won")[i % 4]
    items: list[dict[str, Any]] = [
        dict(
            SK="PROFILE", id=pk, name=f"Demo Customer {i + 1:02}", source="Website", status=["New"]
        ),
        dict(
            SK="COMMUNICATION", email=f"demo{i + 1}@example.com", phone_number=f"+120255501{i:02}"
        ),
        dict(
            SK="FOLLOWUP#" + uid("followup"),
            due_at=due.isoformat(),
            title=f"Confirm quotation {i + 1}",
            status="completed" if i in (6, 7) else "pending",
            channel="phone",
            progress="Pending",
        ),
        dict(
            SK="LEAD#" + uid("lead"),
            status=stage,
            title="Demo quotation",
            updated_at=now.isoformat(),
        ),
        dict(
            SK="ACTIVITY#" + uid("activity"),
            occurred_at=(now - timedelta(minutes=i + 1, days=i % 2)).isoformat(),
            direction="inbound",
            channel="email",
            summary=f"Demo enquiry {i + 1}",
        ),
    ]
    if i % 3 == 0:
        items.append(
            dict(
                SK="CASE#" + uid("case"),
                status="open",
                title="Demo installation",
                sla_due_at=(now + timedelta(hours=12 + i * 3)).isoformat(),
            )
        )
    for item in items:
        item.update(PK=pk, priority=priority, created_at=created)
        item.update(overview_keys(item))
    return items


async def setup_local(db: Any, *, seed: bool = False, migrate: bool = False) -> tuple[int, int]:
    if db.meta.client.meta.endpoint_url.rstrip("/") != "http://localhost:8000":
        raise RuntimeError("Development setup requires DynamoDB Local")
    name = settings.DYNAMODB_TABLE_CUSTOMER
    await provision(db, name)
    table = await db.Table(name)
    changed = await backfill(table) if migrate else 0
    inserted = 0
    if seed:
        now = datetime.now(ZoneInfo(settings.default_timezone)).replace(microsecond=0)
        for i in range(12):
            group = sample_items(i, now)
            key = {"PK": group[0]["PK"], "SK": "PROFILE"}
            if (await table.get_item(Key=key, ConsistentRead=True)).get("Item"):
                continue
            await db.meta.client.transact_write_items(
                TransactItems=[
                    {
                        "Put": {
                            "TableName": name,
                            "Item": item,
                            "ConditionExpression": "attribute_not_exists(PK)",
                        }
                    }
                    for item in group
                ]
            )
            inserted += len(group)
    return changed, inserted


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backfill", action="store_true")
    parser.add_argument("--seed", action="store_true")
    args = parser.parse_args()
    from app.main import app

    async with app.router.lifespan_context(app) as state:
        if not state:
            raise RuntimeError("Missing lifespan state")
        changed, inserted = await setup_local(
            state["dynamodb"], seed=args.seed, migrate=args.backfill
        )
        print(
            settings.DYNAMODB_TABLE_CUSTOMER,
            INDEX,
            "ACTIVE",
            "backfilled",
            changed,
            "inserted",
            inserted,
        )


if __name__ == "__main__":
    asyncio.run(main())
