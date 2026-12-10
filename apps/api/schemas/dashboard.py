"""Request and response shapes for the dashboard (layouts and the widget catalogue)."""

import uuid
from datetime import date
from typing import Literal, Union

from pydantic import BaseModel, Field

WidgetSize = Literal["S", "M", "L"]
SettingValue = Union[int, str]


class DashboardWidget(BaseModel):
    #: Per-layout id, so the same type can appear twice.
    id: str = Field(max_length=32)
    #: The widget type; the screen looks its title up by this.
    type: str = Field(max_length=64)
    size: WidgetSize
    settings: dict[str, SettingValue] = {}


class DashboardSave(BaseModel):
    widgets: list[DashboardWidget] = Field(max_length=64)


class CatalogueSetting(BaseModel):
    key: str
    #: `choice`: pick one of `choices`. `project`: one project of the company
    #: or `all`; `choices` is empty and the page lists the projects itself.
    kind: Literal["choice", "project"] = "choice"
    choices: list[SettingValue] = []
    default: SettingValue


TodoKind = Literal[
    "invoice_overdue",
    "invoice_due_soon",
    "quote_expiring",
    "quote_unanswered",
    "draft_stale",
    "crew_unconfirmed",
    "crew_declined",
]


class TodoItem(BaseModel):
    """One thing that needs a person. The page writes the sentence from
    `kind` and these facts, in the person's language."""

    key: str
    kind: TodoKind
    link: str
    #: A document number, a title or a person's name; data, never translated.
    subject: str | None = None
    #: The customer, or the project for crew.
    detail: str | None = None
    #: Days overdue / until due / until it expires / since sent / since last
    #: touched / until the first day, as the kind says.
    days: int | None = None
    project_id: uuid.UUID | None = None
    project_name: str | None = None
    #: For a stale draft: `quote`, `invoice` or `credit_note`.
    doc_type: Literal["quote", "invoice", "credit_note"] | None = None


class TodoList(BaseModel):
    items: list[TodoItem]
    #: How many items this person has hidden for a week.
    hidden: int


class TodoHide(BaseModel):
    key: str = Field(min_length=3, max_length=200)


class CatalogueEntry(BaseModel):
    type: str
    sizes: list[WidgetSize]
    default_size: WidgetSize
    settings: list[CatalogueSetting] = []


class DashboardResponse(BaseModel):
    widgets: list[DashboardWidget]
    #: True while nothing is saved: the role's default is shown.
    is_default: bool
    #: What this person may add; widgets they may not use are absent.
    catalogue: list[CatalogueEntry]


CalendarKind = Literal["day", "my_day", "invoice_due", "quote_expires"]


class CalendarEvent(BaseModel):
    """One entry on a day. The page writes the label from `kind` and these facts."""

    date: date
    kind: CalendarKind
    #: A project name or a document number; data, never translated.
    label: str
    link: str | None = None
    #: The customer, or a crew member's role.
    detail: str | None = None
    #: prep, shoot, travel, wrap, post or office, for `day` and `my_day`.
    day_type: str | None = None
    project_id: uuid.UUID | None = None


class CalendarResponse(BaseModel):
    events: list[CalendarEvent]
