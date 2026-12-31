from uuid import UUID

from fastapi import HTTPException, Request, status


def get_current_employee_id(request: Request) -> UUID:
    """
    Read the Cognito subject from the API Gateway
    HTTP API JWT authorizer context.

    Employee IDs in DynamoDB should correspond
    to Cognito's sub claim.
    """
    event = request.scope.get("aws.event", {})

    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})

    subject = claims.get("sub")

    if not subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthenticated",
        )

    try:
        return UUID(subject)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid employee identity",
        )
