import logging
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from botocore.exceptions import BotoCoreError, ClientError, ConnectionError, HTTPClientError
from types_aiobotocore_dynamodb.service_resource import DynamoDBServiceResource
from types_aiobotocore_dynamodb.type_defs import TransactWriteItemTypeDef

from app.configure.config import settings
from app.exceptions import CustomerCreationError, CustomerReadError, CustomerStoreUnavailable
from app.schemas.schemas import CustomerCreate, CustomerCreated


logger = logging.getLogger(__name__)

_TRANSIENT_CODES = {
    "ProvisionedThroughputExceededException",
    "ThrottlingException",
    "RequestLimitExceeded",
    "InternalServerError",
    "ServiceUnavailable",
    "TransactionInProgressException",
    "TransactionConflictException",
}


async def create_customer(
    dynamodb: DynamoDBServiceResource, payload: CustomerCreate
) -> CustomerCreated:
    now = datetime.now(timezone.utc)
    # The payload is already validated. Only the server-generated fields are new.
    customer = CustomerCreated.model_construct(
        **payload.model_dump(), id=uuid4(), created_at=now, updated_at=now
    )
    writes = [
        _put_if_new(_profile_item(customer)),
        _put_if_new(_communication_item(customer)),
    ]
    try:
        await dynamodb.meta.client.transact_write_items(TransactItems=writes)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        logger.error("customer_write_failed", extra={"aws_error_code": code})
        if code in _TRANSIENT_CODES:
            raise CustomerStoreUnavailable from exc
        raise CustomerCreationError from exc
    except (ConnectionError, HTTPClientError, TimeoutError) as exc:
        logger.error("customer_store_unavailable", extra={"error_type": type(exc).__name__})
        raise CustomerStoreUnavailable from exc
    except BotoCoreError as exc:
        logger.error("customer_write_failed", extra={"error_type": type(exc).__name__})
        raise CustomerCreationError from exc
    return customer


def _communication_item(customer: CustomerCreated) -> dict[str, Any]:
    item = {
        "PK": str(customer.id),
        "SK": "COMMUNICATION",
        "phone_number": customer.phone_number,
        "alternate_phone": customer.alternate_phone,
        "email": customer.email,
        "website": customer.website,
        "employee": customer.employee,
        "assigned_employee_id": (
            str(customer.assigned_employee_id) if customer.assigned_employee_id else None
        ),
    }
    return {key: value for key, value in item.items() if value is not None}


def _profile_item(customer: CustomerCreated) -> dict[str, Any]:
    customer_id = str(customer.id)
    item = {
        "PK": customer_id,
        "SK": "PROFILE",
        "id": customer_id,
        "name": customer.name,
        "company_name": customer.company_name,
        "address": customer.address,
        "city": customer.city,
        "state": customer.state,
        "postal_code": customer.postal_code,
        "country": customer.country,
        "customer_type": customer.customer_type,
        "industry": customer.industry,
        "location": customer.location,
        "category": customer.category,
        "source": customer.source,
        "notes": customer.notes,
        "status": customer.status,
        "custom_fields": _dynamodb_numbers(customer.custom_fields),
        "created_at": customer.created_at.isoformat().replace("+00:00", "Z"),
        "updated_at": customer.updated_at.isoformat().replace("+00:00", "Z"),
    }
    return {key: value for key, value in item.items() if value is not None}


def _dynamodb_numbers(value: Any) -> Any:
    """DynamoDB requires Decimal for fractional numbers in nested custom fields."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {key: _dynamodb_numbers(v) for key, v in value.items()}
    if isinstance(value, list):
        return [_dynamodb_numbers(v) for v in value]
    return value


def _put_if_new(item: dict[str, Any]) -> TransactWriteItemTypeDef:
    return {
        "Put": {
            "TableName": settings.DYNAMODB_TABLE_CUSTOMER,
            "Item": item,
            "ConditionExpression": "attribute_not_exists(PK)",
        }
    }


@contextmanager
def _customer_read():
    try:
        yield
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        logger.error("customer_read_failed", extra={"aws_error_code": code})
        if code in _TRANSIENT_CODES:
            raise CustomerStoreUnavailable from exc
        raise CustomerReadError from exc
    except (ConnectionError, HTTPClientError, TimeoutError) as exc:
        logger.error("customer_store_unavailable", extra={"error_type": type(exc).__name__})
        raise CustomerStoreUnavailable from exc
    except BotoCoreError as exc:
        logger.error("customer_read_failed", extra={"error_type": type(exc).__name__})
        raise CustomerReadError from exc


async def list_customer_profiles(dynamodb: DynamoDBServiceResource) -> list[dict[str, Any]]:
    profiles = []
    with _customer_read():
        table = await dynamodb.Table(settings.DYNAMODB_TABLE_CUSTOMER)
        options: dict[str, Any] = {
            "FilterExpression": "SK = :profile",
            "ExpressionAttributeValues": {":profile": "PROFILE"},
        }
        while True:
            page = await table.scan(**options)
            for item in page.get("Items", []):
                profile = {k: v for k, v in item.items() if k not in ("PK", "SK")}
                profile["id"] = item["PK"]
                profiles.append(profile)

            # Filtering can leave an empty page even when more records follow.
            cursor = page.get("LastEvaluatedKey")
            if not cursor:
                return profiles
            options["ExclusiveStartKey"] = cursor


async def get_customer(
    dynamodb: DynamoDBServiceResource,
    customer_id: UUID | str,
) -> dict[str, Any] | None:
    with _customer_read():
        table = await dynamodb.Table(settings.DYNAMODB_TABLE_CUSTOMER)
        response = await table.get_item(Key={"PK": str(customer_id), "SK": "PROFILE"})
        return response.get("Item")
