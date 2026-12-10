"""The address of a position, from OpenStreetMap Nominatim (E-fixes, D216).

When a pasted map link gives a position but no street, postcode or city,
`reverse` asks Nominatim's `reverse` endpoint once (`settings.nominatim_url`).
**Only the two coordinates leave the server**, with `format=jsonv2`,
`addressdetails=1` and `zoom=18`, and the same generic User-Agent as the
hospital search — nothing about the company, the project or the person.

* one request per paste, at most one per second from this process (the
  Nominatim usage policy's limit), answers kept an hour per point;
* it fails quietly: anything that goes wrong (no connection, a busy server,
  an unreadable answer) returns `available=False`, the form keeps what the
  link itself said and shows "Address lookup not available on this server".
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Optional

import httpx

from ..config import settings

TIMEOUT_SECONDS = 8.0
CACHE_SECONDS = 3600
MIN_INTERVAL_SECONDS = 1.0
USER_AGENT = "FilmBill (+https://github.com/OddOne1/FilmBill; self-hosted production software)"
NOT_AVAILABLE = "Address lookup not available on this server."

log = logging.getLogger(__name__)
_cache: dict[tuple, tuple[float, "Address"]] = {}
_gate = threading.Lock()
_last_request_at: list[float] = [0.0]


@dataclass(frozen=True)
class Address:
    available: bool = True
    street: Optional[str] = None
    zip: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None


def params(latitude, longitude) -> dict:
    """Everything that is sent. Two coordinates and three fixed switches."""
    return {
        "lat": f"{float(latitude):.6f}",
        "lon": f"{float(longitude):.6f}",
        "format": "jsonv2",
        "addressdetails": "1",
        "zoom": "18",
    }


def _address(body: dict) -> Address:
    parts = body.get("address") or {}
    road = parts.get("road") or parts.get("pedestrian") or parts.get("footway") or parts.get("square")
    number = parts.get("house_number")
    street = " ".join(p for p in (road, number) if p) or None
    city = parts.get("city") or parts.get("town") or parts.get("village") or parts.get("municipality")
    code = (parts.get("country_code") or "").upper()
    return Address(
        street=street,
        zip=parts.get("postcode"),
        city=city,
        country=code if len(code) == 2 else None,
    )


def reset() -> None:
    _cache.clear()
    _last_request_at[0] = 0.0


def reverse(latitude, longitude, *, client: Optional[httpx.Client] = None, sleep=time.sleep) -> Address:
    key = (f"{float(latitude):.6f}", f"{float(longitude):.6f}", settings.nominatim_url)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    own = client is None
    http = client or httpx.Client(timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
    try:
        with _gate:
            wait = MIN_INTERVAL_SECONDS - (time.monotonic() - _last_request_at[0])
            if wait > 0:
                sleep(wait)
            _last_request_at[0] = time.monotonic()
            started = time.monotonic()
            try:
                response = http.get(settings.nominatim_url, params=params(latitude, longitude))
                response.raise_for_status()
                body = response.json()
                if not isinstance(body, dict):
                    raise ValueError("not an object")
            except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
                status = getattr(getattr(error, "response", None), "status_code", "-")
                log.warning(
                    "Nominatim address lookup failed: host=%s error=%s status=%s elapsed=%.2fs",
                    httpx.URL(settings.nominatim_url).host if settings.nominatim_url else "?",
                    type(error).__name__,
                    status,
                    time.monotonic() - started,
                )
                return Address(available=False)
    finally:
        if own:
            http.close()
    found = _address(body)
    _cache[key] = (time.monotonic(), found)
    return found
