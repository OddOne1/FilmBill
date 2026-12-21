"""The wire shape of a project's numbers (the Overview's "Project in numbers" card).

Every part is optional: a part the caller has no right to see is `None`, and the
screen draws nothing for it (it never shows 0 in its place)."""

import datetime as dt
from typing import Optional

from pydantic import BaseModel


class NumbersDays(BaseModel):
    """The project's active production days, by kind."""

    shoot: int
    travel: int
    prep: int
    wrap: int
    post: int
    office: int
    off: int
    #: Every active day, days off included.
    total: int
    first_date: Optional[dt.date] = None
    last_date: Optional[dt.date] = None
    #: First to last day, both counted; None without days. Worked out here so
    #: the screen does no date arithmetic.
    span_days: Optional[int] = None


class NumbersStops(BaseModel):
    #: Stops that are not cancelled or retired.
    active: int
    done: int
    cancelled: int


class NumbersTeam(BaseModel):
    #: Distinct people on a scheduled or booked assignment.
    people: int
    booked: int
    scheduled: int
    declined: int
    #: Scheduled and booked person-days.
    person_days: int


class NumbersGear(BaseModel):
    #: Distinct equipment items held (scheduled or booked).
    items: int
    booked: int
    scheduled: int
    #: Item-days held.
    item_days: int


class NumbersPlaces(BaseModel):
    locations: int
    #: Hotel stays and the nights they cover; None parts need the crew list right.
    hotel_stays: Optional[int] = None
    hotel_nights: Optional[int] = None


class NumbersYou(BaseModel):
    """The caller's own part in this project, when their login is linked to a
    crew contact. Never anybody else's."""

    days: int
    booked_days: int
    first_date: Optional[dt.date] = None
    last_date: Optional[dt.date] = None


class ProjectNumbers(BaseModel):
    days: Optional[NumbersDays] = None
    stops: Optional[NumbersStops] = None
    team: Optional[NumbersTeam] = None
    gear: Optional[NumbersGear] = None
    places: Optional[NumbersPlaces] = None
    call_sheets: Optional[int] = None
    you: Optional[NumbersYou] = None
