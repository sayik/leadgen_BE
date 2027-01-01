from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from types_aiobotocore_dynamodb.service_resource import DynamoDBServiceResource

from app.configure.config import settings
from app.constants.enum import UserRole
from app.core.timezone import parse_workspace_datetime
from app.exceptions import AssignmentDenied
from app.repositories import customer_repository as repository
from app.schemas.overview import Enquiry, Overview
from app.schemas.schemas import CustomerCreate, CustomerCreated
from app.services.access_service import Viewer


def assign_new_customer(payload: CustomerCreate, viewer: Viewer) -> CustomerCreate:
    if viewer.role == UserRole.admin:
        return payload
    team = payload.assigned_team_id
    if team is None and len(viewer.team_ids) == 1:
        team = next(iter(viewer.team_ids))
    if team is not None and team not in viewer.team_ids:
        raise AssignmentDenied
    if viewer.role == UserRole.manager:
        if not team:
            raise AssignmentDenied
        return payload.model_copy(update={"assigned_team_id": team})
    if payload.assigned_employee_id not in (None, viewer.employee_id):
        raise AssignmentDenied
    return payload.model_copy(
        update={"assigned_employee_id": viewer.employee_id, "assigned_team_id": team}
    )


async def create_customer(
    dynamodb: DynamoDBServiceResource, payload: CustomerCreate, viewer: Viewer
) -> CustomerCreated:
    payload = assign_new_customer(payload, viewer)
    now = datetime.now(timezone.utc)
    # The payload is already validated. Only the server-generated fields are new.
    customer = CustomerCreated.model_construct(
        **payload.model_dump(), id=uuid4(), created_at=now, updated_at=now
    )
    await repository.insert_customer(
        dynamodb, _profile_item(customer), _communication_item(customer)
    )
    return customer


def _communication_item(customer: CustomerCreated) -> dict[str, Any]:
    item = {
        "organization_id": settings.ORGANIZATION_ID,
        "PK": str(customer.id),
        "SK": "COMMUNICATION",
        "phone_number": customer.phone_number,
        "alternate_phone": customer.alternate_phone,
        "email": customer.email,
        "website": customer.website,
        "employee": customer.employee,
        "assigned_team_id": customer.assigned_team_id,
        "assigned_employee_id": (
            str(customer.assigned_employee_id) if customer.assigned_employee_id else None
        ),
    }
    item["priority"] = customer.priority.value
    item["created_at"] = customer.created_at.isoformat()
    return {key: value for key, value in item.items() if value is not None}


def _profile_item(customer: CustomerCreated) -> dict[str, Any]:
    customer_id = str(customer.id)
    item = {
        "organization_id": settings.ORGANIZATION_ID,
        "PK": customer_id,
        "SK": "PROFILE",
        "id": customer_id,
        "priority": customer.priority.value,
        "name": customer.name,
        "company_name": customer.company_name,
        "address": customer.address,
        "city": customer.city,
        "state": customer.state,
        "postal_code": customer.postal_code,
        "country": customer.country,
        "customer_type": customer.customer_type,
        "industry": customer.industry,
        "location": customer.location,
        "category": customer.category,
        "source": customer.source,
        "notes": customer.notes,
        "status": customer.status,
        "custom_fields": customer.custom_fields,
        "created_at": customer.created_at.isoformat().replace("+00:00", "Z"),
        "updated_at": customer.updated_at.isoformat().replace("+00:00", "Z"),
    }
    return {key: value for key, value in item.items() if value is not None}


def public_profile(item: dict) -> dict:
    return {
        k: v for k, v in item.items() if k not in ("OverviewPK", "OverviewSK", "organization_id")
    }


async def list_customer_profiles(db, viewer: Viewer) -> list[dict]:
    profiles = []
    async for page in repository.profile_pages(db):
        owners = (
            {}
            if viewer.role == UserRole.admin
            else await repository.assignments(db, [row["PK"] for row in page])
        )
        for row in page:
            if viewer.permits(row, owners):
                profile = public_profile(row)
                profile["id"] = profile.pop("PK")
                profile.pop("SK")
                profiles.append(profile)
    return profiles


async def get_customer(db, customer_id: str, viewer: Viewer) -> dict | None:
    row = await repository.read_profile(db, customer_id)
    if not row:
        return None
    owners = (
        {} if viewer.role == UserRole.admin else await repository.assignments(db, [customer_id])
    )
    return public_profile(row) if viewer.permits(row, owners) else None


def count_customer(view: Overview, row: dict, now: datetime) -> Enquiry | None:
    view.metrics.customers += 1
    created = parse_workspace_datetime(row.get("created_at"), ZoneInfo(view.timezone))
    if not created or created > now:
        return None
    if (created.year, created.month) == (now.year, now.month):
        view.metrics.new_this_month += 1
    detail = "New customer" + (f" \u00b7 {row['source']}" if row.get("source") else "")
    return Enquiry(
        customer_id=row["PK"].removeprefix("CUSTOMER#"),
        name=row.get("name") or "Unknown caller",
        detail=detail,
        occurred_at=created,
    )
