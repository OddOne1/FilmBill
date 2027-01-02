"""Deleting a kind of document (SCOPE D386; Mathias, 2027-01-01).

Real PostgreSQL. What these tests are about: a kind nobody uses goes at once; a
kind in use asks first and says how many documents it touches; after the yes no
document is deleted (also not one in the trash) and each stays findable without
a kind; a standard kind goes the same way, stays gone after a delete of all of them, and an upload that asks for a standard kind that is gone is filed without one; and what becomes of the expiry reminders that
came from the kind (they carry on with the standard days and stop reaching the
admins the kind told).
"""

from __future__ import annotations

from apps.api.models.audit import AuditEvent
from apps.api.models.vault import VaultFile, VaultKind
from apps.api.services import vault_expiry_service

from .test_vault import PDF, _h, _setup, _upload, s3, world  # noqa: F401
from .test_vault_expiry import NOON, _in, _notices, _permit, _run  # noqa: F401


def _kind(client, world, name="Crew visa", **fields):
    made = client.post("/vault/kinds", headers=_h(world), json={"name": name, **fields})
    assert made.status_code == 201, made.text
    return made.json()


def _kinds(client, world):
    return {k["key"]: k for k in client.get("/vault/kinds?all=true", headers=_h(world)).json()["kinds"]}


def _delete(client, world, kind, confirm=False, role="owner", expect=204):
    response = client.delete(f"/vault/kinds/{kind['id']}", headers=_h(world, role), params={"confirm_in_use": True} if confirm else {})
    assert response.status_code == expect, response.text
    return response


def test_a_kind_nobody_uses_is_deleted_at_once(pg_client, world, s3):
    kind = _kind(pg_client, world)
    _delete(pg_client, world, kind)
    assert kind["key"] not in _kinds(pg_client, world)
    world["db"].expire_all()
    assert world["db"].query(VaultKind).filter_by(key=kind["key"]).count() == 0
    event = world["db"].query(AuditEvent).filter(AuditEvent.action == "vault.kind_deleted").one()
    assert "Crew visa" in str(event.changes)


def test_a_kind_in_use_asks_first_and_says_how_many_then_no_document_is_lost(pg_client, world, s3):
    folders = _setup(pg_client, world)
    kind = _kind(pg_client, world, "Crew visa")
    docs = [_upload(pg_client, world, folders["Permits"]["id"], kind=kind["key"], filename=f"visa-{i}.pdf", notes="keep me")["file"] for i in range(3)]
    asked = _delete(pg_client, world, kind, expect=409).json()["detail"]
    assert "3 documents use this kind" in asked and "not deleted" in asked and "without a kind" in asked
    assert kind["key"] in _kinds(pg_client, world) and _kinds(pg_client, world)[kind["key"]]["in_use"] == 3

    _delete(pg_client, world, kind, confirm=True)
    assert kind["key"] not in _kinds(pg_client, world)
    for doc in docs:
        seen = pg_client.get(f"/vault/files/{doc['id']}", headers=_h(world)).json()
        assert seen["kind"] == "untagged" and seen["name"] == doc["name"] and seen["notes"] == "keep me" and seen["deleted_at"] is None
        assert [v["version_no"] for v in seen["versions"]] == [1]
    found = pg_client.get("/vault/search", headers=_h(world), params={"kind": "untagged"}).json()["files"]
    assert sorted(f["name"] for f in found) == ["visa-0.pdf", "visa-1.pdf", "visa-2.pdf"]
    event = world["db"].query(AuditEvent).filter(AuditEvent.action == "vault.kind_deleted").one()
    assert "3" in str(event.changes)


def test_a_document_without_a_kind_can_be_given_one_again_but_not_the_nameless_one(pg_client, world, s3):
    folders = _setup(pg_client, world)
    kind = _kind(pg_client, world)
    doc = _upload(pg_client, world, folders["Permits"]["id"], kind=kind["key"])["file"]
    _delete(pg_client, world, kind, confirm=True)
    renamed = pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world), json={"notes": "still editable"})
    assert renamed.status_code == 200 and renamed.json()["kind"] == "untagged"  # saving something else keeps it as it is
    retag = pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world), json={"kind": "permit"})
    assert retag.status_code == 200 and retag.json()["kind"] == "permit"
    other = _kind(pg_client, world, "Drone licence")
    assert pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world), json={"kind": other["key"]}).json()["kind"] == other["key"]
    assert pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world), json={"kind": "untagged"}).status_code == 422


def test_a_document_in_the_trash_loses_the_kind_too_so_restoring_it_brings_no_dangling_kind(pg_client, world, s3):
    folders = _setup(pg_client, world)
    kind = _kind(pg_client, world)
    doc = _upload(pg_client, world, folders["Permits"]["id"], kind=kind["key"])["file"]
    assert pg_client.delete(f"/vault/files/{doc['id']}", headers=_h(world)).status_code == 204
    _delete(pg_client, world, kind)  # only a trashed document uses it: nothing to ask
    world["db"].expire_all()
    assert world["db"].get(VaultFile, doc["id"]).kind == "untagged"
    restored = pg_client.post(f"/vault/files/{doc['id']}/restore", headers=_h(world))
    assert restored.status_code == 200 and restored.json()["kind"] == "untagged"


def test_a_standard_kind_is_deleted_the_same_way_and_its_documents_stay(pg_client, world, s3):
    folders = _setup(pg_client, world)
    doc = _upload(pg_client, world, folders["Permits"]["id"], kind="permit", filename="drone.pdf")["file"]
    standard = _kinds(pg_client, world)["permit"]
    assert "1 document uses this kind" in _delete(pg_client, world, standard, expect=409).json()["detail"]
    _delete(pg_client, world, standard, confirm=True)
    assert "permit" not in _kinds(pg_client, world)
    assert pg_client.get(f"/vault/files/{doc['id']}", headers=_h(world)).json()["kind"] == "untagged"


def test_a_deleted_standard_kind_does_not_come_back_not_even_when_every_kind_is_gone(pg_client, world, s3):
    for kind in list(_kinds(pg_client, world).values()):
        _delete(pg_client, world, kind)
    assert _kinds(pg_client, world) == {}
    # a later look, as after a restart or an update, seeds nothing
    assert pg_client.get("/vault/kinds", headers=_h(world)).json()["kinds"] == []
    assert _kinds(pg_client, world) == {}
    world["db"].expire_all()
    assert world["db"].query(VaultKind).count() == 0


def test_an_upload_asking_for_a_standard_kind_that_is_gone_is_filed_without_a_kind_not_refused(pg_client, world, s3):
    folders = _setup(pg_client, world)
    _delete(pg_client, world, _kinds(pg_client, world)["photo"])
    _delete(pg_client, world, _kinds(pg_client, world)["other"])
    picture = _upload(pg_client, world, folders["Images"]["id"], kind="photo", filename="set.pdf")["file"]   # what the Photo button sends
    plain = _upload(pg_client, world, folders["Permits"]["id"], kind="other", filename="misc.pdf")["file"]   # the default
    chosen = _upload(pg_client, world, folders["Permits"]["id"], kind="untagged", filename="none.pdf")["file"]
    assert {picture["kind"], plain["kind"], chosen["kind"]} == {"untagged"}
    # a kind nobody ever had is still refused, with a sentence
    refused = _upload(pg_client, world, folders["Permits"]["id"], kind="custom_nonsense", filename="x.pdf", expect=422)
    assert "Choose what kind of document" in refused["detail"]


def test_only_an_owner_or_admin_deletes_and_another_company_cannot(pg_client, world, s3):
    kind = _kind(pg_client, world)
    assert pg_client.delete(f"/vault/kinds/{kind['id']}", headers=_h(world, "staff")).status_code in (403, 404)
    assert pg_client.delete(f"/vault/kinds/{kind['id']}", headers=_h(world, "stranger")).status_code == 404
    assert kind["key"] in _kinds(pg_client, world)
    _delete(pg_client, world, kind, role="admin")


def test_the_list_says_how_many_documents_carry_a_date_and_what_the_fallback_days_are(pg_client, world, s3):
    folders = _setup(pg_client, world)
    kind = _kind(pg_client, world, reminder_days=[30], notify_admins=True)
    _upload(pg_client, world, folders["Permits"]["id"], kind=kind["key"], filename="dated.pdf", expires_on=_in(20))
    _upload(pg_client, world, folders["Permits"]["id"], kind=kind["key"], filename="plain.pdf")
    listed = pg_client.get("/vault/kinds?all=true", headers=_h(world)).json()
    row = next(k for k in listed["kinds"] if k["key"] == kind["key"])
    assert (row["in_use"], row["in_use_dated"]) == (2, 1)
    assert listed["default_reminder_days"] == [60, 30, 14, 7]


def test_after_the_delete_dated_documents_are_still_reminded_on_the_standard_days_and_only_their_owner_hears(pg_client, world, s3):
    folders = _setup(pg_client, world)
    kind = _kind(pg_client, world, reminder_days=[3], notify_admins=True)
    _permit(pg_client, world, folders, _in(20), role="producer", filename="visa.pdf", kind=kind["key"])
    assert _run(world)["notifications"] == 0  # 20 days left and the kind asks at 3: nothing is due
    _delete(pg_client, world, kind, confirm=True)
    assert _run(world)["notifications"] == 1  # the standard 30 day step is now due
    assert [n.title for n in _notices(world, "producer")] == ["visa.pdf expires in 20 days"]
    assert _notices(world, "owner") == [] and _notices(world, "admin") == []  # the kind's "tell the admins too" went with it
    assert vault_expiry_service.due_reminders(20, [60, 30, 14, 7], True) == [60, 30]
