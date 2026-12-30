"""A real CalDAV server for the tests: Radicale, started as its own process.

The calendar push (CAL2) talks CalDAV over HTTP; a test that talked to a double
would pass for exactly as long as the double agrees with our client. Radicale
is an independent implementation of RFC 4791 (GPL-3.0; run as a separate
process only, never imported, and used by the tests alone). Basic sign-in is
real: one user, `alice`, with a password the tests know.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

USER = "alice"
PASSWORD = "correct horse"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Radicale:
    def __init__(self) -> None:
        self.dir = tempfile.TemporaryDirectory(prefix="radicale-")
        root = Path(self.dir.name)
        (root / "users").write_text(f"{USER}:{PASSWORD}\n")
        self.port = _free_port()
        config = root / "config"
        config.write_text(
            "[server]\n"
            f"hosts = 127.0.0.1:{self.port}\n"
            "[auth]\ntype = htpasswd\n"
            f"htpasswd_filename = {root / 'users'}\nhtpasswd_encryption = plain\n"
            "[storage]\n"
            f"filesystem_folder = {root / 'collections'}\n"
            "[logging]\nlevel = warning\n"
        )
        self.process = subprocess.Popen(
            [sys.executable, "-m", "radicale", "--config", str(config)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.base = f"http://127.0.0.1:{self.port}"
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                httpx.get(self.base + "/.web/", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        else:  # pragma: no cover
            self.stop()
            raise RuntimeError("Radicale did not start")

    def stop(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover
            self.process.kill()
        self.dir.cleanup()

    # ─── What a test needs ──────────────────────────────────────────────────

    def _client(self) -> httpx.Client:
        return httpx.Client(auth=(USER, PASSWORD), timeout=10)

    def new_calendar(self, name: str | None = None, component: str = "VEVENT") -> str:
        """A fresh, empty calendar collection; its address. `component="VTODO"` makes a reminders list."""
        url = f"{self.base}/{USER}/{uuid.uuid4().hex}/"
        shown = f"<D:displayname>{name}</D:displayname>" if name else ""
        body = (
            '<?xml version="1.0"?><C:mkcalendar xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
            f'<D:set><D:prop>{shown}<D:resourcetype><D:collection/><C:calendar/></D:resourcetype>'
            f'<C:supported-calendar-component-set><C:comp name="{component}"/></C:supported-calendar-component-set>'
            "</D:prop></D:set></C:mkcalendar>"
        )
        with self._client() as client:
            response = client.request("MKCALENDAR", url, content=body, headers={"Content-Type": "application/xml"})
        assert response.status_code in (200, 201), response.text
        return url

    def events(self, url: str) -> dict:
        """uid -> the VEVENT, parsed by `icalendar` from what the server serves."""
        from icalendar import Calendar

        with self._client() as client:
            response = client.get(url)
        assert response.status_code == 200, response.text
        calendar = Calendar.from_ical(response.content)
        return {str(c["UID"]): c for c in calendar.walk() if c.name == "VEVENT"}

    def put_raw(self, url: str, uid: str, summary: str) -> None:
        """An entry FilmBill did not write."""
        ics = (
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//someone else//EN\r\nBEGIN:VEVENT\r\n"
            f"UID:{uid}\r\nDTSTAMP:20260101T000000Z\r\nDTSTART;VALUE=DATE:20260105\r\n"
            f"DTEND;VALUE=DATE:20260106\r\nSUMMARY:{summary}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        with self._client() as client:
            response = client.put(f"{url}{uid}.ics", content=ics.encode(), headers={"Content-Type": "text/calendar"})
        assert response.status_code in (201, 204), response.text

    def put_event(self, url: str, uid: str, lines: list[str]) -> None:
        """An entry somebody else wrote, with exactly the properties given (one line each)."""
        body = "\r\n".join(
            ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//someone else//EN", "BEGIN:VEVENT", f"UID:{uid}",
             "DTSTAMP:20260101T000000Z", *lines, "END:VEVENT", "END:VCALENDAR", ""]
        )
        with self._client() as client:
            response = client.put(f"{url}{uid}.ics", content=body.encode(), headers={"Content-Type": "text/calendar"})
        assert response.status_code in (201, 204), response.text
