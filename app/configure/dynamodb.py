from collections.abc import AsyncIterator

import aioboto3
from fastapi import FastAPI
from fastapi_lifespan_manager import LifespanManager, State

from app.configure.config import settings

manager = LifespanManager()


@manager.add
async def setup_dynamodb(app: FastAPI) -> AsyncIterator[State]:
    session = aioboto3.Session()

    async with session.resource(
        "dynamodb",
        region_name=settings.AWS_REGION,
        endpoint_url="http://localhost:8000",
        # aws_access_key_id="local",
        # aws_secret_access_key="local",
    ) as dynamodb:
        if settings.SEED_LOCAL_OVERVIEW:
            from scripts.setup_overview_index import setup_local

            await setup_local(dynamodb, seed=True)
        yield {"dynamodb": dynamodb}
