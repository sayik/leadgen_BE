import unittest
from datetime import datetime
from unittest.mock import AsyncMock
from uuid import uuid4

from botocore.exceptions import ClientError, NoCredentialsError
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.access import current_viewer
from app.api.overview import router
from app.configure.config import settings
from app.constants.enum import UserRole
from app.services.access_service import Viewer
from app.services.overview_service import load_overview


class OverviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.table = AsyncMock()
        self.db = AsyncMock()
        self.db.Table.return_value = self.table
        app = FastAPI()
        self.viewer = Viewer(uuid4(), UserRole.admin, settings.ORGANIZATION_ID)
        app.dependency_overrides[current_viewer] = lambda: self.viewer
        app.include_router(router, prefix="/api/v1")

        @app.middleware("http")
        async def inject_db(request, call_next):
            request.state.dynamodb = self.db
            return await call_next(request)

        self.client = TestClient(app)
        self.pk, self.task = str(uuid4()), str(uuid4())
        self.url = f"/api/v1/customers/{self.pk}/follow-ups/{self.task}"
        self.edit = {"status": "Waiting", "note": "Call tomorrow"}

    async def test_workspace_boundaries_and_pagination(self):
        now = datetime.fromisoformat("2026-02-28T20:00:00+00:00")
        today, yesterday = "2026-02-28T19:00:00Z", "2026-02-28T18:00:00Z"

        def row(sk, **fields):
            return {"PK": self.pk, "SK": sk, **fields}

        cursor = {"PK": self.pk, "SK": "COMMUNICATION"}
        self.table.scan.side_effect = [
            {
                "Items": [
                    row("FOLLOWUP#" + self.task, due_at=today, status="pending", notes="Read"),
                    row("FOLLOWUP#" + str(uuid4()), due_at=today, status="completed"),
                    row("FOLLOWUP#" + str(uuid4()), due_at=today, status="cancelled"),
                    row("ACTIVITY#1", direction="inbound", occurred_at=today, summary="Question"),
                    row("ACTIVITY#2", direction="outbound", occurred_at=yesterday),
                    row("COMMUNICATION", phone_number="private"),
                ],
                "LastEvaluatedKey": cursor,
            },
            {
                "Items": [
                    row("PROFILE", name="Jo", created_at=today),
                    row("LEAD#1", status="qualified", priority="high"),
                    row("LEAD#2", status="won", won_at=today),
                    row("LEAD#3", status="lost"),
                    row("CASE#1", status="open", sla_due_at="2026-03-01T10:00:00Z"),
                    row("CASE#2", status="closed"),
                ]
            },
        ]
        task = row("FOLLOWUP#" + self.task, due_at=today, status="pending", notes="Read")
        self.table.query.side_effect = [
            {"Items": [task]},
            {"Items": []},
            {"Items": []},
            {"Items": []},
        ]
        task["OverviewSK"] = "2#example"
        self.db.batch_get_item.return_value = {
            "Responses": {settings.DYNAMODB_TABLE_CUSTOMER: [task]}
        }
        view = await load_overview(self.db, self.viewer, now=now)
        self.assertEqual(self.table.scan.await_args_list[1].kwargs["ExclusiveStartKey"], cursor)
        self.assertEqual(view.metrics.model_dump(), dict.fromkeys(view.metrics.model_dump(), 1))
        self.assertEqual(
            view.pulse.model_dump(),
            {
                "interactions_today": 1,
                "interactions_yesterday": 1,
                "scheduled_today": 2,
                "completed_today": 1,
            },
        )
        self.assertEqual(view.pipeline.qualified, 1)
        self.assertEqual(view.pipeline.won_this_month, 1)
        self.assertEqual(len(view.tasks), 1)
        self.assertEqual(view.tasks[0].customer, "Jo")
        self.assertEqual(view.enquiries[0].detail, "Question")
        self.assertNotIn("private", view.model_dump_json())

    def test_empty_summary(self):
        self.table.scan.return_value = {"Items": []}
        result = self.client.get("/api/v1/overview/summary")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["metrics"]["customers"], 0)
        self.assertEqual(result.json()["tasks"], [])

    def test_save_and_complete(self):
        for complete in (False, True):
            response = self.client.patch(self.url, json={**self.edit, "complete": complete})
            self.assertEqual(response.status_code, 204)
            args = self.table.update_item.await_args_list[-1].kwargs
            self.assertEqual(args["Key"], {"PK": self.pk, "SK": "FOLLOWUP#" + self.task})
            self.assertIn("attribute_exists(PK)", args["ConditionExpression"])
            self.assertEqual("REMOVE OverviewPK, OverviewSK" in args["UpdateExpression"], complete)
            self.assertEqual("completed_at" in args["UpdateExpression"], complete)
            self.assertEqual(args["ExpressionAttributeValues"][":note"], self.edit["note"])

    def test_errors(self):
        self.assertEqual(self.client.patch(self.url, json={"status": "invalid"}).status_code, 422)
        self.table.update_item.assert_not_awaited()
        self.table.update_item.side_effect = ClientError(
            {"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem"
        )
        self.assertEqual(self.client.patch(self.url, json=self.edit).status_code, 409)
        self.table.scan.side_effect = NoCredentialsError()
        self.assertEqual(self.client.get("/api/v1/overview/summary").status_code, 503)
