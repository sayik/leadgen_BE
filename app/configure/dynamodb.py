from collections.abc import AsyncIterator

import aioboto3
from fastapi import FastAPI
from fastapi_lifespan_manager import LifespanManager, State

manager = LifespanManager()


@manager.add
async def setup_dynamodb(app: FastAPI) -> AsyncIterator[State]:
    session = aioboto3.Session()

    async with session.resource(
        "dynamodb",
        region_name="ap-south-1",
        endpoint_url="http://localhost:8000",
        # aws_access_key_id="local",
        # aws_secret_access_key="local",
    ) as dynamodb:
        tables = [table.name async for table in dynamodb.tables.all()]

        print("DynamoDB tables:", tables)
        yield {"dynamodb": dynamodb}
