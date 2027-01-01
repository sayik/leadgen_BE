import unittest
from unittest.mock import AsyncMock
from uuid import uuid4

from botocore.exceptions import ClientError
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.customers import router as customers
from app.api.overview import router
from app.configure.config import settings
from app.repositories.records import projection


class VisibilityTests(unittest.TestCase):
    def setUp(self):
        self.sub = str(uuid4())
        self.pk = str(uuid4())
        self.other = str(uuid4())
        self.employee = {
            "is_active": True,
            "organization_id": settings.ORGANIZATION_ID,
            "team_ids": ["west"],
            "role": "sales",
        }
        self.profile = {"PK": self.pk, "SK": "PROFILE", "name": "Visible"}
        self.owner = {
            "PK": self.pk,
            "SK": "COMMUNICATION",
            "assigned_employee_id": self.sub,
            "assigned_team_id": "west",
        }
        self.secret = {"PK": self.other, "SK": "PROFILE", "name": "Hidden"}
        self.foreign = {
            "PK": str(uuid4()),
            "SK": "PROFILE",
            "name": "Foreign",
            "organization_id": "different",
        }
        self.task = {
            "PK": self.pk,
            "SK": "FOLLOWUP#" + str(uuid4()),
            "assigned_employee_id": self.sub,
            "assigned_team_id": "west",
            "OverviewSK": "1#due",
            "due_at": "2020-01-01T00:00:00Z",
        }
        self.hidden_task = {
            **self.task,
            "PK": self.other,
            "assigned_team_id": "east",
            "assigned_employee_id": self.other,
        }
        self.records = [
            self.profile,
            self.owner,
            self.secret,
            self.foreign,
            self.hidden_task,
            self.task,
        ]
        self.db = AsyncMock()
        self.table = AsyncMock()
        employees = AsyncMock()
        employees.get_item.return_value = {"Item": self.employee}
        self.db.Table.side_effect = (
            lambda name: employees if name == settings.DYNAMODB_TABLE_EMPLOYEE else self.table
        )

        def get(Key, **kwargs):
            return {
                "Item": next(
                    (r for r in self.records if r["PK"] == Key["PK"] and r["SK"] == Key["SK"]), None
                )
            }

        def batch(RequestItems):
            name = settings.DYNAMODB_TABLE_CUSTOMER
            rows = [get(k)["Item"] for k in RequestItems[name]["Keys"]]
            return {"Responses": {name: [r for r in rows if r]}}

        self.db.batch_get_item.side_effect = batch
        self.table.get_item.side_effect = get
        self.table.scan.return_value = {"Items": self.records}
        self.table.query.return_value = {"Items": [self.hidden_task, self.task]}
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.include_router(customers, prefix="/api")

        @app.middleware("http")
        async def gateway(request, call_next):
            request.state.dynamodb = self.db
            request.scope["aws.event"] = {
                "requestContext": {"authorizer": {"jwt": {"claims": {"sub": self.sub}}}}
            }
            return await call_next(request)

        self.client = TestClient(app)
        self.url = "/api/v1/overview"

    def test_identity(self):
        for bad in ({"role": "unknown"}, {"is_active": False}, {"organization_id": "different"}):
            previous = self.employee.copy()
            self.employee.update(bad)
            self.assertEqual(self.client.get(self.url + "/summary").status_code, 403)
            self.employee.update(previous)
        self.sub = ""
        self.assertEqual(
            self.client.get(self.url + "/summary", headers={"X-Role": "admin"}).status_code, 401
        )
        self.table.scan.assert_not_awaited()

    def test_visible_totals(self):
        for role, count in [("admin", 2), ("sales", 1), ("manager", 1)]:
            self.employee["role"] = role
            data = self.client.get(self.url + "/summary").json()
            self.assertEqual(data["metrics"]["customers"], count)
            self.assertEqual(data["metrics"]["follow_ups_due"], count)
            self.assertEqual(len(data["tasks"]), count)
            self.assertNotIn("Foreign", str(data))
            if role != "admin":
                self.assertNotIn(self.other, str(data))
        self.employee["team_ids"] = ["north"]
        self.assertEqual(self.client.get(self.url + "/summary").json()["metrics"]["customers"], 0)

    def test_index_continues_beyond_hidden_page(self):
        self.table.query.side_effect = [
            {"Items": [self.hidden_task], "LastEvaluatedKey": {"PK": self.other}},
            {"Items": [self.task]},
        ]
        response = self.client.get(self.url + "/items?kind=FOLLOWUP&limit=1")
        self.assertEqual(
            response.json(), [{"PK": self.pk, "SK": self.task["SK"], "priority": "high"}]
        )
        self.assertEqual(
            self.table.query.await_args_list[1].kwargs["ExclusiveStartKey"], {"PK": self.other}
        )

    def test_key_and_customer_routes(self):
        for pk, code in [(self.pk, 200), (self.other, 404), (self.foreign["PK"], 404)]:
            self.assertEqual(
                self.client.get(self.url + "/item", params={"PK": pk, "SK": "PROFILE"}).status_code,
                code,
            )
            for prefix in ["/api/customers/", "/api/v1/customers/"]:
                self.assertEqual(self.client.get(prefix + pk).status_code, code)
        self.table.scan.return_value = {"Items": [self.profile, self.secret, self.foreign]}
        self.assertEqual(
            self.client.get("/api/customers").json(), [{"id": self.pk, "name": "Visible"}]
        )
        self.assertEqual(
            self.client.post(
                "/api/customers", json={"phone": "9876543210", "assigned_employee_id": self.other}
            ).status_code,
            403,
        )

    def test_write_scope(self):
        url = f"/api/v1/customers/{self.pk}/follow-ups/{uuid4()}"
        body = {"status": "Waiting", "note": "Call"}
        for role, field, value in [
            ("sales", "assigned_employee_id", self.sub),
            ("manager", "assigned_team_id", "west"),
        ]:
            self.employee["role"] = role
            self.assertEqual(self.client.patch(url, json=body).status_code, 204)
            args = self.table.update_item.await_args_list[-1].kwargs
            self.assertIn("#" + field + " IN", args["ConditionExpression"])
            self.assertEqual(args["ExpressionAttributeValues"][":owner0"], value)
            self.assertIn("organization_id", args["ConditionExpression"])
        self.table.update_item.side_effect = ClientError(
            {"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem"
        )
        self.assertEqual(self.client.patch(url, json=body).status_code, 409)

    def test_alias_names(self):
        self.assertEqual(
            projection("name status created_at")["ProjectionExpression"],
            "#name, #status, #created_at",
        )
