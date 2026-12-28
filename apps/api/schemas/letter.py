"""Plain letters (DD6e)."""

import datetime as dt
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .quote import EmailOut, TextOption, _Strict


class LetterIn(_Strict):
    language: Literal["de", "en"]
    document_date: dt.date
    subject: str = Field(max_length=255)
    body: str = Field(max_length=20000)
    closing: str = Field(default="", max_length=2000)


class LetterOut(BaseModel):
    id: uuid.UUID
    subject: str
    language: str
    document_date: dt.date
    created_at: dt.datetime
    #: DD7: the emails it went out with, newest first.
    emails: list[EmailOut] = []


class LetterList(BaseModel):
    """A contact's letters, and what a new one would start with."""

    letters: list[LetterOut]
    language: Literal["de", "en"]
    texts: list[TextOption]
