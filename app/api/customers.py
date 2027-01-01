from fastapi import APIRouter, Request, status

from app import exceptions as errors
from app.api.access import CurrentViewer
from app.schemas.schemas import CustomerCreate, CustomerCreated
from app.services.customer_service import (
    create_customer as save_customer,
)
from app.services.customer_service import (
    get_customer,
    list_customer_profiles,
)

router = APIRouter(tags=["Customers"])


@router.post("/customers", response_model=CustomerCreated, status_code=status.HTTP_201_CREATED)
@router.post("/v1/customers", response_model=CustomerCreated, status_code=status.HTTP_201_CREATED)
async def create_customer(payload: CustomerCreate, request: Request, viewer: CurrentViewer):
    try:
        return await save_customer(request.state.dynamodb, payload, viewer)
    except errors.AssignmentDenied as exc:
        raise errors.employee_access_denied() from exc
    except errors.CustomerStoreUnavailable as exc:
        raise errors.customer_service_unavailable() from exc
    except errors.CustomerCreationError as exc:
        raise errors.customer_creation_failed() from exc


@router.get("/customers")
@router.get("/v1/customers")
async def list_customers(request: Request, viewer: CurrentViewer) -> list[dict]:
    """List visible customer profiles. Use each id with GET /customers/{customer_id}."""
    try:
        return await list_customer_profiles(request.state.dynamodb, viewer)
    except errors.CustomerStoreUnavailable as exc:
        raise errors.customer_read_unavailable() from exc
    except errors.CustomerReadError as exc:
        raise errors.customer_read_failed() from exc


@router.get("/customers/{customer_id}")
@router.get("/v1/customers/{customer_id}")
async def customer(customer_id: str, request: Request, viewer: CurrentViewer):
    try:
        profile = await get_customer(request.state.dynamodb, customer_id, viewer)
    except errors.CustomerStoreUnavailable as exc:
        raise errors.customer_read_unavailable() from exc
    except errors.CustomerReadError as exc:
        raise errors.customer_read_failed() from exc

    if not profile:
        raise errors.customer_not_found()
    return profile
