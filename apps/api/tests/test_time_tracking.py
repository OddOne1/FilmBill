"""Time tracker (TT1). Real PostgreSQL.

What this file is about, and what it deliberately does not replace:

  * **hours come from the times**, through real requests: a day, an overnight
    shift, a break, and the refusals (same start and end, a break as long as
    the shift) read back from the API and the database.
  * **overtime follows the project's settings**: 8 h, 12 h and all-in are set
    through `PATCH /projects/{id}` and the same entry is read again, so the
    setting is what changes the answer and not the entry.
  * **overtime becomes a DRAFT QUOTE on the stop and nothing else**: the quote
    is read back from the database (type, status, stop, lines, quantities,
    prices); no invoice exists afterwards; offering it twice charges nothing
    twice; discarding the quote releases the hours.
  * **permissions** over the role ladder, and the cross-company 404s in
    `test_company_isolation.py`.
"""

from __future__ import annotations

import uuid
from datetime import date, time
from decimal import Decimal

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.catalog import Item, ItemRate
from apps.api.models.document import Document, DocumentLine
from apps.api.models.project import ProjectBlock
from apps.api.models.time_entry import TimeEntry
from apps.api.services import time_tracking_service as service

from .company_factories import make_crew_assignment, make_item, make_party, make_project_block
from .test_quotes_api import _h, gotenberg_stub, s3, world  # noqa: F401 — fixtures are used by name

JUL = lambda day: date(2026, 7, day)  # noqa: E731


# ─── The world: a project with two stops, a DoP and a gaffer ────────────────


@pytest.fixture
def crew(pg_client, world):
    db, company = world["db"], world["company"]
    project_id = world["project"]["id"]
    stops = {}
    for name in ("Hamburg", "Köln"):
        made = pg_client.post(f"/projects/{project_id}/stops", headers=_h(world), json={"name": name})
        assert made.status_code == 201, made.text
        stops[name] = made.json()["id"]
    project = db.get(__import__("apps.api.models.project", fromlist=["Project"]).Project, uuid.UUID(project_id))
    dop = make_item(db, company, sku="L-DOP", name_de="Kamera", name_en="DoP", kind="labor", bill_rate_day="900.00", cost_rate_day="600.00")
    gaffer = make_item(db, company, sku="L-GAF", name_de="Licht", name_en="Gaffer", kind="labor", bill_rate_day="600.00", cost_rate_day="400.00")
    # The gaffer has an hourly price of their own; the DoP has only a day rate.
    db.add(ItemRate(company_id=company.id, item_id=gaffer.id, rate_type="bill", period_unit="hour", amount=Decimal("80.00"), currency="EUR"))
    db.commit()
    strips = {}
    for name, start in (("Hamburg", JUL(6)), ("Köln", JUL(13))):
        block = make_project_block(db, company, project, start_date=start, end_date=start.replace(day=start.day + 4), label=f"Dreh {name}")
        block.stop_id = uuid.UUID(stops[name])
        strips[name] = block
    db.commit()
    people = {}
    for key, person_name, role, stop in (
        ("anna", "Anna Huber", dop, "Hamburg"), ("ben", "Ben Ohr", gaffer, "Hamburg"), ("cleo", "Cleo Lang", dop, "Köln"),
    ):
        party = make_party(db, company, type="person", name=person_name, is_crew=True)
        block = strips[stop]
        days = [block.start_date.replace(day=block.start_date.day + n) for n in range(5)]
        people[key] = make_crew_assignment(db, company, project, block, party, role=role, dates=days)
    return {"stops": stops, "strips": strips, "people": people, "project_id": project_id, "dop": dop, "gaffer": gaffer}


def _put(client, world, crew, who, day, start, end, brk=None, role="owner", expect=200, **extra):
    body = {"assignment_id": str(crew["people"][who].id), "work_date": day.isoformat(), "start_time": start, "end_time": end, **extra}
    if brk is not None:
        body["break_minutes"] = brk
    response = client.put(f"/projects/{crew['project_id']}/time/entries", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _settings(client, world, crew, **changes):
    response = client.patch(f"/projects/{crew['project_id']}", headers=_h(world), json=changes)
    assert response.status_code == 200, response.text
    return response.json()


def _overtime(client, world, crew, role="owner", expect=200):
    response = client.get(f"/projects/{crew['project_id']}/time/overtime", headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _quote_overtime(client, world, crew, stop, rates, expect=201, role="owner"):
    body = {
        "stop_id": crew["stops"][stop] if stop else None,
        "lines": [{"assignment_id": str(crew["people"][who].id), "hourly_rate": rate} for who, rate in rates.items()],
    }
    response = client.post(f"/projects/{crew['project_id']}/time/overtime/quote", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


# ─── Hours from times ───────────────────────────────────────────────────────


def test_a_day_is_end_minus_start_minus_break_and_overtime_is_what_exceeds_the_base(pg_client, world, crew):
    entry = _put(pg_client, world, crew, "anna", JUL(6), "07:30:00", "19:00:00", brk=60)
    assert entry["worked_minutes"] == 10 * 60 + 30
    assert entry["break_minutes"] == 60
    assert entry["overtime_minutes"] == 30  # the project's base is 10 h until somebody changes it
    assert entry["open_overtime_minutes"] == 30


def test_a_shift_that_ends_after_midnight_counts_through_midnight(pg_client, world, crew):
    entry = _put(pg_client, world, crew, "anna", JUL(6), "22:00:00", "02:00:00", brk=0)
    assert entry["worked_minutes"] == 4 * 60


def test_the_projects_default_break_is_taken_when_none_is_typed_and_a_typed_zero_wins(pg_client, world, crew):
    _settings(pg_client, world, crew, default_break_minutes=45)
    assert _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "18:00:00")["break_minutes"] == 45
    assert _put(pg_client, world, crew, "anna", JUL(7), "08:00:00", "18:00:00", brk=0)["break_minutes"] == 0


def test_retyping_a_day_replaces_it_and_keeps_one_row(pg_client, pg_db, world, crew):
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "18:00:00")
    again = _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "20:00:00")
    assert again["worked_minutes"] == 12 * 60
    pg_db.expire_all()
    assert pg_db.query(TimeEntry).filter(TimeEntry.assignment_id == crew["people"]["anna"].id).count() == 1


@pytest.mark.parametrize(
    "start,end,brk,fragment",
    [
        ("08:00:00", "08:00:00", 0, "same time"),
        ("08:00:00", "12:00:00", 240, "as long as the whole shift"),
        ("08:00:00", "12:00:00", 300, "as long as the whole shift"),
    ],
)
def test_impossible_times_are_refused_with_a_sentence(pg_client, world, crew, start, end, brk, fragment):
    refused = _put(pg_client, world, crew, "anna", JUL(6), start, end, brk=brk, expect=422)
    assert fragment in refused["detail"]


def test_a_day_outside_the_persons_strip_is_refused_and_nothing_is_written(pg_client, pg_db, world, crew):
    refused = _put(pg_client, world, crew, "anna", JUL(20), "08:00:00", "18:00:00", expect=422)
    assert "outside it" in refused["detail"]
    assert pg_db.query(TimeEntry).count() == 0


def test_somebody_who_was_removed_from_the_strip_takes_no_new_hours(pg_client, pg_db, world, crew):
    crew["people"]["anna"].status = "cancelled"
    pg_db.commit()
    refused = _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "18:00:00", expect=422)
    assert "no longer scheduled" in refused["detail"]


def test_an_unknown_assignment_is_a_404(pg_client, world, crew):
    response = pg_client.put(
        f"/projects/{crew['project_id']}/time/entries", headers=_h(world),
        json={"assignment_id": str(uuid.uuid4()), "work_date": "2026-07-06", "start_time": "08:00:00", "end_time": "18:00:00"},
    )
    assert response.status_code == 404


def test_saving_and_clearing_a_day_are_audited_and_an_unchanged_save_is_not(pg_client, pg_db, world, crew):
    entry = _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "18:00:00")
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "18:00:00")  # identical: no second event
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "19:00:00")
    cleared = pg_client.post(f"/projects/{crew['project_id']}/time/entries/{entry['id']}/remove", headers=_h(world))
    assert cleared.status_code == 204
    pg_db.expire_all()
    events = [e.action for e in pg_db.query(AuditEvent).filter(AuditEvent.entity_id == uuid.UUID(entry["id"])).order_by(AuditEvent.created_at)]
    assert events == ["time_entry.saved", "time_entry.saved", "time_entry.removed"]
    assert pg_db.query(TimeEntry).count() == 0


# ─── The project's working hours ────────────────────────────────────────────


def test_the_base_hours_decide_what_overtime_is_and_all_in_has_none(pg_client, world, crew):
    day = ("08:00:00", "20:00:00")  # 12 h
    _put(pg_client, world, crew, "anna", JUL(6), *day, brk=0)

    def overtime():
        rows = pg_client.get(f"/projects/{crew['project_id']}/time/day", headers=_h(world), params={"date": "2026-07-06"}).json()["rows"]
        return next(r for r in rows if r["person"]["name"] == "Anna Huber")["entry"]["overtime_minutes"]

    assert overtime() == 120  # 10 h base
    assert _settings(pg_client, world, crew, base_hours="8")["base_hours"] == "8.00"
    assert overtime() == 240
    _settings(pg_client, world, crew, base_hours="12")
    assert overtime() == 0
    _settings(pg_client, world, crew, base_hours="8", overtime_all_in=True)
    assert overtime() == 0  # all-in: the hours are still counted, none of them is overtime
    rows = pg_client.get(f"/projects/{crew['project_id']}/time/summary", headers=_h(world)).json()
    assert rows["overtime_all_in"] is True
    assert rows["rows"][0]["worked_minutes"] == 720 and rows["rows"][0]["overtime_minutes"] == 0


def test_settings_are_validated_and_audited(pg_client, pg_db, world, crew):
    for bad in ({"base_hours": "0"}, {"base_hours": "25"}, {"overtime_factor": "0.5"}, {"default_break_minutes": -5}):
        assert pg_client.patch(f"/projects/{crew['project_id']}", headers=_h(world), json=bad).status_code == 422, bad
    _settings(pg_client, world, crew, base_hours="8", overtime_factor="2")
    pg_db.expire_all()
    event = pg_db.query(AuditEvent).filter(AuditEvent.action == "project.updated", AuditEvent.entity_id == uuid.UUID(crew["project_id"])).order_by(AuditEvent.created_at.desc()).first()
    changed = event.changes
    assert "base_hours" in str(changed) and "overtime_factor" in str(changed)


# ─── The day and the summary ────────────────────────────────────────────────


def test_the_day_lists_everybody_planned_with_planned_times_and_the_stop_they_belong_to(pg_client, pg_db, world, crew):
    block = crew["strips"]["Hamburg"]
    block.default_call_time, block.default_wrap_time = time(7, 0), time(18, 0)
    pg_db.commit()
    _put(pg_client, world, crew, "anna", JUL(6), "07:00:00", "18:00:00", brk=60)
    day = pg_client.get(f"/projects/{crew['project_id']}/time/day", headers=_h(world), params={"date": "2026-07-06"}).json()
    names = [r["person"]["name"] for r in day["rows"]]
    assert names == ["Anna Huber", "Ben Ohr"]  # Cleo works in Köln the week after
    anna, ben = day["rows"]
    assert anna["entry"]["worked_minutes"] == 600 and ben["entry"] is None
    assert ben["planned_call"].startswith("07:00") and ben["planned_wrap"].startswith("18:00")
    assert anna["person"]["stop_name"] == "Hamburg" and anna["person"]["role_name"] == "Kamera"  # the company's own item name (its default language is German)


def test_the_summary_adds_up_a_range_per_person_and_checks_the_range(pg_client, world, crew):
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "20:00:00", brk=0)  # 12 h
    _put(pg_client, world, crew, "anna", JUL(7), "08:00:00", "17:00:00", brk=0)  # 9 h
    _put(pg_client, world, crew, "ben", JUL(7), "08:00:00", "19:00:00", brk=0)  # 11 h
    url = f"/projects/{crew['project_id']}/time/summary"
    rows = {r["person"]["name"]: r for r in pg_client.get(url, headers=_h(world)).json()["rows"]}
    assert (rows["Anna Huber"]["days"], rows["Anna Huber"]["worked_minutes"], rows["Anna Huber"]["overtime_minutes"]) == (2, 21 * 60, 120)
    assert (rows["Ben Ohr"]["worked_minutes"], rows["Ben Ohr"]["overtime_minutes"]) == (660, 60)
    only_day_two = pg_client.get(url, headers=_h(world), params={"from": "2026-07-07", "to": "2026-07-07"}).json()["rows"]
    assert {r["person"]["name"]: r["worked_minutes"] for r in only_day_two} == {"Anna Huber": 540, "Ben Ohr": 660}
    assert pg_client.get(url, headers=_h(world), params={"from": "2026-07-08", "to": "2026-07-07"}).status_code == 422
    assert pg_client.get(url, headers=_h(world), params={"from": "2020-01-01", "to": "2026-07-07"}).status_code == 422


# ─── Overtime becomes a draft quote on the stop ─────────────────────────────


def _book_overtime(pg_client, world, crew):
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "20:30:00", brk=0)   # 12.5 h: 2.5 h over
    _put(pg_client, world, crew, "anna", JUL(7), "08:00:00", "19:00:00", brk=0)   # 11 h: 1 h over
    _put(pg_client, world, crew, "ben", JUL(6), "08:00:00", "18:00:00", brk=0)    # 10 h: none
    _put(pg_client, world, crew, "cleo", JUL(13), "08:00:00", "21:00:00", brk=0)  # Köln, 13 h: 3 h over


def test_open_overtime_is_grouped_by_stop_with_suggested_rates(pg_client, world, crew):
    _book_overtime(pg_client, world, crew)
    groups = {g["stop_name"]: g for g in _overtime(pg_client, world, crew)["groups"]}
    assert set(groups) == {"Hamburg", "Köln"}
    anna = groups["Hamburg"]["people"][0]
    assert anna["person"]["name"] == "Anna Huber" and anna["minutes"] == 210
    assert [d["minutes"] for d in anna["days"]] == [150, 60]
    # No hourly price on the DoP: day price 900 / 10 h x 1.5 = 135.00.
    assert (anna["hourly_rate"], anna["rate_source"]) == ("135.00", "day")
    assert len(groups["Hamburg"]["people"]) == 1  # Ben worked no overtime
    assert groups["Hamburg"]["customer_name"] == "ORF Enterprise"
    _settings(pg_client, world, crew, base_hours="8", overtime_factor="2")
    anna = {g["stop_name"]: g for g in _overtime(pg_client, world, crew)["groups"]}["Hamburg"]["people"][0]
    assert anna["hourly_rate"] == "225.00"  # 900 / 8 x 2


def test_a_roles_own_hourly_price_beats_the_derived_one(pg_client, world, crew):
    _put(pg_client, world, crew, "ben", JUL(6), "08:00:00", "19:00:00", brk=0)
    ben = _overtime(pg_client, world, crew)["groups"][0]["people"][0]
    assert (ben["hourly_rate"], ben["rate_source"]) == ("80.00", "hour")


def test_the_overtime_quote_is_a_draft_on_the_stop_with_one_priced_line_per_person(pg_client, pg_db, world, crew):
    _book_overtime(pg_client, world, crew)
    made = _quote_overtime(pg_client, world, crew, "Hamburg", {"anna": "135.00"})
    pg_db.expire_all()
    quote = pg_db.get(Document, uuid.UUID(made["quote_id"]))
    assert (quote.type, quote.status, str(quote.stop_id), str(quote.project_id)) == ("quote", "draft", crew["stops"]["Hamburg"], crew["project_id"])
    assert quote.number is None  # a draft takes no number
    assert quote.party_id == world["orf"].id
    lines = pg_db.query(DocumentLine).filter(DocumentLine.document_id == quote.id, DocumentLine.is_active.is_(True)).all()
    assert len(lines) == 1
    line = lines[0]
    assert (line.quantity, line.period_unit, line.period_value, line.unit_price, line.kind) == (Decimal("3.5000"), "hour", Decimal("1.0000"), Decimal("135.0000"), "labor")
    assert "Anna Huber" in line.name
    assert "2:30 h" in line.description and "1:00 h" in line.description
    assert made["people"] == 1 and made["minutes"] == 210
    # Nothing but a quote came out of it.
    assert pg_db.query(Document).filter(Document.type != "quote").count() == 0


def test_the_same_overtime_is_never_quoted_twice_and_a_new_hour_is(pg_client, world, crew):
    _book_overtime(pg_client, world, crew)
    _quote_overtime(pg_client, world, crew, "Hamburg", {"anna": "135.00"})
    groups = {g["stop_name"] for g in _overtime(pg_client, world, crew)["groups"]}
    assert groups == {"Köln"}  # Hamburg's overtime is in the draft
    refused = _quote_overtime(pg_client, world, crew, "Hamburg", {"anna": "135.00"}, expect=422)
    assert "no unquoted overtime" in refused["detail"]
    # Anna stays an hour longer on the 7th: only that hour is open.
    _put(pg_client, world, crew, "anna", JUL(7), "08:00:00", "20:00:00", brk=0)
    anna = {g["stop_name"]: g for g in _overtime(pg_client, world, crew)["groups"]}["Hamburg"]["people"][0]
    assert anna["minutes"] == 60 and [d["date"] for d in anna["days"]] == ["2026-07-07"]


def test_discarding_the_quote_releases_its_hours(pg_client, pg_db, world, crew):
    _book_overtime(pg_client, world, crew)
    made = _quote_overtime(pg_client, world, crew, "Hamburg", {"anna": "135.00"})
    discarded = pg_client.post(f"/quotes/{made['quote_id']}/discard", headers=_h(world))
    assert discarded.status_code in (200, 204), discarded.text
    anna = {g["stop_name"]: g for g in _overtime(pg_client, world, crew)["groups"]}["Hamburg"]["people"][0]
    assert anna["minutes"] == 210


def test_a_day_whose_overtime_is_in_a_quote_cannot_be_cleared(pg_client, world, crew):
    _book_overtime(pg_client, world, crew)
    entry = _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "20:30:00", brk=0)
    _quote_overtime(pg_client, world, crew, "Hamburg", {"anna": "135.00"})
    refused = pg_client.post(f"/projects/{crew['project_id']}/time/entries/{entry['id']}/remove", headers=_h(world))
    assert refused.status_code == 409
    assert "already in the draft quote" in refused.json()["detail"]


def test_only_the_chosen_people_and_only_their_stop_go_into_the_quote(pg_client, pg_db, world, crew):
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "19:00:00", brk=0)
    _put(pg_client, world, crew, "ben", JUL(6), "08:00:00", "19:00:00", brk=0)
    _put(pg_client, world, crew, "cleo", JUL(13), "08:00:00", "19:00:00", brk=0)
    _quote_overtime(pg_client, world, crew, "Hamburg", {"ben": "80.00"})
    left = {g["stop_name"]: [p["person"]["name"] for p in g["people"]] for g in _overtime(pg_client, world, crew)["groups"]}
    assert left == {"Hamburg": ["Anna Huber"], "Köln": ["Cleo Lang"]}


def test_a_project_without_a_customer_cannot_be_quoted_and_nothing_is_changed(pg_client, pg_db, world, crew):
    from apps.api.models.project import Project

    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "19:00:00", brk=0)
    project = pg_db.get(Project, uuid.UUID(crew["project_id"]))
    project.client_party_id = None
    pg_db.commit()
    refused = _quote_overtime(pg_client, world, crew, "Hamburg", {"anna": "135.00"}, expect=422)
    assert "no customer" in refused["detail"]
    pg_db.expire_all()
    assert pg_db.query(Document).count() == 0
    assert pg_db.query(TimeEntry).filter(TimeEntry.quote_id.isnot(None)).count() == 0


def test_a_stop_customer_of_its_own_is_the_one_quoted(pg_client, pg_db, world, crew):
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "19:00:00", brk=0)
    patched = pg_client.patch(
        f"/projects/{crew['project_id']}/stops/{crew['stops']['Hamburg']}", headers=_h(world),
        json={"client_party_id": str(world["berlin"].id)},
    )
    assert patched.status_code == 200, patched.text
    group = _overtime(pg_client, world, crew)["groups"][0]
    assert group["customer_name"] == "Berlin Film GmbH"
    made = _quote_overtime(pg_client, world, crew, "Hamburg", {"anna": "135.00"})
    pg_db.expire_all()
    assert pg_db.get(Document, uuid.UUID(made["quote_id"])).party_id == world["berlin"].id


# ─── Permissions ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("role,can_read,can_write", [
    ("owner", True, True), ("admin", True, True), ("producer", True, True), ("staff", False, False),
])
def test_who_may_read_and_who_may_write_hours(pg_client, world, crew, role, can_read, can_write):
    day = pg_client.get(f"/projects/{crew['project_id']}/time/day", headers=_h(world, role), params={"date": "2026-07-06"})
    assert day.status_code == (200 if can_read else 404), day.text
    body = {"assignment_id": str(crew["people"]["anna"].id), "work_date": "2026-07-06", "start_time": "08:00:00", "end_time": "18:00:00"}
    written = pg_client.put(f"/projects/{crew['project_id']}/time/entries", headers=_h(world, role), json=body)
    assert written.status_code == (200 if can_write else 404), written.text


def test_overtime_prices_are_not_shown_to_staff(pg_client, world, crew):
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "19:00:00", brk=0)
    _overtime(pg_client, world, crew, role="staff", expect=404)
    _quote_overtime(pg_client, world, crew, "Hamburg", {"anna": "135.00"}, expect=404, role="staff")
