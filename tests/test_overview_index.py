import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.access import current_viewer
from app.api.overview import router
from app.configure.config import settings
from app.constants.enum import UserRole
from app.services.access_service import Viewer
from app.services.overview_index import overview_keys
from app.services.overview_service import indexed_records


class IndexTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = AsyncMock()
        self.table = self.db.Table.return_value
        self.pk = str(uuid4())
        self.task = {
            "PK": self.pk,
            "SK": f"FOLLOWUP#{uuid4()}",
            "priority": "urgent",
            "due_at": "2027-01-02T05:30:00+05:30",
        }

    def test_sparse_keys(self):
        keys = overview_keys(self.task)
        self.assertEqual(keys["OverviewPK"], "FOLLOWUP")
        self.assertTrue(keys["OverviewSK"].startswith("0#2027-01-02T00:00:00.000000Z#"))
        for state in ["completed", "cancelled"]:
            self.assertFalse(overview_keys({**self.task, "status": state}))
        self.assertFalse(overview_keys({"PK": "CALL#1", "SK": "PROFILE"}))
        self.assertEqual(
            overview_keys(
                {
                    "PK": "CUSTOMER#" + self.pk,
                    "SK": "PROFILE",
                    "custom_fields": {"priority": "High"},
                }
            )["OverviewSK"][0],
            "1",
        )

    async def test_due_cutoff_and_early_stop(self):
        self.task["OverviewSK"] = overview_keys(self.task)["OverviewSK"]
        self.db.batch_get_item.return_value = {
            "Responses": {settings.DYNAMODB_TABLE_CUSTOMER: [self.task]}
        }
        self.table.query.return_value = {"Items": [self.task]}
        result = await indexed_records(
            self.db,
            Viewer(uuid4(), UserRole.admin, settings.ORGANIZATION_ID),
            "FOLLOWUP",
            limit=1,
            before=datetime(2027, 1, 3, tzinfo=timezone.utc),
        )
        self.assertEqual(result, [self.task])
        self.table.query.assert_awaited_once()
        args = self.table.query.await_args_list[0].kwargs
        self.assertEqual(args["ExpressionAttributeValues"][":end"], "0#2027-01-03T00:00:00.000000Z")
        self.assertEqual(args["Limit"], 1)

    def test_keys_only(self):
        app = FastAPI()
        self.viewer = Viewer(uuid4(), UserRole.admin, settings.ORGANIZATION_ID)
        app.dependency_overrides[current_viewer] = lambda: self.viewer
        app.include_router(router, prefix="/api/v1")

        @app.middleware("http")
        async def db(request, call_next):
            request.state.dynamodb = self.db
            return await call_next(request)

        client = TestClient(app)
        row = {"PK": self.pk, "SK": "COMMUNICATION", "priority": "high"}
        self.table.query.return_value = {
            "Items": [{**row, **overview_keys(row), "phone": "private"}]
        }
        self.db.batch_get_item.return_value = {
            "Responses": {settings.DYNAMODB_TABLE_CUSTOMER: [{**row, **overview_keys(row)}]}
        }
        url = "/api/v1/overview/items?kind=COMMUNICATION&priority=high"
        self.assertEqual(client.get(url).json(), [row])
        self.assertEqual(client.get(url + "&limit=11").status_code, 422)
        args = self.table.query.await_args_list[0].kwargs
        self.assertEqual(args["IndexName"], "OverviewIndex")
        self.assertEqual(
            args["ExpressionAttributeValues"], {":kind": "COMMUNICATION", ":prefix": "1#"}
        )
        self.assertNotIn("FilterExpression", args)
        self.table.scan.assert_not_awaited()

        self.table.get_item.return_value = {"Item": row}
        self.assertEqual(
            client.get(
                "/api/v1/overview/item", params={"PK": self.pk, "SK": "COMMUNICATION"}
            ).json(),
            row,
        )
        self.assertEqual(
            self.table.get_item.await_args_list[0].kwargs["Key"],
            {"PK": self.pk, "SK": "COMMUNICATION"},
        )

    def test_local_fixtures(self):
        from scripts.setup_overview_index import sample_items

        now = datetime(2027, 1, 2, 12, tzinfo=timezone.utc)
        groups = [sample_items(i, now) for i in range(12)]
        self.assertEqual(groups[0], sample_items(0, now))
        rows = [r for group in groups for r in group]
        self.assertEqual(len({(r["PK"], r["SK"]) for r in rows}), 64)
        self.assertEqual(sum(r.get("OverviewPK") == "FOLLOWUP" for r in rows), 10)
        self.assertEqual(sum(r.get("OverviewPK") == "COMMUNICATION" for r in rows), 12)
