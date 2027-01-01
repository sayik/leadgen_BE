# app/schemas.py

from datetime import datetime
from decimal import Decimal
from typing import Generic, Literal, TypeVar
from uuid import UUID

import phonenumbers
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app import exceptions as errors
from app.constants.enum import (
    CustomerStatus,
    FollowUpStatus,
    InteractionChannel,
    InteractionDirection,
    LeadPriority,
    LeadStatus,
    QuotationStatus,
    UserRole,
)

T = TypeVar("T")

# ---------------------------------------------------------
# Base
# ---------------------------------------------------------


class BaseSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
    )


# ---------------------------------------------------------
# Employees
# Authentication is handled by Cognito.
# No passwords are stored in application records.
# ---------------------------------------------------------


class EmployeeCreate(BaseSchema):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    role: UserRole = UserRole.sales


class EmployeeOut(BaseSchema):
    id: UUID
    full_name: str
    email: EmailStr
    role: UserRole
    is_active: bool
    created_at: datetime


class EmployeeUpdate(BaseSchema):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    role: UserRole | None = None
    is_active: bool | None = None


# ---------------------------------------------------------
# Customers
# ---------------------------------------------------------


FormStatus = Literal[
    "Closed",
    "Pending",
    "New",
    "Recurring",
    "Active",
    "Qualified",
    "High value",
    "At risk",
    "Follow-up",
]


def _default_status() -> list[FormStatus]:
    return ["New"]


class CustomerCreate(BaseSchema):
    priority: LeadPriority = LeadPriority.normal
    model_config = ConfigDict(str_strip_whitespace=True, populate_by_name=True)

    name: str = Field(default="Unknown caller", min_length=1, max_length=200)
    company_name: str | None = Field(None, alias="company", max_length=200)
    phone_number: str = Field(alias="phone", max_length=50)
    alternate_phone: str | None = Field(None, alias="alternatePhone", max_length=50)
    email: EmailStr | None = None
    website: str | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = Field(None, alias="postalCode")
    country: str = "India"
    customer_type: Literal["Individual", "Business", "Partner", "Supplier"] = Field(
        "Individual", alias="customerType"
    )
    industry: str | None = None
    employee: str | None = None
    assigned_employee_id: UUID | None = None
    assigned_team_id: str | None = Field(None, min_length=1, max_length=128)
    location: str | None = None
    category: str | None = None
    source: str | None = None
    notes: str | None = None
    custom_fields: dict[str, object] = Field(default_factory=dict)
    status: list[FormStatus] = Field(default_factory=_default_status, min_length=1)

    @model_validator(mode="before")
    @classmethod
    def normalize_form(cls, data):
        if not isinstance(data, dict):
            return data
        values = {
            key: value
            for key, value in data.items()
            if not (isinstance(value, str) and not value.strip())
        }
        if values.get("employee") == "Unassigned":
            values.pop("employee")
        # The form sends the same selections under three keys.
        statuses = values.pop("statuses", None)
        tags = values.pop("tags", None)
        values.setdefault("status", statuses or tags or ["New"])
        return values

    @field_validator("phone_number", "alternate_phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            number = phonenumbers.parse(value, "IN")
        except phonenumbers.NumberParseException as exc:
            raise errors.invalid_phone_number() from exc
        if not phonenumbers.is_possible_number(number) or number.extension:
            raise errors.unsupported_phone_number()
        return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)

    @field_validator("status")
    @classmethod
    def validate_status(cls, values):
        unique = list(dict.fromkeys(values))
        if len(unique) > 1 and {"Closed", "Pending", "New"}.intersection(unique):
            raise errors.conflicting_customer_statuses()
        return unique


class CustomerCreated(CustomerCreate):
    id: UUID
    created_at: datetime
    updated_at: datetime


class CustomerUpdate(BaseSchema):
    name: str | None = Field(default=None, max_length=200)
    company_name: str | None = Field(default=None, max_length=200)
    phone_number: str | None = None
    email: EmailStr | None = None
    address: str | None = None
    location: str | None = None
    category: str | None = None
    status: CustomerStatus | None = None
    notes: str | None = None
    custom_fields: dict[str, object] | None = None


class CustomerOut(BaseSchema):
    id: UUID
    name: str | None
    company_name: str | None
    phone_number: str | None
    email: EmailStr | None
    address: str | None
    location: str | None
    category: str | None
    source: str | None
    status: CustomerStatus
    assigned_employee_id: UUID | None
    notes: str | None
    custom_fields: dict[str, object]
    created_at: datetime
    updated_at: datetime


# Manager-controlled reassignment.
class CustomerAssignmentUpdate(BaseSchema):
    employee_id: UUID | None
    reason: str = Field(min_length=3, max_length=500)


# ---------------------------------------------------------
# Leads / Sales opportunities
# ---------------------------------------------------------


class LeadCreate(BaseSchema):
    customer_id: UUID
    title: str = Field(min_length=2, max_length=200)
    description: str | None = None
    product_or_service: str | None = None
    priority: LeadPriority = LeadPriority.normal
    estimated_value: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    expected_close_at: datetime | None = None


class LeadUpdate(BaseSchema):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    product_or_service: str | None = None
    status: LeadStatus | None = None
    priority: LeadPriority | None = None
    estimated_value: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    expected_close_at: datetime | None = None
    close_reason: str | None = None


class LeadOut(BaseSchema):
    id: UUID
    customer_id: UUID
    title: str
    description: str | None
    product_or_service: str | None
    source: str | None
    status: LeadStatus
    priority: LeadPriority
    estimated_value: Decimal | None
    currency: str
    expected_close_at: datetime | None
    close_reason: str | None
    created_by_id: UUID
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------
# Interactions / Completed activities
# Calls, WhatsApp conversations, emails, meetings, etc.
# ---------------------------------------------------------


class InteractionCreate(BaseSchema):
    customer_id: UUID
    lead_id: UUID | None = None
    channel: InteractionChannel
    direction: InteractionDirection = InteractionDirection.outbound
    occurred_at: datetime | None = None
    summary: str = Field(min_length=2, max_length=2000)
    outcome: str | None = None
    customer_interest: str | None = None
    notes: str | None = None
    metadata: dict[str, object] = Field(default_factory=dict)


class InteractionOut(BaseSchema):
    id: UUID
    customer_id: UUID
    lead_id: UUID | None
    created_by_id: UUID
    channel: InteractionChannel
    direction: InteractionDirection
    occurred_at: datetime
    summary: str
    outcome: str | None
    customer_interest: str | None
    notes: str | None
    metadata: dict[str, object]
    created_at: datetime


# ---------------------------------------------------------
# Follow-ups / Scheduled future activities
# This is where future sales calls are scheduled.
# ---------------------------------------------------------


class FollowUpCreate(BaseSchema):
    customer_id: UUID
    lead_id: UUID | None = None
    title: str = Field(min_length=2, max_length=200)
    purpose: str | None = None
    channel: InteractionChannel = InteractionChannel.phone
    due_at: datetime
    reminder_at: datetime | None = None
    notes: str | None = None


class FollowUpUpdate(BaseSchema):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    purpose: str | None = None
    channel: InteractionChannel | None = None
    due_at: datetime | None = None
    reminder_at: datetime | None = None
    notes: str | None = None


class FollowUpComplete(BaseSchema):
    outcome: str = Field(min_length=2, max_length=1000)
    interaction_id: UUID | None = None
    next_follow_up_at: datetime | None = None
    notes: str | None = None


class FollowUpOut(BaseSchema):
    id: UUID
    customer_id: UUID
    lead_id: UUID | None
    assigned_employee_id: UUID
    created_by_id: UUID
    title: str
    purpose: str | None
    channel: InteractionChannel
    due_at: datetime
    reminder_at: datetime | None
    status: FollowUpStatus
    completed_at: datetime | None
    completed_interaction_id: UUID | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------
# Quotations
# PDF files are stored in S3.
# DynamoDB stores quotation metadata.
# ---------------------------------------------------------


class QuotationCreate(BaseSchema):
    customer_id: UUID
    lead_id: UUID | None = None
    title: str = Field(min_length=2, max_length=200)
    description: str | None = None
    amount: Decimal = Field(ge=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    valid_until: datetime | None = None


class QuotationUpdate(BaseSchema):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    valid_until: datetime | None = None
    status: QuotationStatus | None = None


class QuotationOut(BaseSchema):
    id: UUID
    customer_id: UUID
    lead_id: UUID | None
    title: str
    description: str | None
    amount: Decimal
    currency: str
    status: QuotationStatus
    valid_until: datetime | None
    s3_key: str | None
    version: int
    created_by_id: UUID
    created_at: datetime
    updated_at: datetime


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    next_token: str | None = None
    has_more: bool = False
