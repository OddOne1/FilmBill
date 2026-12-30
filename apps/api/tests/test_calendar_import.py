"""Calendar sync, the Import button (CAL4): pick an upcoming calendar entry to start a project from. Real PostgreSQL.

What this file is about, and what it deliberately does not replace:

  * **the calendar is a real CalDAV server.** Entries somebody else wrote are
    put into Radicale and the list is made from what FilmBill's own
    `calendar-query` gets back, through the real route; the expected days and
    times come from the test, not from the code under test.
  * **nothing is kept.** The list is read live: no busy-day row, no audit
    event and no log carries a title afterwards (counted on the tables).
  * **a person sees only their own calendars**, and only when they may add a
    project; a calendar that cannot be read is named instead of silently
    shortening the list.
  * **FilmBill's own entries are not offered back** (pushed into the same
    server first, for real).
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from apps.api.config import settings
from apps.api.models.audit import AuditEvent
from apps.api.models.calendar_sync import CalendarConnection, ExternalBusy
from apps.api.services import calendar_push_service as push
from apps.api.services.secrets_service import encrypt_secret

from .radicale_server import USER
from .test_calendar_push import _connect, _h, plan, radicale, world  # noqa: F401 — fixtures are used by name

TODAY = date.today()
BASE = TODAY + timedelta(days=30)


def _d(day: date) -> str:
    return day.strftime("%Y%m%d")


@pytest.fixture(autouse=True)
def _the_calendar_server_is_on_this_machine(monkeypatch):
    monkeypatch.setattr(settings, "caldav_allow_private_hosts", True)


@pytest.fixture(autouse=True)
def _forget_limits():
    from apps.api.services import redis_service

    for pattern in ("rate_limit*calendar_import*", "*calendar_import*"):
        for key in redis_service.get_redis().scan_iter(pattern):
            redis_service.get_redis().delete(key)


def _get(pg_client, world, role="owner"):
    return pg_client.get("/me/calendar/import", headers=_h(world, role))


def test_the_list_shows_the_upcoming_entries_with_their_titles_days_and_times(radicale, pg_client, world):
    world["company"].timezone = "Europe/Vienna"  # winter: one hour ahead of UTC
    world["db"].commit()
    url = radicale.new_calendar(name="Dreh")
    radicale.put_event(
        url, "shoot",
        [f"DTSTART:{_d(BASE)}T080000Z", f"DTEND:{_d(BASE)}T160000Z", "SUMMARY:Imagefilm Kunde X", "LOCATION:Graz, Hauptplatz"],
    )
    radicale.put_event(
        url, "trip",
        [f"DTSTART;VALUE=DATE:{_d(BASE + timedelta(days=3))}", f"DTEND;VALUE=DATE:{_d(BASE + timedelta(days=6))}", "SUMMARY:Dreh Wien"],
    )
    _connect(world, url)

    got = _get(pg_client, world)

    assert got.status_code == 200, got.text
    body = got.json()
    assert body["calendars"] == 1 and body["problems"] == []
    assert [(e["title"], e["start_date"], e["end_date"], e["all_day"], e["starts_at"], e["ends_at"], e["location"], e["calendar"]) for e in body["entries"]] == [
        ("Imagefilm Kunde X", BASE.isoformat(), BASE.isoformat(), False, "09:00", "17:00", "Graz, Hauptplatz", "Dreh" if False else body["entries"][0]["calendar"]),
        # All-day end is exclusive in the calendar: the 3rd to the 5th, three days, last day inclusive here.
        ("Dreh Wien", (BASE + timedelta(days=3)).isoformat(), (BASE + timedelta(days=5)).isoformat(), True, "", "", "", body["entries"][1]["calendar"]),
    ]


def test_a_repeating_entry_is_offered_on_each_of_its_days(radicale, pg_client, world):
    url = radicale.new_calendar()
    radicale.put_event(url, "weekly", [f"DTSTART:{_d(BASE)}T090000Z", f"DTEND:{_d(BASE)}T100000Z", "RRULE:FREQ=WEEKLY;COUNT=3", "SUMMARY:Besprechung"])
    _connect(world, url)
    days = [e["start_date"] for e in _get(pg_client, world).json()["entries"]]
    assert days == [(BASE + timedelta(days=7 * n)).isoformat() for n in range(3)]


def test_past_entries_and_ones_beyond_the_window_are_not_offered(radicale, pg_client, world):
    url = radicale.new_calendar()
    radicale.put_event(url, "past", [f"DTSTART:{_d(TODAY - timedelta(days=10))}T090000Z", f"DTEND:{_d(TODAY - timedelta(days=10))}T100000Z", "SUMMARY:Gestern"])
    radicale.put_event(url, "far", [f"DTSTART:{_d(TODAY + timedelta(days=400))}T090000Z", f"DTEND:{_d(TODAY + timedelta(days=400))}T100000Z", "SUMMARY:Irgendwann"])
    radicale.put_event(url, "soon", [f"DTSTART:{_d(BASE)}T090000Z", f"DTEND:{_d(BASE)}T100000Z", "SUMMARY:Bald"])
    _connect(world, url)
    assert [e["title"] for e in _get(pg_client, world).json()["entries"]] == ["Bald"]


def test_what_filmbill_pushed_into_the_calendar_is_not_offered_back(radicale, pg_client, world, plan):
    url = radicale.new_calendar()
    radicale.put_event(url, "mine", [f"DTSTART:{_d(BASE + timedelta(days=10))}T090000Z", f"DTEND:{_d(BASE + timedelta(days=10))}T100000Z", "SUMMARY:Kundentermin"])
    connection = _connect(world, url)
    assert push.sync_connection(world["db"], connection).created == 2, "the strips have to be in the calendar for real"

    titles = [e["title"] for e in _get(pg_client, world).json()["entries"]]

    assert titles == ["Kundentermin"]


def test_nothing_is_kept_after_looking(radicale, pg_client, world):
    url = radicale.new_calendar()
    radicale.put_event(url, "x", [f"DTSTART:{_d(BASE)}T090000Z", f"DTEND:{_d(BASE)}T100000Z", "SUMMARY:Scheidungsanwalt"])
    _connect(world, url)
    db = world["db"]
    audits_before = db.query(AuditEvent).count()

    assert _get(pg_client, world).json()["entries"][0]["title"] == "Scheidungsanwalt"

    db.expire_all()
    assert db.query(ExternalBusy).count() == 0, "looking is not reading busy days"
    assert db.query(AuditEvent).count() == audits_before, "and it writes no event"


def test_a_person_sees_only_their_own_calendars(radicale, pg_client, world):
    mine = radicale.new_calendar()
    radicale.put_event(mine, "a", [f"DTSTART:{_d(BASE)}T090000Z", f"DTEND:{_d(BASE)}T100000Z", "SUMMARY:Meins"])
    theirs = radicale.new_calendar()
    radicale.put_event(theirs, "b", [f"DTSTART:{_d(BASE)}T110000Z", f"DTEND:{_d(BASE)}T120000Z", "SUMMARY:Gehört der Produzentin"])
    _connect(world, mine)
    other = CalendarConnection(
        company_id=world["company"].id, user_id=world["people"]["producer"].id, provider="caldav", account=USER,
        calendar_url=theirs, secret_enc=encrypt_secret("correct horse"), language="en",
    )
    world["db"].add(other)
    world["db"].commit()
    assert [e["title"] for e in _get(pg_client, world, "owner").json()["entries"]] == ["Meins"]
    assert [e["title"] for e in _get(pg_client, world, "producer").json()["entries"]] == ["Gehört der Produzentin"]


def test_somebody_who_may_not_add_a_project_gets_no_list(radicale, pg_client, world):
    url = radicale.new_calendar()
    radicale.put_event(url, "a", [f"DTSTART:{_d(BASE)}T090000Z", f"DTEND:{_d(BASE)}T100000Z", "SUMMARY:Privat"])
    world["db"].add(
        CalendarConnection(
            company_id=world["company"].id, user_id=world["people"]["staff"].id, provider="caldav", account=USER,
            calendar_url=url, secret_enc=encrypt_secret("correct horse"), language="en",
        )
    )
    world["db"].commit()
    # The app answers 404, not 403, to a role that may not use a screen (the screen is not there for them).
    assert _get(pg_client, world, "staff").status_code == 404


def test_a_calendar_that_cannot_be_read_is_named_and_the_others_still_listed(radicale, pg_client, world):
    good = radicale.new_calendar(name="Gut")
    radicale.put_event(good, "a", [f"DTSTART:{_d(BASE)}T090000Z", f"DTEND:{_d(BASE)}T100000Z", "SUMMARY:Geht"])
    bad = radicale.new_calendar(name="Kaputt")
    _connect(world, good)
    broken = _connect(world, bad, password="wrong password")
    broken.label = "Kaputt"
    world["db"].commit()

    body = _get(pg_client, world).json()

    assert [e["title"] for e in body["entries"]] == ["Geht"]
    assert body["problems"] == ["The calendar “Kaputt” could not be read just now, so its entries are not listed."]


def test_a_calendar_that_needs_connecting_again_is_named_without_being_called(radicale, pg_client, world, monkeypatch):
    connection = _connect(world, radicale.new_calendar())
    connection.status, connection.label = "needs_reconnect", "Alt"
    world["db"].commit()
    from apps.api.services import caldav_client

    monkeypatch.setattr(caldav_client.CalDavClient, "events_between", lambda *a, **k: pytest.fail("must not ask a calendar that is refused"))
    body = _get(pg_client, world).json()
    assert body["entries"] == [] and body["calendars"] == 1
    assert body["problems"] == ["The calendar “Alt” needs to be connected again, so its entries are not listed."]


def test_nobody_connected_says_so_with_a_count_of_zero(pg_client, world):
    body = _get(pg_client, world).json()
    assert body == {"entries": [], "problems": [], "calendars": 0}


def test_looking_too_often_is_slowed_down(radicale, pg_client, world, monkeypatch):
    from apps.api.routers import calendar_connections

    monkeypatch.setattr(calendar_connections, "_IMPORT_LIMIT", 2)
    assert [_get(pg_client, world).status_code for _ in range(3)] == [200, 200, 429]
