"""A small CalDAV client: write one entry, delete one entry, check a calendar (CAL2).

Only what pushing needs, over plain HTTPS with httpx (RFC 4791 resources are
just `PUT` and `DELETE` of one `.ics` file each). Deliberately not a general
CalDAV library: discovery of a person's calendars comes with the CalDAV
connect screen; `events_between` reads the entries of a window for CAL3 (busy times).

Every failure is sorted into one of three kinds, because the caller reacts to
the kind and not to the status code:

* `auth`: the server refused our credentials. A refreshed token may fix a
  Google 401 once; after that the person must reconnect.
* `transient`: the server or the network is busy (429, 5xx, timeout). Try
  again on the next run; nothing is lost.
* `permanent`: this one entry was refused (4xx other than the above). The
  rest of the run goes on.
* `blocked`: the address is not one FilmBill may call (`services/url_guard`).
  Applied only to real network traffic; a test that hands in its own
  transport talks to no network and is not guarded.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional
from urllib.parse import quote

import httpx

from . import url_guard

TIMEOUT = httpx.Timeout(20.0, connect=10.0)
USER_AGENT = "FilmBill-CalDAV/1"


class CalDavError(Exception):
    def __init__(self, kind: str, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


@dataclass
class Auth:
    """Either a bearer token or a user name and password. Never both."""

    bearer: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None

    def apply(self, headers: dict) -> Optional[httpx.BasicAuth]:
        if self.bearer:
            headers["Authorization"] = f"Bearer {self.bearer}"
            return None
        if self.username is not None and self.password is not None:
            return httpx.BasicAuth(self.username, self.password)
        return None


def resource_url(calendar_url: str, uid: str) -> str:
    """`<calendar>/<uid>.ics`, with the uid made safe for a path."""
    base = calendar_url if calendar_url.endswith("/") else calendar_url + "/"
    return f"{base}{quote(uid, safe='@')}.ics"


def _classify(response: httpx.Response) -> CalDavError:
    code = response.status_code
    if code in (401, 403):
        return CalDavError("auth", f"The calendar refused the sign-in ({code}).", code)
    if code in (408, 425, 429) or code >= 500:
        return CalDavError("transient", f"The calendar server answered {code}.", code)
    return CalDavError("permanent", f"The calendar refused this entry ({code}).", code)


class CalDavClient:
    def __init__(self, auth: Auth, *, transport: Optional[httpx.BaseTransport] = None):
        self._auth = auth
        self._guarded = transport is None
        self._client = httpx.Client(timeout=TIMEOUT, transport=transport, follow_redirects=False)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "CalDavClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _send(self, method: str, url: str, *, body: Optional[bytes] = None, headers: Optional[dict] = None):
        sent = {"User-Agent": USER_AGENT, **(headers or {})}
        basic = self._auth.apply(sent)
        if self._guarded:
            try:
                url_guard.check(url)
            except url_guard.BlockedAddress as exc:
                raise CalDavError("blocked", str(exc)) from exc
        try:
            return self._client.request(method, url, content=body, headers=sent, auth=basic)
        except httpx.HTTPError as exc:
            raise CalDavError("transient", f"The calendar could not be reached ({type(exc).__name__}).") from exc

    def put(self, calendar_url: str, uid: str, ics: str) -> None:
        response = self._send(
            "PUT",
            resource_url(calendar_url, uid),
            body=ics.encode("utf-8"),
            headers={"Content-Type": "text/calendar; charset=utf-8"},
        )
        if response.status_code not in (200, 201, 204):
            raise _classify(response)

    def delete(self, calendar_url: str, uid: str) -> None:
        response = self._send("DELETE", resource_url(calendar_url, uid))
        # Already gone is the goal.
        if response.status_code not in (200, 202, 204, 404, 410):
            raise _classify(response)

    def propfind(self, url: str, body: bytes, *, depth: str = "0", hops: int = 5) -> tuple[str, str]:
        """PROPFIND, following redirects by hand (each hop is guarded again).

        Returns (the address that answered, the XML). A refusal of the sign-in
        is `auth`; a missing resource is `permanent` with status 404 so the
        caller can try another address.
        """
        for _ in range(hops):
            response = self._send("PROPFIND", url, body=body, headers={"Depth": depth, "Content-Type": "application/xml"})
            if response.status_code in (301, 302, 303, 307, 308) and response.headers.get("location"):
                url = str(httpx.URL(url).join(response.headers["location"]))
                continue
            if response.status_code not in (200, 207):
                raise _classify(response)
            return url, response.text
        raise CalDavError("permanent", "The calendar server sent us in a circle.", 310)

    def events_between(self, calendar_url: str, start: datetime, end: datetime) -> list[str]:
        """The calendar entries (as iCalendar text) that touch `start` .. `end`.

        One CalDAV `calendar-query` with a time range (RFC 4791 section 7.8). A
        recurring entry comes back once, as the server stores it (its RRULE is
        not expanded here). Entries the server cannot give are left out.
        """
        from defusedxml import ElementTree as SafeET

        stamp = lambda moment: moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
        body = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
            "<d:prop><c:calendar-data/></d:prop>"
            '<c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">'
            f'<c:time-range start="{stamp(start)}" end="{stamp(end)}"/>'
            "</c:comp-filter></c:comp-filter></c:filter></c:calendar-query>"
        ).encode()
        response = self._send(
            "REPORT", calendar_url, body=body, headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"}
        )
        if response.status_code not in (200, 207):
            raise _classify(response)
        try:
            root = SafeET.fromstring(response.content)
        except Exception as exc:  # noqa: BLE001 - a body that is not XML is the server's problem, not a crash
            raise CalDavError("transient", "The calendar server sent an answer FilmBill cannot read.") from exc
        found = []
        for node in root.iter("{urn:ietf:params:xml:ns:caldav}calendar-data"):
            if node.text and node.text.strip():
                found.append(node.text)
        return found

    def check(self, calendar_url: str) -> None:
        """The calendar collection answers and accepts our sign-in."""
        response = self._send("PROPFIND", calendar_url, body=_PROPFIND, headers={"Depth": "0", "Content-Type": "application/xml"})
        if response.status_code not in (200, 207):
            raise _classify(response)


_PROPFIND = b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/></d:prop></d:propfind>'

TransportFactory = Callable[[], Optional[httpx.BaseTransport]]
