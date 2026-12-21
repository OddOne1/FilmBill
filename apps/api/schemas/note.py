"""Notes and mentions (N1)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..models.note import NOTE_BODY_MAX


class NoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Plain text. A mention is `@[<user id>]`; use `GET .../notes/people` for the ids.
    body: str = Field(min_length=0, max_length=NOTE_BODY_MAX)
    #: At most one of the two. Neither = a note on the whole project.
    stop_id: Optional[uuid.UUID] = None
    day_id: Optional[uuid.UUID] = None
    #: A reply: the id of a top-level note of this project. A reply takes its parent's scope.
    parent_id: Optional[uuid.UUID] = None
    management_only: bool = False


class NoteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=0, max_length=NOTE_BODY_MAX)


class NotePart(BaseModel):
    kind: Literal["text", "mention"]
    text: str
    #: Set for a mention.
    user_id: Optional[uuid.UUID] = None
    #: A mentioned person who has left the company.
    former: bool = False


class NoteAuthor(BaseModel):
    id: uuid.UUID
    name: str
    former: bool = False


class NoteResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    stop_id: Optional[uuid.UUID] = None
    #: For a day note, the stop its strip is listed under (derived, never stored).
    day_stop_id: Optional[uuid.UUID] = None
    day_id: Optional[uuid.UUID] = None
    day_date: Optional[date] = None
    #: True when the day the note was written for no longer exists.
    day_removed: bool = False
    parent_id: Optional[uuid.UUID] = None
    author: Optional[NoteAuthor] = None
    #: The body as typed, with `@[id]` tokens; empty for a removed note.
    body: str
    #: The body already split into text and mentions; the screen does no parsing.
    parts: list[NotePart]
    management_only: bool
    created_at: datetime
    edited_at: Optional[datetime] = None
    removed: bool = False
    can_edit: bool
    can_remove: bool


class NoteList(BaseModel):
    notes: list[NoteResponse]


class NotePerson(BaseModel):
    id: uuid.UUID
    name: str


class NotePeople(BaseModel):
    people: list[NotePerson]
