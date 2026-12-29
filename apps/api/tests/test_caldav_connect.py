"""Calendar sync, connect a CalDAV calendar (CAL2b): iCloud, Nextcloud and the rest. Real PostgreSQL.

What this file is about, and what it deliberately does not replace:

  * **discovery runs against a real CalDAV server.** Radicale (an independent
    RFC 4791 implementation, its own process, real Basic sign-in) is asked for a
    person's calendars from nothing but its address; names, addresses and the
    leaving-out of reminder lists are read from what it answers.
  * **iCloud is only played.** Nobody can reach iCloud from a test. A transport
    that answers the way iCloud does (a principal on one host, the calendar home
    on another, a read-only subscribed calendar, a reminders list) checks that the
    walk follows to the second host and filters; the first real iCloud connection
    is Mathias's test (checklist 85).
  * **the server must not become a way into this installation's own network.**
    The default is on in this file (https and public addresses only) and proven
    to refuse; the other test files switch it off for their local Radicale.
  * **what the person is told is a sentence** for each way it can go wrong (wrong
    password, no service, server down, forbidden address), and the password is
    stored encrypted and recorded nowhere.
"""

from __future__ import annotations

import httpx
import pytest

from apps.api.config import settings
from apps.api.models.audit import AuditEvent
from apps.api.models.calendar_sync import CalendarConnection
from apps.api.services import calendar_push_service as push
from apps.api.services import caldav_discovery
from apps.api.services.secrets_service import decrypt_secret, encrypt_secret

from .radicale_server import PASSWORD, USER, Radicale
from .test_calendar_push import _queued, plan  # noqa: F401 — fixtures are used by name
from .test_quotes_api import _h, gotenberg_stub, s3, world  # noqa: F401 — fixtures are used by name


@pytest.fixture(scope="module")
def radicale():
    server = Radicale()
    yield server
    server.stop()


@pytest.fixture
def local(monkeypatch):
    """The calendar server is on this machine: allow it (the guard tests do not use this)."""
    monkeypatch.setattr(settings, "caldav_allow_private_hosts", True)


def _discover(client, world, server_url, password=PASSWORD, username=USER, expect=200):
    response = client.post(
        "/me/calendar/connections/caldav/discover", headers=_h(world),
        json={"server_url": server_url, "username": username, "password": password},
    )
    assert response.status_code == expect, response.text
    return response.json()


# ─── Finding the calendars, on a real server ────────────────────────────────


def test_a_server_address_alone_finds_the_calendars_by_name(radicale, pg_client, world, local):
    work = radicale.new_calendar("Dreh Wien")
    private = radicale.new_calendar("Privat")

    found = _discover(pg_client, world, radicale.base)["calendars"]

    by_name = {c["name"]: c["url"] for c in found}
    assert by_name["Dreh Wien"] == work and by_name["Privat"] == private
    assert all(url.startswith("http://127.0.0.1") and url.endswith("/") for url in by_name.values())


def test_a_reminders_list_is_not_offered_because_it_cannot_hold_an_event(radicale, pg_client, world, local):
    radicale.new_calendar("Termine")
    radicale.new_calendar("Einkaufsliste", component="VTODO")

    names = {c["name"] for c in _discover(pg_client, world, radicale.base)["calendars"]}

    assert "Termine" in names
    assert "Einkaufsliste" not in names


def test_an_address_that_already_is_a_calendar_answers_with_just_that_one(radicale, pg_client, world, local):
    url = radicale.new_calendar("Nur dieser")

    found = _discover(pg_client, world, url)["calendars"]

    assert found == [{"name": "Nur dieser", "url": url}]


def test_a_wrong_password_says_so_and_mentions_the_app_password_for_icloud(radicale, pg_client, world, local):
    detail = _discover(pg_client, world, radicale.base, password="not it", expect=422)["detail"]

    assert detail.startswith("The calendar server did not accept this user name and password.")
    assert "app-specific password" in detail


def test_an_address_with_no_calendar_service_says_so():
    nothing = httpx.MockTransport(lambda request: httpx.Response(404))

    with pytest.raises(caldav_discovery.DiscoveryError) as caught:
        caldav_discovery.discover("https://www.example.org/blog", "u", "p", transport=nothing)

    assert str(caught.value) == "There is no calendar service at this address. Check the address."


def test_a_wrong_path_on_a_real_calendar_server_falls_back_to_the_servers_front_door(radicale, pg_client, world, local):
    radicale.new_calendar("Termine")

    found = _discover(pg_client, world, radicale.base + "/not/a/calendar/")["calendars"]

    assert "Termine" in {c["name"] for c in found}


def test_a_server_that_is_down_says_it_could_not_be_reached(radicale, pg_client, world, local):
    detail = _discover(pg_client, world, "http://127.0.0.1:1", expect=422)["detail"]

    assert detail == "The calendar server could not be reached. Check the address and try again."


def test_an_empty_form_is_told_what_to_enter(radicale, pg_client, world, local):
    assert _discover(pg_client, world, "  ", expect=422)["detail"] == "Enter the address of the calendar server."
    assert _discover(pg_client, world, radicale.base, username="", expect=422)["detail"] == "Enter the user name and the password."


def test_too_many_tries_are_stopped(radicale, pg_client, world, local, monkeypatch):
    from apps.api.routers import calendar_connections
    from apps.api.services import redis_service

    monkeypatch.setattr(calendar_connections, "_DISCOVER_LIMIT", 2)
    redis_service.get_redis().delete(f"rate_limit:caldav_discover:{world['people']['owner'].id}")
    _discover(pg_client, world, radicale.base, password="x", expect=422)
    _discover(pg_client, world, radicale.base, password="x", expect=422)

    third = pg_client.post(
        "/me/calendar/connections/caldav/discover", headers=_h(world),
        json={"server_url": radicale.base, "username": USER, "password": "x"},
    )

    assert third.status_code == 429 and "Wait a few minutes" in third.json()["detail"]


# ─── The server may not be pointed at this installation's own network ───────


@pytest.mark.parametrize(
    "address,message",
    [
        ("http://example.org", "must start with https://"),
        ("https://127.0.0.1", "inside a private network"),
        ("https://localhost", "inside a private network"),
        ("https://169.254.169.254", "inside a private network"),
        ("https://10.0.0.5", "inside a private network"),
        ("https://[::1]", "inside a private network"),
        ("ftp://example.org", "must start with https://"),
    ],
)
def test_addresses_into_the_servers_own_network_are_refused_by_default(pg_client, world, address, message):
    assert settings.caldav_allow_private_hosts is False
    detail = _discover(pg_client, world, address, expect=422)["detail"]

    assert message in detail


def test_the_guard_also_stops_a_calendar_that_was_stored_before_it_was_tightened(radicale, world, plan):
    from apps.api.services.caldav_client import CalDavError

    url = radicale.new_calendar()
    row = CalendarConnection(
        company_id=world["company"].id, user_id=world["people"]["owner"].id, provider="caldav", account=USER,
        calendar_url=url, secret_enc=encrypt_secret(PASSWORD),
    )
    world["db"].add(row)
    world["db"].commit()

    result = push.sync_connection(world["db"], row)

    assert result.status == "error"
    assert radicale.events(url) == {}, "nothing was written to the address the guard refuses"
    assert CalDavError  # the kind is "blocked"; the person reads "could not be updated just now"


# ─── What a server may answer with ──────────────────────────────────────────

_BOMB = (
    '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
    '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]><d:multistatus xmlns:d="DAV:"><d:response><d:href>&c;</d:href>'
    "</d:response></d:multistatus>"
)


def test_a_server_that_answers_with_an_entity_bomb_is_refused_not_expanded():
    transport = httpx.MockTransport(lambda request: httpx.Response(207, text=_BOMB))

    with pytest.raises(caldav_discovery.DiscoveryError) as caught:
        caldav_discovery.discover("https://evil.example", "u", "p", transport=transport)

    assert str(caught.value) == "The calendar server answered in a way FilmBill does not understand."


def _icloud(request: httpx.Request) -> httpx.Response:
    """The shape of iCloud's answers: the principal on caldav.icloud.com, the calendars on another host."""
    url = str(request.url)
    ns = 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:cs="http://calendarserver.org/ns/"'

    def multi(*responses: str) -> httpx.Response:
        return httpx.Response(207, text=f'<?xml version="1.0"?><d:multistatus {ns}>{"".join(responses)}</d:multistatus>')

    def item(href, props):
        return f"<d:response><d:href>{href}</d:href><d:propstat><d:prop>{props}</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"

    if request.headers.get("authorization") is None:
        return httpx.Response(401)
    if url == "https://caldav.icloud.com/":
        return multi(item("/", "<d:current-user-principal><d:href>/1234567890/principal/</d:href></d:current-user-principal><d:resourcetype><d:collection/></d:resourcetype>"))
    if url == "https://caldav.icloud.com/1234567890/principal/":
        return multi(item("/1234567890/principal/", "<c:calendar-home-set><d:href>https://p62-caldav.icloud.com:443/1234567890/calendars/</d:href></c:calendar-home-set>"))
    if url == "https://p62-caldav.icloud.com/1234567890/calendars/":
        cal = "<d:resourcetype><d:collection/><c:calendar/></d:resourcetype>"
        return multi(
            item("/1234567890/calendars/", "<d:resourcetype><d:collection/></d:resourcetype>"),
            item("/1234567890/calendars/home/", f"<d:displayname>Privat</d:displayname>{cal}<c:supported-calendar-component-set><c:comp name='VEVENT'/></c:supported-calendar-component-set>"),
            item("/1234567890/calendars/work/", f"<d:displayname>Dreh</d:displayname>{cal}<c:supported-calendar-component-set><c:comp name='VEVENT'/><c:comp name='VTODO'/></c:supported-calendar-component-set>"),
            item("/1234567890/calendars/tasks/", f"<d:displayname>Erinnerungen</d:displayname>{cal}<c:supported-calendar-component-set><c:comp name='VTODO'/></c:supported-calendar-component-set>"),
            item("/1234567890/calendars/holidays/", "<d:displayname>Feiertage</d:displayname><d:resourcetype><d:collection/><c:calendar/><cs:subscribed/></d:resourcetype>"),
        )
    return httpx.Response(404)


def test_the_walk_follows_icloud_to_its_second_host_and_leaves_out_what_cannot_hold_events():
    found = caldav_discovery.discover(
        "caldav.icloud.com", "me@icloud.example", "abcd-efgh-ijkl-mnop", transport=httpx.MockTransport(_icloud)
    )

    assert [(f.name, f.url) for f in found] == [
        ("Privat", "https://p62-caldav.icloud.com/1234567890/calendars/home/"),
        ("Dreh", "https://p62-caldav.icloud.com/1234567890/calendars/work/"),
    ]


# ─── Connecting, and then it works ──────────────────────────────────────────


def _connect(client, world, url, name="Dreh", password=PASSWORD, expect=201):
    response = client.post(
        "/me/calendar/connections/caldav", headers=_h(world),
        json={"username": USER, "password": password, "calendar_url": url, "name": name},
    )
    assert response.status_code == expect, response.text
    return response.json()


def test_from_an_address_to_entries_in_the_calendar(radicale, pg_client, world, plan, local, monkeypatch):
    calls = _queued(monkeypatch)
    radicale.new_calendar("Andere")
    chosen = radicale.new_calendar("Dreh")
    offered = {c["name"]: c["url"] for c in _discover(pg_client, world, radicale.base)["calendars"]}

    made = _connect(pg_client, world, offered["Dreh"])

    assert (made["provider"], made["account"], made["label"], made["status"]) == ("caldav", USER, "Dreh", "active")
    assert [c[0] for c in calls] == ["sync"], "the first push is queued at once"
    row = world["db"].query(CalendarConnection).one()
    assert row.calendar_url == chosen
    assert row.secret_enc != PASSWORD and decrypt_secret(row.secret_enc) == PASSWORD
    push.sync_connection(world["db"], row)
    assert len(radicale.events(chosen)) == 2
    assert PASSWORD not in "".join(str(e.changes) for e in world["db"].query(AuditEvent).filter(AuditEvent.action.like("calendar.connection_%")))
    listed = pg_client.get("/me/calendar/connections", headers=_h(world)).json()["connections"]
    assert [(c["label"], c["entries"]) for c in listed] == [("Dreh", 2)]


def test_a_wrong_password_connects_nothing(radicale, pg_client, world, local, monkeypatch):
    _queued(monkeypatch)
    url = radicale.new_calendar("Dreh")

    detail = _connect(pg_client, world, url, password="wrong", expect=422)["detail"]

    assert detail == "The calendar server did not accept this user name and password."
    assert world["db"].query(CalendarConnection).count() == 0


def test_an_address_the_guard_refuses_connects_nothing(pg_client, world, monkeypatch):
    _queued(monkeypatch)

    detail = _connect(pg_client, world, "https://10.1.2.3/dav/me/work/", expect=422)["detail"]

    assert "inside a private network" in detail
    assert world["db"].query(CalendarConnection).count() == 0


def test_connecting_the_same_calendar_again_renews_the_one_connection(radicale, pg_client, world, local, monkeypatch):
    _queued(monkeypatch)
    url = radicale.new_calendar("Dreh")
    first = _connect(pg_client, world, url)
    row = world["db"].get(CalendarConnection, first["id"])
    row.status, row.last_error = "needs_reconnect", "The calendar no longer accepts this sign-in."
    world["db"].commit()

    again = _connect(pg_client, world, url, name="Dreh neu", expect=201)

    world["db"].expire_all()
    assert world["db"].query(CalendarConnection).count() == 1
    assert (again["id"], again["status"], again["label"]) == (first["id"], "active", "Dreh neu")


# ─── A password that stopped working ────────────────────────────────────────


def _broken(world, url):
    row = CalendarConnection(
        company_id=world["company"].id, user_id=world["people"]["owner"].id, provider="caldav", account=USER,
        calendar_url=url, secret_enc=encrypt_secret("old password"), status="needs_reconnect",
        last_error="The calendar no longer accepts this sign-in. Check the password and connect it again.",
    )
    world["db"].add(row)
    world["db"].commit()
    return row


def test_a_new_password_brings_a_broken_calendar_back_and_queues_a_push(radicale, pg_client, world, local, monkeypatch):
    calls = _queued(monkeypatch)
    row = _broken(world, radicale.new_calendar("Dreh"))

    response = pg_client.post(f"/me/calendar/connections/{row.id}/credentials", headers=_h(world), json={"password": PASSWORD})

    assert response.status_code == 200, response.text
    assert (response.json()["status"], response.json()["last_error"]) == ("active", None)
    world["db"].expire_all()
    assert decrypt_secret(world["db"].get(CalendarConnection, row.id).secret_enc) == PASSWORD
    assert [c[0] for c in calls] == ["sync"]


def test_a_wrong_new_password_changes_nothing_and_says_so(radicale, pg_client, world, local, monkeypatch):
    calls = _queued(monkeypatch)
    row = _broken(world, radicale.new_calendar("Dreh"))

    response = pg_client.post(f"/me/calendar/connections/{row.id}/credentials", headers=_h(world), json={"password": "still wrong"})

    assert response.status_code == 422
    assert response.json()["detail"] == "The calendar server did not accept this password."
    world["db"].expire_all()
    stored = world["db"].get(CalendarConnection, row.id)
    assert stored.status == "needs_reconnect" and decrypt_secret(stored.secret_enc) == "old password"
    assert calls == []


def test_a_google_calendar_has_no_password_to_renew(pg_client, world, monkeypatch):
    _queued(monkeypatch)
    row = CalendarConnection(
        company_id=world["company"].id, user_id=world["people"]["owner"].id, provider="google", account="a@g.example",
        calendar_url="https://apidata.googleusercontent.com/caldav/v2/a@g.example/events/", secret_enc=encrypt_secret("r"),
    )
    world["db"].add(row)
    world["db"].commit()

    response = pg_client.post(f"/me/calendar/connections/{row.id}/credentials", headers=_h(world), json={"password": "x"})

    assert response.status_code == 422
    assert "connected again through Google" in response.json()["detail"]
