"""Payment reminders (D276): request and response shapes. Money is a string."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from .quote import TextOption


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DunningSettingsOut(BaseModel):
    level1_days: int
    level2_days: int
    level3_days: int
    #: Yearly interest in percent as a string, or null for "do not mention interest".
    interest_rate: Optional[str] = None


class DunningSettingsIn(_Strict):
    level1_days: int = Field(ge=1, le=365)
    level2_days: int = Field(ge=1, le=365)
    level3_days: int = Field(ge=1, le=365)
    interest_rate: Optional[Decimal] = Field(default=None, ge=0, le=100)


class OverdueInvoice(BaseModel):
    id: uuid.UUID
    number: Optional[str] = None
    customer_name: Optional[str] = None
    project_name: Optional[str] = None
    currency: str
    gross: str
    open: str
    due_date: date
    days_overdue: int
    #: The highest reminder sent so far (0 = none).
    level: int
    last_sent_at: Optional[datetime] = None
    #: The level whose time has come and was not sent yet, or null.
    suggested_level: Optional[int] = None
    #: The interest the text of reminder 2 and 3 would name, or null.
    interest: Optional[str] = None
    #: The reminder whose letter can be downloaded: the last one sent, if it had one.
    last_letter_id: Optional[uuid.UUID] = None


class ReminderLetterIn(_Strict):
    pay_by: date
    #: Null follows the preset text; "" prints nothing.
    intro_text: Optional[str] = Field(default=None, max_length=5000)
    closing_text: Optional[str] = Field(default=None, max_length=5000)


class ReminderLetterPreview(ReminderLetterIn):
    level: int = Field(ge=1, le=3)


class ReminderLetterDraft(BaseModel):
    """What a letter for this invoice and level would start with."""

    pay_by: date
    texts: list[TextOption]


class OverdueList(BaseModel):
    invoices: list[OverdueInvoice]
    settings: DunningSettingsOut


class ReminderSendRequest(_Strict):
    level: int = Field(ge=1, le=3)
    to: list[str] = Field(max_length=30)
    cc: list[str] = Field(default_factory=list, max_length=30)
    subject: str = Field(max_length=1000)
    body: str = Field(max_length=20000)
    copy_to_me: bool = False
    send_again: bool = False
    #: DD6c: attach a reminder letter too. Null sends the invoice's PDF only.
    letter: Optional[ReminderLetterIn] = None


class ReminderQueued(BaseModel):
    queued: bool = True
