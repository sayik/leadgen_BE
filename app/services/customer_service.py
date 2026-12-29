import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from types_aiobotocore_dynamodb.service_resource import DynamoDBServiceResource

from app.configure.config import settings
from app.schemas.schemas import CustomerCreate, CustomerCreated


async def create_customer(
    dynamodb: DynamoDBServiceResource, payload: CustomerCreate
) -> CustomerCreated:
    now = datetime.now(timezone.utc)
    customer = CustomerCreated(**payload.model_dump(), id=uuid4(), created_at=now, updated_at=now)
    # DynamoDB's resource serializer requires Decimal for fractional custom fields.
    profile = json.loads(customer.model_dump_json(exclude_none=True), parse_float=Decimal)
    pk = profile["id"]
    communication = {"PK": pk, "SK": "COMMUNICATION"}
    for field in (
        "phone_number",
        "alternate_phone",
        "email",
        "website",
        "employee",
        "assigned_employee_id",
    ):
        if field in profile:
            communication[field] = profile.pop(field)
    profile.update(PK=pk, SK="PROFILE")

    await dynamodb.meta.client.transact_write_items(
        TransactItems=[
            {
                "Put": {
                    "TableName": settings.DYNAMODB_TABLE_CUSTOMER,
                    "Item": item,
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            }
            for item in (profile, communication)
        ]
    )
    return customer


async def get_customer(
    dynamodb: DynamoDBServiceResource,
    customer_id: UUID | str,
) -> dict[str, Any] | None:
    table = await dynamodb.Table(settings.DYNAMODB_TABLE_CUSTOMER)
    response = await table.get_item(Key={"PK": str(customer_id), "SK": "PROFILE"})
    return response.get("Item")
