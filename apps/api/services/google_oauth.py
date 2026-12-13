"""Connecting a Google calendar (CAL2): the OAuth 2.0 sign-in and the access token.

Google's CalDAV endpoint accepts only OAuth 2.0 (no passwords). The calendar
itself is still plain CalDAV (`services/caldav_client.py`); this module is
only the login. It speaks to Google with httpx, no Google SDK.

* The client ID and secret come from the environment (`GOOGLE_OAUTH_CLIENT_ID`,
  `GOOGLE_OAUTH_CLIENT_SECRET`): the person's own Google Cloud project. With
  either missing, connecting is switched off and the screen says so.
* `state` is a short-lived signed token naming the person and company, so the
  callback (which has no login of its own, the browser is coming back from
  Google) can only complete a connection that this person started.
* Only the refresh token is stored (encrypted). Access tokens live in Redis
  for as long as Google says they are valid.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote, urlencode

import httpx
from jose import JWTError, jwt

from ..config import settings
from . import redis_service
from .caldav_client import CalDavError

logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CALDAV_BASE = "https://apidata.googleusercontent.com/caldav/v2"
SCOPES = "openid email https://www.googleapis.com/auth/calendar"
STATE_MINUTES = 10
_STATE_TYPE = "calendar_google_state"
_TOKEN_KEY = "calendar:google:access:"

#: Tests swap this for a transport that plays Google; production leaves it None.
TRANSPORT: Optional[httpx.BaseTransport] = None


def configured() -> bool:
    return bool(settings.google_oauth_client_id and settings.google_oauth_client_secret)


def redirect_uri() -> str:
    base = (settings.public_url or settings.frontend_url).rstrip("/")
    return f"{base}/api/calendar/oauth/google/callback"


def calendar_url(account: str) -> str:
    """The primary calendar's CalDAV collection: its id is the account's address."""
    return f"{CALDAV_BASE}/{quote(account, safe='@')}/events/"


def make_state(user_id: uuid.UUID, company_id: uuid.UUID, language: str) -> str:
    payload = {
        "typ": _STATE_TYPE,
        "sub": str(user_id),
        "cid": str(company_id),
        "lang": language,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=STATE_MINUTES),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


@dataclass
class State:
    user_id: uuid.UUID
    company_id: uuid.UUID
    language: str


def read_state(token: str) -> Optional[State]:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        if payload.get("typ") != _STATE_TYPE:
            return None
        return State(uuid.UUID(payload["sub"]), uuid.UUID(payload["cid"]), payload.get("lang") or "en")
    except (JWTError, KeyError, ValueError):
        return None


def authorize_url(state: str) -> str:
    query = urlencode(
        {
            "client_id": settings.google_oauth_client_id,
            "redirect_uri": redirect_uri(),
            "response_type": "code",
            "scope": SCOPES,
            # `offline` + `consent` make Google hand out a refresh token every time.
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def _post(url: str, data: dict) -> httpx.Response:
    try:
        with httpx.Client(timeout=httpx.Timeout(20.0, connect=10.0), transport=TRANSPORT) as client:
            return client.post(url, data=data)
    except httpx.HTTPError as exc:
        raise CalDavError("transient", f"Google could not be reached ({type(exc).__name__}).") from exc


@dataclass
class Exchanged:
    refresh_token: str
    access_token: str
    expires_in: int
    email: str


def exchange_code(code: str) -> Exchanged:
    """Trade the one-time code for tokens. Raises CalDavError('auth') when Google refuses it."""
    response = _post(
        TOKEN_URL,
        {
            "code": code,
            "client_id": settings.google_oauth_client_id,
            "client_secret": settings.google_oauth_client_secret,
            "redirect_uri": redirect_uri(),
            "grant_type": "authorization_code",
        },
    )
    if response.status_code != 200:
        kind = "transient" if response.status_code >= 500 else "auth"
        raise CalDavError(kind, f"Google refused the sign-in ({response.status_code}).", response.status_code)
    body = response.json()
    refresh = body.get("refresh_token")
    if not refresh:
        raise CalDavError("auth", "Google did not hand out a lasting permission.")
    try:
        # Straight from Google over TLS in answer to our own request: the OpenID
        # rules allow reading it without checking the signature.
        claims = jwt.get_unverified_claims(body["id_token"])
        email = str(claims["email"]).lower()
    except (KeyError, JWTError, ValueError) as exc:
        raise CalDavError("auth", "Google did not say which account this is.") from exc
    return Exchanged(refresh, body["access_token"], int(body.get("expires_in", 3600)), email)


def remember_access_token(connection_id: uuid.UUID, token: str, expires_in: int) -> None:
    try:
        redis_service.get_redis().setex(f"{_TOKEN_KEY}{connection_id}", max(60, expires_in - 120), token)
    except Exception:  # noqa: BLE001 - the cache only saves a round trip
        logger.warning("could not cache a Google access token", exc_info=True)


def forget_access_token(connection_id: uuid.UUID) -> None:
    try:
        redis_service.get_redis().delete(f"{_TOKEN_KEY}{connection_id}")
    except Exception:  # noqa: BLE001
        pass


def access_token(connection_id: uuid.UUID, refresh_token: str, *, force: bool = False) -> str:
    """A valid access token: the cached one, or a fresh one from the refresh token."""
    if not force:
        try:
            cached = redis_service.get_redis().get(f"{_TOKEN_KEY}{connection_id}")
        except Exception:  # noqa: BLE001
            cached = None
        if cached:
            return cached
    response = _post(
        TOKEN_URL,
        {
            "client_id": settings.google_oauth_client_id,
            "client_secret": settings.google_oauth_client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    if response.status_code == 200:
        body = response.json()
        remember_access_token(connection_id, body["access_token"], int(body.get("expires_in", 3600)))
        return body["access_token"]
    if response.status_code >= 500 or response.status_code == 429:
        raise CalDavError("transient", f"Google answered {response.status_code}.", response.status_code)
    # `invalid_grant`: revoked, or a test-mode token past its seven days.
    raise CalDavError("auth", "Google no longer accepts this connection.", response.status_code)


def revoke(refresh_token: str) -> None:
    """Best effort: tell Google the permission is gone. Never raises."""
    try:
        _post(REVOKE_URL, {"token": refresh_token})
    except CalDavError:
        pass
