"""Recurring invoices (D277): request and response shapes."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RecurringCreate(_Strict):
    every_months: int = Field(ge=1, le=24)
    first_run: date
    end_date: Optional[date] = None


class RecurringUpdate(_Strict):
    every_months: int = Field(ge=1, le=24)
    next_run: date
    end_date: Optional[date] = None
    is_active: bool


class RecurringOut(BaseModel):
    id: uuid.UUID
    source_id: uuid.UUID
    source_number: Optional[str] = None
    customer_name: Optional[str] = None
    project_name: Optional[str] = None
    currency: str
    gross: str
    every_months: int
    next_run: date
    end_date: Optional[date] = None
    is_active: bool
    runs: int
    last_run_on: Optional[date] = None
    last_document_id: Optional[uuid.UUID] = None
    last_error: Optional[str] = None
    created_at: datetime


class RecurringList(BaseModel):
    schedules: list[RecurringOut]
