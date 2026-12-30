"""Documents attached to notes (V3b). Real PostgreSQL, the store replaced by a fake that records what it holds.

What is asserted is what a reader gets: a document shows with its name and
thumbnail only to somebody who may open its folder, everybody else reads "a
file you cannot open" without a name or an id anywhere in the answer; a
writer cannot attach what they cannot open; a document in the trash reads
"File removed" and asks before it goes; the note never copies a file.
"""

from __future__ import annotations

import json

import pytest

from apps.api.models.note import NoteAttachment

from .test_notes import _h, _list, _post, _url, world  # noqa: F401
from .test_vault import PDF, _setup, _share, _upload, _user, png, s3  # noqa: F401


@pytest.fixture(autouse=True)
def _services(pg_client, s3):  # noqa: F811 - the vault's fake store replaces pg_client's mock
    return s3


def _doc(client, world, folder="Images", name="recce.png", data=None, role="owner"):
    folders = _setup(client, world)
    made = _upload(client, world, folders[folder]["id"], data=data if data is not None else png(), filename=name, kind="photo", role=role)
    return folders, made["file"]


def _only(notes, note_id):
    return next(n for n in notes if n["id"] == note_id)


def test_a_note_carries_a_document_with_its_name_and_thumbnail_and_the_file_counts_it(pg_client, world):
    _, file = _doc(pg_client, world)
    note = _post(pg_client, world, "Look at the car park.", attachment_ids=[file["id"]])
    (attached,) = note["attachments"]
    assert attached["status"] == "ok" and attached["file_id"] == file["id"] and attached["name"] == "recce.png"
    assert attached["content_type"] == "image/png" and attached["thumb_url"].startswith("/files/object/")
    assert [a["name"] for a in _only(_list(pg_client, world), note["id"])["attachments"]] == ["recce.png"]
    assert pg_client.get(f"/vault/files/{file['id']}", headers=_h(world)).json()["attached_notes"] == 1
    # A link, not a copy: nothing was stored for the note.
    assert world["db"].query(NoteAttachment).count() == 1


def test_a_note_with_only_a_photo_is_fine_and_one_with_nothing_is_still_refused(pg_client, world):
    _, file = _doc(pg_client, world)
    assert _post(pg_client, world, "", attachment_ids=[file["id"]])["attachments"][0]["status"] == "ok"
    refused = _post(pg_client, world, "  ", expect=422)
    assert "attach a document" in refused["detail"]


def test_a_note_may_carry_far_more_than_ten_documents(pg_client, world):
    """D368: the limit of ten is gone. Thirty-five real documents on one note, in the order they were given."""
    folders = _setup(pg_client, world)
    ids = [
        _upload(pg_client, world, folders["Images"]["id"], data=png(color=(i, 30, 30)), filename=f"shot-{i:02d}.png", kind="photo")["file"]["id"]
        for i in range(35)
    ]
    note = _post(pg_client, world, "The whole recce.", attachment_ids=ids)
    assert [a["file_id"] for a in note["attachments"]] == ids and {a["status"] for a in note["attachments"]} == {"ok"}
    assert world["db"].query(NoteAttachment).count() == 35
    assert [a["file_id"] for a in _only(_list(pg_client, world), note["id"])["attachments"]] == ids


def test_one_request_cannot_carry_an_unbounded_list(pg_client, world):
    _, file = _doc(pg_client, world)
    refused = _post(pg_client, world, "Too many.", attachment_ids=[file["id"]] * 51, expect=422)
    assert refused["detail"]


def test_a_reader_who_cannot_open_the_folder_gets_no_name_and_no_id(pg_client, world):
    folders, file = _doc(pg_client, world, folder="Permits", name="secret-permit.pdf", data=PDF)
    note = _post(pg_client, world, "Permit is in.", attachment_ids=[file["id"]])
    staff = _only(_list(pg_client, world, role="staff"), note["id"])
    assert [(a["status"], a["file_id"], a["name"], a["thumb_url"]) for a in staff["attachments"]] == [("hidden", None, None, None)]
    assert "secret-permit" not in json.dumps(staff) and file["id"] not in json.dumps(staff)
    # Given access to the folder, the same note shows the document.
    _share(pg_client, world, folders["Permits"]["id"], [{"user_id": _user(world, "staff"), "level": "view"}])
    assert _only(_list(pg_client, world, role="staff"), note["id"])["attachments"][0]["name"] == "secret-permit.pdf"


def test_a_writer_cannot_attach_what_they_cannot_open_and_the_answer_does_not_say_which(pg_client, world):
    _, permit = _doc(pg_client, world, folder="Permits", name="secret-permit.pdf", data=PDF)
    refused = _post(pg_client, world, "Look.", role="staff", attachment_ids=[permit["id"]], expect=422)
    assert "cannot be opened by you" in refused["detail"] and "secret-permit" not in refused["detail"]
    missing = _post(pg_client, world, "Look.", attachment_ids=["00000000-0000-0000-0000-00000000dead"], expect=422)
    assert missing["detail"] == refused["detail"]


def test_a_document_of_another_company_cannot_be_attached(pg_client, world):
    _, file = _doc(pg_client, world)
    response = pg_client.post(_url(world), headers=_h(world, "stranger"), json={"body": "x", "attachment_ids": [file["id"]]})
    assert response.status_code == 404  # the stranger cannot even open the project


def test_a_document_in_the_trash_asks_first_then_reads_file_removed_and_comes_back_when_restored(pg_client, world):
    _, file = _doc(pg_client, world)
    note = _post(pg_client, world, "Photo.", attachment_ids=[file["id"]])
    ask = pg_client.delete(f"/vault/files/{file['id']}", headers=_h(world))
    assert ask.status_code == 409 and "attached to 1 note" in ask.json()["detail"] and "File removed" in ask.json()["detail"]
    assert pg_client.get(f"/vault/files/{file['id']}", headers=_h(world)).status_code == 200  # still there
    assert pg_client.delete(f"/vault/files/{file['id']}", params={"confirm_attached": "true"}, headers=_h(world)).status_code == 204
    gone = _only(_list(pg_client, world), note["id"])["attachments"][0]
    assert (gone["status"], gone["name"], gone["file_id"], gone["thumb_url"]) == ("removed", None, None, None)
    assert pg_client.post(f"/vault/files/{file['id']}/restore", headers=_h(world)).status_code == 200
    assert _only(_list(pg_client, world), note["id"])["attachments"][0]["name"] == "recce.png"


def test_a_document_no_note_carries_is_trashed_without_a_question(pg_client, world):
    _, file = _doc(pg_client, world)
    assert pg_client.delete(f"/vault/files/{file['id']}", headers=_h(world)).status_code == 204


def test_editing_a_note_sets_its_documents_and_leaving_them_out_keeps_them(pg_client, world):
    _, one = _doc(pg_client, world, name="one.png")
    _, two = _doc(pg_client, world, name="two.png", data=png((10, 200, 10)))
    note = _post(pg_client, world, "Two photos.", attachment_ids=[one["id"]])
    path = _url(world, f"/{note['id']}")
    kept = pg_client.patch(path, headers=_h(world), json={"body": "Edited."}).json()
    assert [a["name"] for a in kept["attachments"]] == ["one.png"]
    swapped = pg_client.patch(path, headers=_h(world), json={"body": "Edited.", "attachment_ids": [two["id"]]}).json()
    assert [a["name"] for a in swapped["attachments"]] == ["two.png"]
    assert pg_client.get(f"/vault/files/{one['id']}", headers=_h(world)).json()["attached_notes"] == 0
    # Taking the last one off a note without text is refused: the note would be empty.
    empty = _post(pg_client, world, "", attachment_ids=[two["id"]])
    refused = pg_client.patch(_url(world, f"/{empty['id']}"), headers=_h(world), json={"body": "", "attachment_ids": []})
    assert refused.status_code == 422 and "empty" in refused.json()["detail"]


def test_editing_drops_file_removed_but_keeps_what_the_writer_cannot_see(pg_client, world):
    folders, permit = _doc(pg_client, world, folder="Permits", name="secret-permit.pdf", data=PDF)
    _, photo = _doc(pg_client, world, name="one.png")
    note = _post(pg_client, world, "Both.", attachment_ids=[permit["id"], photo["id"]], role="producer")
    # The producer loses the Permits folder; the note still carries it for those who may open it.
    _share(pg_client, world, folders["Permits"]["id"], [{"user_id": _user(world, "admin"), "level": "edit"}])
    path = _url(world, f"/{note['id']}")
    after = pg_client.patch(path, headers=_h(world, "producer"), json={"body": "Both.", "attachment_ids": []}).json()
    assert [a["status"] for a in after["attachments"]] == ["hidden"]  # the photo was let go, the permit stays
    assert _only(_list(pg_client, world), note["id"])["attachments"][0]["name"] == "secret-permit.pdf"
    # A trashed document is let go by the next edit.
    assert pg_client.delete(f"/vault/files/{permit['id']}", params={"confirm_attached": "true"}, headers=_h(world)).status_code == 204
    again = pg_client.patch(path, headers=_h(world, "producer"), json={"body": "Tidy.", "attachment_ids": []}).json()
    assert again["attachments"] == []


def test_the_count_on_a_file_leaves_out_notes_the_person_cannot_read(pg_client, world):
    folders, file = _doc(pg_client, world)
    _share(pg_client, world, folders["Images"]["id"], [{"user_id": _user(world, "staff"), "level": "view"}])
    _post(pg_client, world, "Plain.", attachment_ids=[file["id"]])
    _post(pg_client, world, "Management only.", attachment_ids=[file["id"]], management_only=True)
    count = lambda role: pg_client.get(f"/vault/files/{file['id']}", headers=_h(world, role)).json()["attached_notes"]  # noqa: E731
    assert count("owner") == 2 and count("staff") == 1
    removed = _post(pg_client, world, "Gone.", attachment_ids=[file["id"]])
    assert pg_client.post(_url(world, f"/{removed['id']}/remove"), headers=_h(world)).status_code == 204
    assert count("owner") == 2  # a removed note no longer carries it


def test_a_project_that_is_discarded_takes_the_links_but_not_the_company_document(pg_client, world):
    from apps.api.models.vault import VaultFile

    _setup(pg_client, world)
    root = next(f for f in pg_client.get("/vault/folders", headers=_h(world)).json()["folders"] if f["kind"] == "company_root")
    file = _upload(pg_client, world, root["id"], data=png(), filename="logo.png", kind="photo")["file"]
    _post(pg_client, world, "Photo.", attachment_ids=[file["id"]])
    assert world["db"].query(NoteAttachment).count() == 1
    assert pg_client.post(f"/projects/{world['project']['id']}/discard", headers=_h(world)).status_code == 200
    world["db"].expire_all()
    assert world["db"].query(NoteAttachment).count() == 0
    assert world["db"].query(VaultFile).filter(VaultFile.name == "logo.png").count() == 1
