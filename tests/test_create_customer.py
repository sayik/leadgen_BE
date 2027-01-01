import io
import json
import logging
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

from botocore.exceptions import ClientError, EndpointConnectionError, NoCredentialsError
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.access import current_viewer
from app.api.customers import router
from app.configure.config import settings
from app.configure.logger import JsonFormatter, log_request
from app.constants.enum import UserRole
from app.services.access_service import Viewer


class CreateCustomerTests(unittest.TestCase):
    def setUp(self):
        self.write = AsyncMock()
        client = SimpleNamespace(transact_write_items=self.write)
        db = SimpleNamespace(meta=SimpleNamespace(client=client))
        app = FastAPI()
        self.viewer = Viewer(uuid4(), UserRole.admin, settings.ORGANIZATION_ID)
        app.dependency_overrides[current_viewer] = lambda: self.viewer
        app.include_router(router, prefix="/api")

        @app.middleware("http")
        async def inject_db(request, call_next):
            request.state.dynamodb = db
            return await call_next(request)

        app.middleware("http")(log_request)
        self.client = TestClient(app)

    def test_form(self):
        statuses = ["Active", "Follow-up"]
        response = self.client.post(
            "/api/v1/customers",
            json={
                "name": " Sam ",
                "company": "ABC",
                "phone": "+91 98765 43210",
                "alternatePhone": "",
                "email": "",
                "website": "",
                "address": "",
                "city": "Delhi",
                "state": "",
                "postalCode": "110001",
                "country": "India",
                "customerType": "Individual",
                "industry": "",
                "employee": "Arjun Nair",
                "source": "Referral",
                "statuses": statuses,
                "status": statuses,
                "tags": statuses,
                "notes": "",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        result = response.json()
        self.assertEqual(UUID(result["id"]).version, 4)
        self.assertEqual(result["phone"], "+919876543210")
        self.write.assert_awaited_once()
        call = self.write.await_args
        assert call is not None
        puts = call.kwargs["TransactItems"]
        items = {}
        for operation in puts:
            put = operation["Put"]
            self.assertEqual(put["TableName"], settings.DYNAMODB_TABLE_CUSTOMER)
            self.assertEqual(put["Item"]["PK"], result["id"])
            items[put["Item"]["SK"]] = put["Item"]
        self.assertEqual(items["PROFILE"]["status"], statuses)
        self.assertEqual(items["PROFILE"]["name"], "Sam")
        self.assertNotIn("phone_number", items["PROFILE"])
        self.assertEqual(items["COMMUNICATION"]["phone_number"], result["phone"])
        self.assertEqual(items["COMMUNICATION"]["employee"], "Arjun Nair")
        self.assertNotIn("assigned_employee_id", items["COMMUNICATION"])

    def test_minimal(self):
        response = self.client.post("/api/customers", json={"phone": "9876543210"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["name"], "Unknown caller")
        self.assertEqual(response.json()["status"], ["New"])

    def test_item_mapping(self):
        employee_id = "a432c034-32bc-478e-9ee4-e391ccf153e3"
        data = {
            "phone": "+919876543210",
            "alternatePhone": "+919876543211",
            "email": "sam@example.com",
            "website": "https://example.com",
            "employee": "Arjun Nair",
            "assigned_employee_id": employee_id,
            "custom_fields": {"prices": [1.25]},
        }
        response = self.client.post("/api/customers", json=data)
        self.assertEqual(response.status_code, 201, response.text)
        result = response.json()
        for key, value in data.items():
            self.assertEqual(result[key], value)
        call = self.write.await_args
        assert call is not None
        writes = call.kwargs["TransactItems"]
        self.assertEqual(len(writes), 2)
        items = {op["Put"]["Item"]["SK"]: op["Put"]["Item"] for op in writes}
        contacts = {
            "phone_number": data["phone"],
            "alternate_phone": data["alternatePhone"],
            "email": data["email"],
            "website": data["website"],
            "employee": data["employee"],
            "assigned_employee_id": employee_id,
        }
        for kind in ("PROFILE", "COMMUNICATION"):
            self.assertEqual(items[kind].pop("OverviewPK"), kind)
            self.assertTrue(items[kind].pop("OverviewSK").startswith("2#"))
        self.assertEqual(items["COMMUNICATION"].pop("priority"), "normal")
        self.assertTrue(items["COMMUNICATION"].pop("created_at"))
        self.assertEqual(
            items["COMMUNICATION"],
            {
                "PK": result["id"],
                "SK": "COMMUNICATION",
                "organization_id": settings.ORGANIZATION_ID,
                **contacts,
            },
        )
        self.assertTrue(contacts.keys().isdisjoint(items["PROFILE"]))
        price = items["PROFILE"]["custom_fields"]["prices"][0]
        self.assertIsInstance(price, Decimal)
        self.assertEqual(price, Decimal("1.25"))

    def test_invalid_inputs_do_not_write(self):
        for data in (
            {},
            {"phone": "  "},
            {"phone": "123"},
            {"phone": "9876543210", "email": "bad"},
            {"phone": "9876543210", "status": ["New", "Active"]},
        ):
            with self.subTest(data=data):
                response = self.client.post("/api/customers", json=data)
                self.assertEqual(response.status_code, 422)
        self.write.assert_not_awaited()

    def test_database_errors_and_private_logs(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonFormatter())
        logger = logging.getLogger("app")
        self.addCleanup(logger.setLevel, logger.level)
        self.addCleanup(logger.removeHandler, handler)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        ids = set()
        for error, expected in [
            (EndpointConnectionError(endpoint_url="private-host"), 503),
            (NoCredentialsError(), 500),
            (
                ClientError(
                    {"Error": {"Code": "ThrottlingException", "Message": "private-message"}},
                    "TransactWriteItems",
                ),
                503,
            ),
            (
                ClientError(
                    {
                        "Error": {
                            "Code": "TransactionCanceledException",
                            "Message": "private-message",
                        }
                    },
                    "TransactWriteItems",
                ),
                500,
            ),
        ]:
            with self.subTest(error=type(error).__name__):
                self.write.side_effect = error
                response = self.client.post(
                    "/api/customers?secret=private-query",
                    headers={"Authorization": "Bearer private-token", "X-Request-ID": "private-id"},
                    json={"phone": "9876543210", "name": "private-name"},
                )
                self.assertEqual(response.status_code, expected)
                request_id = response.headers["X-Request-ID"]
                self.assertNotIn(request_id, ids)
                ids.add(request_id)
                output = stream.getvalue()
                self.assertNotIn("private-", output + response.text)
                self.assertNotIn("9876543210", output + response.text)
                records = [json.loads(line) for line in output.splitlines()]
                self.assertEqual(len(records), 2)
                for record in records:
                    self.assertEqual(record["request_id"], request_id)
                    self.assertEqual(record["route"], "/api/customers")
                    self.assertEqual(record["endpoint"], "create_customer")
                    self.assertTrue(record["date"])
                self.assertTrue(records[0]["function"].endswith(".insert_customer"))
                self.assertEqual(records[1]["status_code"], expected)
                stream.seek(0)
                stream.truncate()
