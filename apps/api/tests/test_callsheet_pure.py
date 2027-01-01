"""The call sheet's pure pieces (C1 part 1): labels, call times, emergency
numbers, the standard layout and the diff.

Golden cases in `fixtures/callsheet/cases.json`, every number written out.
No database, no renderer: these are the rules the resolver and the release
are built on, tested where they live.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, time
from pathlib import Path

import pytest

from apps.api.billing.documents import walk
from apps.api.billing.documents.callsheet import (
    add_day_sections,
    LANGUAGES,
    diff_snapshots,
    emergency_numbers,
    fmt_date,
    fmt_date_range,
    fmt_time,
    label,
    resolve_call,
    resolve_wrap,
    standard_layout,
    time_or_tbd,
)
from apps.api.billing.documents.callsheet.labels import LABELS

CASES = json.loads((Path(__file__).parent / "fixtures" / "callsheet" / "cases.json").read_text())


def _time(value):
    if value is None:
        return None
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def _source(raw):
    if raw is None:
        return None
    return {key: _time(value) for key, value in raw.items()}


# ── call-time resolution ────────────────────────────────────────────────────


@pytest.mark.parametrize("case", CASES["call_times"], ids=[c["name"] for c in CASES["call_times"]])
def test_call_and_wrap_resolve_own_then_day_then_strip(case):
    a, d, s = _source(case["assignment_day"]), _source(case["project_day"]), _source(case["strip"])
    assert fmt_time(resolve_call(a, d, s)) == case["call"]
    assert fmt_time(resolve_wrap(a, d, s)) == case["wrap"]


def test_a_person_with_an_own_call_on_day_1_and_none_on_day_2():
    """The fixture's first two cases as one person across two days: 07:30
    on day 1 (own), 08:00 on day 2 (the day's), never the strip's 09:00."""
    strip = {"default_call_time": time(9, 0)}
    day_1, day_2 = {"call_time": time(8, 0)}, {"call_time": time(8, 0)}
    assert resolve_call({"call_time": time(7, 30)}, day_1, strip) == time(7, 30)
    assert resolve_call({"call_time": None}, day_2, strip) == time(8, 0)


def test_a_missing_call_is_none_and_prints_tbd_in_both_languages():
    assert resolve_call({}, {}, {}) is None
    assert time_or_tbd(fmt_time(None), "en") == "TBD"
    assert time_or_tbd(fmt_time(None), "de") == "TBD"
    assert time_or_tbd("08:00", "de") == "08:00"


def test_resolution_reads_model_like_objects_too():
    class Row:
        call_time = time(6, 0)
        wrap_time = None

    class Strip:
        default_call_time = time(9, 0)
        default_wrap_time = time(20, 0)

    assert resolve_call(Row(), None, Strip()) == time(6, 0)
    assert resolve_wrap(Row(), None, Strip()) == time(20, 0)


# ── dates, times and labels ─────────────────────────────────────────────────


@pytest.mark.parametrize("case", CASES["dates"], ids=[c["date"] for c in CASES["dates"]])
def test_dates_in_english_and_german(case):
    d = date.fromisoformat(case["date"])
    assert fmt_date(d, "en") == case["en"]
    assert fmt_date(d, "de") == case["de"]
    assert fmt_date(d, "en", short=True) == case["en_short"]
    assert fmt_date(d, "de", short=True) == case["de_short"]


def test_the_same_date_differs_by_language():
    d = date(2026, 7, 14)
    assert fmt_date(d, "en") != fmt_date(d, "de")
    assert fmt_date(d, "fr") == fmt_date(d, "en")  # unknown language: English, never blank


def test_a_date_range():
    days = [date(2026, 7, 16), date(2026, 7, 14), date(2026, 7, 15)]
    assert fmt_date_range(days, "en") == "Tuesday 14 July 2026 – Thursday 16 July 2026"
    assert fmt_date_range([date(2026, 7, 14)], "de") == "Dienstag, 14. Juli 2026"
    assert fmt_date_range([], "en") == ""


@pytest.mark.parametrize("case", [c for c in CASES["times"] if c["time"]], ids=lambda c: c["time"])
def test_times_are_24_hour(case):
    assert fmt_time(_time(case["time"])) == case["printed"]


def test_every_label_has_both_languages():
    missing = [key for key, entry in LABELS.items() if set(entry) != set(LANGUAGES)]
    assert missing == []
    assert label("tentative", "de") == "vorläufig"
    assert label("not_verified", "en") == "not verified"
    assert label("verified_by_on", "en", who="Mia", when="1 July 2026") == "verified by Mia on 1 July 2026"


# ── emergency numbers ───────────────────────────────────────────────────────


@pytest.mark.parametrize("case", CASES["emergency"], ids=lambda c: str(c["country"]))
def test_emergency_numbers_only_for_at_de_ch_and_the_eu(case):
    assert emergency_numbers(case["country"]) == case["numbers"]


# ── the standard layout ─────────────────────────────────────────────────────

THREE_DAYS = [date(2026, 7, 14), date(2026, 7, 15), date(2026, 7, 16)]


def test_the_standard_layout_for_a_three_day_strip():
    """9 rows: header, remarks, three day sections, locations, hotels,
    emergency, notes. 21 blocks: those 9 plus key times, weather, crew table
    and schedule inside each of the three sections."""
    rows = standard_layout(THREE_DAYS, {"language": "en"})
    assert [r["id"] for r in rows] == [
        "r-header",
        "r-remarks",
        "r-day-2026-07-14",
        "r-day-2026-07-15",
        "r-day-2026-07-16",
        "r-locations",
        "r-hotels",
        "r-emergency",
        "r-notes",
    ]
    blocks = [b for b, _level, _parent in walk(rows)]
    assert len(rows) == 9
    assert len(blocks) == 21
    assert Counter(b["type"] for b in blocks) == {
        "header": 1,
        "free_text": 2,
        "container": 3,
        "key_times": 3,
        "weather": 3,
        "crew_table": 3,
        "schedule": 3,
        "locations": 1,
        "hotels": 1,
        "emergency": 1,
    }
    # Each day section is bound to its own day, and so is everything in it.
    for day in THREE_DAYS:
        iso = day.isoformat()
        section = next(b for b in blocks if b["id"] == f"day-{iso}")
        assert section["settings"]["day"] == iso and section["settings"]["mode"] == "flow"
        inside = [b for row in section["rows"] for b in row["blocks"]]
        assert [b["type"] for b in inside] == ["key_times", "weather", "crew_table", "schedule"]
        assert all(b["settings"]["day"] == iso for b in inside)
        assert inside[2]["settings"]["bind"] == "day"
        # R1: every flowing block alone in its row.
        assert all(len(row["blocks"]) == 1 for row in section["rows"])
    # Every id unique, every title automatic.
    assert len({b["id"] for b in blocks}) == 21
    assert all(b["title"] == {"text": "", "source": "auto"} for b in blocks)


def test_the_standard_layout_is_deterministic_and_ordered():
    shuffled = [THREE_DAYS[2], THREE_DAYS[0], THREE_DAYS[1], THREE_DAYS[0]]
    assert standard_layout(shuffled, {"language": "en"}) == standard_layout(THREE_DAYS, {"language": "en"})


def test_the_remarks_follow_the_sheet_language():
    en = standard_layout(THREE_DAYS[:1], {"language": "en"})[1]["blocks"][0]["settings"]["html"]
    de = standard_layout(THREE_DAYS[:1], {"language": "de"})[1]["blocks"][0]["settings"]["html"]
    assert en == "<p>All times are local times unless stated otherwise.</p>"
    assert de == "<p>Alle Zeiten sind Ortszeiten, sofern nicht anders angegeben.</p>"


def test_key_times_start_with_crew_call_and_wrap_bound_to_the_day():
    section = standard_layout(THREE_DAYS[:1])[2]["blocks"][0]
    key_times = section["rows"][0]["blocks"][0]
    assert [(r["id"], r["label_key"], r["source"], r["time"]) for r in key_times["settings"]["rows"]] == [
        ("crew_call", "kt_crew_call", "call", None),
        ("camera_ready", "kt_camera_ready", None, None),
        ("lunch", "kt_lunch", None, None),
        ("wrap", "kt_wrap", "wrap", None),
    ]


# ── the diff ────────────────────────────────────────────────────────────────

DAY = "2026-07-14"


def _snapshot(crew: list[dict], schedule: list[dict], extra: dict | None = None) -> dict:
    rows = [
        {"id": "r1", "blocks": [{"id": "crew", "type": "crew_table", "title": {"text": "", "source": "auto"}, "settings": {}}]},
        {"id": "r2", "blocks": [{"id": "sched", "type": "schedule", "title": {"text": "", "source": "auto"}, "settings": {}}]},
        {"id": "r3", "blocks": [{"id": "loc", "type": "locations", "title": {"text": "", "source": "auto"}, "settings": {}}]},
    ]
    data = {
        "crew": {"title": "Crew", "day": DAY, "groups": [{"name": "Crew", "rows": crew}]},
        "sched": {"title": "Schedule", "day": DAY, "rows": schedule},
        "loc": {"title": "Locations", "entries": (extra or {}).get("locations", [])},
    }
    return {"rows": rows, "data": data, "language": "en"}


@pytest.mark.parametrize("case", CASES["diff"], ids=[c["name"] for c in CASES["diff"]])
def test_the_diff_in_sentences(case):
    old = _snapshot(case["old"]["crew"], case["old"]["schedule"])
    new = _snapshot(case["new"]["crew"], case["new"]["schedule"])
    assert diff_snapshots(old, new) == case["sentences"]


def test_other_blocks_report_changed_or_nothing():
    old = _snapshot([], [], {"locations": [{"key": "l1", "name": "Studio"}]})
    new = _snapshot([], [], {"locations": [{"key": "l1", "name": "Studio B"}]})
    assert diff_snapshots(old, new) == ["Locations changed."]
    assert diff_snapshots(old, old) == []


def test_blocks_added_and_removed_say_so():
    old = _snapshot([], [])
    new = _snapshot([], [])
    new["rows"] = new["rows"][:2] + [
        {"id": "r9", "blocks": [{"id": "em", "type": "emergency", "title": {"text": "", "source": "auto"}, "settings": {}}]}
    ]
    new["data"]["em"] = {"title": "Emergency"}
    assert diff_snapshots(old, new) == ["Emergency added.", "Locations removed."]


def test_the_first_release_has_no_changes():
    assert diff_snapshots(None, _snapshot([], [])) == []


def test_a_new_day_gets_a_blank_copy_of_the_section_before_it():
    rows = standard_layout([date(2026, 7, 14), date(2026, 7, 16)], {"language": "en"})
    section = rows[2]["blocks"][0]  # 14 July
    section["rows"][3]["blocks"][0]["settings"]["rows"] = [{"id": "s1", "time": "08:00", "activity": "Set up"}]
    section["rows"][0]["blocks"][0]["settings"]["rows"][2]["time"] = "12:30"
    before = json.dumps(rows, sort_keys=True)

    out = add_day_sections(rows, ["2026-07-15"])

    assert json.dumps(rows, sort_keys=True) == before  # the input is not changed
    assert [r["id"] for r in out][2:5] == ["r-day-2026-07-14", "r-day-2026-07-15", "r-day-2026-07-16"]
    new = out[3]["blocks"][0]
    assert new["id"] == "day-2026-07-15" and new["settings"]["day"] == "2026-07-15"
    assert [r["blocks"][0]["id"] for r in new["rows"]] == [
        "kt-2026-07-15", "weather-2026-07-15", "crew-2026-07-15", "sched-2026-07-15",
    ]
    assert {r["blocks"][0]["settings"]["day"] for r in new["rows"]} == {"2026-07-15"}
    assert new["rows"][3]["blocks"][0]["settings"]["rows"] == []  # nothing typed for the 14th comes along
    assert new["rows"][0]["blocks"][0]["settings"]["rows"][2]["time"] is None
    assert [r for r in out if r["id"] != "r-day-2026-07-15"] == rows  # nothing else moved
    ids = [b["id"] for b, _l, _p in walk(out)]
    assert len(ids) == len(set(ids))


def test_a_day_that_has_a_section_or_a_layout_without_sections_is_left_alone():
    rows = standard_layout(THREE_DAYS, {"language": "en"})
    assert add_day_sections(rows, ["2026-07-15"]) == rows
    flat = [r for r in rows if r["blocks"][0]["type"] != "container"]
    assert add_day_sections(flat, ["2026-07-17"]) == flat
