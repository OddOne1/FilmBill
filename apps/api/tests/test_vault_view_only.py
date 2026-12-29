"""View-only people look at a document in the app and cannot take it (V4a, D366).

Mathias, 2026-12-29: "no download either" (after "view-only people cannot
email"). Real PostgreSQL, the vault's fake store. What these tests are about:
the *server* refuses the download link and the link to a type of file the app
cannot show (the proxy would hand that one over as a download), while a PDF or a
picture can still be looked at; an editor is unaffected; the file says which of
the two the caller is.
"""

from __future__ import annotations

from .test_vault import PDF, _h, _setup, _share, _upload, _user, png, s3, world  # noqa: F401


def _shared(client, world, level):
    folders = _setup(client, world)
    permits = folders["Permits"]["id"]
    _share(client, world, permits, [{"user_id": _user(world, "staff"), "level": level}])
    return permits


def test_a_view_only_person_can_look_but_not_download(pg_client, world, s3):
    permits = _shared(pg_client, world, "view")
    doc = _upload(pg_client, world, permits, filename="location-permit.pdf")["file"]
    h = _h(world, "staff")
    seen = pg_client.get(f"/vault/files/{doc['id']}", headers=h).json()
    assert seen["can_download"] is False and seen["can_edit"] is False and seen["previewable"] is True
    link = pg_client.get(f"/vault/files/{doc['id']}/link", headers=h)
    assert link.status_code == 200 and link.json()["inline"] is True
    served = pg_client.get(link.json()["url"])
    assert served.status_code == 200 and served.content == PDF
    assert "attachment" not in served.headers.get("content-disposition", "")
    refused = pg_client.get(f"/vault/files/{doc['id']}/link", headers=h, params={"download": True})
    assert refused.status_code == 403
    assert "look at documents but not download them" in refused.json()["detail"] and "edit access" in refused.json()["detail"]


def test_a_type_the_app_cannot_show_is_refused_to_a_view_only_person(pg_client, world, s3):
    permits = _shared(pg_client, world, "view")
    sheet = _upload(pg_client, world, permits, data=b"a;b\n1;2\n", filename="rates.csv", kind="other")["file"]
    h = _h(world, "staff")
    assert pg_client.get(f"/vault/files/{sheet['id']}", headers=h).json()["previewable"] is False
    refused = pg_client.get(f"/vault/files/{sheet['id']}/link", headers=h)
    assert refused.status_code == 403 and "only be opened by downloading" in refused.json()["detail"]
    # The owner is not held back by it.
    assert pg_client.get(f"/vault/files/{sheet['id']}/link", headers=_h(world)).status_code == 200


def test_every_version_follows_the_same_rule_and_says_which_can_be_shown(pg_client, world, s3):
    permits = _shared(pg_client, world, "view")
    doc = _upload(pg_client, world, permits, filename="plan.pdf")["file"]
    response = pg_client.post(
        f"/vault/files/{doc['id']}/versions", headers=_h(world), files={"file": ("plan.csv", b"a;b\n")}, data={},
    )
    assert response.status_code in (200, 201), response.text
    h = _h(world, "staff")
    versions = pg_client.get(f"/vault/files/{doc['id']}", headers=h).json()["versions"]
    assert [(v["version_no"], v["previewable"]) for v in versions] == [(2, False), (1, True)]
    assert pg_client.get(f"/vault/files/{doc['id']}/link", headers=h, params={"version": 1}).status_code == 200
    assert pg_client.get(f"/vault/files/{doc['id']}/link", headers=h, params={"version": 2}).status_code == 403
    assert pg_client.get(f"/vault/files/{doc['id']}/link", headers=h, params={"version": 1, "download": True}).status_code == 403


def test_a_person_with_edit_rights_downloads_as_before(pg_client, world, s3):
    permits = _shared(pg_client, world, "edit")
    sheet = _upload(pg_client, world, permits, data=b"a;b\n1;2\n", filename="rates.csv", kind="other")["file"]
    h = _h(world, "staff")
    assert pg_client.get(f"/vault/files/{sheet['id']}", headers=h).json()["can_download"] is True
    link = pg_client.get(f"/vault/files/{sheet['id']}/link", headers=h, params={"download": True})
    assert link.status_code == 200
    assert 'attachment; filename="rates.csv"' in pg_client.get(link.json()["url"]).headers["content-disposition"]


def test_a_picture_can_be_looked_at_by_a_view_only_person(pg_client, world, s3):
    permits = _shared(pg_client, world, "view")
    photo = _upload(pg_client, world, permits, data=png(), filename="recce.png", kind="photo")["file"]
    link = pg_client.get(f"/vault/files/{photo['id']}/link", headers=_h(world, "staff"))
    assert link.status_code == 200 and link.json()["inline"] is True
