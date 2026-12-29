"""The virus scan of uploads (V4a, D369), against a REAL clamd.

What these tests are about is the scanner itself, so it is real: a clamd
process started here, with a tiny signature database written here (no download:
`database.clamav.net` is not reachable from CI sandboxes and a test must not
depend on the day's feed). The signatures are

* a hash of the EICAR test string, which every scanner recognises. The string is
  put together from two halves so this file is not itself flagged, and
* a body pattern, so a marker buried inside a 20 MB document is found too, which
  proves the stream is sent in chunks and clamd reads all of it.

Without a `clamd` binary the tests skip on a laptop and FAIL in CI (CLAUDE.md
17b: a test skipped in CI is not a green). CI installs `clamav-daemon`.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import socket
import subprocess
import time

import pytest

from apps.api.config import settings
from apps.api.models.audit import AuditEvent
from apps.api.models.vault import VaultFile, VaultFileVersion
from apps.api.services import virus_scan_service as scanner

from .test_vault import PDF, _h, _setup, _upload, s3, world  # noqa: F401

MARKER = b"FILMBILL-TEST-MARKER-0042"


def eicar() -> bytes:
    return (r"X5O!P%@AP[4\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*").encode()


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="module")
def clamd(tmp_path_factory):
    binary = shutil.which("clamd") or ("/usr/sbin/clamd" if os.path.exists("/usr/sbin/clamd") else None)
    if binary is None:
        reason = "no clamd binary on this machine, so the virus scan was NOT checked against a real scanner"
        if os.environ.get("CI"):
            pytest.fail(f"{reason}. In CI that is a misconfiguration: the API job installs clamav-daemon.", pytrace=False)
        pytest.skip(reason)
    root = tmp_path_factory.mktemp("clamd")
    db = root / "db"
    db.mkdir()
    bad = eicar()
    (db / "filmbill-test.hdb").write_text(f"{hashlib.md5(bad).hexdigest()}:{len(bad)}:Filmbill.Test.Eicar\n")
    (db / "filmbill-test.ndb").write_text(f"Filmbill.Test.Marker:0:*:{MARKER.hex()}\n")
    port = _free_port()
    config = root / "clamd.conf"
    config.write_text(
        f"TCPSocket {port}\nTCPAddr 127.0.0.1\nDatabaseDirectory {db}\nLogFile {root / 'clamd.log'}\n"
        f"PidFile {root / 'clamd.pid'}\nForeground yes\nStreamMaxLength 100M\nMaxFileSize 100M\nMaxScanSize 200M\n"
        + ("User root\n" if os.geteuid() == 0 else "")
    )
    process = subprocess.Popen([binary, "--config-file", str(config)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        deadline = time.time() + 90
        while time.time() < deadline:
            if process.poll() is not None:
                pytest.fail(f"clamd exited early:\n{process.stdout.read().decode(errors='replace')[-2000:]}\n{(root / 'clamd.log').read_text() if (root / 'clamd.log').exists() else ''}")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1) as probe:
                    probe.sendall(b"zPING\0")
                    if probe.recv(16).startswith(b"PONG"):
                        break
            except OSError:
                time.sleep(0.5)
        else:
            pytest.fail("clamd did not start within 90 seconds")
        yield port
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


@pytest.fixture
def scan_on(clamd, monkeypatch):
    monkeypatch.setattr(settings, "virus_scan", True)
    monkeypatch.setattr(settings, "clamd_host", "127.0.0.1")
    monkeypatch.setattr(settings, "clamd_port", clamd)
    monkeypatch.setattr(settings, "clamd_timeout_seconds", 30)


@pytest.fixture
def scanner_down(monkeypatch):
    monkeypatch.setattr(settings, "virus_scan", True)
    monkeypatch.setattr(settings, "clamd_host", "127.0.0.1")
    monkeypatch.setattr(settings, "clamd_port", _free_port())  # nothing listens there
    monkeypatch.setattr(settings, "clamd_timeout_seconds", 3)


def _counts(world):
    world["db"].expire_all()
    return world["db"].query(VaultFile).count(), world["db"].query(VaultFileVersion).count()


# ─── The client, against the real daemon ────────────────────────────────────


def test_the_real_scanner_finds_the_test_virus_and_lets_a_clean_file_through(scan_on):
    assert scanner.scan(PDF) == scanner.ScanResult(clean=True)
    found = scanner.scan(eicar())
    assert found.clean is False and found.signature == "Filmbill.Test.Eicar.UNOFFICIAL"


def test_a_marker_in_the_middle_of_a_large_file_is_found_so_the_whole_stream_is_read(scan_on):
    size = 20 * 1024 * 1024
    clean = PDF + b"\0" * (size - len(PDF))
    assert scanner.scan(clean).clean is True
    buried = clean[: size // 2] + MARKER + clean[size // 2:]
    assert scanner.scan(buried) == scanner.ScanResult(clean=False, signature="Filmbill.Test.Marker.UNOFFICIAL")


def test_an_answer_that_is_neither_ok_nor_found_is_never_read_as_clean():
    for odd in ("", "INSTREAM size limit exceeded. ERROR", "stream: lstat() failed ERROR", "garbage"):
        with pytest.raises(scanner.ScanUnavailable):
            scanner.parse_answer(odd)
    assert scanner.parse_answer("stream: OK").clean is True
    assert scanner.parse_answer("stream: Win.Test.EICAR_HDB-1 FOUND").signature == "Win.Test.EICAR_HDB-1"


# ─── Uploads ────────────────────────────────────────────────────────────────


def test_an_infected_upload_is_refused_in_words_and_nothing_is_stored(pg_client, world, s3, scan_on):
    folders = _setup(pg_client, world)
    where = folders["Images"]["id"]
    _upload(pg_client, world, where, filename="clean.pdf")
    before, objects = _counts(world), len(s3.objects)
    refused = _upload(pg_client, world, where, data=eicar(), filename="invoice.txt", kind="other", expect=422)
    assert "“invoice.txt” was not saved" in refused["detail"] and "Filmbill.Test.Eicar" in refused["detail"] and "Nothing was stored" in refused["detail"]
    assert _counts(world) == before and len(s3.objects) == objects
    world["db"].expire_all()
    event = world["db"].query(AuditEvent).filter(AuditEvent.action == "vault.upload_blocked").one()
    assert "invoice.txt" in str(event.changes) and "Filmbill.Test.Eicar.UNOFFICIAL" in str(event.changes)
    assert "EICAR-STANDARD" not in str(event.changes)  # names only, never the content


def test_a_new_version_is_scanned_too_and_the_old_one_stays_current(pg_client, world, s3, scan_on):
    folders = _setup(pg_client, world)
    doc = _upload(pg_client, world, folders["Images"]["id"], filename="plan.pdf")["file"]
    refused = pg_client.post(f"/vault/files/{doc['id']}/versions", headers=_h(world), files={"file": ("plan2.txt", eicar())}, data={})
    assert refused.status_code == 422 and "was not saved" in refused.json()["detail"]
    assert pg_client.get(f"/vault/files/{doc['id']}", headers=_h(world)).json()["version_no"] == 1
    ok = pg_client.post(f"/vault/files/{doc['id']}/versions", headers=_h(world), files={"file": ("plan2.pdf", PDF + b"\n%2")}, data={})
    assert ok.status_code == 201 and ok.json()["version_no"] == 2


def test_a_scanner_that_does_not_answer_refuses_every_upload_instead_of_passing_it(pg_client, world, s3, scanner_down):
    folders = _setup(pg_client, world)
    where = folders["Images"]["id"]
    before = _counts(world)
    refused = _upload(pg_client, world, where, filename="harmless.pdf", expect=503)
    assert "“harmless.pdf” was not saved" in refused["detail"] and "not answering" in refused["detail"] and "ask an admin" in refused["detail"]
    assert _counts(world) == before and s3.objects == {}


def test_with_the_scan_switched_off_uploads_are_stored_as_before(pg_client, world, s3, monkeypatch):
    monkeypatch.setattr(settings, "virus_scan", False)
    monkeypatch.setattr(settings, "clamd_port", _free_port())  # nothing to call, and nothing is called
    folders = _setup(pg_client, world)
    assert _upload(pg_client, world, folders["Images"]["id"], data=eicar(), filename="eicar.txt", kind="other")["file"]["name"] == "eicar.txt"


# ─── The settings page's view of the scanner ────────────────────────────────


def test_the_scanner_status_tells_an_admin_whether_it_is_on_and_answering(pg_client, world, scan_on):
    status = pg_client.get("/vault/scanner", headers=_h(world, "admin")).json()
    assert status["enabled"] is True and status["reachable"] is True and "ClamAV" in status["version"]
    assert pg_client.get("/vault/scanner", headers=_h(world, "staff")).status_code in (403, 404)


def test_the_scanner_status_says_when_it_is_off_or_down(pg_client, world, monkeypatch, scanner_down):
    down = pg_client.get("/vault/scanner", headers=_h(world, "admin")).json()
    assert down == {"enabled": True, "reachable": False, "version": None}
    monkeypatch.setattr(settings, "virus_scan", False)
    assert pg_client.get("/vault/scanner", headers=_h(world, "admin")).json() == {"enabled": False, "reachable": False, "version": None}
