"""Virus scan of uploaded documents (V4a, D369), by ClamAV's daemon `clamd`.

**Why ClamAV.** Mathias, 2026-12-29: "Yes for virus scan, check for open source
tools again." ClamAV (GPLv2) is the open-source standard, has an official image
and a signature feed refreshed every day, and speaks a small, documented socket
protocol, so no library is needed: this module is the whole client, built here.
It runs in its own container (`clamav`); FilmBill only talks to it over TCP.

**The protocol** (`man clamd`, INSTREAM): send `zINSTREAM\\0`, then the file in
chunks, each prefixed by its length as four big-endian bytes, then four zero
bytes; clamd answers `stream: OK`, `stream: <Name> FOUND` or `<reason> ERROR`.

**What a failure means.** `scan` never answers "clean" unless clamd said so.
A scanner that is switched on but cannot be reached, times out, or answers
anything unexpected ends in `ScanUnavailable`: the upload is refused with a
sentence that says so, because a scan that silently passes everything when its
container is down is worse than none (the person believes the file was checked).

Nothing here stores or logs file content; only names and the signature name.
"""

from __future__ import annotations

import socket
import struct
from dataclasses import dataclass
from typing import Optional

from ..config import settings

CHUNK = 64 * 1024
#: clamd's answer is one short line; anything longer is not clamd.
_MAX_ANSWER = 4096


class ScanUnavailable(Exception):
    """The scanner is on but gave no usable answer. The reason is for the log, never for the user."""


@dataclass(frozen=True)
class ScanResult:
    clean: bool
    #: The signature clamd matched, for an infected file.
    signature: Optional[str] = None


#: The settings page asks every time it opens; a scanner that does not answer in this long is "not answering" (it was 5 + 5
#: seconds, which held the status card back for up to ten).
STATUS_TIMEOUT_SECONDS = 2


def enabled() -> bool:
    return bool(settings.virus_scan)


def _connect(timeout: float) -> socket.socket:
    try:
        return socket.create_connection((settings.clamd_host, settings.clamd_port), timeout=timeout)
    except OSError as error:
        raise ScanUnavailable(f"cannot reach clamd at {settings.clamd_host}:{settings.clamd_port}: {error}") from error


def _answer(sock: socket.socket) -> str:
    received = b""
    try:
        while len(received) < _MAX_ANSWER:
            piece = sock.recv(1024)
            if not piece:
                break
            received += piece
            if b"\0" in received or b"\n" in received:
                break
    except OSError as error:
        raise ScanUnavailable(f"clamd stopped answering: {error}") from error
    return received.split(b"\0", 1)[0].decode("utf-8", "replace").strip()


def parse_answer(answer: str) -> ScanResult:
    """clamd's one line, as a result. Anything it does not recognise raises, so an odd answer is never "clean"."""
    if answer.endswith(" OK") or answer == "OK":
        return ScanResult(clean=True)
    if answer.endswith(" FOUND"):
        signature = answer[: -len(" FOUND")].split(": ", 1)[-1].strip()
        return ScanResult(clean=False, signature=signature or "unknown")
    raise ScanUnavailable(f"clamd answered: {answer[:200] or 'nothing'}")


def scan(data: bytes, *, timeout: Optional[float] = None) -> ScanResult:
    """Ask clamd about `data`. Blocking: call it from a worker thread inside an async route."""
    sock = _connect(timeout or settings.clamd_timeout_seconds)
    try:
        sock.settimeout(timeout or settings.clamd_timeout_seconds)
        try:
            sock.sendall(b"zINSTREAM\0")
            for start in range(0, len(data), CHUNK):
                chunk = data[start:start + CHUNK]
                sock.sendall(struct.pack(">I", len(chunk)) + chunk)
            sock.sendall(struct.pack(">I", 0))
        except OSError as error:
            # clamd closes the socket at once when a stream is too large for its StreamMaxLength; its reason is waiting.
            reason = _answer(sock) if isinstance(error, (BrokenPipeError, ConnectionResetError)) else ""
            raise ScanUnavailable(f"sending to clamd failed: {error}; clamd said: {reason or 'nothing'}") from error
        return parse_answer(_answer(sock))
    finally:
        sock.close()


def status() -> dict:
    """For the settings page: whether the scan is on and whether the scanner answers now. Sends no file."""
    if not enabled():
        return {"enabled": False, "reachable": False, "version": None}
    try:
        sock = _connect(STATUS_TIMEOUT_SECONDS)
    except ScanUnavailable:
        return {"enabled": True, "reachable": False, "version": None}
    try:
        sock.settimeout(STATUS_TIMEOUT_SECONDS)
        sock.sendall(b"zVERSION\0")
        version = _answer(sock)
    except (OSError, ScanUnavailable):
        return {"enabled": True, "reachable": False, "version": None}
    finally:
        sock.close()
    return {"enabled": True, "reachable": bool(version), "version": version or None}
