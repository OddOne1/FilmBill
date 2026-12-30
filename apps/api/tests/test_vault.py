"""The document vault (V1). Real PostgreSQL, the bucket replaced by a fake that records what it holds.

What is asserted is what a person gets: who opens which folder, what a folder
they may not open looks like to them (nothing, anywhere), what is stored and
what is refused, and that a download link made through the API really serves
the bytes through the file proxy. The real object store is exercised too, where
one is configured (`real_store`; a failure in CI, a skip on a laptop that says so).
"""

from __future__ import annotations

import io
import os
import uuid
from datetime import date, timedelta

import pytest
from botocore.exceptions import BotoCoreError, ClientError
from jose import jwt
from PIL import Image

from apps.api.config import settings
from apps.api.models.audit import AuditEvent
from apps.api.models.vault import VaultFile, VaultFileVersion, VaultFolder, VaultFolderAccess
from apps.api.services import s3_service, vault_service

from .company_factories import make_project_stop
from .test_device_picture import FakeS3 as _FakeS3
from .test_quotes_api import _h, world  # noqa: F401

REAL_GET_S3_CLIENT = s3_service.get_s3_client

PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"


class FakeS3(_FakeS3):
    """The shared fake, which also records deletions instead of failing on them."""

    def __init__(self):
        super().__init__()
        self.deleted: list[str] = []

    def delete_object(self, Bucket, Key):
        self.deleted.append(Key)
        self.objects.pop(Key, None)


@pytest.fixture
def s3(world, monkeypatch):  # noqa: F811 - after `world`, so it replaces pg_client's MagicMock
    fake = FakeS3()
    monkeypatch.setattr("apps.api.services.s3_service.get_s3_client", lambda *a, **k: fake)
    monkeypatch.setattr("apps.api.routers.files.get_s3_client", lambda *a, **k: fake)
    return fake


@pytest.fixture
def real_store(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(s3_service, "get_s3_client", REAL_GET_S3_CLIENT)
    monkeypatch.setattr("apps.api.routers.files.get_s3_client", REAL_GET_S3_CLIENT)
    try:
        s3_service._ensure_bucket_once()
    except (BotoCoreError, ClientError) as error:
        reason = (
            f"no object store at S3_ENDPOINT={os.environ.get('S3_ENDPOINT')!r} "
            f"({type(error).__name__}), so the vault was NOT checked against a real store"
        )
        if os.environ.get("CI"):
            pytest.fail(f"{reason}. In CI that is a misconfiguration: the API job starts MinIO.", pytrace=False)
        pytest.skip(reason)
    return REAL_GET_S3_CLIENT()


def png(color=(200, 30, 30), size=(64, 48)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


# ─── Helpers ────────────────────────────────────────────────────────────────


def _open_project(client, world, role="owner", expect=200):
    response = client.post(f"/projects/{world['project']['id']}/vault/open", headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _folders(client, world, role="owner"):
    response = client.get(f"/projects/{world['project']['id']}/vault", headers=_h(world, role))
    assert response.status_code == 200, response.text
    return response.json()["folders"]


def _named(folders, name):
    found = [f for f in folders if f["name"] == name]
    assert len(found) == 1, f"{name!r} in {[f['name'] for f in folders]}"
    return found[0]


def _upload(client, world, folder_id, data=PDF, filename="permit.pdf", role="owner", expect=201, **form):
    response = client.post(
        f"/vault/folders/{folder_id}/files", headers=_h(world, role),
        files={"file": (filename, data)}, data={"kind": "permit", **form},
    )
    assert response.status_code == expect, response.text
    return response.json()


def _share(client, world, folder_id, entries, restricted=True, role="owner", expect=200):
    response = client.put(f"/vault/folders/{folder_id}/access", headers=_h(world, role), json={"restricted": restricted, "entries": entries})
    assert response.status_code == expect, response.text
    return response.json()


def _user(world, role):
    return str(world["people"][role].id)


def _setup(client, world):
    """The project's folders, made by the owner. Returns {name: folder}."""
    folders = _open_project(client, world)["folders"]
    return {f["name"]: f for f in folders}


# ─── The tree and the template ──────────────────────────────────────────────


def test_a_project_gets_its_template_and_the_owner_opens_every_folder(pg_client, world, s3):
    assert _folders(pg_client, world) == []
    opened = _open_project(pg_client, world)
    names = {f["name"]: f for f in opened["folders"]}
    assert set(names) >= {"Permits", "Contracts", "Insurance", "Quotes received", "Images"}
    root = next(f for f in opened["folders"] if f["kind"] == "project_root")
    assert root["name"].endswith("Spot Sommer 2026") and root["entry_point"] is True
    assert names["Permits"]["restricted"] and names["Contracts"]["restricted"] and names["Insurance"]["restricted"]
    assert not names["Images"]["restricted"] and not names["Quotes received"]["restricted"]
    assert all(f["level"] == "manage" for f in opened["folders"])
    # The company's own folder exists too.
    everything = pg_client.get("/vault/folders", headers=_h(world)).json()
    assert any(f["kind"] == "company_root" for f in everything["folders"]) and everything["needs_setup"] is False


def test_opening_again_changes_nothing_and_a_renamed_template_folder_does_not_come_back(pg_client, world, s3):
    folders = _setup(pg_client, world)
    renamed = pg_client.patch(f"/vault/folders/{folders['Images']['id']}", headers=_h(world), json={"name": "Photos"})
    assert renamed.status_code == 200 and renamed.json()["template_key"] is None
    again = _open_project(pg_client, world)["folders"]
    assert [f["name"] for f in again].count("Photos") == 1 and "Images" not in [f["name"] for f in again]
    assert len({f["id"] for f in again}) == len(again) == len(folders)


def test_a_stop_gets_its_own_folders_when_it_exists_and_not_twice(pg_client, world, s3):
    _setup(pg_client, world)
    db = world["db"]
    from apps.api.models.project import Project

    project = db.get(Project, uuid.UUID(world["project"]["id"]))
    make_project_stop(db, world["company"], project, name="Graz", position=1)
    db.commit()
    folders = _open_project(pg_client, world)["folders"]
    graz = [f for f in folders if f["kind"] == "stop_root"]
    assert [f["name"] for f in graz] == ["Graz"]
    inside = [f for f in folders if f["stop_id"] == graz[0]["stop_id"] and f["kind"] == "folder"]
    assert {f["name"] for f in inside} >= {"Permits", "Images"}
    again = _open_project(pg_client, world)["folders"]
    assert len(again) == len(folders)


def test_only_the_people_who_run_documents_can_set_them_up_and_staff_and_advisor_get_404(pg_client, world, s3):
    for role in ("staff", "tax_advisor"):
        _open_project(pg_client, world, role=role, expect=404)
    for role in ("accountant", "producer", "admin"):
        _open_project(pg_client, world, role=role)


# ─── Who opens what ─────────────────────────────────────────────────────────


def test_the_role_baseline_open_folders_for_the_books_and_producers_restricted_ones_for_producers(pg_client, world, s3):
    _setup(pg_client, world)
    seen = {role: {f["name"] for f in _folders(pg_client, world, role)} for role in ("owner", "admin", "accountant", "producer", "staff", "tax_advisor")}
    assert {"Permits", "Contracts", "Insurance", "Images", "Quotes received"} <= seen["owner"] <= seen["admin"] | seen["owner"]
    assert {"Permits", "Contracts", "Insurance", "Images"} <= seen["producer"]
    # The accountant opens the open folders only; the template restricts the other three to producers.
    assert {"Images", "Quotes received"} <= seen["accountant"] and not {"Permits", "Contracts", "Insurance"} & seen["accountant"]
    assert seen["staff"] == set() and seen["tax_advisor"] == set()
    levels = {f["name"]: f["level"] for f in _folders(pg_client, world, "producer")}
    assert levels["Permits"] == "edit" and levels["Images"] == "edit"


def test_a_folder_shared_by_name_is_opened_as_an_entry_point_and_only_as_far_as_granted(pg_client, world, s3):
    folders = _setup(pg_client, world)
    permits = folders["Permits"]["id"]
    doc = _upload(pg_client, world, permits, filename="location-permit.pdf")["file"]
    _share(pg_client, world, permits, [{"role": "producer", "level": "edit"}, {"user_id": _user(world, "staff"), "level": "view"}])
    staff = {f["name"]: f for f in _folders(pg_client, world, "staff")}
    assert set(staff) == {"Permits"} and staff["Permits"]["level"] == "view" and staff["Permits"]["entry_point"] is True
    detail = pg_client.get(f"/vault/folders/{permits}", headers=_h(world, "staff")).json()
    assert [f["name"] for f in detail["files"]] == ["location-permit.pdf"]
    assert detail["can_edit"] is False and detail["can_manage"] is False and detail["access"] is None
    # View only: no upload, no edit, no delete — every one answers 404.
    _upload(pg_client, world, permits, role="staff", expect=404)
    assert pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world, "staff"), json={"notes": "x"}).status_code == 404
    assert pg_client.delete(f"/vault/files/{doc['id']}", headers=_h(world, "staff")).status_code == 404
    assert pg_client.get(f"/vault/files/{doc['id']}/link", headers=_h(world, "staff")).status_code == 200
    # Sharing it with edit rights lets staff add to it.
    _share(pg_client, world, permits, [{"user_id": _user(world, "staff"), "level": "edit"}])
    _upload(pg_client, world, permits, role="staff", filename="second.pdf")


def test_a_folder_nobody_may_open_for_you_leaves_no_trace_anywhere(pg_client, world, s3):
    folders = _setup(pg_client, world)
    permits = folders["Permits"]["id"]
    doc = _upload(pg_client, world, permits, filename="secret-lease-agreement.pdf", notes="very private note")["file"]
    for role in ("accountant", "staff", "tax_advisor"):
        h = _h(world, role)
        assert pg_client.get(f"/vault/folders/{permits}", headers=h).status_code == 404
        assert pg_client.get(f"/vault/files/{doc['id']}", headers=h).status_code == 404
        assert pg_client.get(f"/vault/files/{doc['id']}/link", headers=h).status_code == 404
        assert pg_client.post(f"/vault/folders/{permits}/files", headers=h, files={"file": ("a.pdf", PDF)}, data={"kind": "permit"}).status_code == 404
        listing = [pg_client.get(f"/projects/{world['project']['id']}/vault", headers=h), pg_client.get("/vault/folders", headers=h)]
        listing += [pg_client.get("/vault/search", headers=h, params={"q": q}) for q in ("secret", "lease", "private", "permit")]
        listing += [pg_client.get("/vault/search", headers=h, params={"expiring": True}), pg_client.get("/vault/search", headers=h)]
        for response in listing:
            assert response.status_code == 200, response.text
            assert "secret-lease-agreement" not in response.text and "very private note" not in response.text
        counts = {f["name"]: f["file_count"] for f in _folders(pg_client, world, role)}
        assert "Permits" not in counts
    assert pg_client.get("/vault/search", headers=_h(world, "owner"), params={"q": "secret"}).json()["files"][0]["name"] == "secret-lease-agreement.pdf"


def test_a_subfolder_can_only_restrict_further_never_open_wider(pg_client, world, s3):
    folders = _setup(pg_client, world)
    permits = folders["Permits"]["id"]
    sub = pg_client.post("/vault/folders", headers=_h(world), json={"parent_id": permits, "name": "Graz"}).json()
    assert sub["restricted"] is False and sub["project_id"] == world["project"]["id"]
    _upload(pg_client, world, sub["id"], filename="graz.pdf")
    # Open on its own, but inside a folder the accountant may not open: closed to the accountant.
    assert pg_client.get(f"/vault/folders/{sub['id']}", headers=_h(world, "accountant")).status_code == 404
    # Naming the accountant on the subfolder alone does not widen anything.
    _share(pg_client, world, sub["id"], [{"user_id": _user(world, "accountant"), "level": "view"}])
    assert pg_client.get(f"/vault/folders/{sub['id']}", headers=_h(world, "accountant")).status_code == 404
    assert "graz.pdf" not in pg_client.get("/vault/search", headers=_h(world, "accountant")).text
    # Narrowing works: the producer is on the parent, but not on the subfolder's own list.
    assert pg_client.get(f"/vault/folders/{sub['id']}", headers=_h(world, "producer")).status_code == 404
    _share(pg_client, world, sub["id"], [{"role": "producer", "level": "view"}])
    detail = pg_client.get(f"/vault/folders/{sub['id']}", headers=_h(world, "producer")).json()
    assert detail["folder"]["level"] == "view" and detail["can_edit"] is False  # the lowest level along the path


def test_the_tax_advisor_never_gets_more_than_view_even_when_given_edit(pg_client, world, s3):
    folders = _setup(pg_client, world)
    images = folders["Images"]["id"]
    _share(pg_client, world, images, [{"user_id": _user(world, "tax_advisor"), "level": "edit"}])
    detail = pg_client.get(f"/vault/folders/{images}", headers=_h(world, "tax_advisor")).json()
    assert detail["folder"]["level"] == "view" and detail["can_edit"] is False
    _upload(pg_client, world, images, role="tax_advisor", expect=404)


def test_only_owner_and_admin_change_who_may_open_a_folder(pg_client, world, s3):
    folders = _setup(pg_client, world)
    images = folders["Images"]["id"]
    for role in ("producer", "accountant", "staff", "tax_advisor"):
        _share(pg_client, world, images, [], role=role, expect=404)
        assert pg_client.get("/vault/people", headers=_h(world, role)).status_code == 404
    _share(pg_client, world, images, [{"user_id": _user(world, "staff"), "level": "view"}], role="admin")
    people = pg_client.get("/vault/people", headers=_h(world)).json()
    assert {p["role"] for p in people["people"]} >= {"owner", "staff"} and "producer" in people["roles"]


def test_a_share_with_a_stranger_or_a_nonsense_entry_is_refused_in_words(pg_client, world, s3):
    folders = _setup(pg_client, world)
    images = folders["Images"]["id"]
    bad = _share(pg_client, world, images, [{"user_id": str(world["stranger"].id), "level": "view"}], expect=422)
    assert "not a member" in bad["detail"]
    assert "either one person or one role" in _share(pg_client, world, images, [{"level": "view"}], expect=422)["detail"]
    assert "not known" in _share(pg_client, world, images, [{"role": "chief", "level": "view"}], expect=422)["detail"]
    assert "listed twice" in _share(pg_client, world, images, [{"role": "staff"}, {"role": "staff"}], expect=422)["detail"]
    company_root = next(f for f in pg_client.get("/vault/folders", headers=_h(world)).json()["folders"] if f["kind"] == "company_root")
    assert "Company documents" in _share(pg_client, world, company_root["id"], [], expect=409)["detail"]


def test_the_number_of_people_who_can_open_a_folder_is_shown(pg_client, world, s3):
    folders = _setup(pg_client, world)
    permits = folders["Permits"]["id"]
    # owner, admin and the producer role (one producer).
    assert pg_client.get(f"/vault/folders/{permits}", headers=_h(world)).json()["audience"] == 3
    _share(pg_client, world, permits, [{"user_id": _user(world, "staff"), "level": "view"}])
    assert pg_client.get(f"/vault/folders/{permits}", headers=_h(world)).json()["audience"] == 3  # owner, admin, staff
    images = folders["Images"]["id"]
    assert pg_client.get(f"/vault/folders/{images}", headers=_h(world)).json()["audience"] == 4  # owner, admin, accountant, producer


def test_every_vault_route_answers_404_to_another_company(pg_client, world, s3):
    folders = _setup(pg_client, world)
    images = folders["Images"]["id"]
    doc = _upload(pg_client, world, images, filename="plan.pdf")["file"]
    h = _h(world, "stranger")
    assert pg_client.get(f"/projects/{world['project']['id']}/vault", headers=h).status_code == 404
    assert pg_client.post(f"/projects/{world['project']['id']}/vault/open", headers=h).status_code == 404
    for path in (f"/vault/folders/{images}", f"/vault/files/{doc['id']}", f"/vault/files/{doc['id']}/link"):
        assert pg_client.get(path, headers=h).status_code == 404, path
    assert pg_client.post("/vault/folders", headers=h, json={"parent_id": images, "name": "x"}).status_code == 404
    assert pg_client.patch(f"/vault/folders/{images}", headers=h, json={"name": "x"}).status_code == 404
    assert pg_client.delete(f"/vault/folders/{images}", headers=h).status_code == 404
    assert pg_client.put(f"/vault/folders/{images}/access", headers=h, json={"restricted": True, "entries": []}).status_code == 404
    assert pg_client.post(f"/vault/folders/{images}/files", headers=h, files={"file": ("a.pdf", PDF)}, data={"kind": "other"}).status_code == 404
    assert pg_client.patch(f"/vault/files/{doc['id']}", headers=h, json={"notes": "x"}).status_code == 404
    assert pg_client.delete(f"/vault/files/{doc['id']}", headers=h).status_code == 404
    assert pg_client.post(f"/vault/files/{doc['id']}/versions", headers=h, files={"file": ("a.pdf", PDF)}).status_code == 404
    assert pg_client.post(f"/vault/files/{doc['id']}/restore", headers=h).status_code == 404
    assert "plan.pdf" not in pg_client.get("/vault/search", headers=h, params={"q": "plan"}).text
    own = pg_client.get("/vault/folders", headers=h).json()
    assert own["folders"] == [] and "plan.pdf" not in str(own)


# ─── What is stored ─────────────────────────────────────────────────────────


def test_a_document_is_stored_listed_and_served_through_the_proxy_with_its_own_bytes(pg_client, world, s3):
    images = _setup(pg_client, world)["Images"]["id"]
    sent = _upload(pg_client, world, images, filename="Permit Graz.pdf", kind="permit", expires_on=(date.today() + timedelta(days=10)).isoformat(), notes="Valid for the market square")
    doc = sent["file"]
    assert doc["name"] == "Permit Graz.pdf" and doc["version_no"] == 1 and doc["size_bytes"] == len(PDF)
    assert doc["previewable"] is True and doc["expiry_state"] == "soon" and doc["uploaded_by"] == "Owner Tester"
    assert doc["path"][-1]["name"] == "Images" and sent["duplicates"] == []
    key = next(k for k in s3.objects if k.endswith("/file.pdf"))
    assert key.startswith(f"vault/{world['company'].id}/{doc['id']}/1/") and s3.objects[key] == PDF
    link = pg_client.get(f"/vault/files/{doc['id']}/link", headers=_h(world)).json()
    assert link["inline"] is True and link["expires_in_seconds"] == 300
    served = pg_client.get(link["url"])
    assert served.status_code == 200 and served.content == PDF and served.headers["content-type"].startswith("application/pdf")
    assert "attachment" not in served.headers.get("content-disposition", "")
    download = pg_client.get(pg_client.get(f"/vault/files/{doc['id']}/link", headers=_h(world), params={"download": True}).json()["url"])
    assert 'attachment; filename="Permit Graz.pdf"' in download.headers["content-disposition"]


def test_a_link_lives_five_minutes_not_a_day(pg_client, world, s3):
    images = _setup(pg_client, world)["Images"]["id"]
    doc = _upload(pg_client, world, images)["file"]
    url = pg_client.get(f"/vault/files/{doc['id']}/link", headers=_h(world)).json()["url"]
    token = url.split("token=")[1].split("&")[0]
    claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    import time

    assert 200 < claims["exp"] - time.time() <= 300
    assert claims["pfx"] == f"vault/{world['company'].id}/{doc['id']}/1"


def test_what_could_run_in_a_page_or_is_not_a_document_is_refused_whatever_it_is_called(pg_client, world, s3):
    images = _setup(pg_client, world)["Images"]["id"]
    cases = [
        ("page.html", b"<!DOCTYPE html><html><script>alert(1)</script></html>"),
        ("logo.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"),
        ("permit.pdf", b"<html><body><script>alert(1)</script></body></html>"),  # a page called a PDF
        ("notes.txt", b"  <script>alert(1)</script>"),
        ("tool.exe", b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff"),
        ("run.sh", b"\x7fELF\x02\x01\x01\x00\x00\x00"),
        ("data.json", b'{"a": 1}'),
    ]
    for name, body in cases:
        response = pg_client.post(f"/vault/folders/{images}/files", headers=_h(world), files={"file": (name, body)}, data={"kind": "other"})
        assert response.status_code == 422, (name, response.text)
        assert "Allowed:" in response.json()["detail"]
    assert s3.objects == {} and world["db"].query(VaultFile).count() == 0
    empty = pg_client.post(f"/vault/folders/{images}/files", headers=_h(world), files={"file": ("a.pdf", b"")}, data={"kind": "other"})
    assert empty.status_code == 422 and "empty" in empty.json()["detail"]


def test_the_stored_type_comes_from_the_bytes_not_from_the_name(pg_client, world, s3):
    images = _setup(pg_client, world)["Images"]["id"]
    picture = _upload(pg_client, world, images, data=png(), filename="holiday.pdf", kind="photo")["file"]
    assert picture["content_type"] == "image/png" and any(k.endswith("/file.png") for k in s3.objects)
    assert not any(k.endswith("/file.pdf") for k in s3.objects)
    text = _upload(pg_client, world, images, data=b"a;b\n1;2\n", filename="rates.csv", kind="other")["file"]
    assert text["content_type"] == "text/csv" and text["previewable"] is False
    zipped = _upload(pg_client, world, images, data=b"PK\x03\x04" + b"\x00" * 40, filename="plan.docx", kind="other")["file"]
    assert zipped["content_type"].endswith("wordprocessingml.document")
    served = pg_client.get(pg_client.get(f"/vault/files/{text['id']}/link", headers=_h(world)).json()["url"])
    assert served.headers["content-type"] == "application/octet-stream"  # never rendered by the browser


def test_a_file_over_the_limit_is_refused_in_words(pg_client, world, s3, monkeypatch):
    images = _setup(pg_client, world)["Images"]["id"]
    monkeypatch.setattr(vault_service, "MAX_FILE_BYTES", 1024)
    response = pg_client.post(f"/vault/folders/{images}/files", headers=_h(world), files={"file": ("big.pdf", PDF + b"0" * 4096)}, data={"kind": "other"})
    assert response.status_code == 422 and "smaller file" in response.json()["detail"]
    assert s3.objects == {}


def test_a_picture_gets_a_thumbnail_and_a_broken_one_is_still_stored(pg_client, world, s3):
    images = _setup(pg_client, world)["Images"]["id"]
    good = _upload(pg_client, world, images, data=png(size=(1200, 800)), filename="recce.png", kind="photo")["file"]
    assert good["thumb_url"] and good["previewable"] is True
    thumb = pg_client.get(good["thumb_url"])
    assert thumb.status_code == 200 and thumb.content[:4] == b"RIFF" and thumb.content[8:12] == b"WEBP"
    with Image.open(io.BytesIO(thumb.content)) as image:
        assert max(image.size) == 480
    broken = _upload(pg_client, world, images, data=b"\x89PNG\r\n\x1a\n" + b"not really a picture", filename="broken.png", kind="photo")["file"]
    assert broken["thumb_url"] is None and broken["previewable"] is True
    pdf = _upload(pg_client, world, images, filename="plan.pdf")["file"]
    assert pdf["thumb_url"] is None


def test_the_same_name_gets_a_number_and_the_same_bytes_are_flagged_but_never_refused(pg_client, world, s3):
    folders = _setup(pg_client, world)
    images, quotes = folders["Images"]["id"], folders["Quotes received"]["id"]
    first = _upload(pg_client, world, images, filename="quote.pdf")
    second = _upload(pg_client, world, images, filename="quote.pdf")
    assert first["file"]["name"] == "quote.pdf" and second["file"]["name"] == "quote (2).pdf"
    assert [d["name"] for d in second["duplicates"]] == ["quote.pdf"] and second["duplicates"][0]["folder_name"] == "Images"
    third = _upload(pg_client, world, quotes, filename="quote.pdf")
    assert {d["folder_name"] for d in third["duplicates"]} == {"Images"} and len(third["duplicates"]) == 2
    # A copy in a folder the person cannot open is not revealed.
    permits = folders["Permits"]["id"]
    _upload(pg_client, world, permits, filename="hidden.pdf")
    seen_by_accountant = _upload(pg_client, world, images, role="accountant", filename="other.pdf")
    assert "hidden.pdf" not in str(seen_by_accountant["duplicates"])


def test_a_new_version_keeps_the_old_one_and_the_dates_can_be_corrected(pg_client, world, s3):
    images = _setup(pg_client, world)["Images"]["id"]
    doc = _upload(pg_client, world, images, filename="insurance.pdf", kind="insurance", expires_on="2027-01-31")["file"]
    new_pdf = PDF + b"% renewed\n"
    response = pg_client.post(
        f"/vault/files/{doc['id']}/versions", headers=_h(world), files={"file": ("insurance-2027.pdf", new_pdf)},
        data={"valid_from": "2027-02-01", "expires_on": "2028-01-31", "note": "Renewed"},
    )
    assert response.status_code == 201, response.text
    detail = response.json()
    assert detail["version_no"] == 2 and detail["name"] == "insurance.pdf" and detail["expires_on"] == "2028-01-31"
    assert [v["version_no"] for v in detail["versions"]] == [2, 1] and detail["versions"][0]["note"] == "Renewed"
    old = pg_client.get(pg_client.get(f"/vault/files/{doc['id']}/link", headers=_h(world), params={"version": 1}).json()["url"])
    new = pg_client.get(pg_client.get(f"/vault/files/{doc['id']}/link", headers=_h(world)).json()["url"])
    assert old.content == PDF and new.content == new_pdf
    assert pg_client.get(f"/vault/files/{doc['id']}/link", headers=_h(world), params={"version": 9}).status_code == 404
    fixed = pg_client.patch(f"/vault/files/{doc['id']}/versions/2", headers=_h(world), json={"expires_on": "2028-03-31"})
    assert fixed.status_code == 200 and fixed.json()["expires_on"] == "2028-03-31" and fixed.json()["valid_from"] == "2027-02-01"
    wrong = pg_client.patch(f"/vault/files/{doc['id']}/versions/2", headers=_h(world), json={"expires_on": "2027-01-01"})
    assert wrong.status_code == 422 and "before" in wrong.json()["detail"]
    world["db"].expire_all()
    assert world["db"].query(VaultFileVersion).filter_by(file_id=uuid.UUID(doc["id"]), version_no=1).one().sha256


def test_expiry_states_and_the_expiring_filter(pg_client, world, s3):
    images = _setup(pg_client, world)["Images"]["id"]
    today = date.today()
    for name, days in (("old.pdf", -3), ("soon.pdf", 12), ("later.pdf", 200)):
        _upload(pg_client, world, images, filename=name, expires_on=(today + timedelta(days=days)).isoformat(), data=PDF + name.encode())
    _upload(pg_client, world, images, filename="never.pdf", data=PDF + b"never")
    detail = pg_client.get(f"/vault/folders/{images}", headers=_h(world)).json()
    states = {f["name"]: f["expiry_state"] for f in detail["files"]}
    assert states == {"old.pdf": "expired", "soon.pdf": "soon", "later.pdf": "ok", "never.pdf": "none"}
    assert detail["folder"]["expired_count"] == 1 and detail["folder"]["soon_count"] == 1
    found = pg_client.get("/vault/search", headers=_h(world), params={"expiring": True}).json()["files"]
    assert {f["name"] for f in found} == {"old.pdf", "soon.pdf"}
    both = pg_client.get("/vault/search", headers=_h(world), params={"q": "pdf", "kind": "permit"}).json()["files"]
    assert len(both) == 4


def test_search_finds_name_notes_tags_kind_and_contact(pg_client, world, s3):
    images = _setup(pg_client, world)["Images"]["id"]
    _upload(pg_client, world, images, filename="a.pdf", notes="Rigging plan for the bridge", tags="bridge, rigging", party_id=str(world["supplier"].id), data=PDF + b"1")
    _upload(pg_client, world, images, filename="b.pdf", kind="contract", data=PDF + b"2")
    def find(q):
        return [f["name"] for f in pg_client.get("/vault/search", headers=_h(world), params={"q": q}).json()["files"]]
    assert find("rigging") == ["a.pdf"] and find("bridge") == ["a.pdf"] and find("Kamera") == ["a.pdf"]
    assert find("contract") == ["b.pdf"] and find("nothing like this") == []
    result = pg_client.get("/vault/search", headers=_h(world), params={"q": "Kamera"}).json()["files"][0]
    assert result["party_name"] == "Kamera Verleih" and result["folder_name"] == "Images"
    assert pg_client.get("/vault/search", headers=_h(world), params={"project_id": world["project"]["id"]}).status_code == 200
    stranger_party = pg_client.post(
        f"/vault/folders/{images}/files", headers=_h(world), files={"file": ("c.pdf", PDF + b"3")},
        data={"kind": "other", "party_id": str(world["other_customer"].id)},
    )
    assert stranger_party.status_code == 422 and "contact" in stranger_party.json()["detail"]


# ─── Moving, trash, folders ─────────────────────────────────────────────────


def test_moving_a_document_needs_edit_rights_on_both_folders(pg_client, world, s3):
    folders = _setup(pg_client, world)
    images, permits = folders["Images"]["id"], folders["Permits"]["id"]
    doc = _upload(pg_client, world, images, filename="x.pdf", role="accountant")["file"]
    refused = pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world, "accountant"), json={"folder_id": permits})
    assert refused.status_code == 422 and "may not add" in refused.json()["detail"]
    moved = pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world, "producer"), json={"folder_id": permits})
    assert moved.status_code == 200 and moved.json()["folder_id"] == permits
    # It left the accountant's view with the move.
    assert pg_client.get(f"/vault/files/{doc['id']}", headers=_h(world, "accountant")).status_code == 404
    renamed = pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world, "producer"), json={"name": "Permit.pdf", "kind": "permit", "tags": ["a", "A", " b "]})
    assert renamed.json()["name"] == "Permit.pdf" and renamed.json()["tags"] == ["a", "b"]
    assert pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world, "producer"), json={"kind": "nonsense"}).status_code == 422


def test_a_deleted_document_goes_to_the_trash_that_only_owner_and_admin_see_and_can_be_restored(pg_client, world, s3):
    images = _setup(pg_client, world)["Images"]["id"]
    doc = _upload(pg_client, world, images, filename="gone.pdf")["file"]
    assert pg_client.delete(f"/vault/files/{doc['id']}", headers=_h(world, "producer")).status_code == 204
    assert pg_client.get(f"/vault/folders/{images}", headers=_h(world)).json()["files"] == []
    assert pg_client.get(f"/vault/files/{doc['id']}", headers=_h(world)).status_code == 404
    assert pg_client.get(f"/vault/files/{doc['id']}/link", headers=_h(world)).status_code == 404
    assert "gone.pdf" not in pg_client.get("/vault/search", headers=_h(world)).text
    assert [f["name"] for f in pg_client.get("/vault/trash", headers=_h(world, "admin")).json()["files"]] == ["gone.pdf"]
    for role in ("producer", "accountant", "staff"):
        assert pg_client.get("/vault/trash", headers=_h(world, role)).status_code == 404
        assert pg_client.post(f"/vault/files/{doc['id']}/restore", headers=_h(world, role)).status_code == 404
    assert s3.objects and s3.deleted == []  # the bytes stay
    restored = pg_client.post(f"/vault/files/{doc['id']}/restore", headers=_h(world))
    assert restored.status_code == 200 and restored.json()["deleted_at"] is None
    assert [f["name"] for f in pg_client.get(f"/vault/folders/{images}", headers=_h(world)).json()["files"]] == ["gone.pdf"]


def test_folders_are_made_renamed_and_archived_only_when_empty_and_the_system_ones_stay(pg_client, world, s3):
    folders = _setup(pg_client, world)
    images = folders["Images"]["id"]
    root = next(f for f in pg_client.get("/vault/folders", headers=_h(world)).json()["folders"] if f["kind"] == "project_root")
    made = pg_client.post("/vault/folders", headers=_h(world, "producer"), json={"parent_id": images, "name": "  Recce   day 1 "})
    assert made.status_code == 201 and made.json()["name"] == "Recce day 1"
    duplicate = pg_client.post("/vault/folders", headers=_h(world), json={"parent_id": images, "name": "recce day 1"})
    assert duplicate.status_code == 409 and "already a folder" in duplicate.json()["detail"]
    assert "no name" in pg_client.post("/vault/folders", headers=_h(world), json={"parent_id": images, "name": " "}).json()["detail"]
    doc = _upload(pg_client, world, made.json()["id"], filename="r.pdf")["file"]
    busy = pg_client.delete(f"/vault/folders/{made.json()['id']}", headers=_h(world))
    assert busy.status_code == 409 and "not empty" in busy.json()["detail"]
    pg_client.delete(f"/vault/files/{doc['id']}", headers=_h(world))
    assert pg_client.delete(f"/vault/folders/{made.json()['id']}", headers=_h(world)).status_code == 204
    assert pg_client.get(f"/vault/folders/{made.json()['id']}", headers=_h(world)).status_code == 404
    assert pg_client.patch(f"/vault/folders/{root['id']}", headers=_h(world), json={"name": "x"}).status_code == 409
    assert pg_client.delete(f"/vault/folders/{root['id']}", headers=_h(world)).status_code == 409


def test_the_project_root_follows_the_projects_name(pg_client, world, s3):
    _setup(pg_client, world)
    renamed = pg_client.patch(f"/projects/{world['project']['id']}", headers=_h(world), json={"name": "Spot Herbst 2026"})
    assert renamed.status_code == 200, renamed.text
    root = next(f for f in _folders(pg_client, world) if f["kind"] == "project_root")
    assert root["name"].endswith("Spot Herbst 2026")


# ─── Audit ──────────────────────────────────────────────────────────────────


def _events(world, action):
    world["db"].expire_all()
    return world["db"].query(AuditEvent).filter(AuditEvent.action == action).all()


def test_changes_are_audited_and_downloads_only_inside_restricted_folders(pg_client, world, s3):
    folders = _setup(pg_client, world)
    images, permits = folders["Images"]["id"], folders["Permits"]["id"]
    open_doc = _upload(pg_client, world, images, filename="open.pdf")["file"]
    secret = _upload(pg_client, world, permits, filename="secret.pdf")["file"]
    pg_client.post(f"/vault/files/{open_doc['id']}/versions", headers=_h(world), files={"file": ("open2.pdf", PDF + b"2")})
    pg_client.patch(f"/vault/files/{open_doc['id']}", headers=_h(world), json={"folder_id": folders["Quotes received"]["id"]})
    pg_client.delete(f"/vault/files/{open_doc['id']}", headers=_h(world))
    for action, n in (("vault.file_added", 2), ("vault.version_added", 1), ("vault.file_moved", 1), ("vault.file_deleted", 1), ("vault.folder_created", 7)):  # company root, project root, five template folders
        assert len(_events(world, action)) >= n, action
    assert len(_events(world, "vault.file_added")) == 2
    pg_client.get(f"/vault/files/{open_doc['id']}/link", headers=_h(world))
    assert _events(world, "vault.file_downloaded") == [] and _events(world, "vault.file_viewed") == []
    pg_client.get(f"/vault/files/{secret['id']}/link", headers=_h(world, "producer"), params={"download": True})
    pg_client.get(f"/vault/files/{secret['id']}/link", headers=_h(world, "producer"))
    assert len(_events(world, "vault.file_downloaded")) == 1 and len(_events(world, "vault.file_viewed")) == 1
    _share(pg_client, world, permits, [{"role": "producer", "level": "edit"}, {"user_id": _user(world, "staff"), "level": "view"}])
    changed = _events(world, "vault.access_changed")
    assert len(changed) == 1 and f"user:{_user(world, 'staff')}=view" in str(changed[0].changes["entries"][1])
    assert changed[0].changes["entries"][0] == ["role:producer=edit"]


def test_an_owner_opening_a_restricted_folder_they_are_not_listed_on_is_audited_once_an_hour(pg_client, world, s3):
    folders = _setup(pg_client, world)
    permits = folders["Permits"]["id"]
    for _ in range(3):
        assert pg_client.get(f"/vault/folders/{permits}", headers=_h(world)).status_code == 200
    assert len(_events(world, "vault.folder_opened_unlisted")) == 1
    # Listed by name: not an unlisted opening.
    _share(pg_client, world, permits, [{"user_id": _user(world, "owner"), "level": "edit"}, {"role": "producer", "level": "edit"}])
    pg_client.get(f"/vault/folders/{permits}", headers=_h(world, "admin"))
    assert len(_events(world, "vault.folder_opened_unlisted")) == 2  # the admin was not listed
    pg_client.get(f"/vault/folders/{permits}", headers=_h(world))
    assert len(_events(world, "vault.folder_opened_unlisted")) == 2


# ─── Deleting a project ─────────────────────────────────────────────────────


def test_a_project_with_stored_documents_cannot_be_deleted_until_they_are_gone_and_then_takes_its_files_with_it(pg_client, world, s3):
    folders = _setup(pg_client, world)
    doc = _upload(pg_client, world, folders["Images"]["id"], data=png(), filename="p.png", kind="photo")["file"]
    check = pg_client.get(f"/projects/{world['project']['id']}/delete-check", headers=_h(world)).json()
    assert any("1 stored document" in b for b in check["blockers"]), check
    blocked = pg_client.post(f"/projects/{world['project']['id']}/discard", headers=_h(world))
    assert blocked.status_code == 409
    pg_client.delete(f"/vault/files/{doc['id']}", headers=_h(world))
    keys = {k for k in s3.objects if f"/{doc['id']}/" in k}
    assert len(keys) == 2  # the picture and its thumbnail
    check = pg_client.get(f"/projects/{world['project']['id']}/delete-check", headers=_h(world)).json()
    assert not any("stored document" in b for b in check["blockers"]), check
    gone = pg_client.post(f"/projects/{world['project']['id']}/discard", headers=_h(world))
    assert gone.status_code == 200, gone.text
    world["db"].expire_all()
    assert world["db"].query(VaultFile).count() == 0 and world["db"].query(VaultFileVersion).count() == 0
    assert world["db"].query(VaultFolder).filter(VaultFolder.project_id.isnot(None)).count() == 0
    assert keys <= set(s3.deleted)


def test_the_company_folder_is_set_up_by_those_who_run_documents(pg_client, world, s3):
    first = pg_client.get("/vault/folders", headers=_h(world)).json()
    assert first["folders"] == [] and first["needs_setup"] is True and first["can_set_up"] is True
    assert pg_client.get("/vault/folders", headers=_h(world, "staff")).json()["can_set_up"] is False
    assert pg_client.post("/vault/open", headers=_h(world, "staff")).status_code == 404
    opened = pg_client.post("/vault/open", headers=_h(world, "accountant")).json()
    assert [f["name"] for f in opened["folders"]] == ["Company documents"]
    assert len(pg_client.post("/vault/open", headers=_h(world)).json()["folders"]) == 1
    first_kind = pg_client.get("/vault/kinds", headers=_h(world, "staff")).json()["kinds"][0]
    assert (first_kind["key"], first_kind["has_expiry"], first_kind["is_system"], first_kind["reminder_days"]) == ("permit", True, True, [60, 30, 14, 7])


# ─── The real object store ──────────────────────────────────────────────────


def test_a_document_goes_into_and_comes_out_of_the_real_store(pg_client, world, real_store):
    images = _setup(pg_client, world)["Images"]["id"]
    doc = _upload(pg_client, world, images, data=png(size=(600, 400)), filename="real.png", kind="photo")["file"]
    detail = pg_client.get(f"/vault/files/{doc['id']}", headers=_h(world)).json()
    assert detail["thumb_url"]
    link = pg_client.get(f"/vault/files/{doc['id']}/link", headers=_h(world)).json()["url"]
    served = pg_client.get(link)
    assert served.status_code == 200 and served.headers["content-type"] == "image/png"
    with Image.open(io.BytesIO(served.content)) as image:
        assert image.size == (600, 400)
    thumb = pg_client.get(detail["thumb_url"])
    assert thumb.status_code == 200 and thumb.content[8:12] == b"WEBP"
    world["db"].expire_all()
    version = world["db"].query(VaultFileVersion).filter_by(file_id=uuid.UUID(doc["id"])).one()
    for key in (version.s3_key, version.thumb_key):
        real_store.delete_object(Bucket=settings.s3_bucket, Key=key)
