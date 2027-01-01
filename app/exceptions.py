"""Application errors and factories for fresh HTTP and validation exceptions."""

from fastapi import HTTPException


class CustomerCreationError(Exception):
    """The customer transaction could not be confirmed."""


class CustomerReadError(Exception):
    """DynamoDB could not return customer data."""


class CustomerStoreUnavailable(Exception):
    """Temporary failure communicating with DynamoDB."""


def unauthenticated() -> HTTPException:
    return HTTPException(401, "Unauthenticated")


def invalid_employee_identity() -> HTTPException:
    return HTTPException(401, "Invalid employee identity")


def employee_not_in_organization() -> HTTPException:
    return HTTPException(404, "Employee not found in this organization")


def team_not_in_organization() -> HTTPException:
    return HTTPException(404, "Team not found in this organization")


def customer_not_found() -> HTTPException:
    return HTTPException(404, "Customer not found")


def team_not_found() -> HTTPException:
    return HTTPException(404, "Team not found")


def lead_not_found() -> HTTPException:
    return HTTPException(404, "Lead not found")


def case_not_found() -> HTTPException:
    return HTTPException(404, "Case not found")


def task_not_found() -> HTTPException:
    return HTTPException(404, "Task not found")


def duplicate_employee_email() -> HTTPException:
    return HTTPException(409, "Email already exists in organization")


def missing_resolution() -> HTTPException:
    return HTTPException(422, "Resolution details are required")


def lead_customer_mismatch() -> HTTPException:
    return HTTPException(422, "Lead must belong to the selected customer")


def case_customer_mismatch() -> HTTPException:
    return HTTPException(422, "Case must belong to the selected customer")


def conflicting_interaction_links() -> HTTPException:
    return HTTPException(422, "An interaction can be linked to a lead or a case, not both")


def conflicting_task_links() -> HTTPException:
    return HTTPException(422, "A task can be associated with a lead or case, not both")


def missing_loss_reason() -> HTTPException:
    return HTTPException(422, "A reason is required when marking a lead as lost")


def customer_service_unavailable() -> HTTPException:
    return HTTPException(
        503, "Customer creation could not be confirmed. Service temporarily unavailable."
    )


def customer_creation_failed() -> HTTPException:
    return HTTPException(500, "Customer creation could not be confirmed.")


def invalid_phone_number() -> ValueError:
    return ValueError("Invalid phone number")


def unsupported_phone_number() -> ValueError:
    return ValueError("Enter a possible phone number without an extension")


def conflicting_customer_statuses() -> ValueError:
    return ValueError("Closed, Pending and New must each be used alone")


def customer_read_failed() -> HTTPException:
    return HTTPException(500, "Could not retrieve customer data.")


def customer_read_unavailable() -> HTTPException:
    return HTTPException(503, "Customer data is temporarily unavailable.")


class OverviewError(Exception):
    """The overview could not be loaded or updated."""


class FollowUpConflict(OverviewError):
    """The follow-up no longer exists or is no longer open."""


def overview_unavailable() -> HTTPException:
    return HTTPException(503, "Overview data is temporarily unavailable.")


def follow_up_conflict() -> HTTPException:
    return HTTPException(409, "This follow-up is no longer open. Refresh the overview.")


def employee_access_denied() -> HTTPException:
    return HTTPException(403, "Employee access denied")


def employee_store_unavailable() -> HTTPException:
    return HTTPException(503, "Employee access is temporarily unavailable")


class AssignmentDenied(Exception):
    """The requested customer assignment is outside the caller's scope."""


class EmployeeStoreError(Exception):
    """Unable to load the authoritative employee profile."""
