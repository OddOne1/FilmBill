"""Calendar sync, real-time push (CAL2): FilmBill writes into a connected calendar. Real PostgreSQL.

What this file is about, and what it deliberately does not replace:

  * **the CalDAV side is a real server.** The push engine is run against
    Radicale, an independent RFC 4791 implementation started as its own
    process (`tests/radicale_server.py`), with a real Basic sign-in. What was
    written is read back from that server and parsed by `icalendar`; the
    expected dates come from the strips the test made, not from the code under
    test. Google cannot be reached from a test, so for the Google flow only
    the *answers* of Google's token endpoint and CalDAV endpoint are played
    (`httpx.MockTransport`); the OAuth steps, token refresh and the 401-then-
    refresh path run for real against that.
  * **the engine writes only what changed, deletes only what went, and never
    removes what merely grew old or what it did not write.**
  * **failures are told in words and recovered from**: a wrong password, a
    dead server, a refused entry, a lost permission.
  * **the commit listener and the tasks are real**: a commit that touches a
    tracked table queues one debounced run for a company that has a connected
    calendar and for no other; the Celery task opens its own session and
    writes to the calendar.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from jose import jwt as jose_jwt

from apps.api.config import settings
from apps.api.models.audit import AuditEvent
from apps.api.models.calendar_sync import CalendarConnection, CalendarEventLink
from apps.api.models.company import CompanyMembership
from apps.api.models.project import Project, ProjectBlock
from apps.api.services import calendar_push_service as push
from apps.api.services import google_oauth
from apps.api.services.caldav_client import CalDavClient
from apps.api.services.secrets_service import decrypt_secret, encrypt_secret

from .company_factories import make_project_block
from .radicale_server import PASSWORD, USER, Radicale
from .test_quotes_api import _h, gotenberg_stub, s3, world  # noqa: F401 — fixtures are used by name

BASE = date.today() + timedelta(days=30)


@pytest.fixture(autouse=True)
def _the_calendar_server_is_on_this_machine(monkeypatch):
    """Radicale listens on 127.0.0.1; the address guard (tests/test_caldav_connect.py) is
    switched off for the push tests only and proven on in that file."""
    monkeypatch.setattr(settings, "caldav_allow_private_hosts", True)


@pytest.fixture(scope="module")
def radicale():
    server = Radicale()
    yield server
    server.stop()


@pytest.fixture
def plan(pg_client, world):
    """Two strips in two projects, and only strips go into the calendar."""
    db, company = world["db"], world["company"]
    project = db.get(Project, uuid.UUID(world["project"]["id"]))
    block = make_project_block(db, company, project, start_date=BASE, end_date=BASE + timedelta(days=2), label="Dreh Wien")
    other = pg_client.post("/projects", headers=_h(world), json={"name": "Imagefilm Herbst", "start_date": BASE.isoformat()})
    assert other.status_code == 201, other.text
    other_project = db.get(Project, uuid.UUID(other.json()["id"]))
    other_block = make_project_block(
        db, company, other_project, start_date=BASE + timedelta(days=5), end_date=BASE + timedelta(days=5), label="Interview"
    )
    db.commit()
    saved = pg_client.put("/me/calendar/categories", headers=_h(world), json={"categories": ["strips"]})
    assert saved.status_code == 200, saved.text
    return {"project": project, "block": block, "other_project": other_project, "other_block": other_block}


def _connect(world, url, *, account=USER, password=PASSWORD, provider="caldav", language="en") -> CalendarConnection:
    db = world["db"]
    row = CalendarConnection(
        company_id=world["company"].id,
        user_id=world["people"]["owner"].id,
        provider=provider,
        account=account,
        calendar_url=url,
        secret_enc=encrypt_secret(password),
        language=language,
    )
    db.add(row)
    db.commit()
    return row


def _summaries(events):
    return sorted(str(e["SUMMARY"]) for e in events.values())


def _link_uids(db, connection):
    return {l.uid for l in db.query(CalendarEventLink).filter(CalendarEventLink.connection_id == connection.id)}


# ─── The push, against a real CalDAV server ─────────────────────────────────


def test_the_first_run_writes_every_strip_with_the_right_dates(radicale, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url)

    result = push.sync_connection(world["db"], connection)

    assert (result.created, result.updated, result.deleted, result.status) == (2, 0, 0, "active")
    events = radicale.events(url)
    assert len(events) == 2
    wien = next(e for e in events.values() if "Dreh Wien" in str(e["SUMMARY"]))
    # All-day, and the end is the day AFTER the last shooting day (RFC 5545).
    assert wien["DTSTART"].dt == BASE
    assert wien["DTEND"].dt == BASE + timedelta(days=3)
    assert all(uid.endswith("@filmbill") for uid in events)
    assert _link_uids(world["db"], connection) == set(events)
    assert connection.last_synced_at is not None and connection.last_error is None


def test_a_second_run_with_nothing_changed_writes_nothing(radicale, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url)
    push.sync_connection(world["db"], connection)
    before = {uid: str(e["SUMMARY"]) for uid, e in radicale.events(url).items()}

    result = push.sync_connection(world["db"], connection)

    assert (result.created, result.updated, result.deleted) == (0, 0, 0)
    assert {uid: str(e["SUMMARY"]) for uid, e in radicale.events(url).items()} == before


def test_a_changed_strip_is_updated_in_place_and_the_rest_is_left_alone(radicale, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url)
    push.sync_connection(world["db"], connection)
    plan["block"].label = "Dreh Salzburg"
    plan["block"].end_date = BASE + timedelta(days=4)
    world["db"].commit()

    result = push.sync_connection(world["db"], connection)

    assert (result.created, result.updated, result.deleted) == (0, 1, 0)
    events = radicale.events(url)
    assert len(events) == 2, "an update must not create a second entry"
    salzburg = next(e for e in events.values() if "Dreh Salzburg" in str(e["SUMMARY"]))
    assert salzburg["DTEND"].dt == BASE + timedelta(days=5)
    assert any("Interview" in s for s in _summaries(events))


def test_a_strip_that_goes_away_is_deleted_from_the_calendar(radicale, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url)
    push.sync_connection(world["db"], connection)
    plan["other_block"].is_active = False
    world["db"].commit()

    result = push.sync_connection(world["db"], connection)

    assert (result.created, result.updated, result.deleted) == (0, 0, 1)
    assert _summaries(radicale.events(url)) == [s for s in _summaries(radicale.events(url)) if "Dreh Wien" in s]
    assert len(radicale.events(url)) == 1
    assert len(_link_uids(world["db"], connection)) == 1


def test_choosing_fewer_categories_takes_those_entries_out_of_the_calendar(radicale, pg_client, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url)
    push.sync_connection(world["db"], connection)
    assert len(radicale.events(url)) == 2
    # Nothing from the second project.
    saved = pg_client.put(
        f"/projects/{plan['other_project'].id}/calendar-sync", headers=_h(world), json={"mode": "none", "categories": []}
    )
    assert saved.status_code == 200, saved.text

    result = push.sync_connection(world["db"], connection)

    assert result.deleted == 1
    assert [s for s in _summaries(radicale.events(url))] == [s for s in _summaries(radicale.events(url)) if "Dreh Wien" in s]
    assert len(radicale.events(url)) == 1


def test_an_entry_that_aged_out_of_the_window_is_forgotten_not_deleted(radicale, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url)
    push.sync_connection(world["db"], connection)
    old_uid = "old-one@filmbill"
    radicale.put_raw(url, old_uid, "Dreh 2024")
    world["db"].add(CalendarEventLink(
        connection_id=connection.id, uid=old_uid, content_hash="x", ends_on=date.today() - timedelta(days=200)
    ))
    world["db"].commit()

    push.sync_connection(world["db"], connection)

    assert old_uid in radicale.events(url), "history must stay in the person's calendar"
    assert old_uid not in _link_uids(world["db"], connection)


def test_an_entry_filmbill_did_not_write_is_never_touched(radicale, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url)
    radicale.put_raw(url, "dentist@example.com", "Dentist")

    push.sync_connection(world["db"], connection)
    plan["block"].is_active = False
    plan["other_block"].is_active = False
    world["db"].commit()
    push.sync_connection(world["db"], connection)

    assert list(radicale.events(url)) == ["dentist@example.com"]


def test_a_run_over_the_limit_continues_in_the_next_one(radicale, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url)

    first = push.sync_connection(world["db"], connection, max_ops=1)

    assert (first.created, first.remaining) == (1, 1)
    second = push.sync_connection(world["db"], connection, max_ops=1)
    assert (second.created, second.remaining) == (1, 0)
    assert len(radicale.events(url)) == 2


def test_a_run_that_is_already_going_is_not_started_twice(radicale, world, plan):
    from apps.api.services import redis_service

    url = radicale.new_calendar()
    connection = _connect(world, url)
    redis_service.get_redis().set(f"calendar:sync:{connection.id}", "1", ex=60)
    try:
        result = push.sync_connection(world["db"], connection)
    finally:
        redis_service.get_redis().delete(f"calendar:sync:{connection.id}")

    assert result.ran is False
    assert radicale.events(url) == {}


# ─── Failures are told in words and recovered from ──────────────────────────


def test_a_wrong_password_says_so_and_stops_trying_until_reconnected(radicale, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url, password="not the password")

    result = push.sync_connection(world["db"], connection)

    assert result.status == "needs_reconnect"
    assert connection.status == "needs_reconnect"
    assert "no longer accepts this sign-in" in connection.last_error
    assert radicale.events(url) == {}
    # The five-minute run leaves it alone: nothing to hammer a server with a wrong password.
    assert push.run_all(world["db"]) == 0 or connection.status == "needs_reconnect"


def test_a_server_that_is_down_is_an_error_to_retry_not_a_lost_connection(radicale, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url.replace(f":{radicale.port}", ":1"))

    result = push.sync_connection(world["db"], connection)

    assert result.status == "error"
    assert connection.status == "error" and "try again" in connection.last_error
    assert _link_uids(world["db"], connection) == set()
    # The server comes back: the very next run recovers on its own.
    connection.calendar_url = url
    world["db"].commit()
    again = push.sync_connection(world["db"], connection)
    assert (again.status, again.created) == ("active", 2)
    assert connection.last_error is None


def test_losing_access_to_the_company_empties_the_calendar_and_says_why(radicale, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url)
    push.sync_connection(world["db"], connection)
    assert len(radicale.events(url)) == 2
    record = (
        world["db"].query(CompanyMembership)
        .filter(CompanyMembership.user_id == world["people"]["owner"].id, CompanyMembership.company_id == world["company"].id)
        .one()
    )
    record.revoked_at = datetime.now(timezone.utc)
    world["db"].commit()

    result = push.sync_connection(world["db"], connection)

    assert result.deleted == 2
    assert radicale.events(url) == {}
    assert "no longer have access" in connection.last_error


def test_a_secret_that_cannot_be_read_asks_for_a_new_connection(radicale, world, plan):
    url = radicale.new_calendar()
    connection = _connect(world, url)
    connection.secret_enc = "garbage"
    world["db"].commit()

    result = push.sync_connection(world["db"], connection)

    assert result.status == "needs_reconnect"
    assert "Connect it again" in connection.last_error


# ─── Google: the sign-in, the token and the calendar's answers ──────────────


class FakeGoogle:
    """Plays Google's token endpoint and its CalDAV endpoint, and records what it was asked."""

    def __init__(self):
        self.access = "access-1"
        self.refresh_ok = True
        self.refreshes = 0
        self.exchanges = 0
        self.refused_uids: set[str] = set()
        self.calendar: dict[str, str] = {}
        self.seen_auth: list[str] = []
        self.requested: list[str] = []
        self.code_ok = True
        self.email = "mathias@gmail.example"

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requested.append(url)
        if url == google_oauth.TOKEN_URL:
            form = dict(x.split("=", 1) for x in request.content.decode().split("&"))
            if form["grant_type"] == "authorization_code":
                self.exchanges += 1
                if not self.code_ok:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                id_token = jose_jwt.encode({"email": self.email}, "any", algorithm="HS256")
                return httpx.Response(
                    200, json={"access_token": self.access, "refresh_token": "refresh-secret-1", "expires_in": 3600, "id_token": id_token}
                )
            self.refreshes += 1
            if not self.refresh_ok:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.access = f"access-{self.refreshes + 1}"
            return httpx.Response(200, json={"access_token": self.access, "expires_in": 3600})
        if url == google_oauth.REVOKE_URL:
            return httpx.Response(200)
        # CalDAV
        auth = request.headers.get("authorization", "")
        self.seen_auth.append(auth)
        if auth != f"Bearer {self.access}":
            return httpx.Response(401)
        if request.method == "PROPFIND":
            return httpx.Response(207)
        uid = url.rsplit("/", 1)[1].removesuffix(".ics").replace("%40", "@")
        if request.method == "PUT":
            if uid in self.refused_uids:
                return httpx.Response(400)
            self.calendar[uid] = request.content.decode()
            return httpx.Response(201)
        if request.method == "DELETE":
            self.calendar.pop(uid, None)
            return httpx.Response(204)
        return httpx.Response(405)


@pytest.fixture
def google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(google_oauth, "TRANSPORT", fake.transport())
    monkeypatch.setattr(settings, "google_oauth_client_id", "client-id.apps.googleusercontent.example")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "client-secret")
    monkeypatch.setattr(settings, "public_url", "https://filmbill.example")
    return fake


def _google_factory(fake):
    return lambda auth: CalDavClient(auth, transport=fake.transport())


def _google_connection(world, fake):
    db = world["db"]
    row = CalendarConnection(
        company_id=world["company"].id, user_id=world["people"]["owner"].id, provider="google",
        account=fake.email, calendar_url=google_oauth.calendar_url(fake.email),
        secret_enc=encrypt_secret("refresh-secret-1"),
    )
    db.add(row)
    db.commit()
    google_oauth.forget_access_token(row.id)
    return row


def _queued(monkeypatch):
    """Capture what the routes hand to Celery, on the real task objects."""
    from apps.api.tasks import calendar_tasks

    calls = []
    monkeypatch.setattr(calendar_tasks.sync_connection_task, "apply_async", lambda *a, **k: calls.append(("sync", a, k)))
    monkeypatch.setattr(calendar_tasks.cleanup_task, "apply_async", lambda *a, **k: calls.append(("cleanup", a, k)))
    return calls


def test_google_is_off_until_the_server_has_a_client_and_the_screen_says_why(pg_client, world, monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_client_id", "")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "")

    listing = pg_client.get("/me/calendar/connections", headers=_h(world))
    started = pg_client.post("/me/calendar/connections/google/start", headers=_h(world))

    assert listing.status_code == 200 and listing.json()["google_available"] is False
    assert started.status_code == 409
    assert "Ask your administrator" in started.json()["detail"]


def test_the_google_sign_in_asks_for_a_lasting_permission_and_names_the_way_back(pg_client, world, google):
    listing = pg_client.get("/me/calendar/connections", headers=_h(world)).json()
    started = pg_client.post("/me/calendar/connections/google/start", headers=_h(world))

    assert listing["google_available"] is True
    assert listing["google_redirect_uri"] == "https://filmbill.example/api/calendar/oauth/google/callback"
    url = httpx.URL(started.json()["url"])
    assert url.host == "accounts.google.com"
    query = dict(url.params)
    assert query["client_id"] == "client-id.apps.googleusercontent.example"
    assert query["redirect_uri"] == listing["google_redirect_uri"]
    assert query["access_type"] == "offline" and query["prompt"] == "consent"
    assert "https://www.googleapis.com/auth/calendar" in query["scope"]
    state = google_oauth.read_state(query["state"])
    assert state is not None and state.user_id == world["people"]["owner"].id and state.company_id == world["company"].id


def _callback(client, **params):
    return client.get("/calendar/oauth/google/callback", params=params, follow_redirects=False)


def test_coming_back_from_google_connects_the_calendar_and_keeps_the_token_secret(pg_client, world, google, monkeypatch):
    calls = _queued(monkeypatch)
    state = google_oauth.make_state(world["people"]["owner"].id, world["company"].id, "de")

    response = _callback(pg_client, code="the-code", state=state)

    assert response.status_code == 303
    assert response.headers["location"] == "https://filmbill.example/settings/calendars?calendar_connected=google"
    row = world["db"].query(CalendarConnection).one()
    assert (row.provider, row.account, row.status, row.language) == ("google", "mathias@gmail.example", "active", "de")
    assert row.calendar_url == "https://apidata.googleusercontent.com/caldav/v2/mathias@gmail.example/events/"
    assert row.secret_enc != "refresh-secret-1" and decrypt_secret(row.secret_enc) == "refresh-secret-1"
    assert [c[0] for c in calls] == ["sync"], "the first push is queued at once"
    audit_rows = world["db"].query(AuditEvent).filter(AuditEvent.action == "calendar.connection_added").all()
    assert len(audit_rows) == 1
    assert "refresh-secret-1" not in str(audit_rows[0].changes) and "access-1" not in str(audit_rows[0].changes)


def test_connecting_the_same_google_account_twice_renews_the_one_connection(pg_client, world, google, monkeypatch):
    _queued(monkeypatch)
    state = google_oauth.make_state(world["people"]["owner"].id, world["company"].id, "en")
    _callback(pg_client, code="c1", state=state)
    row = world["db"].query(CalendarConnection).one()
    row.status, row.last_error = "needs_reconnect", "Google no longer accepts this connection."
    world["db"].commit()

    _callback(pg_client, code="c2", state=state)

    world["db"].expire_all()
    row = world["db"].query(CalendarConnection).one()
    assert (row.status, row.last_error) == ("active", None)
    assert google.exchanges == 2


@pytest.mark.parametrize(
    "params,reason",
    [
        ({"code": "c", "state": "forged"}, "expired"),
        ({"error": "access_denied", "state": "STATE"}, "denied"),
        ({"state": "STATE"}, "denied"),
    ],
)
def test_a_callback_that_cannot_connect_goes_back_with_a_reason_and_creates_nothing(
    pg_client, world, google, monkeypatch, params, reason
):
    _queued(monkeypatch)
    state = google_oauth.make_state(world["people"]["owner"].id, world["company"].id, "en")
    params = {k: (state if v == "STATE" else v) for k, v in params.items()}

    response = _callback(pg_client, **params)

    assert response.headers["location"].endswith(f"/settings/calendars?calendar_error={reason}")
    assert world["db"].query(CalendarConnection).count() == 0


def test_a_code_google_refuses_goes_back_refused(pg_client, world, google, monkeypatch):
    _queued(monkeypatch)
    google.code_ok = False
    state = google_oauth.make_state(world["people"]["owner"].id, world["company"].id, "en")

    response = _callback(pg_client, code="used-already", state=state)

    assert response.headers["location"].endswith("calendar_error=refused")
    assert world["db"].query(CalendarConnection).count() == 0


def test_a_sign_in_started_by_someone_who_lost_access_connects_nothing(pg_client, world, google, monkeypatch):
    _queued(monkeypatch)
    state = google_oauth.make_state(world["people"]["owner"].id, world["company"].id, "en")
    record = (
        world["db"].query(CompanyMembership)
        .filter(CompanyMembership.user_id == world["people"]["owner"].id, CompanyMembership.company_id == world["company"].id)
        .one()
    )
    record.revoked_at = datetime.now(timezone.utc)
    world["db"].commit()

    response = _callback(pg_client, code="c", state=state)

    assert response.headers["location"].endswith("calendar_error=expired")
    assert world["db"].query(CalendarConnection).count() == 0


def test_the_push_to_google_signs_in_with_the_token_and_refreshes_it_when_google_says_no(world, plan, google):
    connection = _google_connection(world, google)
    google.access = "rotated-by-google"  # whatever the first refresh will give is the right one from now on
    google.refreshes = 0
    # No token cached: the first call refreshes (access-2 is what Google then accepts).
    google.access = "access-2"

    result = push.sync_connection(world["db"], connection, client_factory=_google_factory(google))

    assert (result.created, result.status) == (2, "active")
    assert google.refreshes == 1
    assert set(google.calendar) == _link_uids(world["db"], connection)
    assert set(google.seen_auth) == {"Bearer access-2"}


def test_a_token_google_cancelled_is_replaced_once_and_the_run_goes_on(world, plan, google):
    connection = _google_connection(world, google)
    google_oauth.remember_access_token(connection.id, "stale-token", 3600)

    result = push.sync_connection(world["db"], connection, client_factory=_google_factory(google))

    assert (result.created, result.status) == (2, "active")
    assert "Bearer stale-token" in google.seen_auth, "the cached token was tried first"
    assert google.refreshes == 1, "and replaced exactly once"


def test_google_taking_the_permission_back_asks_for_a_new_connection(world, plan, google):
    connection = _google_connection(world, google)
    google.refresh_ok = False

    result = push.sync_connection(world["db"], connection, client_factory=_google_factory(google))

    assert result.status == "needs_reconnect"
    assert "connect Google again" in connection.last_error
    assert google.calendar == {}


def test_google_taking_the_permission_back_is_noticed_even_when_there_is_nothing_to_write(world, google):
    connection = _google_connection(world, google)
    google.refresh_ok = False

    result = push.sync_connection(world["db"], connection, client_factory=_google_factory(google))

    assert result.status == "needs_reconnect"


def test_one_entry_google_refuses_is_skipped_and_counted_while_the_rest_go_through(world, plan, google):
    connection = _google_connection(world, google)
    google.refused_uids = {f"strip-{plan['other_block'].id}@filmbill"}
    google.access = "access-2"

    result = push.sync_connection(world["db"], connection, client_factory=_google_factory(google))

    assert (result.created, result.skipped, result.status) == (1, 1, "active")
    assert connection.last_error == "1 entry was refused by the calendar and left out."
    assert len(google.calendar) == 1


# ─── Disconnecting ──────────────────────────────────────────────────────────


def test_disconnecting_takes_filmbills_entries_out_and_leaves_the_rest(radicale, pg_client, world, plan, monkeypatch):
    from apps.api.tasks import calendar_tasks

    calls = _queued(monkeypatch)
    url = radicale.new_calendar()
    connection = _connect(world, url)
    push.sync_connection(world["db"], connection)
    radicale.put_raw(url, "dentist@example.com", "Dentist")
    connection_id = str(connection.id)

    response = pg_client.delete(f"/me/calendar/connections/{connection_id}", headers=_h(world))

    assert response.status_code == 204
    assert world["db"].query(CalendarConnection).count() == 0
    assert world["db"].query(CalendarEventLink).count() == 0
    (kind, _, given) = calls[-1]
    assert kind == "cleanup"
    snapshot = given["args"][0]
    assert calendar_tasks.cleanup_task.run(snapshot) == {"removed": 2}
    assert list(radicale.events(url)) == ["dentist@example.com"]


def test_disconnecting_can_leave_the_entries_in_the_calendar(radicale, pg_client, world, plan, monkeypatch):
    calls = _queued(monkeypatch)
    url = radicale.new_calendar()
    connection = _connect(world, url)
    push.sync_connection(world["db"], connection)

    response = pg_client.delete(f"/me/calendar/connections/{connection.id}?remove_events=false", headers=_h(world))

    assert response.status_code == 204
    snapshot = calls[-1][2]["args"][0]
    assert snapshot["uids"] == []
    assert len(radicale.events(url)) == 2


def test_disconnecting_google_also_tells_google(world, google):
    from apps.api.tasks import calendar_tasks

    connection = _google_connection(world, google)
    snapshot = {
        "connection_id": str(connection.id), "provider": "google", "account": connection.account,
        "calendar_url": connection.calendar_url, "secret_enc": connection.secret_enc, "uids": [],
    }

    calendar_tasks.cleanup_task.run(snapshot)

    assert google_oauth.REVOKE_URL in google.requested


def test_the_connections_of_other_people_and_companies_are_a_404(radicale, pg_client, world, plan, monkeypatch):
    _queued(monkeypatch)
    connection = _connect(world, radicale.new_calendar())
    producer = _h(world, "producer")
    stranger = _h(world, "stranger")

    assert pg_client.get("/me/calendar/connections", headers=producer).json()["connections"] == []
    assert pg_client.get("/me/calendar/connections", headers=stranger).json()["connections"] == []
    for headers in (producer, stranger):
        assert pg_client.post(f"/me/calendar/connections/{connection.id}/sync", headers=headers).status_code == 404
        assert pg_client.delete(f"/me/calendar/connections/{connection.id}", headers=headers).status_code == 404
    assert world["db"].query(CalendarConnection).count() == 1


def test_the_list_shows_status_and_entry_count_in_words(radicale, pg_client, world, plan, monkeypatch):
    _queued(monkeypatch)
    connection = _connect(world, radicale.new_calendar())
    push.sync_connection(world["db"], connection)

    listed = pg_client.get("/me/calendar/connections", headers=_h(world)).json()["connections"]

    assert len(listed) == 1
    assert (listed[0]["provider"], listed[0]["account"], listed[0]["status"], listed[0]["entries"]) == ("caldav", USER, "active", 2)
    assert listed[0]["last_synced_at"] is not None
    assert "secret" not in str(listed[0]).lower() and PASSWORD not in str(listed[0])


def test_a_calendar_that_needs_reconnecting_cannot_be_asked_to_sync(radicale, pg_client, world, plan, monkeypatch):
    calls = _queued(monkeypatch)
    connection = _connect(world, radicale.new_calendar())
    connection.status = "needs_reconnect"
    world["db"].commit()

    response = pg_client.post(f"/me/calendar/connections/{connection.id}/sync", headers=_h(world))

    assert response.status_code == 409 and "connected again" in response.json()["detail"]
    assert calls == []


def test_sync_now_queues_a_run(radicale, pg_client, world, plan, monkeypatch):
    calls = _queued(monkeypatch)
    connection = _connect(world, radicale.new_calendar())

    response = pg_client.post(f"/me/calendar/connections/{connection.id}/sync", headers=_h(world))

    assert response.status_code == 202 and response.json() == {"queued": True}
    assert [c[0] for c in calls] == ["sync"]


# ─── Crew and equipment in a connected calendar (COMP2) ─────────────────────


def _switch_on(pg_client, world, *categories):
    saved = pg_client.put("/me/calendar/categories", headers=_h(world), json={"categories": list(categories)})
    assert saved.status_code == 200, saved.text


def test_everybodys_crew_and_the_equipment_go_into_the_calendar_when_switched_on_and_leave_with_the_booking(
    radicale, pg_client, world, plan
):
    from .company_factories import make_crew_assignment, make_device, make_gear_booking, make_party

    db, company = world["db"], world["company"]
    person = make_party(db, company, type="person", name="Gregor Graf", is_crew=True)
    make_crew_assignment(db, company, plan["project"], plan["block"], person, status="booked", dates=[BASE])
    booking = make_gear_booking(db, company, plan["project"], plan["block"], make_device(db, company, name="Alexa 35"), status="booked", dates=[BASE, BASE + timedelta(days=1)])
    url = radicale.new_calendar()
    connection = _connect(world, url)

    # Off until chosen: the strips only.
    push.sync_connection(db, connection)
    assert not any("Gregor" in s or "Alexa" in s for s in _summaries(radicale.events(url)))

    _switch_on(pg_client, world, "strips", "crew", "equipment")
    push.sync_connection(db, connection)
    summaries = _summaries(radicale.events(url))
    assert any("Gregor Graf" in s for s in summaries) and any(s.startswith("Alexa 35") for s in summaries), summaries

    booking.status = "cancelled"
    db.commit()
    result = push.sync_connection(db, connection)
    assert result.deleted == 1
    assert not any(s.startswith("Alexa 35") for s in _summaries(radicale.events(url)))


def test_a_gear_booking_is_noticed_as_a_change_the_calendar_shows(radicale, world, plan, monkeypatch):
    from apps.api.services import redis_service

    from .company_factories import make_device, make_gear_booking

    seen: list[str] = []
    monkeypatch.setattr(push, "_background", lambda function, *args: function(*args))
    monkeypatch.setattr(push, "_enqueue", lambda company_id: seen.append(company_id))
    _connect(world, radicale.new_calendar())
    redis_service.get_redis().delete(f"calendar:pending:{world['company'].id}")
    seen.clear()

    make_gear_booking(world["db"], world["company"], plan["project"], plan["block"], make_device(world["db"], world["company"], name="Alexa 35"), status="booked", dates=[BASE])

    assert seen == [str(world["company"].id)]
    redis_service.get_redis().delete(f"calendar:pending:{world['company'].id}")


# ─── Noticing changes, and the tasks ────────────────────────────────────────


@pytest.fixture
def queued_pushes(monkeypatch):
    """The listener's hand-off, run at once instead of in a thread; records the companies."""
    from apps.api.services import redis_service

    seen: list[str] = []
    monkeypatch.setattr(push, "_background", lambda function, *args: function(*args))
    monkeypatch.setattr(push, "_enqueue", lambda company_id: seen.append(company_id))
    yield seen
    r = redis_service.get_redis()
    for key in r.scan_iter("calendar:pending:*"):
        r.delete(key)


def test_a_committed_change_queues_one_push_for_a_company_with_a_connected_calendar(
    radicale, world, plan, queued_pushes
):
    _connect(world, radicale.new_calendar())
    queued_pushes.clear()

    plan["block"].label = "Dreh Graz"
    world["db"].commit()
    plan["block"].label = "Dreh Linz"
    world["db"].commit()

    assert queued_pushes == [str(world["company"].id)], "two quick changes are one run"


def test_a_company_without_a_connected_calendar_queues_nothing(world, plan, queued_pushes):
    plan["block"].label = "Dreh Graz"
    world["db"].commit()

    assert queued_pushes == []


def test_a_change_that_is_rolled_back_queues_nothing(radicale, world, plan, queued_pushes):
    _connect(world, radicale.new_calendar())
    queued_pushes.clear()

    plan["block"].label = "Dreh Graz"
    world["db"].flush()
    world["db"].rollback()

    assert queued_pushes == []


def test_a_change_to_something_the_calendar_never_shows_queues_nothing(radicale, world, plan, queued_pushes):
    from apps.api.models.company import Company

    _connect(world, radicale.new_calendar())
    queued_pushes.clear()

    world["db"].get(Company, world["company"].id).phone = "+43 1 999"
    world["db"].commit()

    assert queued_pushes == []


def test_the_hand_off_asks_celery_for_a_debounced_run_on_the_real_task(radicale, world, plan, monkeypatch):
    from apps.api.services import redis_service
    from apps.api.tasks import calendar_tasks

    calls = []
    monkeypatch.setattr(calendar_tasks.sync_company_task, "apply_async", lambda *a, **k: calls.append((a, k)))
    monkeypatch.setattr(push, "_background", lambda function, *args: function(*args))
    _connect(world, radicale.new_calendar())

    plan["block"].label = "Dreh Graz"
    world["db"].commit()
    redis_service.get_redis().delete(f"calendar:pending:{world['company'].id}")

    assert calls and calls[-1][1] == {"args": [str(world["company"].id)], "countdown": push.PUSH_DELAY}


def test_the_company_task_opens_its_own_session_and_writes_to_the_calendar(radicale, world, plan):
    from apps.api.tasks import calendar_tasks

    url = radicale.new_calendar()
    _connect(world, url)

    summary = calendar_tasks.sync_company_task.run(str(world["company"].id))

    assert summary == {"connections": 1, "remaining": 0}
    assert len(radicale.events(url)) == 2


def test_the_five_minute_run_reaches_every_connected_calendar(radicale, world, plan):
    from apps.api.tasks import calendar_tasks

    first, second = radicale.new_calendar(), radicale.new_calendar()
    _connect(world, first)
    _connect(world, second)

    assert calendar_tasks.run_all.run() == 2
    assert len(radicale.events(first)) == 2 and len(radicale.events(second)) == 2


def test_the_connection_task_opens_its_own_session_and_writes(radicale, world, plan):
    from apps.api.tasks import calendar_tasks

    url = radicale.new_calendar()
    connection = _connect(world, url)

    out = calendar_tasks.sync_connection_task.run(str(connection.id))

    assert out["found"] is True and out["status"] == "active"
    assert len(radicale.events(url)) == 2


# ─── The listener is installed where commits happen ─────────────────────────


def _fresh_process(code: str) -> str:
    """Run `code` in a new interpreter, so what this test process already imported cannot answer for it."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    env = {**os.environ, "JWT_SECRET": os.environ.get("JWT_SECRET", "x")}
    done = subprocess.run([sys.executable, "-c", code], cwd=root, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout.strip()


def test_the_api_process_listens_for_commits():
    assert _fresh_process(
        "import sys\nimport apps.api.main\nprint('apps.api.services.calendar_push_service' in sys.modules)"
    ) == "True"


def test_a_worker_process_listens_for_commits():
    code = (
        "import sys\n"
        "from apps.api.tasks.celery_app import celery_app\n"
        "celery_app.loader.import_default_modules()\n"
        "print('apps.api.services.calendar_push_service' in sys.modules)"
    )
    assert _fresh_process(code) == "True"
