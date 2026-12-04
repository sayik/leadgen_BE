from enum import StrEnum


class UserRole(StrEnum):
    admin = "admin"
    manager = "manager"
    sales = "sales"


class CustomerStatus(StrEnum):
    prospect = "prospect"
    active = "active"
    inactive = "inactive"
    archived = "archived"


class LeadStatus(StrEnum):
    new = "new"
    contacted = "contacted"
    qualified = "qualified"
    quotation_sent = "quotation_sent"
    negotiation = "negotiation"
    won = "won"
    lost = "lost"


class LeadPriority(StrEnum):
    low = "low"
    normal = "normal"
    high = "high"
    urgent = "urgent"


class InteractionChannel(StrEnum):
    phone = "phone"
    whatsapp = "whatsapp"
    email = "email"
    in_person = "in_person"
    other = "other"


class InteractionDirection(StrEnum):
    inbound = "inbound"
    outbound = "outbound"


class FollowUpStatus(StrEnum):
    pending = "pending"
    completed = "completed"
    cancelled = "cancelled"
    overdue = "overdue"


class QuotationStatus(StrEnum):
    draft = "draft"
    sent = "sent"
    accepted = "accepted"
    rejected = "rejected"
    expired = "expired"
