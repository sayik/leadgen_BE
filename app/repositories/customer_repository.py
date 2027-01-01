import logging
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError, ConnectionError, HTTPClientError
from types_aiobotocore_dynamodb.type_defs import TransactWriteItemTypeDef

from app.configure.config import settings
from app.exceptions import (
    CustomerCreationError,
    CustomerReadError,
    CustomerStoreUnavailable,
    OverviewError,
)
from app.repositories.records import customer_assignments, scan_pages
from app.services.overview_index import overview_keys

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


async def insert_customer(dynamodb, profile: dict, communication: dict) -> None:
    profile["custom_fields"] = _dynamodb_numbers(profile["custom_fields"])
    for item in (profile, communication):
        item.update(overview_keys(item))
    writes = [_put_if_new(profile), _put_if_new(communication)]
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


async def profile_pages(dynamodb):
    with _customer_read():
        async for page in scan_pages(
            dynamodb,
            FilterExpression="SK = :profile",
            ExpressionAttributeValues={":profile": "PROFILE"},
            ConsistentRead=True,
        ):
            yield page


async def read_profile(dynamodb, customer_id):
    with _customer_read():
        table = await dynamodb.Table(settings.DYNAMODB_TABLE_CUSTOMER)
        response = await table.get_item(
            Key={"PK": str(customer_id), "SK": "PROFILE"}, ConsistentRead=True
        )
        return response.get("Item")


async def assignments(dynamodb, pks):
    with _customer_read():
        try:
            return await customer_assignments(dynamodb, pks)
        except OverviewError as exc:
            raise CustomerStoreUnavailable from exc


def _dynamodb_numbers(value: Any) -> Any:
    """DynamoDB requires Decimal for fractional numbers in nested custom fields."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {key: _dynamodb_numbers(v) for key, v in value.items()}
    if isinstance(value, list):
        return [_dynamodb_numbers(v) for v in value]
    return value
