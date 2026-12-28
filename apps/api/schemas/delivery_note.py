"""Delivery notes and equipment lists (DD6). No prices anywhere: a quantity is
a string like every decimal on the wire."""

import datetime as dt
import uuid
from decimal import Decimal
from typing import Literal, Optional

from pydantic import Field, field_serializer

from .quote import EmailOut, Language, TextOption, _Strict
from pydantic import BaseModel


class DeliveryNoteLineIn(_Strict):
    name: str = Field(min_length=1, max_length=300)
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=4)
    unit: Optional[str] = Field(default=None, max_length=32)
    note: Optional[str] = Field(default=None, max_length=300)
    category: Optional[str] = Field(default=None, max_length=255)


class DeliveryNoteIn(_Strict):
    party_id: uuid.UUID
    document_date: dt.date
    #: Null follows the project's, then the contact's, then the company's.
    language: Optional[Language] = None
    #: One strip, or a date range, or neither: the whole project. They name
    #: the service period printed on the note.
    block_id: Optional[uuid.UUID] = None
    date_from: Optional[dt.date] = None
    date_to: Optional[dt.date] = None
    #: Null follows the company's preset text; "" prints nothing.
    intro_text: Optional[str] = Field(default=None, max_length=5000)
    closing_text: Optional[str] = Field(default=None, max_length=5000)
    lines: list[DeliveryNoteLineIn] = Field(max_length=500)


class DeliveryNoteCancel(_Strict):
    reason: str = Field(max_length=500)


class GearListLine(BaseModel):
    name: str
    quantity: str
    unit: str
    category: Optional[str] = None


class DeliveryNoteDraft(BaseModel):
    """Where a new delivery note starts: the Gear tab's list and the texts."""

    language: Language
    party_id: Optional[uuid.UUID] = None
    party_name: Optional[str] = None
    lines: list[GearListLine]
    texts: list[TextOption]


class DeliveryNoteOut(BaseModel):
    id: uuid.UUID
    number: str
    status: Literal["issued", "cancelled"]
    document_date: dt.date
    party_id: uuid.UUID
    party_name: Optional[str] = None
    lines: int
    cancel_reason: Optional[str] = None
    created_at: dt.datetime
    #: DD7: the emails it went out with, newest first.
    emails: list[EmailOut] = []


class DeliveryNoteList(BaseModel):
    delivery_notes: list[DeliveryNoteOut]


class EquipmentListMail(BaseModel):
    """What the send window needs to know about a project's equipment list (DD7)."""

    id: uuid.UUID
    number: str = ""
    emails: list[EmailOut] = []
