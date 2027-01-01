import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from botocore.exceptions import EndpointConnectionError, NoCredentialsError
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.access import current_viewer
from app.api.customers import router
from app.configure.config import settings
from app.constants.enum import UserRole
from app.services.access_service import Viewer


class ListCustomerTests(unittest.TestCase):
    def setUp(self):
        self.table = AsyncMock()
        self.db = SimpleNamespace(Table=AsyncMock(return_value=self.table))
        app = FastAPI()
        self.viewer = Viewer(uuid4(), UserRole.admin, settings.ORGANIZATION_ID)
        app.dependency_overrides[current_viewer] = lambda: self.viewer
        app.include_router(router, prefix="/api")

        @app.middleware("http")
        async def inject_db(request, call_next):
            request.state.dynamodb = self.db
            return await call_next(request)

        self.client = TestClient(app)

    def test_list_then_lookup(self):
        first, second = str(uuid4()), str(uuid4())
        cursor = {"PK": first, "SK": "COMMUNICATION"}
        key = {"PK": second, "SK": "PROFILE"}
        record = {**key, "name": "Sam"}
        self.table.scan.side_effect = [
            {"Items": [{"PK": first, "SK": "PROFILE", "name": "Alex"}], "LastEvaluatedKey": cursor},
            {"Items": [], "LastEvaluatedKey": {"PK": second, "SK": "COMMUNICATION"}},
            {"Items": [record]},
        ]
        response = self.client.get("/api/v1/customers")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), [{"name": "Alex", "id": first}, {"name": "Sam", "id": second}]
        )
        self.db.Table.assert_awaited_once_with(settings.DYNAMODB_TABLE_CUSTOMER)
        calls = self.table.scan.await_args_list
        self.assertEqual(calls[1].kwargs["ExclusiveStartKey"], cursor)
        for call in calls:
            self.assertEqual(call.kwargs["FilterExpression"], "SK = :profile")
            self.assertEqual(call.kwargs["ExpressionAttributeValues"], {":profile": "PROFILE"})
        self.table.get_item.return_value = {"Item": record}
        lookup = self.client.get("/api/v1/customers/" + response.json()[1]["id"])
        self.assertEqual(lookup.json(), record)
        self.table.get_item.assert_awaited_once_with(Key=key, ConsistentRead=True)

    def test_empty_and_missing(self):
        self.table.scan.return_value = {"Items": []}
        self.assertEqual(self.client.get("/api/customers").json(), [])
        self.table.get_item.return_value = {}
        self.assertEqual(self.client.get("/api/customers/missing").status_code, 404)

    def test_read_failures(self):
        self.table.scan.side_effect = EndpointConnectionError(endpoint_url="private-host")
        response = self.client.get("/api/v1/customers")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private-host", response.text)
        self.table.get_item.side_effect = NoCredentialsError()
        self.assertEqual(self.client.get("/api/customers/abc").status_code, 500)
