"""Where a person may point FilmBill's server at (CAL2b).

A calendar address is typed by a person and then called by the server, so it
must not be a way to reach what only the server can reach: the database, the
storage, the PDF service, a cloud metadata address. The rule is the shortest
one that keeps that closed:

* only `https` (a password travels in it), and only to an address on the
  public internet, unless `CALDAV_ALLOW_PRIVATE_HOSTS` is set because the
  calendar server lives on the same private network (then `http` and private
  addresses are allowed as well);
* every address the name resolves to is checked, not only the first.

Known limit: the name is resolved here and again by the HTTP client, so a DNS
server that answers differently the second time could slip past. That needs a
member of the company and a DNS server of their own; the guard is meant to stop
the honest mistake and the casual probe, not a determined insider.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

from ..config import settings


class BlockedAddress(Exception):
    """The address is not one FilmBill may call. The message is for the person."""


def _public(ip: ipaddress._BaseAddress) -> bool:
    return not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified
    )


def check(url: str) -> None:
    parts = urlsplit(url)
    host = parts.hostname
    if parts.scheme not in ("http", "https") or not host:
        raise BlockedAddress("The calendar server address must start with https:// and name a server.")
    private_ok = settings.caldav_allow_private_hosts
    if parts.scheme != "https" and not private_ok:
        raise BlockedAddress("The calendar server address must start with https://, so the password is not sent in the open.")
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80))}
    except OSError as exc:
        raise BlockedAddress("The calendar server could not be found. Check the address.") from exc
    if private_ok:
        return
    for address in found:
        if not _public(ipaddress.ip_address(address.split("%")[0])):
            raise BlockedAddress(
                "That address is inside a private network, which FilmBill may not call. "
                "Ask your administrator if the calendar server is on your own network."
            )
