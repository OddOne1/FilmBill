"""Calendar sync, busy times in (CAL3): a booking clashes with what a person has in their own calendar. Real PostgreSQL.

What this file is about, and what it deliberately does not replace:

  * **the calendar is a real CalDAV server.** Entries somebody else wrote are
    put into Radicale and read back by FilmBill's own `calendar-query`
    (REPORT), not handed to the parser as strings; the days that come out are
    compared with dates the test chose, not with what the code returned.
  * **the loop is real.** FilmBill pushes its strips into a calendar and then
    reads busy days from the same calendar: it must find none of its own entries,
    or every booking would clash with itself. Both halves run, against the same
    server.
  * **a warning reaches the booking.** The clash the planner sees comes out of
    the real crew booking route, names the person, says "calendar", and carries
    no title.
  * **what the calendar holds stays out**: titles and places are not stored
    (checked on the table's columns), a free entry and a cancelled one do not
    count, the two switches change the warnings without another read.
  * **the beat run and the connection task open their own sessions and read.**
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import inspect

from apps.api.config import settings
from apps.api.models.audit import AuditEvent
from apps.api.models.calendar_sync import CalendarConnection, ExternalBusy
from apps.api.models.company import CompanyMembership
from apps.api.models.project import Project
from apps.api.services import busy_service
from apps.api.services import calendar_push_service as push
from apps.api.services import crew_assignment_service as crew_service

from .company_factories import make_party, make_project_block
from .radicale_server import PASSWORD, USER, Radicale
from .test_calendar_push import _connect, _h, plan, radicale, world  # noqa: F401 — fixtures are used by name

TODAY = date.today()
BASE = TODAY + timedelta(days=30)


def _d(day: date) -> str:
    return day.strftime("%Y%m%d")


def _read(world, connection, today=TODAY):
    connection.use_for_busy = True
    world["db"].commit()
    return busy_service.refresh_connection(world["db"], connection, today=today)


def _rows(db, connection):
    return sorted(
        (r.start_date, r.end_date, r.all_day, r.tentative)
        for r in db.query(ExternalBusy).filter(ExternalBusy.connection_id == connection.id)
    )


def _days(db, connection):
    out = set()
    for start, end, *_ in _rows(db, connection):
        out |= {start + timedelta(days=n) for n in range((end - start).days + 1)}
    return out


@pytest.fixture(autouse=True)
def _the_calendar_server_is_on_this_machine(monkeypatch):
    """Radicale listens on 127.0.0.1; the address guard is proven on in tests/test_caldav_connect.py."""
    monkeypatch.setattr(settings, "caldav_allow_private_hosts", True)


@pytest.fixture(autouse=True)
def _forget_locks():
    from apps.api.services import redis_service

    for key in redis_service.get_redis().scan_iter("calendar:busy:*"):
        redis_service.get_redis().delete(key)


# ─── Reading a real calendar ────────────────────────────────────────────────


def test_what_the_person_has_in_their_calendar_becomes_busy_days(radicale, world):
    url = radicale.new_calendar()
    radicale.put_event(url, "meeting", [f"DTSTART:{_d(BASE)}T100000Z", f"DTEND:{_d(BASE)}T110000Z", "SUMMARY:Zahnarzt"])
    radicale.put_event(
        url, "trip", [f"DTSTART;VALUE=DATE:{_d(BASE + timedelta(days=3))}", f"DTEND;VALUE=DATE:{_d(BASE + timedelta(days=6))}", "SUMMARY:Urlaub"]
    )
    connection = _connect(world, url)

    outcome = _read(world, connection)

    assert outcome.error is None and outcome.days == 2
    assert _rows(world["db"], connection) == [
        (BASE, BASE, False, False),
        # All-day end is exclusive: the 3rd to the 5th (three days), not the 6th.
        (BASE + timedelta(days=3), BASE + timedelta(days=5), True, False),
    ]
    assert connection.busy_synced_at is not None and connection.busy_error is None


def test_no_title_place_or_guest_is_stored(radicale, world):
    url = radicale.new_calendar()
    radicale.put_event(
        url, "secret", [f"DTSTART:{_d(BASE)}T100000Z", f"DTEND:{_d(BASE)}T110000Z", "SUMMARY:Scheidungsanwalt", "LOCATION:Kanzlei Moser", "ATTENDEE:mailto:x@example.org"]
    )
    connection = _connect(world, url)
    _read(world, connection)

    columns = {c["name"] for c in inspect(world["db"].get_bind()).get_columns("external_busy")}
    assert columns == {"id", "company_id", "connection_id", "start_date", "end_date", "all_day", "tentative"}
    stored = " ".join(str(v) for r in world["db"].query(ExternalBusy).all() for v in (r.start_date, r.end_date))
    assert "Scheidungsanwalt" not in stored and "Kanzlei" not in stored


def test_a_free_entry_and_a_cancelled_one_do_not_count(radicale, world):
    url = radicale.new_calendar()
    radicale.put_event(url, "free", [f"DTSTART:{_d(BASE)}T100000Z", f"DTEND:{_d(BASE)}T110000Z", "TRANSP:TRANSPARENT"])
    radicale.put_event(url, "gone", [f"DTSTART:{_d(BASE + timedelta(days=1))}T100000Z", f"DTEND:{_d(BASE + timedelta(days=1))}T110000Z", "STATUS:CANCELLED"])
    radicale.put_event(url, "real", [f"DTSTART:{_d(BASE + timedelta(days=2))}T100000Z", f"DTEND:{_d(BASE + timedelta(days=2))}T110000Z"])
    connection = _connect(world, url)
    _read(world, connection)
    assert _days(world["db"], connection) == {BASE + timedelta(days=2)}


def test_an_entry_late_in_utc_lands_on_the_day_it_has_in_the_companys_zone(radicale, world):
    world["company"].timezone = "Europe/Vienna"  # winter: one hour ahead of UTC
    world["db"].commit()
    url = radicale.new_calendar()
    # 23:30 UTC is 00:30 the next day in Vienna; and 22:00-23:00 UTC is 23:00-24:00 there: it ends at midnight
    # and so does not touch the day after.
    radicale.put_event(url, "late", [f"DTSTART:{_d(BASE)}T233000Z", f"DTEND:{_d(BASE + timedelta(days=1))}T003000Z"])
    radicale.put_event(url, "ends-at-midnight", [f"DTSTART:{_d(BASE + timedelta(days=5))}T220000Z", f"DTEND:{_d(BASE + timedelta(days=5))}T230000Z"])
    connection = _connect(world, url)
    _read(world, connection)
    assert _days(world["db"], connection) == {BASE + timedelta(days=1), BASE + timedelta(days=5)}


def test_a_weekly_entry_counts_on_each_of_its_days_less_the_one_taken_out_and_the_one_moved(radicale, world):
    import httpx

    url = radicale.new_calendar()
    day = lambda n: BASE + timedelta(days=n)  # noqa: E731
    # Series A: four weekly entries from day 0, the second one taken out (EXDATE).
    radicale.put_event(
        url, "series-a",
        [f"DTSTART:{_d(day(0))}T090000Z", f"DTEND:{_d(day(0))}T100000Z", "RRULE:FREQ=WEEKLY;COUNT=4", f"EXDATE:{_d(day(7))}T090000Z"],
    )
    # Series B: four weekly entries from day 1; the third (day 15) is moved to day 16 by an edited copy
    # that the server stores in the same resource.
    ics = "\r\n".join(
        [
            "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//x//EN",
            "BEGIN:VEVENT", "UID:series-b", "DTSTAMP:20260101T000000Z", f"DTSTART:{_d(day(1))}T090000Z",
            f"DTEND:{_d(day(1))}T100000Z", "RRULE:FREQ=WEEKLY;COUNT=4", "END:VEVENT",
            "BEGIN:VEVENT", "UID:series-b", "DTSTAMP:20260101T000000Z", f"RECURRENCE-ID:{_d(day(15))}T090000Z",
            f"DTSTART:{_d(day(16))}T090000Z", f"DTEND:{_d(day(16))}T100000Z", "END:VEVENT",
            "END:VCALENDAR", "",
        ]
    )
    with httpx.Client(auth=(USER, PASSWORD)) as client:
        put = client.put(f"{url}series-b.ics", content=ics.encode(), headers={"Content-Type": "text/calendar"})
    assert put.status_code in (201, 204), put.text
    connection = _connect(world, url)
    _read(world, connection)

    assert _days(world["db"], connection) == {
        day(0), day(14), day(21),  # series A without its second
        day(1), day(8), day(16), day(22),  # series B with its third moved from 15 to 16
    }


def test_a_calendar_that_stopped_answering_keeps_its_days_and_says_so(radicale, world):
    url = radicale.new_calendar()
    radicale.put_event(url, "one", [f"DTSTART:{_d(BASE)}T100000Z", f"DTEND:{_d(BASE)}T110000Z"])
    connection = _connect(world, url)
    _read(world, connection)
    assert _days(world["db"], connection) == {BASE}

    connection.secret_enc = __import__("apps.api.services.secrets_service", fromlist=["x"]).encrypt_secret("not the password")
    world["db"].commit()
    outcome = busy_service.refresh_connection(world["db"], connection, today=TODAY)

    assert "no longer accepts this sign-in" in outcome.error
    assert connection.busy_error == outcome.error
    assert _days(world["db"], connection) == {BASE}, "an unreachable calendar is not a free calendar"


def test_a_calendar_that_is_not_read_is_never_asked(radicale, world, monkeypatch):
    url = radicale.new_calendar()
    radicale.put_event(url, "one", [f"DTSTART:{_d(BASE)}T100000Z", f"DTEND:{_d(BASE)}T110000Z"])
    connection = _connect(world, url)  # use_for_busy is off until the person says so
    asked = []
    monkeypatch.setattr(busy_service, "_read", lambda *a, **k: asked.append(1))
    outcome = busy_service.refresh_connection(world["db"], connection, today=TODAY)
    assert outcome.ran is False and asked == []
    assert _rows(world["db"], connection) == []


# ─── The loop ───────────────────────────────────────────────────────────────


def test_what_filmbill_pushed_into_a_calendar_is_not_read_back_as_busy(radicale, world, plan):
    url = radicale.new_calendar()
    radicale.put_event(url, "mine", [f"DTSTART:{_d(BASE + timedelta(days=10))}T100000Z", f"DTEND:{_d(BASE + timedelta(days=10))}T110000Z"])
    connection = _connect(world, url)

    pushed = push.sync_connection(world["db"], connection)
    assert pushed.created == 2, "the push has to have really written FilmBill's own strips into this calendar"
    in_calendar = radicale.events(url)
    assert sum(1 for uid in in_calendar if uid.endswith("@filmbill")) == 2

    _read(world, connection)
    # The strips (BASE..BASE+2 and BASE+5) are in the calendar and must not be busy; only the person's own entry is.
    assert _days(world["db"], connection) == {BASE + timedelta(days=10)}


# ─── The switches ───────────────────────────────────────────────────────────


def _party_for_owner(world, name="Felix Moser"):
    db = world["db"]
    party = make_party(db, world["company"], type="person", name=name, is_crew=True)
    party.user_id = world["people"]["owner"].id
    db.commit()
    return party


def test_the_two_switches_change_what_counts_without_reading_the_calendar_again(radicale, world):
    url = radicale.new_calendar()
    radicale.put_event(url, "allday", [f"DTSTART;VALUE=DATE:{_d(BASE)}", f"DTEND;VALUE=DATE:{_d(BASE + timedelta(days=1))}"])
    radicale.put_event(url, "maybe", [f"DTSTART:{_d(BASE + timedelta(days=2))}T100000Z", f"DTEND:{_d(BASE + timedelta(days=2))}T110000Z", "STATUS:TENTATIVE"])
    radicale.put_event(url, "sure", [f"DTSTART:{_d(BASE + timedelta(days=4))}T100000Z", f"DTEND:{_d(BASE + timedelta(days=4))}T110000Z"])
    connection = _connect(world, url)
    _read(world, connection)
    party = _party_for_owner(world)
    db, company = world["db"], world["company"]
    window = (BASE - timedelta(days=1), BASE + timedelta(days=8))

    def busy():
        db.expire_all()
        return busy_service.busy_days(db, company.id, [party.id], *window)[party.id]

    assert busy() == {BASE, BASE + timedelta(days=2), BASE + timedelta(days=4)}  # both on, as Mathias chose
    connection.all_day_busy = False
    db.commit()
    assert busy() == {BASE + timedelta(days=2), BASE + timedelta(days=4)}
    connection.tentative_busy = False
    db.commit()
    assert busy() == {BASE + timedelta(days=4)}
    connection.use_for_busy = False
    db.commit()
    assert busy() == set()


def test_only_a_person_linked_to_a_login_with_a_calendar_has_busy_days(radicale, world):
    url = radicale.new_calendar()
    radicale.put_event(url, "one", [f"DTSTART:{_d(BASE)}T100000Z", f"DTEND:{_d(BASE)}T110000Z"])
    connection = _connect(world, url)
    _read(world, connection)
    db, company = world["db"], world["company"]
    linked = _party_for_owner(world)
    stranger = make_party(db, company, type="person", name="Nora Kern", is_crew=True)
    db.commit()
    got = busy_service.busy_days(db, company.id, [linked.id, stranger.id], BASE, BASE)
    assert got == {linked.id: {BASE}, stranger.id: set()}


# ─── What the planner sees ──────────────────────────────────────────────────


def test_booking_a_person_who_is_busy_in_their_calendar_warns_and_still_books(radicale, pg_client, world, plan):
    url = radicale.new_calendar()
    radicale.put_event(url, "dentist", [f"DTSTART:{_d(BASE + timedelta(days=1))}T100000Z", f"DTEND:{_d(BASE + timedelta(days=1))}T110000Z", "SUMMARY:Zahnarzt"])
    connection = _connect(world, url)
    _read(world, connection)
    party = _party_for_owner(world)
    project, block = plan["project"], plan["block"]

    made = pg_client.post(
        f"/projects/{project.id}/blocks/{block.id}/crew", headers=_h(world), json={"people": [{"party_id": str(party.id)}]}
    )

    assert made.status_code == 201, made.text
    clash = made.json()["clashes"][0]
    assert clash["kind"] == "unavailable"
    assert clash["dates"] == [(BASE + timedelta(days=1)).isoformat()]
    assert clash["message"].startswith("Felix Moser has another entry in their calendar on ")
    assert "Check with them before booking, or untick those days." in clash["message"]
    assert "Zahnarzt" not in str(made.json()), "the title of the entry never leaves the calendar"
    assert len(made.json()["assignments"]) == 1, "a warning, never a block"


def test_a_booking_on_a_free_day_has_no_calendar_warning(radicale, pg_client, world, plan):
    url = radicale.new_calendar()
    radicale.put_event(url, "far", [f"DTSTART:{_d(BASE + timedelta(days=20))}T100000Z", f"DTEND:{_d(BASE + timedelta(days=20))}T110000Z"])
    connection = _connect(world, url)
    _read(world, connection)
    party = _party_for_owner(world)
    made = pg_client.post(
        f"/projects/{plan['project'].id}/blocks/{plan['block'].id}/crew", headers=_h(world), json={"people": [{"party_id": str(party.id)}]}
    )
    assert made.status_code == 201 and made.json()["clashes"] == []


def test_the_availability_grid_marks_the_day_busy_elsewhere_without_a_title(radicale, pg_client, world, plan):
    url = radicale.new_calendar()
    radicale.put_event(url, "x", [f"DTSTART:{_d(BASE + timedelta(days=1))}T100000Z", f"DTEND:{_d(BASE + timedelta(days=1))}T110000Z", "SUMMARY:Privat"])
    connection = _connect(world, url)
    _read(world, connection)
    party = _party_for_owner(world)
    occupied = crew_service.occupations(world["db"], world["company"].id, [party.id], BASE, BASE + timedelta(days=3))[party.id]
    assert [(o.date, o.kind, o.reason, o.from_calendar) for o in occupied] == [
        (BASE + timedelta(days=1), "unavailable", crew_service.CALENDAR_REASON, True)
    ]
    assert crew_service.day_state(occupied) == "unavailable"


# ─── The switch on the screen, over the real route ──────────────────────────


def test_switching_the_reading_off_forgets_the_days_and_on_reads_again(radicale, pg_client, world, plan, monkeypatch):
    from apps.api.tasks import calendar_tasks

    queued = []
    monkeypatch.setattr(calendar_tasks.sync_connection_task, "apply_async", lambda *a, **k: queued.append(a))
    url = radicale.new_calendar()
    radicale.put_event(url, "x", [f"DTSTART:{_d(BASE)}T100000Z", f"DTEND:{_d(BASE)}T110000Z"])
    connection = _connect(world, url)
    _read(world, connection)
    db = world["db"]
    assert _rows(db, connection)

    off = pg_client.patch(f"/me/calendar/connections/{connection.id}", headers=_h(world), json={"use_for_busy": False})
    assert off.status_code == 200, off.text
    assert off.json()["use_for_busy"] is False and off.json()["busy_entries"] == 0
    db.expire_all()
    assert _rows(db, connection) == [] and connection.busy_synced_at is None

    on = pg_client.patch(f"/me/calendar/connections/{connection.id}", headers=_h(world), json={"use_for_busy": True})
    assert on.status_code == 200 and on.json()["use_for_busy"] is True
    assert len(queued) == 1, "switching it on reads the calendar now, not at the next beat"
    actions = [e.action for e in db.query(AuditEvent).filter(AuditEvent.entity_id == connection.id)]
    assert actions.count("calendar.busy_changed") == 2


def test_the_list_says_what_is_read_and_how_much(radicale, pg_client, world, plan):
    url = radicale.new_calendar()
    radicale.put_event(url, "x", [f"DTSTART:{_d(BASE)}T100000Z", f"DTEND:{_d(BASE)}T110000Z"])
    connection = _connect(world, url)
    _read(world, connection)
    listed = pg_client.get("/me/calendar/connections", headers=_h(world)).json()["connections"][0]
    assert (listed["use_for_busy"], listed["all_day_busy"], listed["tentative_busy"], listed["busy_entries"]) == (True, True, True, 1)
    assert listed["busy_synced_at"] is not None and listed["busy_error"] is None


def test_disconnecting_takes_the_busy_days_with_it(radicale, pg_client, world, plan, monkeypatch):
    from apps.api.tasks import calendar_tasks

    monkeypatch.setattr(calendar_tasks.cleanup_task, "apply_async", lambda *a, **k: None)
    url = radicale.new_calendar()
    radicale.put_event(url, "x", [f"DTSTART:{_d(BASE)}T100000Z", f"DTEND:{_d(BASE)}T110000Z"])
    connection = _connect(world, url)
    _read(world, connection)
    gone = pg_client.delete(f"/me/calendar/connections/{connection.id}", headers=_h(world))
    assert gone.status_code == 204
    world["db"].expire_all()
    assert world["db"].query(ExternalBusy).count() == 0


def test_a_new_connection_reads_busy_days_unless_the_person_says_otherwise(radicale, pg_client, world, monkeypatch):
    from apps.api.tasks import calendar_tasks

    monkeypatch.setattr(calendar_tasks.sync_connection_task, "apply_async", lambda *a, **k: None)
    monkeypatch.setattr(settings, "caldav_allow_private_hosts", True)
    url = radicale.new_calendar(name="Privat")
    made = pg_client.post(
        "/me/calendar/connections/caldav",
        headers=_h(world),
        json={"username": USER, "password": PASSWORD, "calendar_url": url, "name": "Privat"},
    )
    assert made.status_code == 201, made.text
    assert made.json()["use_for_busy"] is True and made.json()["all_day_busy"] is True and made.json()["tentative_busy"] is True


# ─── The background runs open their own sessions ────────────────────────────


def test_the_fifteen_minute_run_reads_every_calendar_that_is_switched_on(radicale, world):
    from apps.api.tasks import calendar_tasks

    url = radicale.new_calendar()
    radicale.put_event(url, "x", [f"DTSTART:{_d(BASE)}T100000Z", f"DTEND:{_d(BASE)}T110000Z"])
    on = _connect(world, url)
    on.use_for_busy = True
    off_url = radicale.new_calendar()
    radicale.put_event(off_url, "y", [f"DTSTART:{_d(BASE + timedelta(days=1))}T100000Z", f"DTEND:{_d(BASE + timedelta(days=1))}T110000Z"])
    off = _connect(world, off_url, account=USER)
    world["db"].commit()

    assert calendar_tasks.busy_run_all.run() == 1
    world["db"].expire_all()
    assert _days(world["db"], on) == {BASE}
    assert _days(world["db"], off) == set()


def test_the_connection_task_reads_busy_days_after_pushing(radicale, world, plan):
    from apps.api.tasks import calendar_tasks

    url = radicale.new_calendar()
    radicale.put_event(url, "x", [f"DTSTART:{_d(BASE + timedelta(days=9))}T100000Z", f"DTEND:{_d(BASE + timedelta(days=9))}T110000Z"])
    connection = _connect(world, url)
    connection.use_for_busy = True
    world["db"].commit()

    result = calendar_tasks.sync_connection_task.run(str(connection.id))

    assert result["found"] is True
    world["db"].expire_all()
    assert len(radicale.events(url)) == 3, "the push ran"
    assert _days(world["db"], connection) == {BASE + timedelta(days=9)}, "and the read ran after it"


def test_the_beat_names_the_fifteen_minute_run():
    from apps.api.tasks.celery_app import celery_app

    entry = celery_app.conf.beat_schedule["calendar-busy-run-all"]
    assert entry["task"] == "calendar_busy.run_all" and entry["schedule"] == 900.0
    assert celery_app.conf.task_routes["calendar_busy.run_all"] == {"queue": "maintenance"}
