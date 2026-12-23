"""The head of a quote, invoice or credit note: a letter with the envelope
window, or compact with the addresses moved up (DD2). Chosen on the draft,
kept through finalizing and copying."""

from __future__ import annotations

from .test_invoices_api import (  # noqa: F401 — fixtures are used by name
    SERVICE_PERIOD,
    _credit,
    _fin,
    _finalized_quote,
    _invoice_from,
    _patch,
)
from .test_quotes_api import (  # noqa: F401 — fixtures are used by name
    _create,
    _factors_budget,
    _finalize,
    _get,
    _h,
    _post,
    _preview,
    gotenberg_stub,
    s3,
    world,
)

COMPACT = 'class="head compact"'
WINDOW = 'class="return-line"'


def _draft(client, world):
    return _create(client, world, _factors_budget(client, world))


def _set_head(client, world, quote_id, head, expect=200):
    response = client.patch(f"/quotes/{quote_id}", headers=_h(world), json={"head_style": head})
    assert response.status_code == expect, response.text
    return response.json()


def test_a_draft_starts_as_a_letter_and_can_be_made_compact_and_back(pg_client, world):
    quote = _draft(pg_client, world)
    assert quote["head_style"] == "letter"
    letter = _preview(pg_client, world, quote["id"])
    assert WINDOW in letter and COMPACT not in letter

    assert _set_head(pg_client, world, quote["id"], "compact")["head_style"] == "compact"
    compact = _preview(pg_client, world, quote["id"])
    assert COMPACT in compact and WINDOW not in compact
    # Both addresses are still printed: only the window is gone.
    for printed in ("ORF", world["company"].legal_name):
        assert printed in compact

    assert _set_head(pg_client, world, quote["id"], "letter")["head_style"] == "letter"
    assert _preview(pg_client, world, quote["id"]) == letter
    _set_head(pg_client, world, quote["id"], "tall", expect=422)


def test_the_head_is_fixed_at_finalizing_and_travels_to_new_versions_invoices_and_credit_notes(
    pg_client, world, s3, gotenberg_stub
):
    quote = _draft(pg_client, world)
    _set_head(pg_client, world, quote["id"], "compact")
    _finalize(pg_client, world, quote["id"])
    _set_head(pg_client, world, quote["id"], "letter", expect=409)
    assert COMPACT in _preview(pg_client, world, quote["id"])

    version = _post(pg_client, world, f"/quotes/{quote['id']}/new-version")
    assert version["head_style"] == "compact"

    invoice = _invoice_from(pg_client, world, quote)
    assert invoice["head_style"] == "compact"
    _patch(pg_client, world, invoice["id"], SERVICE_PERIOD)
    _fin(pg_client, world, invoice["id"])
    assert _credit(pg_client, world, invoice["id"])["head_style"] == "compact"


def test_an_invoice_draft_has_its_own_choice(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, _factors_budget(pg_client, world))
    invoice = _invoice_from(pg_client, world, quote)
    assert invoice["head_style"] == "letter"
    assert _patch(pg_client, world, invoice["id"], {"head_style": "compact"})["head_style"] == "compact"
    page = pg_client.get(f"/invoices/{invoice['id']}/preview", headers=_h(world)).json()["html"]
    assert COMPACT in page


def test_the_designer_previews_both_heads(pg_client, world):
    def page(**body):
        response = pg_client.post("/documents/letter/preview", headers=_h(world), json=body)
        assert response.status_code == 200, response.text
        return response.json()["html"]

    assert WINDOW in page() and COMPACT not in page()
    compact = page(head_style="compact")
    assert COMPACT in compact and WINDOW not in compact
