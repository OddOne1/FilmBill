"""Weather on call sheets (C2). Real PostgreSQL.

**The weather server is a real HTTP server** on a local port (rule 17b): the
API's own client opens the connection, sends its own query and reads the
answer. What it answers is a real Open-Meteo reply for Vienna, recorded from a
self-hosted server (`fixtures/weather/open-meteo-vienna.json`), with its dates
moved to the call sheet world's July 2026 — so the numbers asserted here are
read out of that file, not typed to match the code.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import date, datetime, time, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest

from apps.api.billing.documents.callsheet import weather
from apps.api.config import settings
from apps.api.models.audit import AuditEvent
from apps.api.models.call_sheet import CallSheet

from .test_call_sheets_api import DAY1, _create, _h, _preview, _resolved, gotenberg_stub, s3, world  # noqa: F401

REPLY = json.loads((Path(__file__).parent / "fixtures" / "weather" / "open-meteo-vienna.json").read_text())


def _moved(reply: dict, first: date) -> dict:
    """The recorded reply as if its first day were `first`."""
    offset = first - date.fromisoformat(reply["daily"]["time"][0])
    out = json.loads(json.dumps(reply))
    out["daily"]["time"] = [(date.fromisoformat(d) + offset).isoformat() for d in reply["daily"]["time"]]
    out["hourly"]["time"] = [
        f"{(date.fromisoformat(t[:10]) + offset).isoformat()}{t[10:]}" for t in reply["hourly"]["time"]
    ]
    return out


class _Server:
    def __init__(self):
        self.asked: list[dict] = []
        self.reply = _moved(REPLY, DAY1)
        self.status = 200
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                owner.asked.append({k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()})
                body = json.dumps(owner.reply).encode()
                self.send_response(owner.status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}/v1/forecast"


@pytest.fixture
def server(monkeypatch):
    fake = _Server()
    monkeypatch.setattr(settings, "weather_url", fake.url)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.delenv(name, raising=False)
    yield fake
    fake.http.shutdown()
    fake.http.server_close()


def _refresh(client, world, sheet_id, role="producer"):
    response = client.post(f"/call-sheets/{sheet_id}/weather/refresh", headers=_h(world, role))
    assert response.status_code == 200, response.text
    return response.json()


def _block(client, world, sheet_id, iso="2026-07-14"):
    return _resolved(client, world, sheet_id)["data"][f"weather-{iso}"]


def _age(db, sheet_id, minutes):
    """Make the stored forecast `minutes` older."""
    db.expire_all()
    row = db.get(CallSheet, uuid.UUID(sheet_id))
    stored = json.loads(json.dumps(row.weather))
    older = lambda stamp: (datetime.fromisoformat(stamp) - timedelta(minutes=minutes)).isoformat()
    for place in stored["places"].values():
        place["fetched_at"] = older(place["fetched_at"])
        for day in place["days"].values():
            day["at"] = older(day["at"])
    row.weather = stored
    db.commit()


# ─── pure ───────────────────────────────────────────────────────────────────


def test_the_recorded_reply_is_read_whole():
    parsed = weather.parse_reply(REPLY, fetched_at=datetime(2026, 7, 1, tzinfo=timezone.utc))
    assert parsed["timezone"] == "Europe/Vienna"
    assert len(parsed["days"]) == 16
    first = parsed["days"][REPLY["daily"]["time"][0]]
    assert first["tmax"] == REPLY["daily"]["temperature_2m_max"][0]
    assert len(first["hours"]) == 24
    assert first["hours"][12][:3] == ["12:00", REPLY["hourly"]["weather_code"][12], REPLY["hourly"]["temperature_2m"][12]]


@pytest.mark.parametrize("body", [None, [], {}, {"error": True}, {"daily": {}, "hourly": {}, "timezone": "UTC"}])
def test_something_that_is_not_a_forecast_is_refused(body):
    with pytest.raises(ValueError):
        weather.parse_reply(body, fetched_at=datetime.now(timezone.utc))


def test_a_value_the_forecast_lacks_prints_a_dash_never_a_zero():
    assert weather.day_line({"code": None, "tmax": None, "tmin": None}, "en") == {"sky": "—", "temp": "—", "rain": "—", "wind": "—"}
    assert weather.rain_text(None, 1.53, "de") == "1,5 mm"
    assert weather.rain_text(0.0, 0.0, "en") == "0 %"
    assert weather.temp_text(-3.1, 2.4, "de") == "-3 bis 2 °C"
    assert weather.temp_text(-0.2, 0.4, "en") == "0 to 0 °C"


def test_the_hours_run_from_call_to_wrap_and_past_midnight():
    days = weather.parse_reply(_moved(REPLY, DAY1), fetched_at=datetime.now(timezone.utc))["days"]
    rows = weather.hour_rows(days, DAY1, call=time(8, 30), wrap=time(19, 0), step=3, language="en")
    assert [r["time"] for r in rows] == ["08:00", "11:00", "14:00", "17:00"]
    night = weather.hour_rows(days, DAY1, call=time(20, 0), wrap=time(2, 0), step=3, language="en")
    assert [r["time"] for r in night] == ["20:00", "23:00", "02:00"]
    # 02:00 is the NEXT day's 02:00.
    assert night[2]["temp"] == f"{round(REPLY['hourly']['temperature_2m'][26])} °C"
    unknown = weather.hour_rows(days, DAY1, call=None, wrap=None, step=1, language="en")
    assert unknown[0]["time"] == "06:00" and unknown[-1]["time"] == "20:00" and len(unknown) == 15


def test_sunrise_and_sunset_are_computed_for_the_position():
    """Vienna on 14 July: the sun rises shortly after five and sets shortly
    before nine in the evening (summer time)."""
    rise, set_ = weather.sun_times("48.2082", "16.3738", DAY1, ZoneInfo("Europe/Vienna"))
    assert "05:00" <= rise <= "05:20" and "20:40" <= set_ <= "21:00"
    # Tromsø in July: the sun does not set.
    assert weather.sun_times("69.65", "18.96", DAY1, ZoneInfo("Europe/Oslo")) == (None, None)


def test_the_sheets_settings_win_over_the_projects():
    mine = {"detail": "1h", "show": ["temp"], "outlook_days": 2}
    theirs = {"detail": "day", "show": ["sky"], "outlook_days": 0}
    assert weather.effective_settings(mine, theirs) == mine
    assert weather.effective_settings(None, theirs) == theirs
    assert weather.effective_settings(None, None) == {"detail": "3h", "show": ["sky", "temp", "rain", "wind", "sun"], "outlook_days": 0}


# ─── fetching ───────────────────────────────────────────────────────────────


def test_resolving_previewing_and_releasing_never_ask_the_weather_server(pg_client, world, s3, gotenberg_stub, server):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    block = _block(pg_client, world, sheet["id"])
    _preview(pg_client, world, sheet["id"])
    released = pg_client.post(f"/call-sheets/{sheet['id']}/release", headers=_h(world), json={})
    assert released.status_code == 201, released.text
    assert server.asked == []
    # Before the first fetch the cells are empty and say so.
    line = block["lines"][0]
    assert line["sky"] == "—" and line["temp"] == "—" and line["forecast"] is False and line["note"]
    assert block["as_of"] is None and block["source"] is None


def test_the_sun_is_printed_only_in_a_time_zone_that_is_known(pg_client, pg_db, world, server):
    """The company's zone stands in for a location in its own country; a UTC
    company or a location abroad waits for the forecast to name the zone."""
    sheet = _create(pg_client, world, days=["2026-07-14"])
    assert _block(pg_client, world, sheet["id"])["lines"][0]["sunrise"] == "—"  # the company is on UTC
    world["company"].timezone = "Europe/Vienna"
    pg_db.commit()
    assert _block(pg_client, world, sheet["id"])["lines"][0]["sunrise"].startswith("05:")
    world["studio"].country = "US"
    pg_db.commit()
    assert _block(pg_client, world, sheet["id"])["lines"][0]["sunrise"] == "—"
    _refresh(pg_client, world, sheet["id"])
    assert _block(pg_client, world, sheet["id"])["lines"][0]["sunrise"].startswith("05:")


def test_a_refresh_sends_only_the_position_and_prints_the_forecast(pg_client, pg_db, world, server):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    before = pg_db.get(CallSheet, uuid.UUID(sheet["id"]))
    stamp, version = before.updated_at, before.draft_version

    assert _refresh(pg_client, world, sheet["id"]) == {"configured": True, "updated": True, "failed": False}
    assert len(server.asked) == 1
    sent = server.asked[0]
    assert set(sent) == {"latitude", "longitude", "daily", "hourly", "timezone", "forecast_days"}
    assert (sent["latitude"], sent["longitude"], sent["forecast_days"]) == ("48.208", "16.374", "16")

    block = _block(pg_client, world, sheet["id"])
    line = block["lines"][0]
    daily = REPLY["daily"]
    assert line["temp"] == f"{round(daily['temperature_2m_min'][0])} to {round(daily['temperature_2m_max'][0])} °C"
    assert line["wind"].startswith(f"{round(daily['wind_speed_10m_max'][0])} km/h, gusts ")
    assert line["forecast"] is True and line["note"] == ""
    # The strip's day 1 runs 08:00 to 19:00.
    assert [h["time"] for h in block["hours"]] == ["08:00", "11:00", "14:00", "17:00"]
    assert block["as_of"] and block["source"] == "Open-Meteo.com (CC BY 4.0)" and block["location"] == "Studio Wien"

    html = _preview(pg_client, world, sheet["id"])["html"]
    assert line["temp"] in html and "Forecast as of " in html and "Weather data: Open-Meteo.com (CC BY 4.0)" in html

    pg_db.expire_all()
    after = pg_db.get(CallSheet, uuid.UUID(sheet["id"]))
    assert (after.updated_at, after.draft_version) == (stamp, version)  # a forecast arriving is not an edit


def test_a_young_forecast_is_not_fetched_again(pg_client, pg_db, world, server):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    _refresh(pg_client, world, sheet["id"])
    assert _refresh(pg_client, world, sheet["id"]) == {"configured": True, "updated": False, "failed": False}
    assert len(server.asked) == 1
    _age(pg_db, sheet["id"], 31)
    assert _refresh(pg_client, world, sheet["id"])["updated"] is True
    assert len(server.asked) == 2


def test_one_request_per_position_whatever_the_number_of_days(pg_client, world, server):
    sheet = _create(pg_client, world)  # three days, one studio
    _refresh(pg_client, world, sheet["id"])
    assert len(server.asked) == 1
    assert _block(pg_client, world, sheet["id"], "2026-07-16")["lines"][0]["forecast"] is True


def test_a_server_that_fails_leaves_the_last_forecast(pg_client, pg_db, world, server):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    _refresh(pg_client, world, sheet["id"])
    shown = _block(pg_client, world, sheet["id"])
    _age(pg_db, sheet["id"], 31)
    server.status = 500
    assert _refresh(pg_client, world, sheet["id"]) == {"configured": True, "updated": False, "failed": True}
    assert _block(pg_client, world, sheet["id"])["lines"] == shown["lines"]


def test_a_released_revision_keeps_its_forecast(pg_client, pg_db, world, s3, gotenberg_stub, server):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    _refresh(pg_client, world, sheet["id"])
    _age(pg_db, sheet["id"], 120)  # fetched two hours before the release
    released = pg_client.post(f"/call-sheets/{sheet['id']}/release", headers=_h(world), json={})
    assert released.status_code == 201, released.text
    revision = lambda: pg_client.get(f"/call-sheets/{sheet['id']}/revisions/1", headers=_h(world)).json()
    printed = revision()["snapshot"]["data"]["weather-2026-07-14"]
    assert printed["lines"][0]["forecast"] is True
    changes = lambda: pg_client.get(f"/call-sheets/{sheet['id']}/changes", headers=_h(world)).json()["sentences"]

    # The same forecast fetched again is not a change, only newer.
    _refresh(pg_client, world, sheet["id"])
    assert _block(pg_client, world, sheet["id"])["as_of"] != printed["as_of"]
    assert changes() == []

    server.reply["daily"]["temperature_2m_max"][0] = 33.0
    _age(pg_db, sheet["id"], 31)
    _refresh(pg_client, world, sheet["id"])
    assert changes() == ["Weather (Tue 14 Jul) changed."]
    assert revision()["snapshot"]["data"]["weather-2026-07-14"] == printed


def test_weather_that_is_not_set_up_says_so_and_asks_nothing(pg_client, world, monkeypatch):
    monkeypatch.setattr(settings, "weather_url", "")
    sheet = _create(pg_client, world, days=["2026-07-14"])
    assert _refresh(pg_client, world, sheet["id"]) == {"configured": False, "updated": False, "failed": False}
    messages = [w["message"] for w in _resolved(pg_client, world, sheet["id"])["warnings"]]
    assert "Weather is not set up on this server. Ask your administrator." in messages


def test_a_location_without_a_position_has_no_weather_and_is_not_asked(pg_client, pg_db, world, server):
    world["studio"].latitude = world["studio"].longitude = None
    pg_db.commit()
    sheet = _create(pg_client, world, days=["2026-07-14"])
    assert _refresh(pg_client, world, sheet["id"])["updated"] is False
    assert server.asked == []
    resolved = _resolved(pg_client, world, sheet["id"])
    line = resolved["data"]["weather-2026-07-14"]["lines"][0]
    assert line["sunrise"] == "—" and line["note"] == "No forecast: the location has no position"
    assert any("has no shooting location with a position" in w["message"] for w in resolved["warnings"])


# ─── settings and typed values ──────────────────────────────────────────────


def test_project_default_and_a_sheets_own_settings(pg_client, pg_db, world, server):
    project = world["project"].id
    sheet = _create(pg_client, world, days=["2026-07-14"])
    _refresh(pg_client, world, sheet["id"])
    default = {"detail": "day", "show": ["sky", "temp"], "outlook_days": 2}
    saved = pg_client.put(f"/projects/{project}/weather-settings", headers=_h(world), json={"settings": default})
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"own": default, "effective": default, "configured": True}

    block = _block(pg_client, world, sheet["id"])
    assert block["show"] == ["sky", "temp"] and block["hours"] == []
    assert [line["key"] for line in block["lines"]] == ["2026-07-14", "2026-07-15", "2026-07-16"]
    html = _preview(pg_client, world, sheet["id"])["html"]
    assert ">Sky<" in html and ">Wind<" not in html and ">Sunrise<" not in html

    own = {"detail": "1h", "show": ["rain"], "outlook_days": 0}
    changed = pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(world), json={"weather_settings": own})
    assert changed.status_code == 200, changed.text
    assert changed.json()["weather_settings"] == own and changed.json()["weather_effective"] == own
    block = _block(pg_client, world, sheet["id"])
    assert block["show"] == ["rain"] and len(block["lines"]) == 1 and len(block["hours"]) == 12

    copy = pg_client.post(f"/call-sheets/{sheet['id']}/duplicate", headers=_h(world), json={}).json()
    assert copy["weather_settings"] == own

    # A change of something else leaves them; an explicit null follows the project.
    renamed = pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(world), json={"name": "Day one"}).json()
    assert renamed["weather_settings"] == own
    followed = pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(world), json={"weather_settings": None}).json()
    assert followed["weather_settings"] is None and followed["weather_effective"] == default

    actions = [a.action for a in pg_db.query(AuditEvent).filter(AuditEvent.entity_id == project)]
    assert "project.weather_settings_changed" in actions


def test_who_may_refresh_and_set_the_weather(pg_client, world, server):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    project = world["project"].id
    body = {"settings": {"detail": "day", "show": ["sky"], "outlook_days": 0}}
    for role in ("staff", "accountant", "tax_advisor"):
        assert pg_client.post(f"/call-sheets/{sheet['id']}/weather/refresh", headers=_h(world, role)).status_code == 404, role
        assert pg_client.put(f"/projects/{project}/weather-settings", headers=_h(world, role), json=body).status_code == 404, role
    assert server.asked == []


@pytest.mark.parametrize(
    "bad",
    [
        {"detail": "2h", "show": ["sky"], "outlook_days": 0},
        {"detail": "day", "show": [], "outlook_days": 0},
        {"detail": "day", "show": ["sky"], "outlook_days": 16},
    ],
)
def test_settings_that_make_no_sense_are_refused(pg_client, world, bad):
    response = pg_client.put(f"/projects/{world['project'].id}/weather-settings", headers=_h(world), json={"settings": bad})
    assert response.status_code == 422, response.text


def test_a_typed_value_replaces_the_forecast_and_reset_brings_it_back(pg_client, world, server):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    _refresh(pg_client, world, sheet["id"])
    forecast = _block(pg_client, world, sheet["id"])["lines"][0]["sky"]
    typed = pg_client.post(
        f"/call-sheets/{sheet['id']}/overrides", headers=_h(world),
        json={"block_id": "weather-2026-07-14", "key": "2026-07-14", "field": "sky", "value": "Hail expected"},
    )
    assert typed.status_code == 200, typed.text
    line = _block(pg_client, world, sheet["id"])["lines"][0]
    assert line["sky"] == "Hail expected" and line["overridden"] == {"sky": True} and line["bound"] == {"sky": forecast}
    assert "Hail expected" in _preview(pg_client, world, sheet["id"])["html"]
    back = pg_client.post(
        f"/call-sheets/{sheet['id']}/overrides/reset", headers=_h(world),
        json={"block_id": "weather-2026-07-14", "key": "2026-07-14", "field": "sky"},
    )
    assert back.status_code == 200, back.text
    assert _block(pg_client, world, sheet["id"])["lines"][0]["sky"] == forecast
