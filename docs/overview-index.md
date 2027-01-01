# OverviewIndex on DynamoDB Local

Run from the backend root with the project virtual environment active and DynamoDB Local listening on port 8000.

    python -m scripts.setup_overview_index --backfill --seed

The command enters the FastAPI lifespan and uses its DynamoDB resource. It creates the configured customer table if missing and provisions the index if needed. It rejects endpoints other than http://localhost:8000. Omit --seed for schema setup alone. Use --backfill for a one-time scan after importing old records. The migration checks for concurrent edits. If a conditional write fails, rerun after resolving the change.

For an ephemeral database, set SEED_LOCAL_OVERVIEW=true in the local backend environment before starting FastAPI. Startup will provision the table and index and insert missing demo groups. The default is false. Existing demo profiles are skipped, so edits survive application reloads. Data disappears when the in-memory DynamoDB process stops.

## Keys

OverviewPK is the type prefix from SK. OverviewSK consists of a priority rank, UTC timestamp, PK and SK joined by #. Urgent, high, normal and low use ranks 0 to 3. Equal priorities sort earliest first. Missing priorities default to normal. Follow-ups use due_at, cases use sla_due_at, leads use expected_close_at, activities use occurred_at, communications use updated_at and profiles use created_at. Missing dates fall back to created_at or sort last. Undated follow-ups are excluded.

Use overview_keys(item) when writing or rescheduling records. Remove both index attributes on completion or cancellation. DynamoDB maintains the index asynchronously. The GSI contains only keys. Base PK and SK remain unchanged, including legacy CUSTOMER# prefixes.

## Reads

- GET /api/v1/overview/items?kind=COMMUNICATION&priority=high&limit=5 returns matching base keys. Omit priority for all tiers. Limit is 1 to 10.
- GET /api/v1/overview/item?PK=...&SK=... reads one base item with a limited field projection. URL-encode # as %23.
- GET /api/v1/overview/summary queries up to three due follow-ups in priority order, querying each tier until filled. It still scans for workspace totals and recent enquiries.

## Employee access

The API expects an API Gateway HTTP API JWT authorizer. It reads sub from the trusted request scope and loads the current role and membership from the configured employee table with a strongly consistent GetItem. Do not trust client-supplied roles, team IDs or headers for identity.

Example native DynamoDB employee item for a manager

```json
{
  "PK": "EMPLOYEE#550e8400-e29b-41d4-a716-446655440001",
  "SK": "PROFILE",
  "organization_id": "default",
  "role": "manager",
  "is_active": true,
  "team_ids": ["west", "central"]
}
```

Provision the employee table with string PK and SK. The employee UUID must equal the Cognito subject. The API serves one ORGANIZATION_ID per deployment. Legacy customer records without organization_id belong to default only. Inactive, unknown and wrong-organization employees are denied. The employee table is separate from the demo customer seeder.

- admin sees all organization records.
- manager sees records whose assigned_team_id belongs to their team_ids.
- sales sees records whose assigned_employee_id equals their Cognito subject.
- Profiles, interactions, leads and cases use the COMMUNICATION assignment. Follow-ups require their own assignment. Unassigned records are visible to admins only.
- New sales customers are assigned to the caller. A sole team is automatically selected. Managers must select an authorized team if they have more than one. A display name never grants access.
- The GSI remains workspace-wide. Current base records and assignments are checked before results are counted or returned. Multiple pages can be required to fill a restricted preview. The aggregate scan still evaluates the workspace.

For local Swagger testing only, set LOCAL_DEMO_ADMIN=true in the development environment and bind Uvicorn to 127.0.0.1. This opt-in grants local admin access only for loopback requests to a development app using localhost:8000 DynamoDB, the default organization and no API Gateway event. Leave it off for shared or deployed environments. With it off, requests without API Gateway identity return 401. SEED_LOCAL_OVERVIEW only provisions demo data.
