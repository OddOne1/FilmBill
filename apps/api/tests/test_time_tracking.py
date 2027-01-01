"""Time tracker (TT1). Real PostgreSQL.

What this file is about, and what it deliberately does not replace:

  * **hours come from the times**, through real requests: a day, an overnight
    shift, a break, and the refusals (same start and end, a break as long as
    the shift) read back from the API and the database.
  * **overtime follows the project's settings**: 8 h, 12 h and all-in are set
    through `PATCH /projects/{id}` and the same entry is read again, so the
    setting is what changes the answer and not the entry.
  * **overtime is calculated on a sheet (TT2) and charged only after approval**:
    the sheet, its lines, its charges and the invoice lines are read back from
    the database; the law comes from the rules file of the company's country;
    nothing reaches an invoice before the sheet is approved, and the same day
    is never on two sheets.
  * **permissions** over the role ladder, and the cross-company 404s in
    `test_company_isolation.py`.
"""

from __future__ import annotations

import uuid
from datetime import date, time
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from apps.api.models.audit import AuditEvent
from apps.api.models.catalog import Item, ItemRate
from apps.api.models.document import Document, DocumentLine
from apps.api.models.overtime_sheet import OvertimeSheet, OvertimeSheetLine
from apps.api.models.project import Project, ProjectBlock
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


def _sheet_url(crew, sheet=None, tail=""):
    base = f"/projects/{crew['project_id']}/time/overtime/sheets"
    return base + (f"/{sheet}" if sheet else "") + tail


def _make_sheet(client, world, crew, stop="Hamburg", expect=201, role="owner"):
    body = {"stop_id": crew["stops"][stop] if stop else None}
    response = client.post(_sheet_url(crew), headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _rate(client, world, crew, sheet, who, rate, expect=200, role="owner"):
    response = client.put(
        _sheet_url(crew, sheet["id"], "/rate"), headers=_h(world, role),
        json={"assignment_id": str(crew["people"][who].id), "hourly_rate": rate},
    )
    assert response.status_code == expect, response.text
    return response.json()


def _act(client, world, crew, sheet, action, expect=200, role="owner", **body):
    response = client.post(_sheet_url(crew, sheet["id"], f"/{action}"), headers=_h(world, role), json=body or None)
    assert response.status_code == expect, response.text
    return response.json() if response.content else None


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


# ─── The overtime rules are data ────────────────────────────────────────────


def test_the_rules_come_from_the_file_of_the_companys_country_and_easter_moves_the_holidays():
    from apps.api.services import overtime_rules as rules

    at, de = rules.rules_for_country("AT"), rules.rules_for_country("de")
    assert (at.pack, de.pack) == ("at", "de") and rules.rules_for_country("FR") is None and rules.rules_for_country(None) is None
    assert rules.easter(2026) == date(2026, 4, 5) and rules.easter(2027) == date(2027, 3, 28)
    # Easter Monday is a holiday in both; Good Friday only in Germany; 26 October only in Austria.
    assert rules.day_kind(at, date(2026, 4, 6)) == rules.day_kind(de, date(2026, 4, 6)) == "holiday"
    assert (rules.day_kind(at, date(2026, 4, 3)), rules.day_kind(de, date(2026, 4, 3))) == ("weekday", "holiday")
    assert (rules.day_kind(at, date(2026, 10, 26)), rules.day_kind(de, date(2026, 10, 26))) == ("holiday", "weekday")
    assert rules.day_kind(at, date(2026, 7, 12)) == "rest_day" and rules.day_kind(at, date(2026, 7, 13)) == "weekday"


def _charged(pack, start, end, *, day=date(2026, 7, 13), base=8, brk=0, factor="1", **switch):
    """(day kind, [(what, percent, minutes)]) for one shift; 2026-07-13 is a Monday."""
    from apps.api.services import overtime_rules as rules

    first, last = time.fromisoformat(start), time.fromisoformat(end)
    worked = service.worked_minutes(first, last, brk)
    kind, found = rules.charge_portions(
        rules.rules_for_country(pack), day, start=first, end=last, worked_minutes=worked, base_minutes=base * 60,
        overtime_minutes=max(0, worked - base * 60), agreed_factor=Decimal(factor), **switch,
    )
    return kind, [(what, int(percent), minutes) for what, percent, minutes in found]


def _portions(pack, start, end, **more):
    """Only the overtime part."""
    kind, found = _charged(pack, start, end, **more)
    return kind, [(percent, minutes) for what, percent, minutes in found if what == "overtime"]


def test_the_first_two_overtime_hours_are_50_percent_and_the_rest_100():
    assert _portions("AT", "08:00", "18:00") == ("weekday", [(50, 120)])
    assert _portions("AT", "08:00", "18:01") == ("weekday", [(50, 120), (100, 1)])
    assert _portions("AT", "08:00", "20:30") == ("weekday", [(50, 120), (100, 150)])
    # The break is not worked time: the steps move with it.
    assert _portions("AT", "08:00", "19:00", brk=30) == ("weekday", [(50, 120), (100, 30)])


def test_the_two_hours_count_from_the_projects_daily_hours():
    assert _portions("AT", "08:00", "20:00", base=10) == ("weekday", [(50, 120)])            # hours 11 and 12
    assert _portions("AT", "08:00", "21:00", base=10) == ("weekday", [(50, 120), (100, 60)])


def test_overtime_already_offered_on_an_old_quote_has_used_up_the_first_step():
    from apps.api.services import overtime_rules as rules

    # 11 h on an 8 h day, the first 2.5 h already quoted: the open half hour is the third hour.
    assert rules.charge_portions(
        rules.rules_for_country("AT"), date(2026, 7, 13), start=time(8), end=time(19), worked_minutes=660,
        base_minutes=480, overtime_minutes=30, agreed_factor=Decimal(1),
    ) == ("weekday", [("overtime", Decimal(100), 30)])


@pytest.mark.parametrize("start,end,expected", [
    ("13:00", "22:00", [(50, 60)]),                   # ends where the night starts
    ("13:00", "22:30", [(50, 60), (100, 30)]),        # the second overtime hour runs into the night
    ("20:00", "05:00", [(100, 60)]),                  # after midnight, still night
    ("21:00", "07:00", [(50, 60), (100, 60)]),        # overtime 05:00-07:00: night until 06:00, then the first step
])
def test_overtime_at_night_is_100_percent(start, end, expected):
    assert _portions("AT", start, end) == ("weekday", sorted(expected))


def test_the_surcharge_is_the_larger_of_the_law_and_the_agreed_factor():
    sunday = date(2026, 7, 12)
    assert _portions("AT", "08:00", "19:00", factor="1.75") == ("weekday", [(75, 120), (100, 60)])  # the contract pays more at first
    assert _portions("AT", "08:00", "19:00", factor="2.5") == ("weekday", [(150, 180)])
    assert _portions("AT", "08:00", "18:00", day=sunday) == ("rest_day", [(100, 120)])           # the rest day pays more
    assert _portions("DE", "14:00", "00:00") == ("weekday", [(0, 120)])                          # no statutory surcharge, no night rule
    assert _portions("DE", "08:00", "19:00", factor="1.5") == ("weekday", [(50, 180)])


SAT, SUN, TUE = date(2026, 7, 11), date(2026, 7, 12), date(2026, 7, 14)


def test_saturday_is_100_percent_from_the_5th_hour_and_from_15_at_the_latest():
    # 08:00-19:00 on an 8 h day: normal hours from the 5th one (12:00-16:00), all overtime.
    assert _charged("AT", "08:00", "19:00", day=SAT) == ("saturday", [("overtime", 100, 180), ("saturday", 100, 240)])
    # 14:00-19:00 is only 5 hours, but everything from 15:00 counts.
    assert _charged("AT", "14:00", "19:00", day=SAT) == ("saturday", [("saturday", 100, 240)])
    assert _charged("AT", "08:00", "19:00", day=SAT, weekend=False) == ("saturday", [("overtime", 50, 120), ("overtime", 100, 60)])


def test_sunday_and_holiday_add_a_surcharge_on_the_whole_day_beside_the_overtime():
    assert _charged("AT", "08:00", "18:00", day=SUN) == ("rest_day", [("day", 100, 480), ("overtime", 100, 120)])
    assert _charged("AT", "09:00", "12:00", day=date(2026, 10, 26)) == ("holiday", [("day", 100, 480)])  # three hours, the whole day
    assert _charged("AT", "08:00", "18:00", day=SUN, weekend=False) == ("rest_day", [("overtime", 50, 120)])
    assert _charged("DE", "08:00", "16:00", day=SUN) == ("rest_day", [])


def test_night_hours_inside_the_normal_day_are_50_percent_and_100_in_a_weekend_night():
    assert _charged("AT", "18:00", "02:00", day=TUE) == ("weekday", [("night", 50, 240)])
    assert _charged("AT", "18:00", "02:00", day=TUE, night=False) == ("weekday", [])
    # Monday 04:00 still belongs to Sunday's night; Tuesday 04:00 after the holiday to the holiday's.
    assert _charged("AT", "04:00", "10:00", day=date(2026, 7, 13)) == ("weekday", [("night", 100, 120)])
    assert _charged("AT", "04:00", "10:00", day=date(2026, 10, 27)) == ("weekday", [("night", 100, 120)])
    assert _charged("AT", "04:00", "10:00", day=TUE) == ("weekday", [("night", 50, 120)])
    # Saturday into Sunday: 20:00-22:00 is Saturday, 22:00-04:00 a weekend night.
    assert _charged("AT", "20:00", "04:00", day=SAT) == ("saturday", [("night", 100, 360), ("saturday", 100, 120)])


def test_an_all_in_project_still_surcharges_every_night_hour_when_night_is_switched_on():
    assert _charged("AT", "18:00", "06:00", day=TUE, overtime=False) == ("weekday", [("night", 50, 480)])


def test_a_rules_file_with_half_a_night_rule_is_refused(tmp_path):
    from apps.api.services import overtime_rules as rules

    broken = tmp_path / "xx.yaml"
    broken.write_text((rules.DIRECTORY / "de.yaml").read_text() + 'night_start: "22:00"\n')
    with pytest.raises(rules.RulesError, match="belong together"):
        rules._load(broken)


# ─── The overtime sheet ─────────────────────────────────────────────────────


def _book_overtime(pg_client, world, crew):
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "20:30:00", brk=0)   # Monday, 12.5 h: 2.5 h over
    _put(pg_client, world, crew, "anna", JUL(7), "08:00:00", "19:00:00", brk=0)   # 11 h: 1 h over
    _put(pg_client, world, crew, "ben", JUL(6), "08:00:00", "18:00:00", brk=0)    # 10 h: none
    _put(pg_client, world, crew, "cleo", JUL(13), "08:00:00", "21:00:00", brk=0)  # Köln, 13 h: 3 h over


def test_open_overtime_is_grouped_by_stop_and_names_the_law_that_applies(pg_client, world, crew):
    _book_overtime(pg_client, world, crew)
    data = _overtime(pg_client, world, crew)
    assert data["blocked_reason"] is None and data["sheets"] == []
    groups = {g["stop_name"]: g for g in data["groups"]}
    assert (groups["Hamburg"]["people"], groups["Hamburg"]["days"], groups["Hamburg"]["minutes"]) == (1, 2, 210)
    assert (groups["Köln"]["people"], groups["Köln"]["days"], groups["Köln"]["minutes"]) == (1, 1, 180)
    # The company sits in Austria.
    assert (data["rules"]["pack"], data["rules"]["overtime_surcharge_percent"], data["rules"]["max_daily_minutes"]) == ("at", "50.00", 720)
    assert data["rules"]["confirmed"] is False  # the numbers are still unconfirmed, and the screen says so


def test_a_sheet_has_one_line_per_person_and_day_with_the_law_the_suggested_price_and_the_limit(pg_client, pg_db, world, crew):
    _book_overtime(pg_client, world, crew)
    _put(pg_client, world, crew, "ben", JUL(7), "06:00:00", "20:00:00", brk=0)  # 14 h: over the daily limit of 12 h
    sheet = _make_sheet(pg_client, world, crew)
    assert (sheet["status"], sheet["stop_name"], sheet["rules"]["pack"], sheet["currency"]) == ("draft", "Hamburg", "at", "EUR")
    # Both prices are suggestions until somebody types another. Anna: 3 h x 135.00 + 0.5 h x 180.00;
    # Ben (80.00 an hour): 2 h x 120.00 + 2 h x 160.00.
    assert sheet["total"] == "1055.00"
    rows = {(l["person_name"], l["work_date"], l["surcharge_percent"]): l for l in sheet["lines"]}
    # A day that crosses the first 2 overtime hours has one line per surcharge.
    assert {key: l["overtime_minutes"] for key, l in rows.items()} == {
        ("Anna Huber", "2026-07-06", "50.00"): 120, ("Anna Huber", "2026-07-06", "100.00"): 30,
        ("Anna Huber", "2026-07-07", "50.00"): 60,
        ("Ben Ohr", "2026-07-07", "50.00"): 120, ("Ben Ohr", "2026-07-07", "100.00"): 120,
    }
    anna = rows[("Anna Huber", "2026-07-06", "50.00")]
    assert (anna["worked_minutes"], anna["day_kind"], anna["over_limit"]) == (750, "weekday", True)  # 12.5 h is over the 12 h limit
    assert rows[("Anna Huber", "2026-07-06", "100.00")]["over_limit"] is True
    # The DoP has only a day rate: 900 / 10 h = 90.00 an hour; the gaffer's own hourly price is 80.00. The surcharge is on top.
    assert (anna["hourly_rate"], anna["rate_source"], anna["unit_price"]) == ("90.00", "day", "135.00")
    assert rows[("Anna Huber", "2026-07-07", "50.00")]["over_limit"] is False  # 11 h is inside it
    ben = rows[("Ben Ohr", "2026-07-07", "100.00")]
    assert (ben["hourly_rate"], ben["rate_source"], ben["over_limit"], ben["unit_price"]) == ("80.00", "hour", True, "160.00")
    # Köln is another sheet; the same days cannot be on a second Hamburg sheet.
    assert _make_sheet(pg_client, world, crew, expect=422)["detail"].startswith("There is nothing left to charge")
    assert len(_make_sheet(pg_client, world, crew, stop="Köln")["lines"]) == 2  # Cleo: 2 h + 1 h
    assert len(_overtime(pg_client, world, crew)["sheets"]) == 2 and _overtime(pg_client, world, crew)["groups"] == []


def test_the_database_refuses_a_second_line_for_the_same_day_and_surcharge(pg_client, pg_db, world, crew):
    _book_overtime(pg_client, world, crew)
    _make_sheet(pg_client, world, crew)
    taken = pg_db.query(OvertimeSheetLine).filter(OvertimeSheetLine.surcharge_percent == Decimal("100")).one()
    copy = {c.name: getattr(taken, c.name) for c in OvertimeSheetLine.__table__.columns if c.name != "id"}
    pg_db.add(OvertimeSheetLine(**copy))
    with pytest.raises(IntegrityError, match="uq_overtime_sheet_lines_entry_kind"):
        pg_db.flush()
    pg_db.rollback()


def test_the_charges_are_hours_times_price_times_one_plus_the_surcharge_and_add_up(pg_client, world, crew):
    _book_overtime(pg_client, world, crew)
    sheet = _make_sheet(pg_client, world, crew)
    sheet = _rate(pg_client, world, crew, sheet, "anna", "100.00")
    # 3 h x (100.00 x 1.5) + 0.5 h x (100.00 x 2.0), as one invoice line per surcharge.
    assert [(c["person_name"], c["minutes"], c["unit_price"], c["amount"]) for c in sheet["charges"]] == [
        ("Anna Huber", 180, "150.00", "450.00"), ("Anna Huber", 30, "200.00", "100.00"),
    ]
    assert sheet["total"] == "550.00"
    left_out = next(l for l in sheet["lines"] if l["work_date"] == "2026-07-07")
    sheet = pg_client.put(_sheet_url(crew, sheet["id"], f"/lines/{left_out['id']}"), headers=_h(world), json={"included": False}).json()
    assert sheet["total"] == "400.00" and sheet["charges"][0]["minutes"] == 120  # 2 h x 150.00 + 0.5 h x 200.00


def test_a_sunday_and_a_holiday_carry_the_rest_day_surcharge_and_the_agreed_factor_can_pay_more(pg_client, pg_db, world, crew):
    sunday = make_project_block(pg_db, world["company"], pg_db.get(__import__("apps.api.models.project", fromlist=["Project"]).Project, uuid.UUID(crew["project_id"])), start_date=JUL(12), end_date=JUL(12), label="Sonntag")
    party = make_party(pg_db, world["company"], type="person", name="Dora Sonntag", is_crew=True)
    crew["people"]["dora"] = make_crew_assignment(pg_db, world["company"], pg_db.get(__import__("apps.api.models.project", fromlist=["Project"]).Project, uuid.UUID(crew["project_id"])), sunday, party, role=crew["dop"], dates=[JUL(12)])
    _put(pg_client, world, crew, "dora", JUL(12), "08:00:00", "19:00:00", brk=0)  # Sunday, 1 h over
    sheet = _make_sheet(pg_client, world, crew, stop=None)
    line = sheet["lines"][0]
    assert (line["day_kind"], line["surcharge_percent"]) == ("rest_day", "100.00")
    assert _rate(pg_client, world, crew, sheet, "dora", "90.00")["charges"][0]["unit_price"] == "180.00"  # 90.00 x 2.0


def _strip(pg_db, world, crew, who, name, day):
    """One more person, booked for one day on a strip without a stop."""
    project = pg_db.get(Project, uuid.UUID(crew["project_id"]))
    block = make_project_block(pg_db, world["company"], project, start_date=day, end_date=day, label=f"{who} {day.isoformat()}")
    party = make_party(pg_db, world["company"], type="person", name=name, is_crew=True)
    crew["people"][who] = make_crew_assignment(pg_db, world["company"], project, block, party, role=crew["dop"], dates=[day])


def _sunday_and_saturday(pg_client, pg_db, world, crew):
    _strip(pg_db, world, crew, "sam", "Sam Tag", JUL(11))
    _strip(pg_db, world, crew, "dora", "Dora Sonntag", JUL(12))
    _put(pg_client, world, crew, "sam", JUL(11), "08:00:00", "19:00:00", brk=0)   # Saturday, 10 h day: 1 h over
    _put(pg_client, world, crew, "dora", JUL(12), "08:00:00", "14:00:00", brk=0)  # Sunday, 6 h, nothing over
    return _make_sheet(pg_client, world, crew, stop=None)


def test_a_weekend_sheet_charges_surcharges_beside_overtime_and_carries_them_onto_the_invoice(pg_client, pg_db, world, crew):
    sheet = _sunday_and_saturday(pg_client, pg_db, world, crew)
    # The DoP: 900.00 a day, 90.00 an hour on a 10 h project day.
    assert [(c["person_name"], c["kind"], c["quantity"], c["unit_price"], c["amount"]) for c in sheet["charges"]] == [
        ("Dora Sonntag", "day", "1", "900.00", "900.00"),       # +100 % on the day rate
        ("Sam Tag", "overtime", "1.0000", "180.00", "180.00"),  # Saturday overtime +100 %
        ("Sam Tag", "saturday", "6.0000", "90.00", "540.00"),   # the surcharge alone, 5th to 10th hour
    ]
    assert sheet["total"] == "1620.00"
    _act(pg_client, world, crew, sheet, "approve")
    invoice = _draft_invoice(pg_client, world)
    done = _to_invoice(pg_client, world, crew, sheet, invoice)
    assert done["lines"] == 3
    pg_db.expire_all()
    lines = pg_db.query(DocumentLine).filter(DocumentLine.document_id == uuid.UUID(invoice["id"]), DocumentLine.is_active.is_(True)).all()
    by_name = {l.name: (l.quantity, l.period_unit, l.unit_price) for l in lines}
    assert by_name["Sunday/holiday surcharge Dora Sonntag"] == (Decimal("1.0000"), "day", Decimal("900.0000"))
    assert by_name["Saturday surcharge Sam Tag"] == (Decimal("6.0000"), "hour", Decimal("90.0000"))
    assert "Overtime Sam Tag" in by_name
    assert Decimal(pg_client.get(f"/invoices/{invoice['id']}", headers=_h(world)).json()["totals"]["net"]) == Decimal("1620.00")


def test_the_day_price_is_typed_apart_from_the_hourly_price(pg_client, pg_db, world, crew):
    sheet = _sunday_and_saturday(pg_client, pg_db, world, crew)
    url = _sheet_url(crew, sheet["id"], "/rate")
    body = {"assignment_id": str(crew["people"]["dora"].id), "hourly_rate": "1000.00", "per": "day"}
    changed = pg_client.put(url, headers=_h(world), json=body).json()
    assert [c["amount"] for c in changed["charges"] if c["kind"] == "day"] == ["1000.00"]
    assert pg_client.put(url, headers=_h(world), json={**body, "per": "hour"}).status_code == 404  # no hourly line
    assert _rate(pg_client, world, crew, changed, "sam", "100.00")["total"] == "1800.00"  # 1000 + 200 + 600


def test_a_short_engagement_takes_the_weekend_surcharges_off_and_can_be_put_back(pg_client, pg_db, world, crew):
    sheet = _sunday_and_saturday(pg_client, pg_db, world, crew)
    url = _sheet_url(crew, sheet["id"], "/exception")

    def switch(who, on):
        response = pg_client.put(url, headers=_h(world), json={"assignment_id": str(crew["people"][who].id), "short_engagement": on})
        assert response.status_code == 200, response.text
        return response.json()

    off = switch("sam", True)
    # The overtime stays, at the ordinary first step; the Saturday surcharge is left out.
    assert [(c["kind"], c["surcharge_percent"], c["amount"]) for c in off["charges"] if c["person_name"] == "Sam Tag"] == [
        ("overtime", "50.00", "135.00")
    ]
    off = switch("dora", True)
    assert off["total"] == "135.00" and all(l["exception"] for l in off["lines"])
    # Nothing of these days is offered to a second sheet while they are switched off.
    assert _make_sheet(pg_client, world, crew, stop=None, expect=422)
    back = (switch("sam", False), switch("dora", False))[1]
    assert back["total"] == "1620.00" and not any(l["exception"] for l in back["lines"])
    assert pg_db.query(AuditEvent).filter(AuditEvent.action == "overtime_sheet.exception_changed").count() == 4
    _act(pg_client, world, crew, back, "approve")
    locked = pg_client.put(url, headers=_h(world), json={"assignment_id": str(crew["people"]["sam"].id), "short_engagement": True})
    assert locked.status_code == 409


def test_each_surcharge_is_switched_per_project_and_all_in_switches_all_three_off(pg_client, pg_db, world, crew):
    _put(pg_client, world, crew, "anna", JUL(6), "16:00:00", "23:00:00", brk=0)  # Monday, 7 h, one of them at night
    assert _overtime(pg_client, world, crew)["groups"][0]["surcharge_days"] == 1
    assert _settings(pg_client, world, crew, charge_night=False)["charge_weekend"] is True
    assert _overtime(pg_client, world, crew)["groups"] == []
    allin = _settings(pg_client, world, crew, overtime_all_in=True)
    assert (allin["charge_night"], allin["charge_weekend"]) == (False, False)
    # Night alone can be switched back on while the project stays all-in.
    assert _settings(pg_client, world, crew, charge_night=True)["overtime_all_in"] is True
    sheet = _make_sheet(pg_client, world, crew)
    assert [(c["kind"], c["amount"]) for c in sheet["charges"]] == [("night", "45.00")]  # 1 h x 90.00 x 50 %
    left = _settings(pg_client, world, crew, overtime_all_in=False)
    assert (left["charge_night"], left["charge_weekend"]) == (True, True)


def test_in_germany_the_law_adds_no_surcharge_so_only_the_agreed_factor_counts(pg_client, pg_db, world, crew):
    world["company"].address_country = "DE"
    pg_db.commit()
    _settings(pg_client, world, crew, overtime_factor="1")
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "19:00:00", brk=0)
    sheet = _make_sheet(pg_client, world, crew)
    assert (sheet["rules"]["pack"], sheet["lines"][0]["surcharge_percent"], sheet["lines"][0]["unit_price"]) == ("de", "0.00", "90.00")
    # An 11 h day is inside Germany's 10 h limit? No: 11 h > 10 h, so it is flagged.
    assert sheet["lines"][0]["over_limit"] is True


def test_no_country_or_a_country_without_rules_gives_a_sentence_and_no_sheet(pg_client, pg_db, world, crew):
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "19:00:00", brk=0)
    for country, fragment in ((None, "no country yet"), ("FR", "no overtime rules for your company's country (FR)")):
        world["company"].address_country = country
        pg_db.commit()
        data = _overtime(pg_client, world, crew)
        assert fragment in data["blocked_reason"] and data["groups"] == [] and data["rules"] is None
        assert fragment in _make_sheet(pg_client, world, crew, expect=422)["detail"]
    assert pg_db.query(OvertimeSheet).count() == 0


def test_all_in_and_time_tracking_off_make_no_sheet_and_tracking_off_takes_no_hours(pg_client, pg_db, world, crew):
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "19:00:00", brk=0)
    _settings(pg_client, world, crew, overtime_all_in=True)
    assert "all-in" in _make_sheet(pg_client, world, crew, expect=422)["detail"]
    _settings(pg_client, world, crew, overtime_all_in=False, time_tracking=False)
    assert "switched off" in _make_sheet(pg_client, world, crew, expect=422)["detail"]
    refused = pg_client.put(
        f"/projects/{crew['project_id']}/time/entries", headers=_h(world),
        json={"assignment_id": str(crew["people"]["ben"].id), "work_date": "2026-07-06", "start_time": "08:00:00", "end_time": "18:00:00"},
    )
    assert refused.status_code == 422 and "switched off" in refused.json()["detail"]
    assert _settings(pg_client, world, crew, time_tracking=True)["time_tracking"] is True


def test_approval_needs_a_price_for_everybody_and_locks_the_sheet_until_it_is_reopened(pg_client, pg_db, world, crew):
    _book_overtime(pg_client, world, crew)
    _put(pg_client, world, crew, "ben", JUL(8), "08:00:00", "19:00:00", brk=0)
    sheet = _make_sheet(pg_client, world, crew)
    _rate(pg_client, world, crew, sheet, "ben", None)
    refused = _act(pg_client, world, crew, sheet, "approve", expect=422)
    assert "missing for Ben Ohr" in refused["detail"]
    _rate(pg_client, world, crew, sheet, "ben", "85.00")
    approved = _act(pg_client, world, crew, sheet, "approve")
    assert approved["status"] == "approved" and approved["approved_at"]
    # Locked: no price, no line change, no second approval, and the hours cannot be rewritten under it.
    assert "approved and locked" in _rate(pg_client, world, crew, sheet, "ben", "99.00", expect=409)["detail"]
    assert _act(pg_client, world, crew, sheet, "approve", expect=409)
    assert _act(pg_client, world, crew, sheet, "discard", expect=409)
    entry = _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "21:00:00", brk=0, expect=409)
    assert "on an overtime sheet" in entry["detail"]
    day = pg_client.get(f"/projects/{crew['project_id']}/time/day", headers=_h(world), params={"date": "2026-07-06"}).json()
    anna = next(r for r in day["rows"] if r["person"]["name"] == "Anna Huber")["entry"]
    assert anna["sheet_id"] == sheet["id"] and anna["open_overtime_minutes"] == 0 and anna["overtime_minutes"] == 150
    cleared = pg_client.post(f"/projects/{crew['project_id']}/time/entries/{anna['id']}/remove", headers=_h(world))
    assert cleared.status_code == 409
    reopened = _act(pg_client, world, crew, sheet, "reopen")
    assert reopened["status"] == "draft" and reopened["approved_at"] is None
    charges = {c["person_name"]: c for c in _rate(pg_client, world, crew, sheet, "ben", "99.00")["charges"]}
    assert charges["Ben Ohr"]["unit_price"] == "148.50"


def test_a_discarded_draft_frees_its_days_and_every_step_is_audited(pg_client, pg_db, world, crew):
    _book_overtime(pg_client, world, crew)
    sheet = _make_sheet(pg_client, world, crew)
    _rate(pg_client, world, crew, sheet, "anna", "100.00")
    _act(pg_client, world, crew, sheet, "approve")
    _act(pg_client, world, crew, sheet, "reopen")
    assert pg_client.post(_sheet_url(crew, sheet["id"], "/discard"), headers=_h(world)).status_code == 204
    assert pg_client.get(_sheet_url(crew, sheet["id"]), headers=_h(world)).status_code == 404
    assert {g["stop_name"]: g["minutes"] for g in _overtime(pg_client, world, crew)["groups"]} == {"Hamburg": 210, "Köln": 180}
    assert pg_db.query(OvertimeSheetLine).count() == 0
    actions = [a.action for a in pg_db.query(AuditEvent).filter(AuditEvent.action.like("overtime_sheet.%")).order_by(AuditEvent.created_at)]
    assert actions[0] == "overtime_sheet.created" and actions[-3:] == ["overtime_sheet.approved", "overtime_sheet.reopened", "overtime_sheet.discarded"]
    assert "overtime_sheet.line_edited" in actions


def _draft_invoice(client, world, **extra):
    body = {"party_id": str(world["orf"].id), "project_id": world["project"]["id"], "language": "en", **extra}
    response = client.post("/invoices", headers=_h(world), json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _approved_sheet(pg_client, world, crew):
    _book_overtime(pg_client, world, crew)
    sheet = _make_sheet(pg_client, world, crew)
    _rate(pg_client, world, crew, sheet, "anna", "100.00")
    return _act(pg_client, world, crew, sheet, "approve")


def _to_invoice(client, world, crew, sheet, invoice, expect=200, role="owner"):
    response = client.post(_sheet_url(crew, sheet["id"], "/invoice"), headers=_h(world, role), json={"invoice_id": invoice["id"]})
    assert response.status_code == expect, response.text
    return response.json()


def test_nothing_reaches_an_invoice_before_the_sheet_is_approved(pg_client, pg_db, world, crew):
    _book_overtime(pg_client, world, crew)
    sheet = _make_sheet(pg_client, world, crew)
    _rate(pg_client, world, crew, sheet, "anna", "100.00")
    invoice = _draft_invoice(pg_client, world)
    refused = _to_invoice(pg_client, world, crew, sheet, invoice, expect=409)
    assert "Only an approved sheet" in refused["detail"]
    pg_db.expire_all()
    assert pg_db.query(DocumentLine).filter(DocumentLine.document_id == uuid.UUID(invoice["id"]), DocumentLine.is_active.is_(True)).count() == 0
    # A draft sheet offers no invoice either, and nothing exists but the draft.
    assert pg_db.query(Document).filter(Document.type == "invoice").count() == 1


def test_an_approved_sheet_becomes_one_line_per_person_and_surcharge_on_a_draft_invoice_once(pg_client, pg_db, world, crew):
    sheet = _approved_sheet(pg_client, world, crew)
    invoice = _draft_invoice(pg_client, world)
    targets = pg_client.get(_sheet_url(crew, sheet["id"], "/invoices"), headers=_h(world)).json()
    assert [t["id"] for t in targets] == [invoice["id"]] and targets[0]["plan_final"] is False
    done = _to_invoice(pg_client, world, crew, sheet, invoice)
    assert done["lines"] == 2 and done["invoice_id"] == invoice["id"] and done["sheet"]["invoice_id"] == invoice["id"]
    pg_db.expire_all()
    lines = pg_db.query(DocumentLine).filter(DocumentLine.document_id == uuid.UUID(invoice["id"]), DocumentLine.is_active.is_(True)).all()
    assert len(lines) == 2
    line, later = sorted(lines, key=lambda l: l.unit_price)
    assert (line.quantity, line.period_unit, line.unit_price, line.kind) == (Decimal("3.0000"), "hour", Decimal("150.0000"), "labor")
    assert "Anna Huber" in line.name and "2:00 h" in line.description and "surcharge 50 %" in line.description
    assert (later.quantity, later.unit_price) == (Decimal("0.5000"), Decimal("200.0000"))
    assert "0:30 h" in later.description and "surcharge 100 %" in later.description
    doc = pg_db.get(Document, uuid.UUID(invoice["id"]))
    assert doc.status == "draft" and doc.number is None  # the invoice is still a draft; nothing was finalized
    assert Decimal(pg_client.get(f"/invoices/{invoice['id']}", headers=_h(world)).json()["totals"]["net"]) == Decimal(done["sheet"]["total"]) == Decimal("550.00")
    # Once only; and a sheet on an invoice cannot be reopened.
    assert "already on a draft invoice" in _to_invoice(pg_client, world, crew, sheet, _draft_invoice(pg_client, world), expect=409)["detail"]
    assert "already on a draft invoice" in _act(pg_client, world, crew, sheet, "reopen", expect=409)["detail"]
    assert pg_db.query(AuditEvent).filter(AuditEvent.action == "overtime_sheet.invoiced").count() == 1


def test_an_invoice_of_another_project_or_currency_or_a_finalized_one_is_not_a_target(pg_client, pg_db, world, crew):
    sheet = _approved_sheet(pg_client, world, crew)
    other = pg_client.post("/invoices", headers=_h(world), json={"party_id": str(world["orf"].id)}).json()  # no project
    assert other["id"] and pg_client.get(_sheet_url(crew, sheet["id"], "/invoices"), headers=_h(world)).json() == []
    response = pg_client.post(_sheet_url(crew, sheet["id"], "/invoice"), headers=_h(world), json={"invoice_id": other["id"]})
    assert response.status_code == 404  # an invoice outside this project is not even visible here
    assert pg_client.post(_sheet_url(crew, sheet["id"], "/invoice"), headers=_h(world), json={"invoice_id": str(uuid.uuid4())}).status_code == 404


def test_on_the_final_invoice_of_a_billing_plan_the_lines_go_under_changes_and_additions(pg_client, pg_db, world, s3, gotenberg_stub, crew):
    from .test_billing_plans_api import HALF_AND_FINAL, _issue, _make, _plan
    from .test_invoices_api import _finalized_quote

    quote = _finalized_quote(pg_client, world)
    plan = _plan(pg_client, world, quote, HALF_AND_FINAL)
    _issue(pg_client, world, _make(pg_client, world, quote, plan["items"][0]))
    final = _make(pg_client, world, quote, plan["items"][1])
    sheet = _approved_sheet(pg_client, world, crew)
    targets = pg_client.get(_sheet_url(crew, sheet["id"], "/invoices"), headers=_h(world)).json()
    assert [(t["id"], t["plan_final"]) for t in targets] == [(final["id"], True)]
    _to_invoice(pg_client, world, crew, sheet, final)
    pg_db.expire_all()
    from apps.api.models.document import DocumentGroup

    group = pg_db.query(DocumentGroup).filter(DocumentGroup.document_id == uuid.UUID(final["id"]), DocumentGroup.is_addition.is_(True)).one()
    held = pg_db.query(DocumentLine).filter(DocumentLine.group_id == group.id, DocumentLine.is_active.is_(True)).all()
    assert sorted(l.unit_price for l in held) == [Decimal("150.0000"), Decimal("200.0000")]


@pytest.mark.parametrize("role,sees,edits,invoices", [
    ("owner", True, True, True), ("admin", True, True, True), ("producer", True, True, True),
    ("accountant", True, False, False), ("staff", False, False, False),
])
def test_who_may_see_make_and_charge_a_sheet(pg_client, world, crew, role, sees, edits, invoices):
    _book_overtime(pg_client, world, crew)
    sheet = _make_sheet(pg_client, world, crew)
    read = pg_client.get(_sheet_url(crew, sheet["id"]), headers=_h(world, role))
    assert read.status_code == (200 if sees else 404), read.text
    made = pg_client.post(_sheet_url(crew), headers=_h(world, role), json={"stop_id": crew["stops"]["Köln"]})
    assert made.status_code == (201 if edits else 404), made.text
    targets = pg_client.get(_sheet_url(crew, sheet["id"], "/invoices"), headers=_h(world, role))
    assert targets.status_code == (200 if invoices else 404), targets.text


def test_a_day_above_the_legal_limit_notifies_the_people_who_run_the_project_once_and_charging_still_works(pg_client, pg_db, world, crew):
    from apps.api.models.activity import Notification, NotificationType

    def notices():
        pg_db.expire_all()
        return pg_db.query(Notification).filter(Notification.type == NotificationType.project).all()

    world["company"].default_language = "en"
    pg_db.commit()
    _put(pg_client, world, crew, "anna", JUL(6), "08:00:00", "19:00:00", brk=0)  # 11 h: inside the 12 h limit
    assert notices() == []
    saved = _put(pg_client, world, crew, "anna", JUL(6), "06:00:00", "20:00:00", brk=0)  # 14 h
    assert saved["worked_minutes"] == 840  # kept, not refused
    first = notices()
    assert first and all("14:00 h" in n.body and "above the legal limit of 12:00 h" in n.body and "can still be charged" in n.body for n in first)
    assert all(n.link == f"/projects/{crew['project_id']}?tab=time" for n in first)
    # Saving the same long day again, or making it longer, is not a second notice; a staff member gets none.
    _put(pg_client, world, crew, "anna", JUL(6), "06:00:00", "21:00:00", brk=0)
    assert len(notices()) == len(first)
    from apps.api.models.company import CompanyMembership, CompanyRole

    runners = pg_db.query(CompanyMembership).filter(
        CompanyMembership.company_id == world["company"].id,
        CompanyMembership.role.in_((CompanyRole.owner, CompanyRole.admin, CompanyRole.producer)),
    ).count()
    assert len(first) == runners and runners >= 1  # exactly the people who run the project, one notice each
    # And the overtime of that day is still on the sheet, flagged, approvable and chargeable.
    sheet = _make_sheet(pg_client, world, crew)
    assert [l["overtime_minutes"] for l in sheet["lines"]] == [120, 180]
    assert all(l["over_limit"] is True and l["included"] is True for l in sheet["lines"])
    _rate(pg_client, world, crew, sheet, "anna", "100.00")
    approved = _act(pg_client, world, crew, sheet, "approve")
    assert approved["status"] == "approved" and approved["total"] == "900.00"  # 2 h x 150.00 + 3 h x 200.00


def test_a_producer_may_approve_and_an_accountant_may_not(pg_client, world, crew):
    _book_overtime(pg_client, world, crew)
    sheet = _make_sheet(pg_client, world, crew)
    _rate(pg_client, world, crew, sheet, "anna", "100.00")
    _act(pg_client, world, crew, sheet, "approve", expect=404, role="accountant")
    assert _act(pg_client, world, crew, sheet, "approve", role="producer")["status"] == "approved"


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
    _make_sheet(pg_client, world, crew, expect=404, role="staff")


def test_the_quote_route_of_tt1_is_gone(pg_client, world, crew):
    gone = pg_client.post(f"/projects/{crew['project_id']}/time/overtime/quote", headers=_h(world), json={"stop_id": None, "lines": []})
    assert gone.status_code in (404, 405)
