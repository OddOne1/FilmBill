"""Finding a person's calendars on a CalDAV server (CAL2b): iCloud, Nextcloud and the rest.

The person gives the server's address, a user name and a password (for iCloud
and most others an *app* password); this walks the standard way down
(RFC 6764 / RFC 4791):

1. the address itself: if it already is a calendar, that is the answer;
2. the user's *principal* (`current-user-principal`), asking again at
   `/.well-known/caldav` when the address itself has none;
3. the principal's *calendar home* (`calendar-home-set`; iCloud answers with an
   address on another host, which is followed);
4. the home's children that are calendars for events, leaving out reminder
   lists, subscribed (read-only) calendars and anything that cannot hold an event.

Nothing is stored here. Every failure ends in a `DiscoveryError` whose message is
a sentence for the person.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

import httpx
from defusedxml import ElementTree as ET

from .caldav_client import Auth, CalDavClient, CalDavError

DAV = "{DAV:}"
CALDAV = "{urn:ietf:params:xml:ns:caldav}"
APPLE = "{http://calendarserver.org/ns/}"

_PRINCIPAL = (
    b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop>'
    b"<d:current-user-principal/><d:resourcetype/><d:displayname/></d:prop></d:propfind>"
)
_HOME = (
    b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop>'
    b"<c:calendar-home-set/></d:prop></d:propfind>"
)
_LIST = (
    b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop>'
    b"<d:displayname/><d:resourcetype/><c:supported-calendar-component-set/></d:prop></d:propfind>"
)


class DiscoveryError(Exception):
    """`str(error)` is a sentence for the person."""


@dataclass
class Found:
    name: str
    url: str


def _normal(server_url: str) -> str:
    value = (server_url or "").strip()
    if not value:
        raise DiscoveryError("Enter the address of the calendar server.")
    if "://" not in value:
        value = "https://" + value
    parts = urlsplit(value)
    if not parts.hostname:
        raise DiscoveryError("The calendar server address is not valid. Check it.")
    return value if parts.path else urlunsplit((parts.scheme, parts.netloc, "/", parts.query, ""))


def _responses(xml: str):
    try:
        root = ET.fromstring(xml)
    except Exception as exc:  # noqa: BLE001 - a server that answers with something else
        raise DiscoveryError("The calendar server answered in a way FilmBill does not understand.") from exc
    for node in root.iter(DAV + "response"):
        href = node.findtext(DAV + "href")
        yield href, node


def _prop(node, name: str):
    for propstat in node.iter(DAV + "propstat"):
        status = propstat.findtext(DAV + "status") or ""
        if " 200 " not in status + " ":
            continue
        found = propstat.find(DAV + "prop/" + name)
        if found is not None:
            return found
    return None


def _href_in(prop) -> Optional[str]:
    if prop is None:
        return None
    return prop.findtext(DAV + "href")


def _join(base: str, href: str) -> str:
    return str(httpx.URL(base).join(href))


def _slash(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path if parts.path.endswith("/") else parts.path + "/", "", ""))


def _explain(exc: CalDavError) -> DiscoveryError:
    if exc.kind == "auth":
        return DiscoveryError(
            "The calendar server did not accept this user name and password. "
            "For iCloud use an app-specific password, not your Apple ID password."
        )
    if exc.kind == "blocked":
        return DiscoveryError(str(exc))
    if exc.kind == "transient":
        return DiscoveryError("The calendar server could not be reached. Check the address and try again.")
    return DiscoveryError("There is no calendar service at this address. Check the address.")


def discover(server_url: str, username: str, password: str, *, transport: Optional[httpx.BaseTransport] = None) -> list[Found]:
    start = _normal(server_url)
    if not username or not password:
        raise DiscoveryError("Enter the user name and the password.")
    try:
        with CalDavClient(Auth(username=username, password=password), transport=transport) as client:
            return _walk(client, start)
    except CalDavError as exc:
        raise _explain(exc) from exc


def _walk(client: CalDavClient, start: str) -> list[Found]:
    # 1. The address itself, then the well-known one.
    answered = None
    last: Optional[CalDavError] = None
    origin = urlunsplit((urlsplit(start).scheme, urlsplit(start).netloc, "", "", ""))
    for candidate in (start, origin + "/.well-known/caldav"):
        try:
            answered = client.propfind(candidate, _PRINCIPAL, depth="0")
            break
        except CalDavError as exc:
            # A 403 on an address that is not the server's front door usually means "not yours",
            # which for the person is the same as "no calendar service here"; a refused password is a 401.
            if exc.kind == "permanent" or exc.status == 403:
                last = exc
                continue
            raise
    if answered is None:
        raise CalDavError("permanent", "no service", 404) if last is None or last.status == 403 else last
    where, xml = answered

    principal: Optional[str] = None
    for href, node in _responses(xml):
        kind = _prop(node, "{DAV:}resourcetype")
        if kind is not None and kind.find(CALDAV + "calendar") is not None:
            return [Found(_name(node, where), _slash(_join(where, href or where)))]
        principal = principal or _href_in(_prop(node, "{DAV:}current-user-principal"))
    if not principal:
        raise DiscoveryError("This server does not say where its calendars are. Check the address.")
    principal_url = _join(where, principal)

    # 2. The calendar home.
    where, xml = client.propfind(principal_url, _HOME, depth="0")
    home: Optional[str] = None
    for _, node in _responses(xml):
        home = home or _href_in(_prop(node, CALDAV + "calendar-home-set"))
    if not home:
        raise DiscoveryError("This server has no calendars for this user.")
    home_url = _slash(_join(where, home))

    # 3. The calendars in it.
    where, xml = client.propfind(home_url, _LIST, depth="1")
    found: list[Found] = []
    for href, node in _responses(xml):
        kind = _prop(node, "{DAV:}resourcetype")
        if kind is None or kind.find(CALDAV + "calendar") is None or kind.find(APPLE + "subscribed") is not None:
            continue
        components = _prop(node, CALDAV + "supported-calendar-component-set")
        if components is not None:
            names = {c.get("name", "").upper() for c in components.findall(CALDAV + "comp")}
            if names and "VEVENT" not in names:
                continue
        found.append(Found(_name(node, where, href), _slash(_join(where, href or ""))))
    if not found:
        raise DiscoveryError("This user has no calendar that can hold events on this server.")
    return found


def _name(node, where: str, href: Optional[str] = None) -> str:
    named = _prop(node, "{DAV:}displayname")
    if named is not None and (named.text or "").strip():
        return named.text.strip()
    path = (href or urlsplit(where).path).rstrip("/")
    return path.rsplit("/", 1)[-1] or "Calendar"
