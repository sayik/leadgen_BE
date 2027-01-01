from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Progress = Literal["Pending", "In progress", "Waiting"]


class FollowUpEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Progress
    note: str = Field(max_length=2000)
    complete: bool = False


class AttentionItem(BaseModel):
    id: UUID
    customer_id: UUID
    customer: str
    title: str
    due_at: datetime
    status: Progress
    priority: str
    kind: str
    note: str


class Enquiry(BaseModel):
    customer_id: UUID
    name: str
    detail: str
    occurred_at: datetime


class Metrics(BaseModel):
    customers: int = 0
    new_this_month: int = 0
    open_opportunities: int = 0
    need_attention: int = 0
    follow_ups_due: int = 0
    overdue: int = 0
    open_cases: int = 0
    approaching_sla: int = 0


class Pulse(BaseModel):
    interactions_today: int = 0
    interactions_yesterday: int = 0
    scheduled_today: int = 0
    completed_today: int = 0


class Pipeline(BaseModel):
    new_or_callback: int = 0
    qualified: int = 0
    proposal_or_negotiation: int = 0
    won_this_month: int = 0


class Overview(BaseModel):
    timezone: str
    metrics: Metrics = Field(default_factory=Metrics)
    pulse: Pulse = Field(default_factory=Pulse)
    pipeline: Pipeline = Field(default_factory=Pipeline)
    tasks: list[AttentionItem] = Field(default_factory=list)
    enquiries: list[Enquiry] = Field(default_factory=list)
