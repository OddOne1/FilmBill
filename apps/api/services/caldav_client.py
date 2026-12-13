"""A small CalDAV client: write one entry, delete one entry, check a calendar (CAL2).

Only what pushing needs, over plain HTTPS with httpx (RFC 4791 resources are
just `PUT` and `DELETE` of one `.ics` file each). Deliberately not a general
CalDAV library: discovery of a person's calendars comes with the CalDAV
connect screen, and reading busy times with CAL3.

Every failure is sorted into one of three kinds, because the caller reacts to
the kind and not to the status code:

* `auth`: the server refused our credentials. A refreshed token may fix a
  Google 401 once; after that the person must reconnect.
* `transient`: the server or the network is busy (429, 5xx, timeout). Try
  again on the next run; nothing is lost.
* `permanent`: this one entry was refused (4xx other than the above). The
  rest of the run goes on.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional
from urllib.parse import quote

import httpx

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

    def check(self, calendar_url: str) -> None:
        """The calendar collection answers and accepts our sign-in."""
        response = self._send("PROPFIND", calendar_url, body=_PROPFIND, headers={"Depth": "0", "Content-Type": "application/xml"})
        if response.status_code not in (200, 207):
            raise _classify(response)


_PROPFIND = b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/></d:prop></d:propfind>'

TransportFactory = Callable[[], Optional[httpx.BaseTransport]]
