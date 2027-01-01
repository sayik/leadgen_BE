from uuid import UUID

from fastapi import Request

from app import exceptions as errors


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

    if not isinstance(subject, str) or not subject:
        raise errors.unauthenticated()

    try:
        return UUID(subject)
    except ValueError:
        raise errors.invalid_employee_identity()
