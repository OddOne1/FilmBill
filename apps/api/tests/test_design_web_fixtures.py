"""The Design screens' test fixtures are the API's real answers (D1 part 3).

The web tests (`apps/web/components/design/__tests__/`) stub `@/lib/api`,
so what they prove is only as good as the answers they are handed (rule 17b).
These answers are not written by hand: each is what the real route returns
for a known request, through the real engine, saved as JSON. This test asks
the routes again and compares — so a change to the catalog, to a refusal
sentence or to the check's shape fails HERE, by name, instead of leaving the
web suite green against an API that no longer exists.

To regenerate after a deliberate change:

    REGEN_WEB_FIXTURES=1 python -m pytest apps/api/tests/test_design_web_fixtures.py

and commit the JSON with the change.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from apps.api.models.company import CompanyRole
from apps.api.models.site_settings import SiteSettings

from .company_factories import auth_headers, grant, make_company, make_superadmin, make_user

FIXTURES = Path(__file__).resolve().parents[2] / "web" / "components" / "design" / "__tests__" / "fixtures" / "api.json"


def _block(catalog: dict, block_type: str, block_id: str, **changes) -> dict:
    entry = next(b for b in catalog["blocks"] if b["type"] == block_type)
    block = json.loads(json.dumps(entry["default_block"]))
    block["id"] = block_id
    block.update(changes)
    return block


def _answers(client, headers) -> dict:
    catalog = client.get("/documents/catalog", headers=headers)
    assert catalog.status_code == 200, catalog.text
    catalog = catalog.json()
    page = catalog["default_page"]
    header = _block(catalog, "header", "hdr")
    contacts = _block(catalog, "contacts_table", "crew")
    text = _block(catalog, "free_text", "notes")
    # Header and contacts in separate rows: fine.
    good = {"page": page, "rows": [{"id": "r1", "blocks": [header]}, {"id": "r2", "blocks": [contacts]}, {"id": "r3", "blocks": [text]}]}
    # The contacts table dropped BESIDE the header: rule R1 refuses it.
    r1 = {"page": page, "rows": [{"id": "r1", "blocks": [header, contacts]}, {"id": "r3", "blocks": [text]}]}
    # Two fixed blocks side by side, one 40 mm and one fill.
    narrow = _block(catalog, "header", "hdr", width={"unit": "mm", "value": 40})
    filler = _block(catalog, "header", "logo2", width={"unit": "fill", "value": None})
    widths = {"page": page, "rows": [{"id": "r1", "blocks": [narrow, filler]}]}
    out = {"catalog": catalog, "layouts": {"good": good, "r1": r1, "widths": widths}, "checks": {}}
    for name, layout in out["layouts"].items():
        response = client.post("/documents/layouts/check", json=layout, headers=headers)
        assert response.status_code == 200, response.text
        out["checks"][name] = response.json()
    letters = client.get("/documents/letter/catalog", headers=headers)
    assert letters.status_code == 200, letters.text
    out["letter_catalog"] = letters.json()
    mails = client.get("/documents/mail/catalog", headers=headers)
    assert mails.status_code == 200, mails.text
    out["mail_catalog"] = mails.json()
    return out


@pytest.mark.realdb
def test_the_web_fixtures_are_what_the_api_answers(pg_client, pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "YON Studio OG", address_country="AT")
    owner = make_user(pg_db, "fixtures-owner@example.com")
    grant(pg_db, company, owner, CompanyRole.owner)
    pg_db.commit()

    answers = _answers(pg_client, auth_headers(owner, company))
    # The answers say what the web tests rely on, so a fixture regenerated
    # from a broken engine cannot quietly make them pass.
    assert answers["checks"]["good"]["ok"] is True
    assert answers["checks"]["r1"]["ok"] is False
    assert "grows with its content" in answers["checks"]["r1"]["problems"][0]["message"]
    assert answers["checks"]["widths"]["ok"] is True
    assert answers["checks"]["widths"]["widths_mm"]["hdr"] == 40.0
    assert answers["letter_catalog"]["grid"] == {"columns": 12, "row_mm": 5}
    assert [b["type"] for b in answers["mail_catalog"]["blocks"] if b["required"]] == ["message", "footer"]

    if os.environ.get("REGEN_WEB_FIXTURES") == "1":
        FIXTURES.parent.mkdir(parents=True, exist_ok=True)
        FIXTURES.write_text(json.dumps(answers, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    stored = json.loads(FIXTURES.read_text(encoding="utf-8"))
    assert stored == answers, (
        "apps/web/components/design/__tests__/fixtures/api.json is not what the API answers any more. "
        "Regenerate it with REGEN_WEB_FIXTURES=1 (see this file's docstring) and commit it."
    )
