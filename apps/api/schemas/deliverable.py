"""Deliverables and review rounds (B3, D284): request and response shapes."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


DeliverableStatus = Literal["planned", "in_progress", "in_review", "approved", "delivered"]


class DeliverableCreate(_Strict):
    name: str = Field(max_length=200)
    format: Optional[str] = Field(default=None, max_length=300)
    due_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=5000)


class DeliverableUpdate(_Strict):
    name: str = Field(max_length=200)
    format: Optional[str] = Field(default=None, max_length=300)
    due_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=5000)
    is_active: bool = True


class RoundSend(_Strict):
    sent_on: date
    feedback_due: Optional[date] = None
    note: Optional[str] = Field(default=None, max_length=2000)


class RoundClose(_Strict):
    outcome: Literal["changes", "approved"]
    closed_on: date
    feedback: Optional[str] = Field(default=None, max_length=5000)


class DeliveredRequest(_Strict):
    delivered_on: date


class RoundOut(BaseModel):
    number: int
    sent_on: date
    feedback_due: Optional[date] = None
    outcome: Literal["open", "changes", "approved"]
    closed_on: Optional[date] = None
    note: Optional[str] = None
    feedback: Optional[str] = None
    #: Waiting for feedback past the date the customer was asked for it.
    waiting_late: bool = False


class DeliverableOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    format: Optional[str] = None
    due_date: Optional[date] = None
    status: DeliverableStatus
    delivered_on: Optional[date] = None
    notes: Optional[str] = None
    is_active: bool
    late: bool
    rounds: list[RoundOut]
    created_at: datetime


class DeliverableList(BaseModel):
    deliverables: list[DeliverableOut]
