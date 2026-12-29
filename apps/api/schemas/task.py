"""Tasks (N2)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from datetime import time as dtime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from ..models.task import TASK_DETAILS_MAX, TASK_TITLE_MAX


class TaskPerson(BaseModel):
    id: uuid.UUID
    name: str
    #: Has left the company (the name is kept so old tasks stay readable).
    former: bool = False


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=0, max_length=TASK_TITLE_MAX)
    details: Optional[str] = Field(default=None, max_length=TASK_DETAILS_MAX)
    #: Defaults to the person creating the task.
    owner_id: Optional[uuid.UUID] = None
    due_date: Optional[date] = None
    stop_id: Optional[uuid.UUID] = None


class TaskUpdate(BaseModel):
    """Only the fields that are sent change; `due_date: null` clears the date."""

    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = Field(default=None, max_length=TASK_TITLE_MAX)
    details: Optional[str] = Field(default=None, max_length=TASK_DETAILS_MAX)
    owner_id: Optional[uuid.UUID] = None
    due_date: Optional[date] = None
    stop_id: Optional[uuid.UUID] = None


class GeneralTaskCreate(TaskCreate):
    """A new task from the planner: for a project, or for none."""

    project_id: Optional[uuid.UUID] = None


class TaskResponse(BaseModel):
    id: uuid.UUID
    #: None for a general task.
    project_id: Optional[uuid.UUID] = None
    project_name: Optional[str] = None
    stop_id: Optional[uuid.UUID] = None
    stop_name: Optional[str] = None
    title: str
    details: Optional[str] = None
    owner: Optional[TaskPerson] = None
    created_by: Optional[TaskPerson] = None
    due_date: Optional[date] = None
    status: str
    done_at: Optional[datetime] = None
    done_by: Optional[TaskPerson] = None
    #: Open and its due date is before today (in the project's reminder time zone).
    overdue: bool = False
    created_at: datetime
    can_edit: bool = False
    can_remove: bool = False


class TaskList(BaseModel):
    tasks: list[TaskResponse]
    open_count: int
    overdue_count: int
    done_count: int


class AllTasks(BaseModel):
    """Every task of the company the caller may read, for the planner."""

    tasks: list[TaskResponse]
    #: True when older ticked-off tasks were left out.
    more_done: bool = False


class TaskPeople(BaseModel):
    people: list[TaskPerson]


class StarterResult(BaseModel):
    added: list[TaskResponse]
    #: Titles that were already there and were left alone.
    skipped: list[str]


class MyTask(BaseModel):
    id: uuid.UUID
    #: Both None for a general task.
    project_id: Optional[uuid.UUID] = None
    project_name: Optional[str] = None
    title: str
    due_date: Optional[date] = None
    overdue: bool = False
    created_by: Optional[TaskPerson] = None


class MyTasks(BaseModel):
    tasks: list[MyTask]
    open_count: int
    overdue_count: int


class ReminderSettings(BaseModel):
    """The daily reminder as stored: a project's `None` means "the company's"."""

    time: Optional[dtime] = None
    timezone: Optional[str] = None
    lead_days: Optional[int] = None


class ReminderSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    time: Optional[dtime] = None
    timezone: Optional[str] = Field(default=None, max_length=64)
    lead_days: Optional[int] = Field(default=None, ge=0, le=14)


class CompanyReminderResponse(BaseModel):
    time: dtime
    timezone: str
    lead_days: int


class ProjectReminderResponse(BaseModel):
    #: What this project stores (None = follows the company).
    own: ReminderSettings
    #: What applies, after the company's values are filled in.
    effective: CompanyReminderResponse
