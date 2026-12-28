"""Order confirmations (DD6b). Money is the quote's and is not sent again."""

import datetime as dt
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .quote import EmailOut, TextOption, _Strict


class OrderConfirmationIn(_Strict):
    document_date: dt.date
    #: Null follows the company's preset text; "" prints nothing.
    intro_text: Optional[str] = Field(default=None, max_length=5000)
    closing_text: Optional[str] = Field(default=None, max_length=5000)


class OrderConfirmationCancel(_Strict):
    reason: str = Field(max_length=500)


class OrderConfirmationOut(BaseModel):
    id: uuid.UUID
    number: str
    status: Literal["issued", "cancelled"]
    document_date: dt.date
    cancel_reason: Optional[str] = None
    created_at: dt.datetime
    #: DD7: the emails it went out with, newest first.
    emails: list[EmailOut] = []


class OrderConfirmationList(BaseModel):
    """What a quote has, and what a new confirmation would start with."""

    order_confirmations: list[OrderConfirmationOut]
    #: False while the quote is not accepted, or a confirmation still stands.
    can_create: bool
    texts: list[TextOption] = []
