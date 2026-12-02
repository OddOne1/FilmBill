"""A picture on every item (UI-2). Real PostgreSQL.

Three layers, each against the real thing it is about:

  * the item's own routes (`POST /catalog/items/{id}/image`, `…/remove`)
    for every kind — owned equipment, rented-in equipment, a crew role —
    with the bucket replaced by `FakeS3` (`test_device_picture.py`'s, for
    its reasons). Every upload asserts the fake really holds the objects;
  * the REAL object store, where one is configured: the same upload through
    a real MinIO and the proxy, and `/health/storage` writing, reading back
    and deleting in it. In CI MinIO runs (`.github/workflows/ci.yml`), and
    a missing one FAILS there instead of skipping (a skip in CI is not a
    green); on a laptop without one it skips and says so;
  * migration 0040 on a scratch database migrated to 0039: a device's key
    is copied to its item, an item with its own picture keeps it, a second
    run changes nothing.
"""

import io
import os
import uuid

import pytest
from botocore.exceptions import BotoCoreError, ClientError
from PIL import Image
from sqlalchemy import create_engine, text

from apps.api.models.audit import AuditEvent
from apps.api.models.catalog import Item
from apps.api.models.company import CompanyRole
from apps.api.models.site_settings import SiteSettings
from apps.api.routers import health
from apps.api.services import s3_service

from .company_factories import (
    auth_headers,
    grant,
    make_company,
    make_device,
    make_item,
    make_superadmin,
    make_user,
)
from .test_device_picture import FakeS3, picture
from .test_projects_api import _alembic, _scratch_database

#: The real client factory, taken before any fixture replaces it with a
#: MagicMock (`pg_client` does, for the whole test).
REAL_GET_S3_CLIENT = s3_service.get_s3_client


@pytest.fixture
def s3(monkeypatch):
    fake = FakeS3()
    monkeypatch.setattr("apps.api.services.s3_service.get_s3_client", lambda *a, **k: fake)
    monkeypatch.setattr("apps.api.routers.files.get_s3_client", lambda *a, **k: fake)
    return fake


@pytest.fixture
def real_store(monkeypatch):
    """The configured object store, for real — or a skip that says so (a
    FAILURE in CI, where MinIO is started on purpose)."""
    monkeypatch.setattr(s3_service, "get_s3_client", REAL_GET_S3_CLIENT)
    monkeypatch.setattr("apps.api.routers.files.get_s3_client", REAL_GET_S3_CLIENT)
    try:
        s3_service._ensure_bucket_once()
    except (BotoCoreError, ClientError) as error:
        reason = (
            f"no object store at S3_ENDPOINT={os.environ.get('S3_ENDPOINT')!r} "
            f"({type(error).__name__}), so the real-store upload was NOT checked"
        )
        if os.environ.get("CI"):
            pytest.fail(
                f"{reason}. In CI that is a misconfiguration: the API job starts MinIO.",
                pytrace=False,
            )
        pytest.skip(reason)
    return REAL_GET_S3_CLIENT()


@pytest.fixture
def world(pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "YON Studio OG", address_country="AT")
    owner = make_user(pg_db, "item-pic-owner@example.com")
    grant(pg_db, company, owner, CompanyRole.owner)
    pg_db.commit()
    owned = make_device(pg_db, company, name="Alexa 35")
    rented = make_item(pg_db, company, sku=None, name_de=None, name_en="Hired crane", kind="equipment_rental")
    role = make_item(pg_db, company, sku=None, name_de=None, name_en="Producer", kind="labor")
    pg_db.commit()
    return {
        "company": company,
        "owner": owner,
        "owned_device": owned,
        "owned": pg_db.get(Item, owned.catalog_item_id),
        "rented": rented,
        "role": role,
    }


def _h(world, user=None, company=None):
    return auth_headers(user or world["owner"], company or world["company"])


def _upload(pg_client, headers, item_id, payload, name="photo.png", content_type="image/png"):
    return pg_client.post(
        f"/catalog/items/{item_id}/image", headers=headers, files={"file": (name, payload, content_type)}
    )


# ─── Every kind ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("which", ["owned", "rented", "role"])
def test_every_kind_of_item_gets_a_picture_and_a_thumbnail(pg_client, pg_db, world, s3, which):
    item = world[which]
    response = _upload(pg_client, _h(world), item.id, picture("JPEG", size=(2400, 1200)), name="x.jpg")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["image_url"].startswith("/files/object/") and body["thumbnail_url"].startswith("/files/object/")

    pg_db.expire_all()
    key = pg_db.get(Item, item.id).image_key
    assert key.startswith(f"items/{world['company'].id}/{item.id}/")
    thumb = key.replace(".webp", "-thumb.webp")
    assert set(s3.objects) == {key, thumb}  # the positive marker: really stored
    assert Image.open(io.BytesIO(s3.objects[key])).format == "WEBP"
    assert max(Image.open(io.BytesIO(s3.objects[thumb])).size) == 160

    # The detail, the list and the proxy all serve it.
    detail = pg_client.get(f"/catalog/items/{item.id}", headers=_h(world)).json()
    assert detail["thumbnail_url"].startswith("/files/object/")
    kind = "labor" if which == "role" else "equipment_rental"
    rows = pg_client.get(f"/catalog/items?kind={kind}", headers=_h(world)).json()["items"]
    row = next(r for r in rows if r["id"] == str(item.id))
    assert row["thumbnail_url"].startswith("/files/object/")
    served = pg_client.get(detail["thumbnail_url"])
    assert served.status_code == 200 and served.content == s3.objects[thumb]


def test_an_owned_items_ownership_and_device_show_the_items_picture(pg_client, world, s3):
    item, device = world["owned"], world["owned_device"]
    _upload(pg_client, _h(world), item.id, picture())
    detail = pg_client.get(f"/catalog/items/{item.id}", headers=_h(world)).json()
    assert detail["ownership"]["thumbnail_url"] == detail["thumbnail_url"]
    listed = pg_client.get("/catalog/items?kind=equipment_rental", headers=_h(world)).json()["items"]
    summary = next(r for r in listed if r["id"] == str(item.id))["owned_summary"]
    assert summary["thumbnail_url"].startswith("/files/object/")
    old_route = pg_client.get(f"/devices/{device.id}", headers=_h(world)).json()
    assert old_route["thumbnail_url"].startswith("/files/object/")


# ─── Refusals ───────────────────────────────────────────────────────────────


def test_a_text_file_is_refused_with_a_sentence(pg_client, pg_db, world, s3):
    response = _upload(pg_client, _h(world), world["rented"].id, b"a shopping list\n", name="list.txt", content_type="text/plain")
    assert response.status_code == 422
    assert response.json()["detail"] == "That file is not a JPEG, PNG or WebP picture. Choose a photo."
    assert s3.objects == {}


def test_a_renamed_program_is_refused_whatever_its_name_says(pg_client, pg_db, world, s3):
    """The type is the CONTENT's: a Windows program called `photo.jpg` and
    sent as `image/jpeg` is still not a picture."""
    program = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff" + b"\x00" * 2048
    response = _upload(pg_client, _h(world), world["rented"].id, program, name="photo.jpg", content_type="image/jpeg")
    assert response.status_code == 422
    assert "not a JPEG, PNG or WebP picture" in response.json()["detail"]
    assert s3.objects == {}
    pg_db.expire_all()
    assert pg_db.get(Item, world["rented"].id).image_key is None


def test_a_six_megabyte_photo_is_refused_and_told_the_limit(pg_client, world, s3):
    response = _upload(pg_client, _h(world), world["role"].id, b"\xff\xd8\xff" + b"0" * (6 * 1024 * 1024))
    assert response.status_code == 422
    assert response.json()["detail"].startswith("That picture is ")
    assert "the limit is 5 MB" in response.json()["detail"]
    assert s3.objects == {}


# ─── Replace, remove, audit ─────────────────────────────────────────────────


def test_replace_and_remove_keep_the_objects_and_audit_the_item(pg_client, pg_db, world, s3):
    item = world["rented"]
    _upload(pg_client, _h(world), item.id, picture())
    pg_db.expire_all()
    first = pg_db.get(Item, item.id).image_key
    _upload(pg_client, _h(world), item.id, picture("WEBP", color=(0, 0, 200)))
    pg_db.expire_all()
    second = pg_db.get(Item, item.id).image_key
    assert first != second and first in s3.objects and second in s3.objects

    removed = pg_client.post(f"/catalog/items/{item.id}/image/remove", headers=_h(world))
    assert removed.status_code == 200
    assert (removed.json()["image_url"], removed.json()["thumbnail_url"]) == (None, None)
    pg_db.expire_all()
    assert pg_db.get(Item, item.id).image_key is None
    events = [
        (e.action, e.changes["image_key"])
        for e in pg_db.query(AuditEvent)
        .filter(AuditEvent.entity_id == item.id, AuditEvent.action.like("item.image%"))
        .order_by(AuditEvent.created_at, AuditEvent.id)
    ]
    assert events == [
        ("item.image_changed", [None, first]),
        ("item.image_changed", [first, second]),
        ("item.image_removed", [second, None]),
    ]


def test_the_deprecated_device_route_sets_the_same_picture(pg_client, pg_db, world, s3):
    device = world["owned_device"]
    response = pg_client.post(
        f"/devices/{device.id}/image", headers=_h(world), files={"file": ("p.png", picture(), "image/png")}
    )
    assert response.status_code == 200, response.text
    pg_db.expire_all()
    key = pg_db.get(Item, device.catalog_item_id).image_key
    assert key.startswith(f"items/{world['company'].id}/{device.catalog_item_id}/")
    item = pg_client.get(f"/catalog/items/{device.catalog_item_id}", headers=_h(world)).json()
    assert item["image_url"].startswith("/files/object/")
    paths = pg_client.get("/openapi.json").json()["paths"]
    assert paths["/devices/{device_id}/image"]["post"]["deprecated"] is True
    assert "deprecated" not in paths["/catalog/items/{item_id}/image"]["post"]


# ─── Who may ────────────────────────────────────────────────────────────────


def test_staff_see_the_picture_and_cannot_change_it(pg_client, pg_db, world, s3):
    item = world["role"]
    _upload(pg_client, _h(world), item.id, picture())
    staff = make_user(pg_db, "item-pic-staff@example.com")
    grant(pg_db, world["company"], staff, CompanyRole.staff)
    pg_db.commit()
    read = pg_client.get(f"/catalog/items/{item.id}", headers=_h(world, staff))
    assert read.status_code == 200
    assert read.json()["thumbnail_url"].startswith("/files/object/")
    before = dict(s3.objects)
    assert _upload(pg_client, _h(world, staff), item.id, picture()).status_code == 404
    assert pg_client.post(f"/catalog/items/{item.id}/image/remove", headers=_h(world, staff)).status_code == 404
    assert s3.objects == before


def test_another_companys_item_is_a_404_and_nothing_is_stored(pg_client, pg_db, world, s3):
    other = make_company(pg_db, "Other Films GmbH")
    theirs = make_item(pg_db, other, sku=None, name_de=None, name_en="Their lens")
    pg_db.commit()
    assert _upload(pg_client, _h(world), theirs.id, picture()).status_code == 404
    assert pg_client.post(f"/catalog/items/{theirs.id}/image/remove", headers=_h(world)).status_code == 404
    assert s3.objects == {}
    pg_db.expire_all()
    assert pg_db.get(Item, theirs.id).image_key is None


# ─── The storage health check ───────────────────────────────────────────────


@pytest.fixture
def fresh_health(monkeypatch):
    monkeypatch.setattr(health, "STORAGE_CHECK_SECONDS", 0.0)
    health._storage_cache.clear()
    yield
    health._storage_cache.clear()


class _RefusingS3(FakeS3):
    def put_object(self, Bucket, Key, Body, **_):
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "secret endpoint detail"}}, "PutObject")


def test_a_storage_that_refuses_writes_is_a_503_with_a_sentence(client, monkeypatch, fresh_health):
    monkeypatch.setattr(s3_service, "get_s3_client", lambda *a, **k: _RefusingS3())
    response = client.get("/health/storage")
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail.startswith("This server's file storage refused to write a test file (ClientError).")
    assert "S3_ENDPOINT" in detail and "secret endpoint detail" not in detail


class _DeletingS3(FakeS3):
    def delete_object(self, Bucket, Key):
        self.deleted = Key
        self.objects.pop(Key)


def test_a_working_storage_is_written_read_back_and_cleaned_up(client, monkeypatch, fresh_health):
    fake = _DeletingS3()
    monkeypatch.setattr(s3_service, "get_s3_client", lambda *a, **k: fake)
    response = client.get("/health/storage")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ok"
    assert fake.deleted.startswith("health/storage-check-") and fake.objects == {}


def test_the_answer_is_reused_so_the_open_route_cannot_be_used_to_write_at_will(client, monkeypatch):
    health._storage_cache.clear()
    writes = []

    class Counting(_DeletingS3):
        def put_object(self, Bucket, Key, Body, **_):
            writes.append(Key)
            super().put_object(Bucket, Key, Body)

    fake = Counting()
    monkeypatch.setattr(s3_service, "get_s3_client", lambda *a, **k: fake)
    for _ in range(5):
        assert client.get("/health/storage").status_code == 200
    assert len(writes) == 1
    health._storage_cache.clear()


# ─── The real object store ──────────────────────────────────────────────────


def test_the_health_check_passes_against_the_real_store(client, real_store, fresh_health):
    response = client.get("/health/storage")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ok"


def test_an_upload_through_the_real_store_is_served_back_by_the_proxy(pg_client, pg_db, world, real_store):
    item = world["rented"]
    response = _upload(pg_client, _h(world), item.id, picture("PNG", size=(900, 600)))
    assert response.status_code == 200, response.text
    pg_db.expire_all()
    key = pg_db.get(Item, item.id).image_key
    stored = real_store.get_object(Bucket=os.environ.get("S3_BUCKET", "filmbill-test"), Key=key)["Body"].read()
    assert Image.open(io.BytesIO(stored)).format == "WEBP"
    served = pg_client.get(response.json()["image_url"])
    assert served.status_code == 200 and served.content == stored


# ─── Migration 0040 ─────────────────────────────────────────────────────────


@pytest.fixture
def at_revision_0039(pg_engine):
    name, url, admin = _scratch_database(os.environ["DATABASE_URL"])
    result = _alembic(url, "upgrade", "0039_item_names_english_required")
    if result.returncode != 0:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()
        pytest.fail(f"could not migrate to 0039:\n{result.stderr}")
    engine = create_engine(url)
    try:
        yield engine, url
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_the_migration_copies_each_devices_picture_to_its_item_once(at_revision_0039):
    engine, url = at_revision_0039
    with engine.begin() as conn:
        company = conn.execute(
            text(
                "INSERT INTO companies (id, legal_name, default_currency, default_language, fiscal_year_start_month, "
                "timezone, require_2fa_roles, tax_advisor_reports) VALUES (gen_random_uuid(), 'YON', 'EUR', 'de', 1, "
                "'Europe/Vienna', '[]', false) RETURNING id"
            )
        ).scalar()

        def item(name):
            return conn.execute(
                text(
                    "INSERT INTO items (id, company_id, name_en, kind) VALUES (gen_random_uuid(), :c, :n, "
                    "'equipment_rental') RETURNING id"
                ),
                {"c": company, "n": name},
            ).scalar()

        def device(item_id, key, active=True):
            conn.execute(
                text(
                    "INSERT INTO devices (id, company_id, catalog_item_id, image_s3_key, is_active, quantity_owned) "
                    "VALUES (gen_random_uuid(), :c, :i, :k, :a, 1)"
                ),
                {"c": company, "i": item_id, "k": key, "a": active},
            )

        pictured, bare, retired = item("Alexa 35"), item("Dolly"), item("Old lamp")
        device(pictured, f"devices/{company}/d1/a.webp")
        device(bare, None)
        device(retired, f"devices/{company}/d3/c.webp", active=False)

    def keys():
        with engine.connect() as conn:
            return dict(conn.execute(text("SELECT id, image_key FROM items")).all())

    up = _alembic(url, "upgrade", "0040_item_pictures")
    assert up.returncode == 0, up.stderr
    after = keys()
    assert after[pictured] == f"devices/{company}/d1/a.webp"
    assert after[bare] is None
    assert after[retired] == f"devices/{company}/d3/c.webp"

    # A picture set on the item afterwards is not overwritten by a re-run.
    with engine.begin() as conn:
        conn.execute(text("UPDATE items SET image_key = 'items/x/new.webp' WHERE id = :i"), {"i": pictured})
    assert _alembic(url, "downgrade", "0039_item_names_english_required").returncode == 0
    with engine.connect() as conn:
        back = conn.execute(text("SELECT image_s3_key FROM devices WHERE catalog_item_id = :i"), {"i": pictured}).scalar()
    assert back == "items/x/new.webp"  # the down path keeps the newer picture
    again = _alembic(url, "upgrade", "0040_item_pictures")
    assert again.returncode == 0, again.stderr
    assert keys()[pictured] == "items/x/new.webp"
    assert keys()[bare] is None
