"""Hospitals near a point, from OpenStreetMap (L1b decision 2).

One request per point to the Overpass API: every `amenity=hospital` within
the radius, with its tags. No key, no account; a generic User-Agent and
nothing about the company or the project is sent — only a coordinate.

**Several servers (E-fixes).** `settings.overpass_urls` lists them, comma-
separated; they are tried in order, each with one retry after a short wait
when it says it is busy (429 / 504), all within `BUDGET_SECONDS`. What went
wrong is told apart — the server cannot connect at all, the map service is
busy, or it answered something unreadable — as `HospitalSearchError.kind`,
with a sentence for each. The real cause (exception class, status, host,
time taken) is logged at WARNING; the coordinates never are.

**The last real attempt** is kept in `last_attempt()` for the health line
(`GET /health/services`): reachable, not reachable, or not tried yet. A
cache hit is not an attempt; nothing is ever sent just to fill the line.

**Good manners towards the free servers (E-fixes 2).** The main public server
(overpass-api.de) bans addresses that send an anonymous User-Agent, ignore a
429, or ask again and again; its usage policy says to wait at least 30
seconds after a 429. So: the User-Agent names the project and where to read
it; a 429 is never retried at once; a server that was busy, too slow or
blocked is left alone for a while (`PAUSE_SECONDS`) instead of being asked on
every page view; and answers are kept for a day. A server that says "banned"
is reported as such (`blocked`): the fix is a server of one's own, not a retry.

Answers are kept in memory for a day per rounded point and radius, so
opening a project's Locations tab twice does not ask twice.

`emergency=yes` in OpenStreetMap means the hospital has an emergency
department; many entries do not say either way (`emergency: None`). The
suggestion list puts the ones that say yes first and shows the others as
"emergency department not confirmed".
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from urllib.parse import urlsplit

import httpx

from ..config import settings

#: How long one request may take before the next server is tried. A server
#: that connects and then says nothing (the busy free instance does this)
#: must not use up the time of the servers behind it.
TIMEOUT_SECONDS = 15.0
#: What Overpass itself is told it may spend (`[timeout:…]`): a little less
#: than `TIMEOUT_SECONDS`, so it answers "too slow" rather than us hanging up.
SERVER_TIMEOUT_SECONDS = 12
#: All servers and retries together, for one point.
BUDGET_SECONDS = 45.0
#: The wait before the one retry on a busy server.
RETRY_WAIT_SECONDS = 1.5
#: Hospitals do not move: one day is plenty, and fewer questions to a free server.
CACHE_SECONDS = 86400
#: "Busy" in the person's words: the server is there, but not now.
BUSY_STATUSES = frozenset({429, 502, 503, 504})
#: The only status worth one quick retry on the same server. Never 429: the
#: Overpass usage policy asks for 30 seconds there, and repeated 429s get an
#: address banned.
RETRY_STATUSES = frozenset({504})
#: The server refuses this address or this client (403, 406).
BLOCKED_STATUSES = frozenset({403, 406})
#: How long a server that failed is not asked again. A ban does not lift by
#: itself; a busy or slow server may.
PAUSE_SECONDS = {"cannot_connect": 60.0, "busy": 300.0, "unreadable": 300.0, "blocked": 6 * 3600.0}

CANNOT_CONNECT = "cannot_connect"
BUSY = "busy"
UNREADABLE = "unreadable"
BLOCKED = "blocked"

SENTENCES = {
    CANNOT_CONNECT: "This server cannot reach the map service. Add the hospital by hand.",
    BUSY: "The free map service is busy. Try again in a minute, or add the hospital by hand.",
    UNREADABLE: (
        "The map service answered with something FilmBill cannot read. Try again later, "
        "or add the hospital by hand."
    ),
    BLOCKED: (
        "The free map service has blocked this server's internet address. "
        "Add the hospital by hand, or ask your administrator to set up a map server of your own."
    ),
}

log = logging.getLogger(__name__)
USER_AGENT = "FilmBill (+https://github.com/OddOne1/FilmBill; self-hosted production software)"

_cache: dict[tuple, tuple[float, list["OsmHospital"]]] = {}


class HospitalSearchError(RuntimeError):
    """The map service did not answer usefully. Shown as a sentence; `kind`
    is `cannot_connect`, `busy` or `unreadable`."""

    def __init__(self, kind: str):
        super().__init__(SENTENCES[kind])
        self.kind = kind


#: The last real attempt, as seen by this process. The production API runs
#: several worker processes, so the attempt is also written to Redis
#: (`LAST_ATTEMPT_KEY`) and read from there first: the health line must not
#: depend on which worker answers it. Without Redis, this process's own.
_last: dict = {}
LAST_ATTEMPT_KEY = "filmbill:health:overpass:last"


def last_attempt() -> Optional[dict]:
    """`{"reachable": bool, "kind": str | None, "at": iso}` or None."""
    import json

    try:
        from .redis_service import get_redis

        stored = get_redis().get(LAST_ATTEMPT_KEY)
        if stored:
            return json.loads(stored)
    except Exception:  # noqa: BLE001 - Redis down: this process's own memory
        pass
    return dict(_last) if _last else None


def forget_last_attempt() -> None:
    _last.clear()
    _paused.clear()
    try:
        from .redis_service import get_redis

        get_redis().delete(LAST_ATTEMPT_KEY)
    except Exception:  # noqa: BLE001
        pass


#: url -> (monotonic time until which it is left alone, the kind it failed with)
_paused: dict[str, tuple[float, str]] = {}


def forget_pauses() -> None:
    _paused.clear()


def urls() -> list[str]:
    return [u.strip() for u in (settings.overpass_urls or "").split(",") if u.strip()]


@dataclass(frozen=True)
class OsmHospital:
    osm_ref: str
    name: str
    latitude: Decimal
    longitude: Decimal
    emergency: Optional[bool]
    phone: Optional[str] = None
    street: Optional[str] = None
    zip: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    website: Optional[str] = None


def query_text(latitude, longitude, radius_m: int) -> str:
    return (
        f"[out:json][timeout:{SERVER_TIMEOUT_SECONDS}];"
        f'nwr["amenity"="hospital"](around:{int(radius_m)},{float(latitude):.6f},{float(longitude):.6f});'
        "out center tags 60;"
    )


def _hospital(element: dict) -> Optional[OsmHospital]:
    tags = element.get("tags") or {}
    name = tags.get("name")
    lat = element.get("lat", (element.get("center") or {}).get("lat"))
    lng = element.get("lon", (element.get("center") or {}).get("lon"))
    if not name or lat is None or lng is None:
        return None
    street = " ".join(p for p in (tags.get("addr:street"), tags.get("addr:housenumber")) if p) or None
    emergency = tags.get("emergency")
    return OsmHospital(
        osm_ref=f"{element.get('type', 'node')}/{element.get('id')}",
        name=name,
        latitude=Decimal(str(lat)).quantize(Decimal("0.000001")),
        longitude=Decimal(str(lng)).quantize(Decimal("0.000001")),
        emergency=True if emergency == "yes" else False if emergency == "no" else None,
        phone=tags.get("phone") or tags.get("contact:phone"),
        street=street,
        zip=tags.get("addr:postcode"),
        city=tags.get("addr:city"),
        country=(tags.get("addr:country") or "").upper() or None,
        website=tags.get("website") or tags.get("contact:website"),
    )


class _Failed(Exception):
    def __init__(self, kind: str, status: Optional[int] = None):
        self.kind = kind
        self.status = status


def _ask(http: httpx.Client, url: str, query: str, timeout: float) -> list:
    """One request. Raises `_Failed` with the kind of failure."""
    try:
        response = http.post(url, data={"data": query}, timeout=timeout)
    except httpx.TimeoutException as error:
        if isinstance(error, httpx.ConnectTimeout):
            raise _Failed(CANNOT_CONNECT) from error
        # Connected, then no answer in time: the server is there but too slow.
        raise _Failed(BUSY) from error
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        raise _Failed(CANNOT_CONNECT) from error
    if response.status_code in BUSY_STATUSES:
        raise _Failed(BUSY, response.status_code)
    if response.status_code in BLOCKED_STATUSES:
        raise _Failed(BLOCKED, response.status_code)
    if response.status_code >= 400:
        raise _Failed(UNREADABLE, response.status_code)
    try:
        body = response.json()
        elements = body.get("elements", [])
    except (ValueError, AttributeError) as error:
        raise _Failed(UNREADABLE, response.status_code) from error
    if "banned" in str(body.get("error") or "").lower() or "blocked" in str(body.get("error") or "").lower():
        raise _Failed(BLOCKED, response.status_code)
    # Overpass answers 200 with an empty list and a "remark" when it gave up
    # (query too slow, out of memory). That is not "no hospital nearby".
    remark = str(body.get("remark") or "")
    if "runtime error" in remark.lower() or "timed out" in remark.lower():
        raise _Failed(BUSY, response.status_code)
    if not isinstance(elements, list):
        raise _Failed(UNREADABLE, response.status_code)
    return elements


def _log(url: str, failure: _Failed, elapsed: float, attempt: int) -> None:
    """The real cause, for whoever runs the server. Never the coordinates
    (the query carries them, so neither the query nor the error text of an
    httpx exception — which can quote the request — is logged)."""
    cause = failure.__cause__
    log.warning(
        "Overpass hospital search failed: host=%s kind=%s error=%s status=%s elapsed=%.2fs attempt=%d",
        urlsplit(url).hostname or "?",
        failure.kind,
        type(cause).__name__ if cause is not None else "-",
        failure.status if failure.status is not None else "-",
        elapsed,
        attempt,
    )


def _overall(kinds: list[str]) -> str:
    """Which sentence when every server failed: cannot connect only when
    none could be reached at all; else busy if any was busy; else
    unreadable."""
    if all(k == CANNOT_CONNECT for k in kinds):
        return CANNOT_CONNECT
    if BUSY in kinds:
        return BUSY
    if BLOCKED in kinds:
        return BLOCKED
    return UNREADABLE


def _remember(reachable: bool, kind: Optional[str]) -> None:
    import json

    _last.clear()
    _last.update(reachable=reachable, kind=kind, at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"))
    try:
        from .redis_service import get_redis

        get_redis().set(LAST_ATTEMPT_KEY, json.dumps(_last))
    except Exception:  # noqa: BLE001 - the search itself must not fail on this
        log.warning("Could not note the hospital search result for the health line (Redis unavailable).")


def near(
    latitude,
    longitude,
    radius_m: int,
    *,
    url: Optional[str] = None,
    client: Optional[httpx.Client] = None,
    use_cache: bool = True,
    sleep=time.sleep,
    budget_seconds: float = BUDGET_SECONDS,
) -> list[OsmHospital]:
    servers = [url] if url else urls()
    key = (round(float(latitude), 3), round(float(longitude), 3), int(radius_m), tuple(servers))
    hit = _cache.get(key)
    if use_cache and hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    query = query_text(latitude, longitude, radius_m)
    own = client is None
    http = client or httpx.Client(timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
    started = time.monotonic()
    kinds: list[str] = []
    elements = None
    sent = False
    try:
        for server in servers:
            paused = _paused.get(server)
            if paused and time.monotonic() < paused[0]:
                # Failed a moment ago: not asked again yet (it would only be
                # the same answer, and a refusing server counts requests).
                kinds.append(paused[1])
                continue
            for attempt in (1, 2):
                remaining = budget_seconds - (time.monotonic() - started)
                if remaining <= 0:
                    break
                asked = time.monotonic()
                sent = True
                try:
                    elements = _ask(http, server, query, min(TIMEOUT_SECONDS, remaining))
                    break
                except _Failed as failure:
                    _log(server, failure, time.monotonic() - asked, attempt)
                    kinds.append(failure.kind)
                    retry = (
                        attempt == 1
                        and failure.status in RETRY_STATUSES
                        and budget_seconds - (time.monotonic() - started) > RETRY_WAIT_SECONDS
                    )
                    if not retry:
                        _paused[server] = (time.monotonic() + PAUSE_SECONDS[failure.kind], failure.kind)
                        break
                    sleep(RETRY_WAIT_SECONDS)
            if elements is not None:
                break
    finally:
        if own:
            http.close()
    if elements is None:
        kind = _overall(kinds or [CANNOT_CONNECT])
        if sent:  # a server we left alone is not a new attempt
            _remember(kind != CANNOT_CONNECT, kind)
        raise HospitalSearchError(kind)
    _remember(True, None)
    found = [h for h in (_hospital(e) for e in elements) if h is not None]
    _cache[key] = (time.monotonic(), found)
    return found
