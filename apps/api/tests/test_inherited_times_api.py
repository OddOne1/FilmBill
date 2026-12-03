"""E-fixes part 5a: call and wrap times that "vanish".

Mathias set call and wrap per day; My schedule showed them, the crew row's
fields were empty. The crew row showed only the person's OWN override, and he
had set the time on the day (or the strip). These tests reproduce both paths
— a time on the day, a time on the person — and pin what the screens now get:
the inherited value and where it comes from, so an empty field can show it.

And the rule that keeps it honest: a time saved equal to what the field
inherits is not stored as an override, at either level, or a later change
to the day (or strip) would silently stop reaching the person.

The world is the location-links one: strip "Shoot" 6–10 July 2026, Anna on
7, 8 and 9 July. Real PostgreSQL.
"""

from apps.api.models.crew import CrewAssignmentDay

from .test_location_links_api import ISO, _base, _calendar_strip, _crew, _day, _h, world  # noqa: F401


def _days(row):
    return {d["date"]: d for d in row["days"]}


def _strip_default(pg_client, world, call=None, wrap=None):
    made = pg_client.patch(_base(world), headers=_h(world), json={"default_call_time": call, "default_wrap_time": wrap})
    assert made.status_code == 200, made.text


def _set_day(pg_client, pg_db, world, day, **times):
    made = pg_client.patch(f"/projects/{world['film'].id}/days/{_day(pg_db, world, day).id}", headers=_h(world), json=times)
    assert made.status_code == 200, made.text
    return made.json()


def _set_person(pg_client, world, days):
    """Anna's days with these own times: {day: (call, wrap)}."""
    made = pg_client.patch(
        f"/projects/{world['film'].id}/crew/{world['assignment'].id}",
        headers=_h(world),
        json={"days": [{"date": ISO(d), "call_time": c, "wrap_time": w} for d, (c, w) in sorted(days.items())]},
    )
    assert made.status_code == 200, made.text


def _stored(pg_db, world):
    pg_db.expire_all()
    rows = pg_db.query(CrewAssignmentDay).filter(
        CrewAssignmentDay.assignment_id == world["assignment"].id, CrewAssignmentDay.is_active.is_(True)
    )
    return {r.date.isoformat(): (r.call_time and r.call_time.isoformat(), r.wrap_time and r.wrap_time.isoformat()) for r in rows}


def test_reproduction_a_time_set_on_the_day_leaves_the_persons_own_field_empty(pg_client, pg_db, world):
    """Mathias's path: 18:00–23:00 on the day. My schedule shows them (the
    effective times); the crew row's own fields are rightly empty — and now
    say where the time comes from."""
    _set_day(pg_client, pg_db, world, 8, call_time="18:00", wrap_time="23:00")
    day = _days(_crew(pg_client, world))[ISO(8)]
    assert (day["call_time"], day["wrap_time"]) == (None, None)
    assert (day["effective_call_time"], day["effective_wrap_time"]) == ("18:00:00", "23:00:00")
    assert (day["inherited_call_time"], day["inherited_call_source"]) == ("18:00:00", "day")
    assert (day["inherited_wrap_time"], day["inherited_wrap_source"]) == ("23:00:00", "day")


def test_the_strips_default_is_inherited_with_its_source_and_nothing_reads_not_set(pg_client, pg_db, world):
    _strip_default(pg_client, world, call="07:00")
    _set_day(pg_client, pg_db, world, 8, call_time="18:00")
    days = _days(_crew(pg_client, world))
    assert (days[ISO(7)]["inherited_call_time"], days[ISO(7)]["inherited_call_source"]) == ("07:00:00", "strip")
    assert (days[ISO(8)]["inherited_call_time"], days[ISO(8)]["inherited_call_source"]) == ("18:00:00", "day")
    # No wrap anywhere: nothing inherited, no source — the field reads "not set".
    assert (days[ISO(7)]["inherited_wrap_time"], days[ISO(7)]["inherited_wrap_source"]) == (None, None)
    # The calendar day says the same about itself.
    cal = {d["date"]: d for d in _calendar_strip(pg_client, world)["days"]}
    assert (cal[ISO(7)]["effective_call_source"], cal[ISO(7)]["inherited_call_time"]) == ("strip", "07:00:00")
    assert (cal[ISO(8)]["effective_call_source"], cal[ISO(8)]["effective_call_time"]) == ("day", "18:00:00")
    assert cal[ISO(7)]["effective_wrap_source"] is None


def test_reproduction_a_time_set_on_the_person_is_their_own(pg_client, pg_db, world):
    _strip_default(pg_client, world, call="07:00")
    _set_person(pg_client, world, {7: ("06:00", None), 8: (None, None), 9: (None, None)})
    day = _days(_crew(pg_client, world))[ISO(7)]
    assert (day["call_time"], day["effective_call_time"]) == ("06:00:00", "06:00:00")
    # What a Reset would bring back.
    assert (day["inherited_call_time"], day["inherited_call_source"]) == ("07:00:00", "strip")


def test_saving_the_inherited_time_on_the_person_is_no_override(pg_client, pg_db, world):
    _set_day(pg_client, pg_db, world, 8, call_time="18:00", wrap_time="23:00")
    _set_person(pg_client, world, {7: (None, None), 8: ("18:00", "22:00"), 9: (None, None)})
    assert _stored(pg_db, world)[ISO(8)] == (None, "22:00:00")
    # So a later change to the day still reaches the person.
    _set_day(pg_client, pg_db, world, 8, call_time="19:00")
    day = _days(_crew(pg_client, world))[ISO(8)]
    assert (day["call_time"], day["effective_call_time"]) == (None, "19:00:00")
    assert (day["wrap_time"], day["effective_wrap_time"]) == ("22:00:00", "22:00:00")


def test_saving_the_strips_default_on_the_day_is_no_override(pg_client, pg_db, world):
    _strip_default(pg_client, world, call="07:00", wrap="19:00")
    saved = _set_day(pg_client, pg_db, world, 8, call_time="07:00", wrap_time="20:00")
    assert (saved["call_time"], saved["wrap_time"]) == (None, "20:00:00")
    _strip_default(pg_client, world, call="06:30", wrap="19:00")
    cal = {d["date"]: d for d in _calendar_strip(pg_client, world)["days"]}
    assert (cal[ISO(8)]["effective_call_time"], cal[ISO(8)]["effective_call_source"]) == ("06:30:00", "strip")
    assert _days(_crew(pg_client, world))[ISO(8)]["effective_call_time"] == "06:30:00"


def test_a_different_time_is_still_an_override_and_clearing_it_resets(pg_client, pg_db, world):
    _strip_default(pg_client, world, call="07:00")
    _set_person(pg_client, world, {7: ("08:00", None), 8: (None, None), 9: (None, None)})
    assert _stored(pg_db, world)[ISO(7)] == ("08:00:00", None)
    _set_person(pg_client, world, {7: (None, None), 8: (None, None), 9: (None, None)})
    assert _stored(pg_db, world)[ISO(7)] == (None, None)
