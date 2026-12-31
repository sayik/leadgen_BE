
import os
import boto3
from functools import lru_cache


@lru_cache
def get_dynamodb():
    return boto3.resource(
        "dynamodb",
        region_name=os.environ.get("AWS_REGION", "ap-south-1"),
    )


def get_customers_table():
    return get_dynamodb().Table(
        os.environ["CUSTOMERS_TABLE"]
    )


def get_customer_phone_index_table():
    return get_dynamodb().Table(
        os.environ["CUSTOMER_PHONE_INDEX_TABLE"]
    )
