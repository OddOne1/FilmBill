"""UI-3 part 1 (D198): a budget is archived from the overview, never deleted.

Real Postgres throughout. The fixture's budgets, by name:

* **Spare** — unlocked, not primary, no cost entries: the plain allowed path.
* **Approved** — locked, not primary, no cost entries: allowed only with
  `confirm_locked`.
* **With costs** — one open commitment that is not voided: refused.
* **Voided costs** — one commitment that IS voided: allowed (a voided entry
  is history, not a live cost).
* **Wrapped** — closed (and so locked): refused.
* **Main** — the primary: needs a successor named in the same request, and
  is refused outright when it is the project's only budget.
"""

import uuid
from datetime import datetime, timezone

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.company import CompanyRole
from apps.api.models.project import Budget
from apps.api.models.site_settings import SiteSettings
from apps.api.services.permissions import PERMISSIONS

from .company_factories import (
    auth_headers,
    grant,
    make_budget,
    make_budget_commitment,
    make_budget_section,
    make_company,
    make_project,
    make_superadmin,
    make_user,
)


@pytest.fixture
def world(pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "YON Studio OG", address_country="AT")
    owner = make_user(pg_db, "archive-owner@example.com")
    grant(pg_db, company, owner, CompanyRole.owner)
    project = make_project(pg_db, company, name="Spot Sommer 2026")
    pg_db.commit()
    return {"db": pg_db, "company": company, "owner": owner, "project": project}


def _headers(world, user=None):
    return auth_headers(user or world["owner"], world["company"])


def _budget(world, name, **kwargs):
    return make_budget(world["db"], world["company"], world["project"], name=name, **kwargs)


def _archive(client, world, budget, expect=200, user=None, **body):
    response = client.post(
        f"/budgets/{budget.id}/archive", headers=_headers(world, user), json=body
    )
    assert response.status_code == expect, response.text
    return response.json()


def _listed(client, world, archived=False):
    suffix = "?include_archived=true" if archived else ""
    response = client.get(
        f"/projects/{world['project'].id}/budgets{suffix}", headers=_headers(world)
    )
    assert response.status_code == 200, response.text
    return [row["name"] for row in response.json()]


def _budget_count(client, world):
    response = client.get(f"/projects/{world['project'].id}", headers=_headers(world))
    assert response.status_code == 200, response.text
    return response.json()["budget_count"]


def _actions(world, budget):
    world["db"].expire_all()
    return [
        row.action
        for row in world["db"]
        .query(AuditEvent)
        .filter(AuditEvent.entity_id == budget.id)
        .order_by(AuditEvent.created_at, AuditEvent.id)
    ]


# ─── The allowed paths ──────────────────────────────────────────────────────


def test_a_plain_budget_is_archived_and_leaves_the_list_and_the_totals(pg_client, world):
    _budget(world, "Main", is_primary=True)
    spare = _budget(world, "Spare")
    assert _budget_count(pg_client, world) == 2

    answer = _archive(pg_client, world, spare)

    assert answer["is_active"] is False
    assert _listed(pg_client, world) == ["Main"]
    assert _budget_count(pg_client, world) == 1, "an archived budget still counts in the project's totals"
    assert _listed(pg_client, world, archived=True) == ["Main", "Spare"]
    assert "budget.archived" in _actions(world, spare)


def test_an_archived_budget_stays_readable_by_id_and_refuses_writes(pg_client, world):
    _budget(world, "Main", is_primary=True)
    spare = _budget(world, "Spare")
    _archive(pg_client, world, spare)

    for path in (f"/budgets/{spare.id}", f"/budgets/{spare.id}/calculated", f"/budgets/{spare.id}/tracking"):
        response = pg_client.get(path, headers=_headers(world))
        assert response.status_code == 200, f"{path}: {response.text}"

    refused = pg_client.patch(
        f"/budgets/{spare.id}", headers=_headers(world), json={"name": "Renamed"}
    )
    assert refused.status_code == 409
    assert "Spare" in refused.json()["detail"] and "Restore it first" in refused.json()["detail"]


def test_a_budget_whose_only_entries_are_voided_can_be_archived(pg_client, world):
    _budget(world, "Main", is_primary=True)
    voided = _budget(world, "Voided costs")
    section = make_budget_section(world["db"], world["company"], voided)
    entry = make_budget_commitment(world["db"], world["company"], voided, section)
    entry.voided_at = datetime.now(timezone.utc)
    entry.void_reason = "Typed twice"
    world["db"].commit()

    assert _archive(pg_client, world, voided)["is_active"] is False


def test_a_locked_budget_needs_the_confirmation_that_names_the_lock(pg_client, world):
    _budget(world, "Main", is_primary=True)
    approved = _budget(world, "Approved", locked_at=datetime.now(timezone.utc))

    refused = _archive(pg_client, world, approved, expect=422)
    assert "Approved" in refused["detail"] and "locked" in refused["detail"]
    assert _listed(pg_client, world) == ["Main", "Approved"]

    assert _archive(pg_client, world, approved, confirm_locked=True)["is_active"] is False


def test_the_primary_goes_only_with_a_successor_named_in_the_same_request(pg_client, world):
    main = _budget(world, "Main", is_primary=True)
    spare = _budget(world, "Spare")

    refused = _archive(pg_client, world, main, expect=422)
    assert "primary" in refused["detail"] and "Choose" in refused["detail"]

    # A successor from another project (or company) is not a choice.
    other_project = make_project(world["db"], world["company"], name="Other", project_number="PRJ-2026-002")
    elsewhere = make_budget(world["db"], world["company"], other_project, name="Elsewhere")
    _archive(pg_client, world, main, expect=422, new_primary_budget_id=str(elsewhere.id))

    _archive(pg_client, world, main, new_primary_budget_id=str(spare.id))

    world["db"].expire_all()
    assert world["db"].get(Budget, spare.id).is_primary is True
    assert world["db"].get(Budget, main.id).is_primary is False
    assert _listed(pg_client, world) == ["Spare"]
    assert "budget.set_primary" in _actions(world, spare)


# ─── The four refusals ──────────────────────────────────────────────────────


def test_a_budget_with_a_live_commitment_is_refused(pg_client, world):
    _budget(world, "Main", is_primary=True)
    costly = _budget(world, "With costs")
    section = make_budget_section(world["db"], world["company"], costly)
    make_budget_commitment(world["db"], world["company"], costly, section)

    refused = _archive(pg_client, world, costly, expect=409)

    assert "With costs" in refused["detail"]
    assert "Void or move its cost entries first, or keep the budget" in refused["detail"]
    assert _listed(pg_client, world) == ["Main", "With costs"]


def test_a_closed_budget_is_refused(pg_client, world):
    _budget(world, "Main", is_primary=True)
    now = datetime.now(timezone.utc)
    wrapped = _budget(world, "Wrapped", locked_at=now)
    wrapped.closed_at = now
    world["db"].commit()

    refused = _archive(pg_client, world, wrapped, expect=409, confirm_locked=True)

    assert "Wrapped" in refused["detail"] and "closed" in refused["detail"]
    assert _listed(pg_client, world) == ["Main", "Wrapped"]


def test_the_only_budget_of_a_project_is_refused(pg_client, world):
    main = _budget(world, "Main", is_primary=True)

    refused = _archive(pg_client, world, main, expect=409)

    assert "only budget" in refused["detail"] and "Create another budget first" in refused["detail"]
    assert _listed(pg_client, world) == ["Main"]


# ─── Restore ────────────────────────────────────────────────────────────────


def test_restore_brings_it_back_into_the_list_and_the_totals(pg_client, world):
    _budget(world, "Main", is_primary=True)
    spare = _budget(world, "Spare")
    _archive(pg_client, world, spare)

    response = pg_client.post(f"/budgets/{spare.id}/restore", headers=_headers(world))

    assert response.status_code == 200, response.text
    assert response.json()["is_active"] is True
    assert response.json()["is_primary"] is False
    assert _listed(pg_client, world) == ["Main", "Spare"]
    assert _budget_count(pg_client, world) == 2
    assert _actions(world, spare)[-1] == "budget.restored"


def test_restoring_an_active_budget_is_refused_with_a_sentence(pg_client, world):
    spare = _budget(world, "Spare", is_primary=True)
    response = pg_client.post(f"/budgets/{spare.id}/restore", headers=_headers(world))
    assert response.status_code == 409
    assert "not archived" in response.json()["detail"]


# ─── Isolation and permissions ──────────────────────────────────────────────


def test_another_companys_budget_cannot_be_archived_or_restored(pg_client, world):
    other = make_company(world["db"], "Other Films GmbH", address_country="DE")
    their_project = make_project(world["db"], other, name="Theirs")
    theirs = make_budget(world["db"], other, their_project, name="Theirs")
    for action in ("archive", "restore"):
        response = pg_client.post(
            f"/budgets/{theirs.id}/{action}", headers=_headers(world), json={}
        )
        assert response.status_code == 404, f"{action}: {response.text}"
    world["db"].expire_all()
    assert world["db"].get(Budget, theirs.id).is_active is True


@pytest.mark.parametrize("role", tuple(CompanyRole), ids=lambda r: r.value)
def test_archiving_follows_the_budget_edit_matrix(pg_client, world, role):
    _budget(world, "Main", is_primary=True)
    spare = _budget(world, "Spare")
    user = make_user(world["db"], f"archive-matrix-{role.value}@example.com")
    grant(world["db"], world["company"], user, role)
    world["db"].commit()

    response = pg_client.post(
        f"/budgets/{spare.id}/archive", headers=_headers(world, user), json={}
    )

    expected = 200 if role in PERMISSIONS["budgets.edit"] else 404
    assert response.status_code == expected, f"{role.value}: {response.text}"


def test_an_unknown_budget_is_404_not_a_sentence(pg_client, world):
    response = pg_client.post(
        f"/budgets/{uuid.uuid4()}/archive", headers=_headers(world), json={}
    )
    assert response.status_code == 404
