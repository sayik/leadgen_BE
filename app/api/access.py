from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from app import exceptions as errors
from app.configure.config import settings
from app.constants.enum import UserRole
from app.core.auth import get_current_employee_id
from app.repositories.employee_repository import employee_profile
from app.services.access_service import Viewer, resolve_viewer


async def current_viewer(request: Request) -> Viewer:
    db = request.state.dynamodb
    if (
        settings.LOCAL_DEMO_ADMIN
        and settings.environment == "development"
        and settings.ORGANIZATION_ID == "default"
        and "aws.event" not in request.scope
        and request.client
        and request.client.host in ("127.0.0.1", "::1")
        and db.meta.client.meta.endpoint_url.rstrip("/") == "http://localhost:8000"
    ):
        return Viewer(UUID(int=0), UserRole.admin, "default")
    employee_id = get_current_employee_id(request)
    try:
        profile = await employee_profile(db, employee_id)
    except errors.EmployeeStoreError as exc:
        raise errors.employee_store_unavailable() from exc
    viewer = resolve_viewer(employee_id, profile)
    if viewer is None:
        raise errors.employee_access_denied()
    return viewer


CurrentViewer = Annotated[Viewer, Depends(current_viewer)]
