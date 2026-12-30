"""The forecast for a position, from an Open-Meteo server (C2).

The server is our own (`settings.weather_url`, the `open-meteo` container of
the compose files): Open-Meteo's free hosted API is for non-commercial use
only, so it is never the default. **Only the two coordinates leave the API**,
with a fixed list of weather variables — nothing about the company, the project
or a person.

One call gives the whole 16 days for one position. It fails quietly into
`WeatherUnavailable`: a call sheet keeps the forecast it already has.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

import httpx

from ..billing.documents.callsheet import weather
from ..config import settings

#: A cold cache reads from the public data store and takes a few seconds.
# The first question about a new place makes our weather server download the
# data blocks for it; measured at up to a minute on an empty cache.
TIMEOUT_SECONDS = 60.0
USER_AGENT = "FilmBill (+https://github.com/OddOne1/FilmBill; self-hosted production software)"

log = logging.getLogger(__name__)


class WeatherUnavailable(Exception):
    """The forecast could not be read. The text is for the log, not a person."""


def configured() -> bool:
    return bool(settings.weather_url.strip())


def params(latitude, longitude) -> dict:
    """Everything that is sent."""
    return {
        "latitude": f"{float(latitude):.3f}",
        "longitude": f"{float(longitude):.3f}",
        "daily": ",".join(weather.DAILY_VARIABLES),
        "hourly": ",".join(weather.HOURLY_VARIABLES),
        "timezone": "auto",
        "forecast_days": str(weather.FORECAST_DAYS),
    }


def forecast(latitude, longitude, *, client: Optional[httpx.Client] = None) -> dict:
    """The stored form of the forecast (`weather.parse_reply`)."""
    own = client is None
    http = client or httpx.Client(timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
    try:
        response = http.get(settings.weather_url.strip(), params=params(latitude, longitude))
        response.raise_for_status()
        return weather.parse_reply(response.json(), fetched_at=datetime.now(timezone.utc))
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
        status = getattr(getattr(error, "response", None), "status_code", "-")
        log.warning("Weather forecast failed: error=%s status=%s", type(error).__name__, status)
        raise WeatherUnavailable(f"{type(error).__name__} {status}") from None
    finally:
        if own:
            http.close()
