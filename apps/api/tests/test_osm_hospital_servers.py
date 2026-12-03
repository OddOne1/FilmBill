"""E-fixes part 1: the hospital search says what failed, tries more than one
server, logs the real cause without the coordinates, and leaves the last real
attempt for the health line.

Every request goes through a real `httpx.Client` whose transport is a
`MockTransport` — the thing under test (`osm_hospitals.near`: the order of
the servers, the retry, the classification, the log line) runs unchanged;
only the network is replaced. One test (`test_a_real_refused_connection…`)
uses a real socket nobody listens on, so "cannot connect" is also proven
against the real transport.
"""

import logging

import httpx
import pytest

from apps.api.config import settings
from apps.api.routers.health import health_services
from apps.api.services import osm_hospitals

LAT, LNG = "48.208176", "16.373819"
A = "https://overpass-a.example/api/interpreter"
B = "https://overpass-b.example/api/interpreter"
ANSWER = {"elements": [{"type": "node", "id": 7, "lat": 48.2209, "lon": 16.3469, "tags": {"name": "AKH Wien", "emergency": "yes"}}]}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    osm_hospitals._cache.clear()
    osm_hospitals.forget_last_attempt()
    monkeypatch.setattr(settings, "overpass_urls", f"{A},{B}")
    yield
    osm_hospitals._cache.clear()
    osm_hospitals.forget_last_attempt()


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _search(handler, **kw):
    return osm_hospitals.near(LAT, LNG, 30000, client=_client(handler), sleep=lambda s: None, **kw)


def _refused(request):
    raise httpx.ConnectError("[Errno 111] Connection refused", request=request)


def _dns(request):
    raise httpx.ConnectError("[Errno -3] Temporary failure in name resolution", request=request)


def _timeout(request):
    raise httpx.ConnectTimeout("timed out", request=request)


@pytest.mark.parametrize("handler", [_refused, _dns, _timeout], ids=["refused", "dns", "timeout"])
def test_no_server_reachable_says_this_server_cannot_reach_the_map_service(handler):
    with pytest.raises(osm_hospitals.HospitalSearchError) as failed:
        _search(handler)
    assert failed.value.kind == "cannot_connect"
    assert str(failed.value) == "This server cannot reach the map service. Add the hospital by hand."


@pytest.mark.parametrize("status", [429, 502, 503, 504])
def test_a_busy_answer_says_busy(status):
    with pytest.raises(osm_hospitals.HospitalSearchError) as failed:
        _search(lambda request: httpx.Response(status))
    assert failed.value.kind == "busy"
    assert str(failed.value) == "The free map service is busy. Try again in a minute, or add the hospital by hand."


@pytest.mark.parametrize(
    "response",
    [httpx.Response(200, text="<html>not json</html>"), httpx.Response(200, json={"elements": "x"}), httpx.Response(400, text="bad query")],
    ids=["html", "elements-not-a-list", "400"],
)
def test_an_unreadable_answer_says_so(response):
    with pytest.raises(osm_hospitals.HospitalSearchError) as failed:
        _search(lambda request: response)
    assert failed.value.kind == "unreadable"
    assert str(failed.value).startswith("The map service answered with something FilmBill cannot read.")


def test_the_first_server_fails_the_second_answers():
    asked = []

    def handler(request):
        asked.append(str(request.url))
        if request.url.host == "overpass-a.example":
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json=ANSWER)

    found = _search(handler)
    assert [h.name for h in found] == ["AKH Wien"]
    assert asked == [A, B]


def test_a_busy_server_is_asked_once_more_after_a_wait_then_the_next():
    asked, waited = [], []

    def handler(request):
        asked.append(request.url.host)
        return httpx.Response(429) if request.url.host == "overpass-a.example" else httpx.Response(200, json=ANSWER)

    found = osm_hospitals.near(LAT, LNG, 30000, client=_client(handler), sleep=waited.append)
    assert [h.name for h in found] == ["AKH Wien"]
    assert asked == ["overpass-a.example", "overpass-a.example", "overpass-b.example"]
    assert waited == [osm_hospitals.RETRY_WAIT_SECONDS]


def test_a_503_is_not_retried_on_the_same_server():
    asked = []

    def handler(request):
        asked.append(request.url.host)
        return httpx.Response(503)

    with pytest.raises(osm_hospitals.HospitalSearchError):
        _search(handler)
    assert asked == ["overpass-a.example", "overpass-b.example"]


def test_the_budget_stops_the_round():
    asked = []

    def handler(request):
        asked.append(request.url.host)
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(osm_hospitals.HospitalSearchError):
        _search(handler, budget_seconds=0)
    assert asked == []


def test_mixed_failures_busy_wins_over_cannot_connect():
    def handler(request):
        if request.url.host == "overpass-a.example":
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(504)

    with pytest.raises(osm_hospitals.HospitalSearchError) as failed:
        _search(handler)
    assert failed.value.kind == "busy"


def test_the_log_line_names_the_cause_and_never_the_coordinates(caplog):
    caplog.set_level(logging.WARNING, logger="apps.api.services.osm_hospitals")
    with pytest.raises(osm_hospitals.HospitalSearchError):
        _search(_refused)
    lines = [r.getMessage() for r in caplog.records if r.name == "apps.api.services.osm_hospitals"]
    assert len(lines) == 2
    first = lines[0]
    # The positive markers: host, kind, the exception class, elapsed time.
    assert "host=overpass-a.example" in first
    assert "kind=cannot_connect" in first
    assert "error=ConnectError" in first
    assert "elapsed=" in first
    assert all(r.levelno == logging.WARNING for r in caplog.records if r.name == "apps.api.services.osm_hospitals")
    # And the coordinates, in any of their spellings, in none of them.
    for line in lines:
        for fragment in ("48.208", "16.373", "48.21", "16.37"):
            assert fragment not in line, line


def test_a_real_refused_connection_is_cannot_connect(monkeypatch):
    """Through the real transport: port 9 on localhost has no listener."""
    monkeypatch.setattr(settings, "overpass_urls", "http://127.0.0.1:9/api/interpreter")
    with pytest.raises(osm_hospitals.HospitalSearchError) as failed:
        osm_hospitals.near(LAT, LNG, 30000, sleep=lambda s: None)
    assert failed.value.kind == "cannot_connect"


def test_the_setting_is_a_comma_separated_list(monkeypatch):
    monkeypatch.setattr(settings, "overpass_urls", f" {A} , ,{B}")
    assert osm_hospitals.urls() == [A, B]


def test_the_default_list_has_two_public_servers():
    from apps.api.config import Settings

    default = Settings.model_fields["overpass_urls"].default
    assert default.split(",") == [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.private.coffee/api/interpreter",
    ]


# ─── The health line ────────────────────────────────────────────────────────


def _hospital_line():
    return health_services()["services"][0]


def test_the_health_line_before_any_search_is_not_tried_yet():
    line = _hospital_line()
    assert (line["name"], line["state"], line["checked_at"]) == ("Map services: hospitals (Overpass)", "not_tried", None)
    assert line["hosts"] == ["overpass-a.example", "overpass-b.example"]


def test_the_health_line_follows_the_last_real_attempt():
    with pytest.raises(osm_hospitals.HospitalSearchError):
        _search(_refused)
    line = _hospital_line()
    assert (line["state"], line["detail"]) == (
        "not_reachable",
        "This server cannot reach the map service. Add the hospital by hand.",
    )
    assert line["checked_at"]
    _search(lambda request: httpx.Response(200, json=ANSWER))
    assert (_hospital_line()["state"], _hospital_line()["detail"]) == ("reachable", None)


def test_a_cache_hit_is_not_an_attempt():
    _search(lambda request: httpx.Response(200, json=ANSWER))
    osm_hospitals.forget_last_attempt()
    # Same point again: answered from the cache, nothing sent, nothing noted.
    _search(_refused)
    assert _hospital_line()["state"] == "not_tried"


def test_the_last_attempt_is_shared_through_redis_not_kept_per_process():
    """The real Redis (CI has one): another worker process, which never ran
    the search, must read the same line. Simulated by clearing this
    process's memory after the search."""
    import json

    from apps.api.services.redis_service import get_redis

    with pytest.raises(osm_hospitals.HospitalSearchError):
        _search(_refused)
    stored = get_redis().get(osm_hospitals.LAST_ATTEMPT_KEY)
    assert json.loads(stored)["kind"] == "cannot_connect"
    osm_hospitals._last.clear()
    assert _hospital_line()["state"] == "not_reachable"
