from fastapi import APIRouter, HTTPException, Request, status

from app.schemas.schemas import CustomerCreate, CustomerCreated
from app.services.customer_service import create_customer as save_customer, get_customer


router = APIRouter(tags=["Customers"])


@router.post("/customers", response_model=CustomerCreated, status_code=status.HTTP_201_CREATED)
@router.post("/v1/customers", response_model=CustomerCreated, status_code=status.HTTP_201_CREATED)
async def create_customer(payload: CustomerCreate, request: Request):
    return await save_customer(request.state.dynamodb, payload)


# @router.get(
#     "",
#     response_model=PaginatedResponse[CustomerOut],
# )
# def list_customers(
#     limit: int = Query(default=25, ge=1, le=100),
#     next_token: str | None = None,
#     employee_id: UUID = Depends(get_current_employee_id),
#     service: CustomerService = Depends(get_customer_service),
# ):
#     try:
#         result = service.list_customers(
#             employee_id=employee_id,
#             limit=limit,
#             next_token=next_token,
#         )

#         return result

#     except ValueError as exc:
#         raise HTTPException(
#             status_code=status.HTTP_400_BAD_REQUEST,
#             detail=str(exc),
#         )


@router.get(
    "/customers/{customer_id}",
)
async def customer(
    customer_id: str,
    request: Request,
):
    """What is the incoming request hold? request body and the dynamodb session is important"""
    customer = await get_customer(request.state.dynamodb, customer_id)

    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found",
        )

    # if customer.get("assigned_employee_id") != str(employee_id):
    #     raise HTTPException(
    #         status_code=status.HTTP_404_NOT_FOUND,
    #         detail="Customer not found",
    #     )

    return customer
