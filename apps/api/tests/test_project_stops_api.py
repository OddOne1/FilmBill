"""Stops of a project (multi-stop projects, slice 1). Real PostgreSQL.

What this file is about, and what it deliberately does not replace:

  * **a move changes a link and nothing else.** A finalized quote and a
    finalized invoice are moved into a stop, out of it, and from stop to stop;
    the row's number, totals, recipient, finalize time and stored PDF
    (`document_versions`, with its hash) are read back from the database and
    compared with what they were. A test that only looked at the response
    would pass for a move that rewrote the document.
  * **the preview changes nothing, the confirmed request does.** Both are
    real requests; the preview is checked by reading the rows afterwards.
  * **what travels together does.** Every version of a quote, and a credit
    note with its invoice, so a listing can never split a pair.
  * **every move is audited**, one event per row that changed, with the stop
    before and after, and none for a row that was already there.
  * **the first-stop choices**: strips and budgets move, quotes stay.
  * **retiring** is refused while an open document is listed under the stop,
    with the document named, and allowed afterwards.
  * **permissions** over the whole role ladder, and the cross-company 404s in
    `test_company_isolation.py`.
"""

from __future__ import annotations

import uuid

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.company import CompanyRole
from apps.api.models.document import Document, DocumentVersion
from apps.api.models.project import Budget, ProjectBlock

from .company_factories import make_project_block
from .test_invoices_api import (  # noqa: F401 — fixtures are used by name
    SERVICE_PERIOD,
    _credit,
    _final_invoice,
    _fin,
    _finalized_quote,
    _invoice_from,
    _patch,
)
from .test_quotes_api import (  # noqa: F401
    _finalize as _fin_quote,
    _budget,
    _create,
    _factors_budget,
    _h,
    gotenberg_stub,
    s3,
    world,
)

VIEW_ROLES = ("owner", "admin", "accountant", "producer", "staff")
EDIT_ROLES = ("owner", "admin", "producer")


def _project(world):
    return world["project"]["id"]


def _stop(client, world, name="Stop 1", expect=201, role="owner", **body):
    response = client.post(f"/projects/{_project(world)}/stops", headers=_h(world, role), json={"name": name, **body})
    assert response.status_code == expect, response.text
    return response.json()


def _stops(client, world, role="owner", **params):
    response = client.get(f"/projects/{_project(world)}/stops", headers=_h(world, role), params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _move(client, world, kind, ids, to=None, confirm=True, expect=200, role="owner", **extra):
    body = {"kind": kind, "ids": ids, "to_stop_id": to, "confirm": confirm, **extra}
    response = client.post(f"/projects/{_project(world)}/stops/move", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _row(db, model, row_id):
    db.expire_all()
    return db.get(model, uuid.UUID(row_id) if isinstance(row_id, str) else row_id)


def _stop_of(db, model, row_id):
    stop_id = _row(db, model, row_id).stop_id
    return str(stop_id) if stop_id else None


def _moves(db, entity_id):
    db.expire_all()
    return (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "stop.moved", AuditEvent.entity_id == uuid.UUID(str(entity_id)))
        .all()
    )


def _frozen(db, doc_id):
    """Everything about a finalized document that a move must not touch."""
    doc = _row(db, Document, doc_id)
    versions = db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id).all()
    return {
        "number": doc.number,
        "status": doc.status,
        "totals": doc.totals,
        "recipient": doc.recipient,
        "finalized_at": doc.finalized_at,
        "title": doc.title,
        "versions": [(v.pdf_key, v.pdf_sha256, v.pdf_bytes, v.number) for v in versions],
    }


# ─── Adding stops ───────────────────────────────────────────────────────────


def test_a_project_has_no_stops_until_one_is_added_and_counts_them_after(pg_client, world):
    assert _stops(pg_client, world)["stops"] == []
    one = _stop(pg_client, world, "Stop 1 – Hamburg")
    two = _stop(pg_client, world, "Stop 2 – Köln")
    assert (one["position"], two["position"]) == (1, 2)
    listed = _stops(pg_client, world)
    assert [s["name"] for s in listed["stops"]] == ["Stop 1 – Hamburg", "Stop 2 – Köln"]
    project = pg_client.get(f"/projects/{_project(world)}", headers=_h(world)).json()
    assert project["stop_count"] == 2


def test_a_stops_dates_come_from_its_strips_and_nowhere_else(pg_client, world):
    stop = _stop(pg_client, world)
    assert (stop["start_date"], stop["end_date"]) == (None, None)
    from datetime import date

    project = _row(world["db"], __import__("apps.api.models.project", fromlist=["Project"]).Project, _project(world))
    first = make_project_block(world["db"], world["company"], project, start_date=date(2026, 7, 6), end_date=date(2026, 7, 9))
    second = make_project_block(world["db"], world["company"], project, start_date=date(2026, 7, 13), end_date=date(2026, 7, 14), type="post")
    world["db"].commit()
    _move(pg_client, world, "strip", [str(first.id), str(second.id)], to=stop["id"])
    shown = _stops(pg_client, world)["stops"][0]
    assert (shown["start_date"], shown["end_date"]) == ("2026-07-06", "2026-07-14")
    assert shown["counts"]["strips"] == 2


def test_an_empty_name_is_refused_with_a_sentence(pg_client, world):
    response = pg_client.post(f"/projects/{_project(world)}/stops", headers=_h(world), json={"name": "   "})
    assert response.status_code == 409
    assert "name of the stop" in response.json()["detail"]


def test_a_stop_can_have_its_own_customer_and_only_one_of_this_company(pg_client, world):
    stop = _stop(pg_client, world, client_party_id=str(world["hamburg"].id))
    assert stop["client_name"] == "Hamburg Media GmbH"
    foreign = pg_client.post(
        f"/projects/{_project(world)}/stops", headers=_h(world),
        json={"name": "Stolen", "client_party_id": str(world["other_customer"].id)},
    )
    assert foreign.status_code == 404


def test_renaming_and_changing_status_are_audited(pg_client, world):
    stop = _stop(pg_client, world)
    response = pg_client.patch(
        f"/projects/{_project(world)}/stops/{stop['id']}", headers=_h(world), json={"name": "Stop 1 – Wien", "status": "confirmed"}
    )
    assert response.status_code == 200 and response.json()["status"] == "confirmed"
    world["db"].expire_all()
    actions = [e.action for e in world["db"].query(AuditEvent).filter(AuditEvent.entity_id == uuid.UUID(stop["id"]))]
    assert sorted(actions) == ["project_stop.created", "project_stop.updated"]
    bad = pg_client.patch(f"/projects/{_project(world)}/stops/{stop['id']}", headers=_h(world), json={"status": "finished"})
    assert bad.status_code == 422


def test_the_stop_label_is_a_project_setting_and_an_empty_one_goes_back_to_the_default(pg_client, world):
    path = f"/projects/{_project(world)}"
    response = pg_client.patch(path, headers=_h(world), json={"stop_label": "Drehblock", "stop_label_plural": "Drehblöcke"})
    assert response.status_code == 200, response.text
    assert (response.json()["stop_label"], response.json()["stop_label_plural"]) == ("Drehblock", "Drehblöcke")
    assert _stops(pg_client, world)["stop_label_plural"] == "Drehblöcke"
    cleared = pg_client.patch(path, headers=_h(world), json={"stop_label": "  ", "stop_label_plural": ""}).json()
    assert (cleared["stop_label"], cleared["stop_label_plural"]) == (None, None)


# ─── The first stop: what moves into it ─────────────────────────────────────


def test_the_first_stop_moves_only_what_the_dialog_chose(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    budget = _budget(pg_client, world, "Estimate")
    quote = _finalized_quote(pg_client, world, _factors_budget(pg_client, world))
    from apps.api.models.project import Project

    strip = make_project_block(db, world["company"], _row(db, Project, _project(world)), label="Shoot")
    db.commit()

    listed = _stops(pg_client, world)
    assert listed["project_level"]["strips"] == 1
    assert listed["project_level"]["budgets"] == 2
    assert listed["project_level"]["quotes"] == 1

    stop = _stop(pg_client, world, "Stop 1", move={"strips": True, "budgets": True, "quotes": False, "invoices": False})
    assert _stop_of(db, ProjectBlock, strip.id) == stop["id"]
    assert _stop_of(db, Budget, budget["id"]) == stop["id"]
    assert _stop_of(db, Document, quote["id"]) is None  # the overall quote stays at project level
    assert _stops(pg_client, world)["project_level"]["quotes"] == 1
    # one event per moved row, none for the quote
    assert len(_moves(db, strip.id)) == 1 and len(_moves(db, budget["id"])) == 1
    assert _moves(db, quote["id"]) == []


def test_choosing_quotes_in_the_first_stop_dialog_moves_a_finalized_quote_untouched(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    quote = _finalized_quote(pg_client, world)
    before = _frozen(db, quote["id"])
    stop = _stop(pg_client, world, "Stop 1", move={"quotes": True})
    assert _stop_of(db, Document, quote["id"]) == stop["id"]
    assert _frozen(db, quote["id"]) == before


# ─── Moving, in every direction ─────────────────────────────────────────────


def test_a_preview_changes_nothing_and_says_what_would_move(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    quote = _finalized_quote(pg_client, world)
    stop = _stop(pg_client, world)
    preview = _move(pg_client, world, "document", [quote["id"]], to=stop["id"], confirm=False)
    assert preview["moved"] is False and preview["changed"] == 1
    assert preview["to_stop_name"] == "Stop 1"
    assert [i["label"] for i in preview["items"]] == [f"Quote {quote['number']}"]
    assert preview["items"][0]["finalized"] is True
    assert any("Finalized documents keep their content" in n for n in preview["notes"])
    assert _stop_of(db, Document, quote["id"]) is None
    assert _moves(db, quote["id"]) == []


def test_a_finalized_invoice_moves_in_every_direction_and_is_never_rewritten(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    invoice = _final_invoice(pg_client, world)
    frozen = _frozen(db, invoice["id"])
    one, two = _stop(pg_client, world, "Stop 1"), _stop(pg_client, world, "Stop 2")

    for target, expected in ((one["id"], one["id"]), (two["id"], two["id"]), (None, None), (one["id"], one["id"])):
        result = _move(pg_client, world, "document", [invoice["id"]], to=target)
        assert result["moved"] is True and result["changed"] == 1
        assert _stop_of(db, Document, invoice["id"]) == expected
        assert _frozen(db, invoice["id"]) == frozen

    events = sorted(_moves(db, invoice["id"]), key=lambda e: e.created_at)
    assert len(events) == 4
    assert [(e.changes["stop_id"][0], e.changes["stop_id"][1]) for e in events] == [
        (None, one["id"]), (one["id"], two["id"]), (two["id"], None), (None, one["id"]),
    ]


def test_moving_to_where_a_row_already_is_changes_nothing_and_writes_nothing(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    quote = _finalized_quote(pg_client, world)
    stop = _stop(pg_client, world)
    _move(pg_client, world, "document", [quote["id"]], to=stop["id"])
    again = _move(pg_client, world, "document", [quote["id"]], to=stop["id"])
    assert again["changed"] == 0 and again["items"][0]["unchanged"] is True
    assert len(_moves(db, quote["id"])) == 1


def test_a_credit_note_always_travels_with_its_invoice_and_back(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    invoice = _final_invoice(pg_client, world)
    note = _credit(pg_client, world, invoice["id"])
    stop = _stop(pg_client, world)
    # asking for the credit note moves the invoice too, and says so
    preview = _move(pg_client, world, "document", [note["id"]], to=stop["id"], confirm=False)
    assert sorted(i["label"].split()[0] for i in preview["items"]) == ["Credit", "Invoice"]
    assert [i["follows"] for i in preview["items"] if i["id"] == invoice["id"]] == [True]
    _move(pg_client, world, "document", [note["id"]], to=stop["id"])
    assert _stop_of(db, Document, invoice["id"]) == stop["id"] == _stop_of(db, Document, note["id"])
    _move(pg_client, world, "document", [invoice["id"]], to=None)
    assert _stop_of(db, Document, invoice["id"]) is None and _stop_of(db, Document, note["id"]) is None


def test_every_revision_of_a_quote_travels_together_but_a_new_version_is_its_own_quote(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    first = _finalized_quote(pg_client, world)
    # r2 shares the number and the chain, so it is the same quote
    response = pg_client.post(f"/quotes/{first['id']}/revise", headers=_h(world), json={"reason": "Customer changed the days"})
    assert response.status_code == 201, response.text
    second = response.json()
    # "New version" (V2) is an independent quote, and stays where it is
    other = pg_client.post(f"/quotes/{first['id']}/new-version", headers=_h(world), json={})
    assert other.status_code in (200, 201), other.text
    stop = _stop(pg_client, world)
    result = _move(pg_client, world, "document", [second["id"]], to=stop["id"])
    assert result["changed"] == 2
    assert _stop_of(db, Document, first["id"]) == stop["id"] == _stop_of(db, Document, second["id"])
    assert _stop_of(db, Document, other.json()["id"]) is None


def test_invoices_made_from_a_quote_stay_put_and_the_window_says_so(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    quote = _finalized_quote(pg_client, world)
    invoice = _invoice_from(pg_client, world, quote)
    stop = _stop(pg_client, world)
    preview = _move(pg_client, world, "document", [quote["id"]], to=stop["id"], confirm=False)
    assert any("1 invoice(s) made from these quotes stay where they are" in n for n in preview["notes"])
    _move(pg_client, world, "document", [quote["id"]], to=stop["id"])
    assert _stop_of(db, Document, invoice["id"]) is None


def test_a_strip_takes_its_call_sheets_note_with_it(pg_client, world):
    db = world["db"]
    from apps.api.models.project import Project

    strip = make_project_block(db, world["company"], _row(db, Project, _project(world)), label="Shoot")
    db.commit()
    stop = _stop(pg_client, world)
    preview = _move(pg_client, world, "strip", [str(strip.id)], to=stop["id"], confirm=False)
    assert any("takes its crew, equipment" in n for n in preview["notes"])


def test_a_move_names_a_stop_of_this_project_that_is_in_use(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    stop = _stop(pg_client, world)
    # a stop that does not exist, and one that exists but is retired
    missing = pg_client.post(
        f"/projects/{_project(world)}/stops/move", headers=_h(world),
        json={"kind": "document", "ids": [quote["id"]], "to_stop_id": str(uuid.uuid4()), "confirm": True},
    )
    assert missing.status_code == 404
    pg_client.post(f"/projects/{_project(world)}/stops/{stop['id']}/retire", headers=_h(world))
    retired = pg_client.post(
        f"/projects/{_project(world)}/stops/move", headers=_h(world),
        json={"kind": "document", "ids": [quote["id"]], "to_stop_id": stop["id"], "confirm": True},
    )
    assert retired.status_code == 409 and "retired" in retired.json()["detail"]


def test_a_row_of_another_project_cannot_be_moved_through_this_one(pg_client, world, s3, gotenberg_stub):
    other = pg_client.post(
        "/projects", headers=_h(world), json={"name": "Other job", "start_date": "2026-09-01"}
    ).json()
    budget = pg_client.post(f"/projects/{other['id']}/budgets", headers=_h(world), json={"name": "Elsewhere"}).json()
    stop = _stop(pg_client, world)
    response = pg_client.post(
        f"/projects/{_project(world)}/stops/move", headers=_h(world),
        json={"kind": "budget", "ids": [budget["id"]], "to_stop_id": stop["id"], "confirm": True},
    )
    assert response.status_code == 404
    assert _stop_of(world["db"], Budget, budget["id"]) is None


# ─── Retiring ───────────────────────────────────────────────────────────────


def test_a_stop_with_an_open_document_cannot_be_retired_and_the_sentence_names_it(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world)  # finalized and unpaid: open
    stop = _stop(pg_client, world)
    _move(pg_client, world, "document", [invoice["id"]], to=stop["id"])
    refused = pg_client.post(f"/projects/{_project(world)}/stops/{stop['id']}/retire", headers=_h(world))
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert invoice["number"] in detail and "Stop 1 still has 1 open document" in detail
    assert _stops(pg_client, world)["stops"][0]["is_active"] is True


def test_a_paid_stop_can_be_retired_restored_and_left_out_of_the_list_while_retired(pg_client, world, s3, gotenberg_stub):
    from .test_invoices_api import _pay

    invoice = _final_invoice(pg_client, world)
    stop = _stop(pg_client, world)
    _move(pg_client, world, "document", [invoice["id"]], to=stop["id"])
    _pay(pg_client, world, invoice["id"], invoice["totals"]["gross"])
    done = pg_client.post(f"/projects/{_project(world)}/stops/{stop['id']}/retire", headers=_h(world))
    assert done.status_code == 200 and done.json()["is_active"] is False
    assert _stops(pg_client, world)["stops"] == []
    assert [s["id"] for s in _stops(pg_client, world, include_retired=True)["stops"]] == [stop["id"]]
    back = pg_client.post(f"/projects/{_project(world)}/stops/{stop['id']}/restore", headers=_h(world))
    assert back.json()["is_active"] is True


def test_a_draft_listed_under_a_stop_blocks_retiring_it(pg_client, world, s3, gotenberg_stub):
    draft = _create(pg_client, world, _factors_budget(pg_client, world))
    stop = _stop(pg_client, world)
    _move(pg_client, world, "document", [draft["id"]], to=stop["id"])
    assert pg_client.post(f"/projects/{_project(world)}/stops/{stop['id']}/retire", headers=_h(world)).status_code == 409


# ─── Who may ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("role", VIEW_ROLES)
def test_everyone_who_sees_projects_sees_stops(pg_client, world, role):
    _stop(pg_client, world)
    assert len(_stops(pg_client, world, role=role)["stops"]) == 1


@pytest.mark.parametrize("role", [r.value for r in CompanyRole if r.value not in EDIT_ROLES])
def test_only_the_edit_roles_add_change_retire_or_move(pg_client, world, role, s3, gotenberg_stub):
    stop = _stop(pg_client, world)
    quote = _finalized_quote(pg_client, world)
    base = f"/projects/{_project(world)}/stops"
    headers = _h(world, role)
    assert pg_client.post(base, headers=headers, json={"name": "Nope"}).status_code == 404
    assert pg_client.patch(f"{base}/{stop['id']}", headers=headers, json={"name": "Nope"}).status_code == 404
    assert pg_client.post(f"{base}/{stop['id']}/retire", headers=headers).status_code == 404
    assert pg_client.post(
        f"{base}/move", headers=headers, json={"kind": "document", "ids": [quote["id"]], "to_stop_id": stop["id"], "confirm": True}
    ).status_code == 404
    assert _stop_of(world["db"], Document, quote["id"]) is None


def test_a_company_of_another_owner_sees_none_of_it(pg_client, world):
    _stop(pg_client, world)
    response = pg_client.get(f"/projects/{_project(world)}/stops", headers=_h(world, "stranger"))
    assert response.status_code == 404


def test_there_is_no_delete_route_under_stops(client):
    from fastapi.openapi.utils import get_openapi

    from apps.api.main import app

    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    deletes = [
        path for path, item in schema["paths"].items() if "/stops" in path and "delete" in item
    ]
    assert deletes == []
    assert any("/stops" in path for path in schema["paths"])  # the check looked at something


# ─── New rows are created in the stop they are made in ──────────────────────


def test_a_budget_and_a_strip_can_be_created_in_a_stop_and_say_so(pg_client, world):
    stop = _stop(pg_client, world)
    budget = pg_client.post(
        f"/projects/{_project(world)}/budgets", headers=_h(world), json={"name": "Hamburg", "stop_id": stop["id"]}
    )
    assert budget.status_code == 201, budget.text
    assert budget.json()["stop_id"] == stop["id"]
    strip = pg_client.post(
        f"/projects/{_project(world)}/blocks", headers=_h(world),
        json={"type": "shoot", "start_date": "2026-07-06", "end_date": "2026-07-08", "stop_id": stop["id"]},
    )
    assert strip.status_code == 201, strip.text
    calendar = pg_client.get(f"/projects/{_project(world)}/calendar", headers=_h(world)).json()
    assert [s["stop_id"] for s in calendar["strips"]] == [stop["id"]]
    assert _stops(pg_client, world)["stops"][0]["counts"]["budgets"] == 1


def test_a_stop_of_another_project_or_a_retired_one_is_refused_for_a_new_budget(pg_client, world):
    other = pg_client.post("/projects", headers=_h(world), json={"name": "Other job", "start_date": "2026-09-01"}).json()
    foreign = pg_client.post(
        f"/projects/{other['id']}/stops", headers=_h(world), json={"name": "Not ours"}
    ).json()
    refused = pg_client.post(
        f"/projects/{_project(world)}/budgets", headers=_h(world), json={"name": "X", "stop_id": foreign["id"]}
    )
    assert refused.status_code == 404
    stop = _stop(pg_client, world)
    pg_client.post(f"/projects/{_project(world)}/stops/{stop['id']}/retire", headers=_h(world))
    retired = pg_client.post(
        f"/projects/{_project(world)}/budgets", headers=_h(world), json={"name": "X", "stop_id": stop["id"]}
    )
    assert retired.status_code == 409 and "retired" in retired.json()["detail"]


def test_a_quote_an_invoice_a_credit_note_and_a_revision_stay_in_the_stop_of_what_they_come_from(
    pg_client, world, s3, gotenberg_stub
):
    db = world["db"]
    stop = _stop(pg_client, world, "Stop 1 – Hamburg")
    budget = _factors_budget(pg_client, world)
    _move(pg_client, world, "budget", [budget["id"]], to=stop["id"])
    quote = _create(pg_client, world, budget)
    assert quote["stop_id"] == stop["id"] and quote["stop_name"] == "Stop 1 – Hamburg"
    quote = _fin_quote(pg_client, world, quote["id"])
    invoice = _invoice_from(pg_client, world, quote)
    assert invoice["stop_id"] == stop["id"]
    _patch(pg_client, world, invoice["id"], SERVICE_PERIOD)
    invoice = _fin(pg_client, world, invoice["id"])
    note = _credit(pg_client, world, invoice["id"])
    assert note["stop_id"] == stop["id"]
    revised = pg_client.post(f"/quotes/{quote['id']}/revise", headers=_h(world), json={"reason": "Customer changed the days"})
    # an invoice was made from the quote, so it cannot be revised: the other copy is a new version
    assert revised.status_code in (201, 409)
    version = pg_client.post(f"/quotes/{quote['id']}/new-version", headers=_h(world), json={}).json()
    assert version["stop_id"] == stop["id"]
    listed = pg_client.get("/quotes", headers=_h(world), params={"project_id": _project(world)}).json()["quotes"]
    assert {q["stop_name"] for q in listed} == {"Stop 1 – Hamburg"}


def test_a_quote_without_a_budget_can_be_created_in_a_stop_of_its_project(pg_client, world):
    stop = _stop(pg_client, world)
    created = pg_client.post(
        "/quotes", headers=_h(world),
        json={"party_id": str(world["orf"].id), "project_id": _project(world), "stop_id": stop["id"]},
    )
    assert created.status_code == 201, created.text
    assert created.json()["stop_id"] == stop["id"]
    no_project = pg_client.post(
        "/quotes", headers=_h(world), json={"party_id": str(world["orf"].id), "stop_id": stop["id"]}
    )
    assert no_project.status_code == 422 and "belongs to a project" in no_project.json()["detail"]


# ─── Deleting a project that has stops ──────────────────────────────────────


def test_a_project_with_stops_and_only_drafts_is_deleted_with_its_stops(pg_client, world):
    from apps.api.models.project import Project, ProjectStop

    db = world["db"]
    stop = _stop(pg_client, world, "Stop 1")
    budget = _factors_budget(pg_client, world)
    _move(pg_client, world, "budget", [budget["id"]], to=stop["id"])
    check = pg_client.get(f"/projects/{_project(world)}/delete-check", headers=_h(world)).json()
    assert check["can_delete"] is True and "1 stop" in check["removes"]

    response = pg_client.post(f"/projects/{_project(world)}/discard", headers=_h(world), json={})
    assert response.status_code == 200, response.text
    db.expire_all()
    assert db.query(Project).filter(Project.id == uuid.UUID(_project(world))).count() == 0
    assert db.query(ProjectStop).filter(ProjectStop.id == uuid.UUID(stop["id"])).count() == 0


def test_a_finalized_document_listed_under_a_stop_still_blocks_deleting_the_project(pg_client, world, s3, gotenberg_stub):
    one = _stop(pg_client, world, "Stop 1")
    quote = _finalized_quote(pg_client, world)
    _move(pg_client, world, "document", [quote["id"]], to=one["id"])
    check = pg_client.get(f"/projects/{_project(world)}/delete-check", headers=_h(world)).json()
    assert check["can_delete"] is False
    assert any("finalized documents" in line for line in check["blockers"])
# ─── Figures (slice 3) ──────────────────────────────────────────────────────


from decimal import Decimal  # noqa: E402

from .test_invoices_api import _pay  # noqa: E402


def _figures(client, world, role="owner", expect=200):
    response = client.get(f"/projects/{_project(world)}/stops/figures", headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _dec(value):
    return Decimal(value)


def test_figures_of_a_project_without_stops_are_all_at_project_level(pg_client, world):
    figures = _figures(pg_client, world)
    assert figures["stops"] == []
    # Nothing exists yet: a missing budget is null, never 0.
    assert figures["project_level"]["budget"] is None
    assert figures["total"]["budget"] is None
    assert figures["project_level"]["invoices"]["count"] == 0


def test_a_stop_with_no_budget_says_so_instead_of_showing_zero(pg_client, world):
    _stop(pg_client, world, "Stop 1")
    figures = _figures(pg_client, world)
    assert figures["stops"][0]["budget"] is None
    assert figures["stops"][0]["quotes"]["count"] == 0


def test_invoice_figures_follow_the_invoice_into_its_stop_and_add_up(pg_client, world, s3, gotenberg_stub):
    one = _stop(pg_client, world, "Stop 1")
    inside = _final_invoice(pg_client, world)
    outside = _final_invoice(pg_client, world)
    _move(pg_client, world, "document", [inside["id"]], to=one["id"])
    _pay(pg_client, world, inside["id"], "100.00")

    figures = _figures(pg_client, world)
    stop, level, total = figures["stops"][0]["invoices"], figures["project_level"]["invoices"], figures["total"]["invoices"]
    gross = _dec(inside["totals"]["gross"])
    assert stop["count"] == 1 and level["count"] == 1 and total["count"] == 2
    assert _dec(stop["invoiced_net"]) == _dec(inside["totals"]["net"])
    assert _dec(stop["invoiced_gross"]) == gross
    assert _dec(stop["paid"]) == Decimal("100.00")
    assert _dec(stop["open"]) == gross - Decimal("100.00")
    # The other invoice is untouched by a payment on this one.
    assert _dec(level["paid"]) == 0
    assert _dec(level["open"]) == _dec(outside["totals"]["gross"])
    assert _dec(total["open"]) == _dec(stop["open"]) + _dec(level["open"])
    assert _dec(total["invoiced_net"]) == _dec(inside["totals"]["net"]) + _dec(outside["totals"]["net"])


def test_a_credit_note_is_counted_with_the_stop_of_its_invoice(pg_client, world, s3, gotenberg_stub):
    one = _stop(pg_client, world, "Stop 1")
    invoice = _final_invoice(pg_client, world)
    draft = _credit(pg_client, world, invoice["id"])
    credit = _fin(pg_client, world, draft["id"], kind="credit-notes")
    _move(pg_client, world, "document", [invoice["id"]], to=one["id"])

    figures = _figures(pg_client, world)
    assert _dec(figures["project_level"]["invoices"]["credited_net"]) == 0
    stop = figures["stops"][0]["invoices"]
    assert _dec(stop["credited_net"]) == -_dec(credit["totals"]["net"]) != 0
    # A full credit note leaves nothing open on the invoice.
    assert _dec(stop["open"]) == 0


def test_overall_quote_is_shown_beside_the_stop_quotes_with_the_difference(pg_client, world, s3, gotenberg_stub):
    one = _stop(pg_client, world, "Stop 1")
    overall = _finalized_quote(pg_client, world)
    in_stop = _finalized_quote(pg_client, world)
    _move(pg_client, world, "document", [in_stop["id"]], to=one["id"])

    figures = _figures(pg_client, world)
    assert _dec(figures["overall_quoted_net"]) == _dec(overall["totals"]["net"])
    assert _dec(figures["stops_quoted_net"]) == _dec(in_stop["totals"]["net"])
    assert _dec(figures["difference_net"]) == _dec(overall["totals"]["net"]) - _dec(in_stop["totals"]["net"])
    assert _dec(figures["total"]["quotes"]["quoted_net"]) == _dec(overall["totals"]["net"]) + _dec(in_stop["totals"]["net"])


def test_a_draft_quote_is_not_quoted(pg_client, world, s3, gotenberg_stub):
    _create(pg_client, world, _factors_budget(pg_client, world))
    assert _figures(pg_client, world)["project_level"]["quotes"]["count"] == 0


def test_budget_figures_are_the_budgets_own_numbers_and_follow_it_into_its_stop(pg_client, world):
    one = _stop(pg_client, world, "Stop 1")
    budget = _factors_budget(pg_client, world)
    _move(pg_client, world, "budget", [budget["id"]], to=one["id"])
    calculated = pg_client.get(f"/budgets/{budget['id']}/calculated", headers=_h(world, "owner")).json()

    figures = _figures(pg_client, world)
    mine = figures["stops"][0]["budget"]
    assert mine["budget_id"] == budget["id"] and mine["budget_count"] == 1
    assert _dec(mine["baseline_net"]) == _dec(calculated["totals"]["baseline"]["net"])
    assert _dec(mine["net_with_extras"]) == _dec(calculated["totals"]["with_extras"]["net"])
    assert figures["project_level"]["budget"] is None
    assert _dec(figures["total"]["budget"]["baseline_net"]) == _dec(mine["baseline_net"])


@pytest.mark.parametrize("role,sees_budget,sees_quotes,sees_invoices", [
    ("owner", True, True, True),
    ("accountant", True, True, True),
    ("staff", False, False, False),
])
def test_figures_only_contain_what_the_role_may_see(pg_client, world, role, sees_budget, sees_quotes, sees_invoices):
    _stop(pg_client, world, "Stop 1")
    _factors_budget(pg_client, world)
    figures = _figures(pg_client, world, role=role)
    part = figures["project_level"]
    assert (part["budget"] is not None) == sees_budget
    assert (part["quotes"] is not None) == sees_quotes
    assert (part["invoices"] is not None) == sees_invoices


# ─── Duplicate a stop ───────────────────────────────────────────────────────


def _duplicate(client, world, stop_id, name="Stop 2", start="2026-08-03", expect=201, role="owner"):
    body = {"name": name}
    if start is not None:
        body["start_date"] = start
    response = client.post(f"/projects/{_project(world)}/stops/{stop_id}/duplicate", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _dec(value):
    return Decimal(value)


def test_figures_of_a_project_without_stops_are_all_at_project_level(pg_client, world):
    figures = _figures(pg_client, world)
    assert figures["stops"] == []
    # Nothing exists yet: a missing budget is null, never 0.
    assert figures["project_level"]["budget"] is None
    assert figures["total"]["budget"] is None
    assert figures["project_level"]["invoices"]["count"] == 0


def test_a_stop_with_no_budget_says_so_instead_of_showing_zero(pg_client, world):
    _stop(pg_client, world, "Stop 1")
    figures = _figures(pg_client, world)
    assert figures["stops"][0]["budget"] is None
    assert figures["stops"][0]["quotes"]["count"] == 0


def test_invoice_figures_follow_the_invoice_into_its_stop_and_add_up(pg_client, world, s3, gotenberg_stub):
    one = _stop(pg_client, world, "Stop 1")
    inside = _final_invoice(pg_client, world)
    outside = _final_invoice(pg_client, world)
    _move(pg_client, world, "document", [inside["id"]], to=one["id"])
    _pay(pg_client, world, inside["id"], "100.00")

    figures = _figures(pg_client, world)
    stop, level, total = figures["stops"][0]["invoices"], figures["project_level"]["invoices"], figures["total"]["invoices"]
    gross = _dec(inside["totals"]["gross"])
    assert stop["count"] == 1 and level["count"] == 1 and total["count"] == 2
    assert _dec(stop["invoiced_net"]) == _dec(inside["totals"]["net"])
    assert _dec(stop["invoiced_gross"]) == gross
    assert _dec(stop["paid"]) == Decimal("100.00")
    assert _dec(stop["open"]) == gross - Decimal("100.00")
    # The other invoice is untouched by a payment on this one.
    assert _dec(level["paid"]) == 0
    assert _dec(level["open"]) == _dec(outside["totals"]["gross"])
    assert _dec(total["open"]) == _dec(stop["open"]) + _dec(level["open"])
    assert _dec(total["invoiced_net"]) == _dec(inside["totals"]["net"]) + _dec(outside["totals"]["net"])


def test_a_credit_note_is_counted_with_the_stop_of_its_invoice(pg_client, world, s3, gotenberg_stub):
    one = _stop(pg_client, world, "Stop 1")
    invoice = _final_invoice(pg_client, world)
    draft = _credit(pg_client, world, invoice["id"])
    credit = _fin(pg_client, world, draft["id"], kind="credit-notes")
    _move(pg_client, world, "document", [invoice["id"]], to=one["id"])

    figures = _figures(pg_client, world)
    assert _dec(figures["project_level"]["invoices"]["credited_net"]) == 0
    stop = figures["stops"][0]["invoices"]
    assert _dec(stop["credited_net"]) == -_dec(credit["totals"]["net"]) != 0
    # A full credit note leaves nothing open on the invoice.
    assert _dec(stop["open"]) == 0


def test_overall_quote_is_shown_beside_the_stop_quotes_with_the_difference(pg_client, world, s3, gotenberg_stub):
    one = _stop(pg_client, world, "Stop 1")
    overall = _finalized_quote(pg_client, world)
    in_stop = _finalized_quote(pg_client, world)
    _move(pg_client, world, "document", [in_stop["id"]], to=one["id"])

    figures = _figures(pg_client, world)
    assert _dec(figures["overall_quoted_net"]) == _dec(overall["totals"]["net"])
    assert _dec(figures["stops_quoted_net"]) == _dec(in_stop["totals"]["net"])
    assert _dec(figures["difference_net"]) == _dec(overall["totals"]["net"]) - _dec(in_stop["totals"]["net"])
    assert _dec(figures["total"]["quotes"]["quoted_net"]) == _dec(overall["totals"]["net"]) + _dec(in_stop["totals"]["net"])


def test_a_draft_quote_is_not_quoted(pg_client, world, s3, gotenberg_stub):
    _create(pg_client, world, _factors_budget(pg_client, world))
    assert _figures(pg_client, world)["project_level"]["quotes"]["count"] == 0


def test_budget_figures_are_the_budgets_own_numbers_and_follow_it_into_its_stop(pg_client, world):
    one = _stop(pg_client, world, "Stop 1")
    budget = _factors_budget(pg_client, world)
    _move(pg_client, world, "budget", [budget["id"]], to=one["id"])
    calculated = pg_client.get(f"/budgets/{budget['id']}/calculated", headers=_h(world, "owner")).json()

    figures = _figures(pg_client, world)
    mine = figures["stops"][0]["budget"]
    assert mine["budget_id"] == budget["id"] and mine["budget_count"] == 1
    assert _dec(mine["baseline_net"]) == _dec(calculated["totals"]["baseline"]["net"])
    assert _dec(mine["net_with_extras"]) == _dec(calculated["totals"]["with_extras"]["net"])
    assert figures["project_level"]["budget"] is None
    assert _dec(figures["total"]["budget"]["baseline_net"]) == _dec(mine["baseline_net"])


@pytest.mark.parametrize("role,sees_budget,sees_quotes,sees_invoices", [
    ("owner", True, True, True),
    ("accountant", True, True, True),
    ("staff", False, False, False),
])
def test_figures_only_contain_what_the_role_may_see(pg_client, world, role, sees_budget, sees_quotes, sees_invoices):
    _stop(pg_client, world, "Stop 1")
    _factors_budget(pg_client, world)
    figures = _figures(pg_client, world, role=role)
    part = figures["project_level"]
    assert (part["budget"] is not None) == sees_budget
    assert (part["quotes"] is not None) == sees_quotes
    assert (part["invoices"] is not None) == sees_invoices
def _stop_with_strips_and_budget(pg_client, world):
    from datetime import date

    from apps.api.models.project import Project

    project = _row(world["db"], Project, _project(world))
    one = _stop(pg_client, world, "Stop 1 – Hamburg")
    first = make_project_block(world["db"], world["company"], project, start_date=date(2026, 7, 6), end_date=date(2026, 7, 9))
    second = make_project_block(world["db"], world["company"], project, start_date=date(2026, 7, 13), end_date=date(2026, 7, 14), type="post")
    world["db"].commit()
    _move(pg_client, world, "strip", [str(first.id), str(second.id)], to=one["id"])
    budget = _factors_budget(pg_client, world)
    _move(pg_client, world, "budget", [budget["id"]], to=one["id"])
    return one, budget


def test_duplicating_a_stop_shifts_its_strips_keeps_their_distance_and_copies_the_budget(pg_client, world):
    one, budget = _stop_with_strips_and_budget(pg_client, world)
    result = _duplicate(pg_client, world, one["id"], start="2026-08-03")

    assert result["strips"] == 2 and result["budgets"] == 1
    new = result["stop"]
    assert new["id"] != one["id"] and new["name"] == "Stop 2"
    # July 6 → August 3 is 28 days; both strips move by the same 28 days.
    assert (new["start_date"], new["end_date"]) == ("2026-08-03", "2026-08-11")
    assert new["counts"]["strips"] == 2 and new["counts"]["budgets"] == 1
    # The original is untouched.
    stops = {s["id"]: s for s in _stops(pg_client, world)["stops"]}
    assert (stops[one["id"]]["start_date"], stops[one["id"]]["end_date"]) == ("2026-07-06", "2026-07-14")
    assert stops[one["id"]]["counts"]["budgets"] == 1

    # The copy of the budget is its own budget with the same numbers, unlocked and not primary.
    copies = [b for b in pg_client.get(f"/projects/{_project(world)}/budgets", headers=_h(world)).json() if b["stop_id"] == new["id"]]
    assert len(copies) == 1 and copies[0]["id"] != budget["id"] and copies[0]["is_primary"] is False
    original = pg_client.get(f"/budgets/{budget['id']}/calculated", headers=_h(world)).json()["totals"]["baseline"]["net"]
    copied = pg_client.get(f"/budgets/{copies[0]['id']}/calculated", headers=_h(world)).json()["totals"]["baseline"]["net"]
    assert copied == original


def test_duplicating_says_what_it_did_not_copy(pg_client, world):
    one, _ = _stop_with_strips_and_budget(pg_client, world)
    result = _duplicate(pg_client, world, one["id"])
    assert any("Crew, gear, hotel stays and call sheets were not copied" in note for note in result["notes"])


def test_a_stop_with_strips_needs_a_start_date_for_its_copy(pg_client, world):
    one, _ = _stop_with_strips_and_budget(pg_client, world)
    refused = _duplicate(pg_client, world, one["id"], start=None, expect=409)
    assert "start date" in refused["detail"]
    assert len(_stops(pg_client, world)["stops"]) == 1  # nothing was left behind


def test_an_empty_stop_can_be_duplicated_without_a_date(pg_client, world):
    one = _stop(pg_client, world, "Stop 1")
    result = _duplicate(pg_client, world, one["id"], start=None)
    assert result["strips"] == 0 and result["budgets"] == 0 and result["stop"]["name"] == "Stop 2"


def test_duplicating_is_audited_on_the_new_stop(pg_client, world):
    one, _ = _stop_with_strips_and_budget(pg_client, world)
    result = _duplicate(pg_client, world, one["id"])
    db = world["db"]
    db.expire_all()
    events = db.query(AuditEvent).filter(AuditEvent.entity_id == uuid.UUID(result["stop"]["id"])).all()
    duplicated = [e for e in events if e.action == "project_stop.duplicated"]
    assert len(duplicated) == 1
    assert duplicated[0].changes["copied_from"][1] == one["id"] and duplicated[0].changes["strips"][1] == 2


@pytest.mark.parametrize("role", ["accountant", "staff"])
def test_readers_cannot_duplicate_a_stop(pg_client, world, role):
    one = _stop(pg_client, world, "Stop 1")
    _duplicate(pg_client, world, one["id"], start=None, expect=404, role=role)


def test_a_producer_without_budget_rights_still_gets_the_strips_and_is_told_the_budget_stayed(pg_client, world, monkeypatch):
    one, _ = _stop_with_strips_and_budget(pg_client, world)
    from apps.api.middleware.company import Membership

    real = Membership.can
    monkeypatch.setattr(Membership, "can", lambda self, permission: False if permission == "budgets.edit" else real(self, permission))
    result = _duplicate(pg_client, world, one["id"])
    assert result["strips"] == 2 and result["budgets"] == 0
    assert any("budget was not copied" in note for note in result["notes"])


# ─── Billing plans per stop (slice 4) ───────────────────────────────────────


from .test_billing_plans_api import HALF_AND_FINAL, _get_plan, _make, _plan  # noqa: E402


def _plan_with_stops(pg_client, world, stop_ids):
    quote = _finalized_quote(pg_client, world)
    items = [
        {**HALF_AND_FINAL[0], "stop_id": stop_ids[0]},
        {**HALF_AND_FINAL[1], "stop_id": stop_ids[1]},
    ]
    return quote, _plan(pg_client, world, quote, items)


def test_a_milestone_names_its_stop_and_its_invoice_is_listed_there_while_the_quote_stays_put(pg_client, world, s3, gotenberg_stub):
    one, two = _stop(pg_client, world, "Stop 1"), _stop(pg_client, world, "Stop 2")
    quote, plan = _plan_with_stops(pg_client, world, [one["id"], two["id"]])
    assert [i["stop_id"] for i in plan["items"]] == [one["id"], two["id"]]
    assert [i["stop_name"] for i in plan["items"]] == ["Stop 1", "Stop 2"]

    advance = _make(pg_client, world, quote, plan["items"][0])
    db = world["db"]
    assert _stop_of(db, Document, advance["id"]) == one["id"]
    # The quote itself is where it was (project level), and so is every other row.
    assert _stop_of(db, Document, quote["id"]) is None


def test_a_milestone_without_a_stop_keeps_the_quotes_place(pg_client, world, s3, gotenberg_stub):
    one = _stop(pg_client, world, "Stop 1")
    quote = _finalized_quote(pg_client, world)
    _move(pg_client, world, "document", [quote["id"]], to=one["id"])
    plan = _plan(pg_client, world, quote)
    assert plan["items"][0]["stop_id"] is None
    advance = _make(pg_client, world, quote, plan["items"][0])
    assert _stop_of(world["db"], Document, advance["id"]) == one["id"]


def test_a_milestone_can_be_moved_to_another_stop_until_its_invoice_exists(pg_client, world, s3, gotenberg_stub):
    one, two = _stop(pg_client, world, "Stop 1"), _stop(pg_client, world, "Stop 2")
    quote, plan = _plan_with_stops(pg_client, world, [one["id"], one["id"]])
    item = plan["items"][0]
    response = pg_client.patch(f"/quotes/{quote['id']}/billing-plan/items/{item['id']}", headers=_h(world), json={"stop_id": two["id"]})
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["stop_id"] == two["id"]
    cleared = pg_client.patch(f"/quotes/{quote['id']}/billing-plan/items/{item['id']}", headers=_h(world), json={"stop_id": None})
    assert cleared.json()["items"][0]["stop_id"] is None
    _make(pg_client, world, quote, item)
    refused = pg_client.patch(f"/quotes/{quote['id']}/billing-plan/items/{item['id']}", headers=_h(world), json={"stop_id": one["id"]})
    assert refused.status_code == 409


def test_a_milestone_cannot_name_a_retired_stop_or_one_of_another_project(pg_client, world, s3, gotenberg_stub):
    one = _stop(pg_client, world, "Stop 1")
    retired = _stop(pg_client, world, "Stop 2")
    assert pg_client.post(f"/projects/{_project(world)}/stops/{retired['id']}/retire", headers=_h(world)).status_code == 200
    quote = _finalized_quote(pg_client, world)
    items = [{**HALF_AND_FINAL[0], "stop_id": retired["id"]}, HALF_AND_FINAL[1]]
    refusal = pg_client.put(f"/quotes/{quote['id']}/billing-plan", headers=_h(world), json={"items": items})
    assert refusal.status_code in (409, 422) and "retired" in refusal.text
    stray = [{**HALF_AND_FINAL[0], "stop_id": str(uuid.uuid4())}, HALF_AND_FINAL[1]]
    unknown = pg_client.put(f"/quotes/{quote['id']}/billing-plan", headers=_h(world), json={"items": stray})
    assert unknown.status_code in (409, 422) and "does not belong to this project" in unknown.text
    assert one["id"]  # a real stop of the project is accepted (the tests above)


# ─── The stop in names (slice 5) ────────────────────────────────────────────


def _project_name(client, world):
    return client.get(f"/projects/{_project(world)}", headers=_h(world)).json()["name"]


def test_a_new_quote_in_a_stop_gets_a_subject_with_the_stop_and_a_typed_one_wins(pg_client, world):
    stop = _stop(pg_client, world, "Stop 3 – Köln")
    name = _project_name(pg_client, world)
    made = _create(pg_client, world, _factors_budget(pg_client, world), stop_id=stop["id"])
    assert made["title"] == f"{name} – Stop 3 – Köln"
    typed = _create(pg_client, world, _factors_budget(pg_client, world), stop_id=stop["id"], title="Köln, the second weekend")
    assert typed["title"] == "Köln, the second weekend"


def test_the_email_subject_of_a_document_in_a_stop_names_the_stop(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    name = _project_name(pg_client, world)
    plain = pg_client.get(f"/quotes/{quote['id']}/email-draft", headers=_h(world)).json()["subject"]
    assert plain.endswith(f"– {name}")
    stop = _stop(pg_client, world, "Stop 3 – Köln")
    _move(pg_client, world, "document", [quote["id"]], to=stop["id"])
    staged = pg_client.get(f"/quotes/{quote['id']}/email-draft", headers=_h(world)).json()["subject"]
    assert staged.endswith(f"– {name} – Stop 3 – Köln")


# ─── Splitting the rest by stop (proportional) ──────────────────────────────


from .test_quotes_api import _rounding_budget  # noqa: E402


def _split(client, world, quote, items=None, expect=200, role="owner"):
    response = client.post(
        f"/quotes/{quote['id']}/billing-plan/split-by-stop", headers=_h(world, role), json={"items": items or []},
    )
    assert response.status_code == expect, response.text
    return response.json()


def _grouped_quote(client, world, sizes):
    """An overall quote with one group per stop name; each group's net is
    `size` × 100.00 (one labour line of that quantity)."""
    from .test_quotes_api import _line, _section

    budget = _budget(client, world, "Season")
    for name, size in sizes.items():
        section = _section(client, world, budget["id"], name)
        _line(client, world, budget["id"], section["id"], f"Crew {name}", quantity=str(size), period_value="1", unit_price="100.00")
    return _finalized_quote(client, world, budget)


def test_the_rest_is_split_in_proportion_to_the_groups_named_like_the_stops(pg_client, world, s3, gotenberg_stub):
    one, two = _stop(pg_client, world, "Stop 1"), _stop(pg_client, world, "Stop 2")
    quote = _grouped_quote(pg_client, world, {"Stop 1": 10, "Stop 2": 30})
    result = _split(pg_client, world, quote, HALF_AND_FINAL)
    kinds = [(i["kind"], i["percent"], i["stop_id"]) for i in result["items"]]
    # 50 % up front stays; the other 50 % is shared 1 : 3, the last stop's invoice is the final one.
    assert kinds[0] == ("advance", "50", None)
    assert kinds[1][0] == "partial" and Decimal(kinds[1][1]) == Decimal("12.5") and kinds[1][2] == one["id"]
    assert kinds[2] == ("final", None, two["id"])
    shares = {s["stop_name"]: s for s in result["shares"]}
    assert shares["Stop 1"]["source"] == "group" and shares["Stop 1"]["source_name"] == "Stop 1"
    assert Decimal(shares["Stop 1"]["net"]) == Decimal("1000") and Decimal(shares["Stop 2"]["net"]) == Decimal("3000")
    assert Decimal(shares["Stop 1"]["share_percent"]) == Decimal("25") and Decimal(shares["Stop 2"]["share_percent"]) == Decimal("75")
    # Nothing was saved by asking.
    assert _get_plan(pg_client, world, quote)["exists"] is False
    # The proposal is a plan the normal save accepts, and the invoices name their stops.
    plan = _plan(pg_client, world, quote, [{k: v for k, v in i.items() if k != "id"} for i in result["items"]])
    assert [i["stop_name"] for i in plan["items"]] == [None, "Stop 1", "Stop 2"]


def test_without_groups_the_stops_own_quotes_are_the_basis(pg_client, world, s3, gotenberg_stub):
    one, two = _stop(pg_client, world, "Stop 1"), _stop(pg_client, world, "Stop 2")
    overall = _finalized_quote(pg_client, world)
    small = _finalized_quote(pg_client, world, _rounding_budget(pg_client, world))
    big = _finalized_quote(pg_client, world)
    _move(pg_client, world, "document", [small["id"]], to=one["id"])
    _move(pg_client, world, "document", [big["id"]], to=two["id"])
    result = _split(pg_client, world, overall, HALF_AND_FINAL)
    shares = {s["stop_name"]: s for s in result["shares"]}
    assert shares["Stop 1"]["source"] == "quotes" and shares["Stop 1"]["source_name"] == "1"
    a, b = Decimal(small["totals"]["net"]), Decimal(big["totals"]["net"])
    assert Decimal(shares["Stop 1"]["net"]) == a and Decimal(shares["Stop 2"]["net"]) == b
    expected = (a / (a + b) * 100).quantize(Decimal("0.0001"))
    assert Decimal(shares["Stop 1"]["share_percent"]) == expected
    # The overall quote itself is not counted as a basis of the stop it might be listed in.
    assert Decimal(result["items"][1]["percent"]) == (Decimal(50) * a / (a + b)).quantize(Decimal("0.0001"))


def test_three_stops_that_do_not_divide_evenly_still_add_up(pg_client, world, s3, gotenberg_stub):
    for name in ("Stop 1", "Stop 2", "Stop 3"):
        _stop(pg_client, world, name)
    quote = _grouped_quote(pg_client, world, {"Stop 1": 10, "Stop 2": 10, "Stop 3": 10})
    result = _split(pg_client, world, quote, HALF_AND_FINAL)
    percents = [Decimal(i["percent"]) for i in result["items"] if i["percent"] is not None]
    assert percents == [Decimal("50"), Decimal("16.6667"), Decimal("16.6667")]
    assert result["items"][-1]["kind"] == "final" and result["items"][-1]["percent"] is None
    assert sum(percents) < 100  # the final invoice bills what is left, 16.6666
    _plan(pg_client, world, quote, [{k: v for k, v in i.items() if k != "id"} for i in result["items"]])


def test_a_fixed_advance_makes_the_stop_invoices_fixed_amounts_too(pg_client, world, s3, gotenberg_stub):
    _stop(pg_client, world, "Stop 1"), _stop(pg_client, world, "Stop 2")
    quote = _grouped_quote(pg_client, world, {"Stop 1": 10, "Stop 2": 30})  # net 4 000.00
    advance = {"label": "Anzahlung", "kind": "advance", "amount": "1000", "trigger": "manual"}
    result = _split(pg_client, world, quote, [advance, HALF_AND_FINAL[1]])
    assert [i["amount"] for i in result["items"]] == ["1000", "750.00", None]  # 3 000 left, split 1 : 3
    assert all(i["percent"] is None for i in result["items"])


def test_a_stop_without_a_group_or_a_quote_is_left_out_and_said_so(pg_client, world, s3, gotenberg_stub):
    for name in ("Stop 1", "Stop 2", "Stop 3"):
        _stop(pg_client, world, name)
    quote = _grouped_quote(pg_client, world, {"Stop 1": 10, "Stop 2": 30})
    result = _split(pg_client, world, quote, HALF_AND_FINAL)
    assert [s["stop_name"] for s in result["shares"]] == ["Stop 1", "Stop 2"]
    assert any("Stop 3 is left out" in note for note in result["notes"])


def test_nothing_to_split_by_is_said_in_words(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    refused = _split(pg_client, world, quote, expect=422)
    assert "fewer than two stops" in refused["detail"]
    _stop(pg_client, world, "Stop 1"), _stop(pg_client, world, "Stop 2")
    refused = _split(pg_client, world, quote, expect=422)
    assert "Name the groups of this quote like the stops" in refused["detail"]


def test_a_retired_stop_is_not_part_of_the_split_and_someone_without_invoice_rights_gets_a_404(pg_client, world, s3, gotenberg_stub):
    one, two, three = (_stop(pg_client, world, name) for name in ("Stop 1", "Stop 2", "Stop 3"))
    assert pg_client.post(f"/projects/{_project(world)}/stops/{three['id']}/retire", headers=_h(world)).status_code == 200
    quote = _grouped_quote(pg_client, world, {"Stop 1": 10, "Stop 2": 30, "Stop 3": 60})
    result = _split(pg_client, world, quote, HALF_AND_FINAL)
    assert [s["stop_name"] for s in result["shares"]] == ["Stop 1", "Stop 2"]
    for role in ("accountant", "staff"):
        _split(pg_client, world, quote, HALF_AND_FINAL, expect=404, role=role)
