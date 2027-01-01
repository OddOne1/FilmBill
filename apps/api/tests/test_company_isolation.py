"""Cross-company isolation, for every company-scoped endpoint there is.

The case list is NOT hand-written. It is derived from the app's own OpenAPI
document, filtered to the `companies` tag, and every operation found there
must appear in `CASES` below — so adding an endpoint under that tag without
writing a case FAILS this file rather than quietly escaping it. That is the
one property that makes this suite still true in P4, when there are forty
endpoints instead of seven.

Two things are checked per scoped operation:

  1. sending `X-Company-Id: B` as a user who is only in A answers 404;
  2. naming one of B's rows in the path, while correctly scoped to A,
     answers 404 as well.

Both, because they fail independently. The first is the dependency
(`middleware/company.py`); the second is the query (`services/permissions.py::
scoped`), and an endpoint can pass the first while leaking on the second — a
membership id from another company looked up without a `company_id` filter is
found, and answering 403 or 200 for it confirms it exists.

404 and not 403 throughout: CLAUDE.md rule 6. A 403 says "this company exists
and you are not in it", which is a fact about a business relationship that
neither party published.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from fastapi.openapi.utils import get_openapi

from apps.api.billing.documents.letter import default_layout
from apps.api.billing.documents import mail as mail_engine
from apps.api.models.document_design import DocumentLayout
from apps.api.models.party import PartyVatCheck

from apps.api.models.company import CompanyRole
from apps.api.services import number_series

from .company_factories import (
    auth_headers,
    grant,
    make_bank_account,
    make_budget,
    make_budget_actual,
    make_budget_adjustment,
    make_budget_commitment,
    make_budget_global,
    make_budget_line,
    make_budget_section,
    make_device,
    make_device_alternative,
    make_device_association,
    make_device_unit,
    make_company,
    make_crew_assignment,
    make_crew_role,
    make_crew_unavailability,
    make_gear_booking,
    make_item,
    make_hotel_stay,
    make_location,
    make_location_attachment,
    make_project_location,
    make_document_asset,
    make_document_layout,
    make_document_theme,
    make_item_category,
    make_number_series,
    make_party,
    make_party_tax_id,
    make_project,
    make_project_block,
    make_project_stop,
    make_project_day,
    make_rental_factor_group,
    make_superadmin,
    make_tax_class,
    make_tax_code,
    make_unit,
    make_user,
    unrelated_company_id,
)

#: What makes an operation company-scoped: its PATH, not its tag.
#:
#: The company-scoped routes are spelled `/company/...` — singular, "the one
#: I am acting in" — and `/companies` (plural) is the two operations that have
#: no company context by definition. That is the design invariant stated in
#: `middleware/company.py`, and selecting on it is what makes this file
#: automatic: a new router under `/company/...` is caught here whatever tag it
#: carries.
#:
#: It used to select on the `companies` TAG, which was the same set until
#: P0b-3 added `/company/number-series` under a tag of its own. Those four
#: endpoints would have escaped silently — the file would have gone on
#: passing, and reading as coverage.
#: `/parties` is company-scoped too, and is NOT under `/company/...`.
#:
#: P1b added it as a top-level path because a customer list is not a company
#: setting, and that very nearly made fourteen endpoints invisible to this
#: file — the same way P0b-3's number-series endpoints nearly escaped when the
#: selector was a TAG. Listed explicitly rather than widened to "anything
#: scoped", because the point of this function is that adding a path somebody
#: forgot about makes a test fail rather than quietly pass.
#: `/catalog` and `/calc` join them for A1, and the reasoning repeats a third
#: time: twenty-three endpoints on top-level paths. `/calc/preview` touches no
#: company-scoped ROW at all — it is pure arithmetic — and it is in here
#: anyway, because it takes a company context through `require()` and
#: "pointing the header at a company you are not in is a 404" has to be true
#: of every endpoint that takes one, not only of the ones that read a table.
#: A2 adds `/projects`, and for the fourth time the same reasoning: a
#: project list is not a company setting, so it is a top-level path, and a
#: top-level path that is not named here is invisible to this file.
_SCOPED_PREFIXES = (
    "/company/",
    "/parties",
    "/catalog",
    "/calc",
    "/projects",
    "/budgets",
    # B2b. The crew list and the gear list — top-level paths a fifth and
    # sixth time, named here for the same reason as the four above.
    "/crew",
    "/devices",
    # B2c-2. The gear planner's availability — a seventh top-level path.
    "/gear",
    # R2. The Team page's crew column, and a member's own crew profile and
    # schedule: `/me/crew…` and `/me/schedule` take a company context
    # (unlike `/me/notifications`, which is the user's own across companies).
    "/team",
    "/me/crew",
    "/me/schedule",
    # CAL1. What goes into a person's own calendar, per company.
    "/me/calendar",
    # L1. Locations — an eighth top-level path, for the same reason.
    "/locations",
    # D1. Document design: themes, layouts, images and the preview.
    "/documents",
    # C1. Call sheets — a top-level path once more, for the same reason.
    "/call-sheets",
    # Q1. Quotes — and once more: until this line, every `/quotes` route
    # was invisible here, and only the four quote routes under `/company`
    # and `/projects` tripped the guard below.
    "/quotes",
    # Q2. The New quote dialog's options when there is no project — a new
    # top-level path, so it was invisible here until this line.
    "/quote-options",
    # I1. Invoices and credit notes: two more top-level paths, invisible to
    # this guard until they were named (it caught only `POST
    # /quotes/{quote_id}/invoice`, which sits under `/quotes`).
    "/invoices",
    "/credit-notes",
    # D276. Payment reminders: `/dunning` is a new top-level path.
    "/dunning",
    # D277. Recurring invoices: another top-level path.
    "/recurring-invoices",
    # D284. Deliverables: another top-level path.
    "/deliverables",
    # PO1. Purchase orders: another top-level path.
    "/purchase-orders",
    # DD6. Delivery notes: and another.
    "/delivery-notes",
    "/order-confirmations",
    "/letters",
    # V1. The document vault: another top-level path.
    "/vault",
    # PL1, PL2. The planner, and tasks over every project or none: two more.
    "/planner",
    "/year-plan",
    "/tasks",
    # RC1. Receipts: another top-level path.
    "/receipts",
)
_SCOPED_EXACT = (
    "/companies", "/company", "/parties", "/projects", "/crew", "/devices", "/gear", "/team", "/locations",
    "/documents", "/quotes", "/quote-options", "/invoices", "/credit-notes", "/tasks/mine",
)


def _is_company_scoped(path: str) -> bool:
    return path in _SCOPED_EXACT or path.startswith(_SCOPED_PREFIXES)

#: Marks an operation that takes no company context BY DESIGN, with the
#: reason. Listing your own companies and creating a new one are the only two
#: — in both, a company context is either the answer or does not exist yet.
#:
#: Spelled as an explicit entry rather than as an exclusion list somewhere
#: else, so that adding one is a visible act in the same table as the real
#: cases. A new endpoint cannot land here by omission.
NO_COMPANY_CONTEXT = "no-company-context"

#: How to exercise each operation.
#:
#: A path may contain `{membership_id}` or `{bank_account_id}`. Both are
#: substituted with the id of a row belonging to the **other** company, which
#: is what makes the second test below a real check rather than a request for
#: something that does not exist: a router that forgot its `company_id` filter
#: FINDS that row, and answering anything but 404 for it confirms it exists.
#:
#: Every placeholder a path can carry must appear in `OTHER_COMPANY_ROWS`
#: below, or the substitution silently leaves `{…}` in the URL and the
#: endpoint 404s for the wrong reason — a green test proving nothing. There is
#: an assertion for exactly that.
#: A 1×1 PNG, for the device picture upload's isolation case.
_TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00"
    b"\x00\x00\x00IEND\xaeB`\x82"
)


def _decodable_png() -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (2, 2), (10, 20, 30)).save(out, format="PNG")
    return out.getvalue()



def _document_cases(prefix: str) -> dict:
    """The routes `/invoices` and `/credit-notes` share (I1), with the same
    bodies the quote's cases use."""
    item = prefix + "/{doc_id}"
    return {
        f"GET {prefix}": {"body": None},
        f"GET {item}": {"body": None},
        f"PATCH {item}": {"body": {"title": "Stolen"}},
        f"POST {item}/lines": {"body": {"name": "Stolen", "unit_price": "1"}},
        f"PATCH {item}/lines/{{line_id}}": {"body": {"name": "Stolen"}},
        f"POST {item}/lines/{{line_id}}/remove": {"body": {}},
        f"PATCH {item}/groups/{{group_id}}": {"body": {"title": "Stolen"}},
        f"POST {item}/adjustments": {"body": {"label": "Stolen", "type": "discount", "mode": "percent", "value": "5"}},
        f"PATCH {item}/adjustments/{{adjustment_id}}": {"body": {"label": "Stolen"}},
        f"POST {item}/adjustments/{{adjustment_id}}/remove": {"body": {}},
        f"GET {item}/preview": {"body": None},
        f"GET {item}/text-options": {"body": None},
        f"GET {item}/draft.pdf": {"body": None},
        f"GET {item}/finalize-check": {"body": None},
        f"POST {item}/finalize": {"body": {}},
        f"GET {item}/pdf": {"body": None},
        f"GET {item}/e-invoice.xml": {"body": None},
        f"GET {item}/xrechnung.xml": {"body": None},
        f"POST {item}/mark-sent": {"body": {"note": "Stolen"}},
        f"GET {item}/email-draft": {"body": None},
        f"POST {item}/send-email": {"body": {"to": ["stolen@example.com"], "subject": "Stolen", "body": "Stolen"}},
        f"GET {item}/pick-options": {"body": None},
        f"POST {item}/lines/pick": {"body": {"picks": [{"source": "item", "id": "00000000-0000-4000-8000-000000000001"}]}},
        f"POST {item}/groups": {"body": {"title": "Stolen"}},
        f"POST {item}/groups/{{group_id}}/remove": {"body": {"lines": "with_lines"}},
        f"POST {item}/move": {"body": {"kind": "line", "id": "00000000-0000-4000-8000-000000000001", "index": 0}},
        f"POST {item}/discard": {"body": {}},
    }


CASES: dict[str, object] = {
    "GET /companies": NO_COMPANY_CONTEXT,
    "POST /companies": NO_COMPANY_CONTEXT,
    "GET /company": {"body": None},
    "PATCH /company": {"body": {"trading_name": "Stolen"}},
    "GET /company/members": {"body": None},
    "POST /company/members": {
        "body": {"email": "someone-new@example.com", "role": "staff"}
    },
    "PATCH /company/members/{membership_id}": {"body": {"role": "admin"}},
    "DELETE /company/members/{membership_id}": {"body": None},
    "GET /company/bank-accounts": {"body": None},
    "POST /company/bank-accounts": {
        "body": {"iban": "AT61 1904 3002 3457 3201", "label": "Theirs"}
    },
    "PATCH /company/bank-accounts/{bank_account_id}": {"body": {"label": "Stolen"}},
    "DELETE /company/bank-accounts/{bank_account_id}": {"body": None},
    # B1.2: the production fee preset. Company-level, no row id — the
    # header is the whole boundary, which is what the first test walks.
    "GET /company/production-fee": {"body": None},
    "PUT /company/production-fee": {"body": {"percent": "8", "kinds": []}},
    # P0b-3. `document_type` is one nothing seeds, so the legitimate-request
    # half of the second test creates a series rather than colliding with a
    # seeded one — a 409 there would read as a scoping failure.
    "GET /company/number-series": {"body": None},
    "POST /company/number-series": {
        "body": {
            "document_type": "isolation_probe",
            "name": "Probe",
            "pattern": "PR-{YYYY}-{SEQ}",
        }
    },
    "PATCH /company/number-series/{series_id}": {"body": {"name": "Stolen"}},
    # D292. Another company's series is a 404 on the reset, dry run or not;
    # `test_number_reset.py` also proves the owner's own reset works.
    "POST /company/number-series/{series_id}/reset": {"body": {"dry_run": True}},
    # The preview carries a `series_id` in its BODY rather than its path, so
    # the placeholder substitution below cannot reach it. Its own case lives
    # in test_number_series.py
    # (`test_previewing_another_companys_series_is_404`) — recorded here
    # because this table is where somebody looks for it.
    "POST /company/number-series/preview": {
        "body": {"pattern": "AR-{YYYY}-{SEQ}", "reset": "yearly", "padding": 4}
    },
    # P0b-3 part 5. Read-only, and the only endpoint on `audit_events` — the
    # table has no write endpoint and cannot have one. `audit_events` is also
    # the one business table without the `CompanyScoped` mixin, because
    # `company_id` is nullable for install-level events, so the scoping is a
    # named function (`services/audit.company_events`) rather than
    # `scoped()`. That makes this case load-bearing rather than routine.
    "GET /company/audit-events": {"body": None},
    # P1a. The tax configuration. `PATCH` carries another company's code id
    # in its PATH, so it is the half of this file that catches a missing
    # `company_id` filter rather than a missing dependency — a code id looked
    # up without one is FOUND, and answering anything but 404 confirms it
    # exists.
    "GET /company/tax/codes": {"body": None},
    "PATCH /company/tax/codes/{tax_code_id}": {"body": {"name": "Stolen"}},
    "GET /company/tax/classes": {"body": None},
    "GET /company/tax/rules": {"body": None},
    # Reads nothing of B's by id, but it DOES read B's whole tax table when
    # the header says B — which is the first of the two checks below, and the
    # one that would leak a competitor's rates.
    "POST /company/tax/propose": {"body": {"buyer_country": "DE"}},
    # P1a-2. Creating a rate or a no-tax case writes into whichever company
    # the header names, so the first check below is the whole point: a user
    # in A must not be able to add a rate to B.
    "POST /company/tax/rates": {
        "body": {"label": "Stolen rate", "rate": "7"}
    },
    "POST /company/tax/no-tax-cases": {
        "body": {"label": "Stolen case", "category": "E"}
    },
    "PATCH /company/tax/classes/{tax_class_id}": {
        "body": {"label": "Stolen"}
    },
    # Serves a fixed system list and reads no company data at all. It still
    # takes a company context, because `require()` is how an endpoint gets
    # one and an endpoint without one cannot be written here by accident.
    "GET /company/tax/no-tax-categories": {"body": None},
    # P1b part 0. Both write into whichever company the header names, so the
    # first check below is the whole point: a user in A must not be able to
    # move B's country or reinstall B's rates.
    "POST /company/tax/country-change/preview": {"body": {"country": "DE"}},
    "POST /company/tax/country-change": {
        "body": {"country": "DE", "mode": "apply_pack"}
    },
    # P1b. Fourteen endpoints on a top-level path, which is why
    # `_is_company_scoped` had to learn about `/parties`: without that they
    # would all have been invisible here.
    "GET /parties": {"body": None},
    "POST /parties": {"body": {"type": "organisation", "name": "Stolen"}},
    "GET /parties/{party_id}": {"body": None},
    "PATCH /parties/{party_id}": {"body": {"name": "Stolen"}},
    "POST /parties/{party_id}/archive": {"body": None},
    "POST /parties/{party_id}/reactivate": {"body": None},
    "GET /parties/{party_id}/children": {"body": None},
    "POST /parties/{party_id}/addresses": {
        "body": {"kind": "billing", "street": "Stolen 1"}
    },
    "POST /parties/{party_id}/contact-points": {
        "body": {"kind": "email", "value": "stolen@example.com"}
    },
    "POST /parties/{party_id}/bank-accounts": {
        "body": {"iban": "AT61 1904 3002 3457 3201"}
    },
    "GET /parties/{party_id}/resolved": {"body": None},
    "GET /parties/{party_id}/vat-checks": {"body": None},
    # Tax identifiers (P1b-2). Eleven endpoints, and every one of them takes
    # a party id — so every one is a way to read or change another
    # company's customer if the scoping is ever dropped.
    "GET /parties/{party_id}/tax-ids": {"body": None},
    "POST /parties/{party_id}/tax-ids": {
        "body": {"kind": "vat", "value": "ATU16360407"}
    },
    # P1b-4 part 3. Writes nothing, but it reads the party's country for
    # tax — another company's — so it is a 404 like the rest.
    "POST /parties/{party_id}/tax-ids/detect": {"body": {"value": "ATU16360407"}},
    "PATCH /parties/{party_id}/tax-ids/{tax_id_id}": {
        "body": {"notes": "theirs"}
    },
    "POST /parties/{party_id}/tax-ids/{tax_id_id}/retire": {"body": None},
    "POST /parties/{party_id}/tax-ids/{tax_id_id}/reactivate": {"body": None},
    # Deliberately NOT exercised against a live registry: the handler would
    # 404 before reaching a provider, which is the whole point.
    "POST /parties/{party_id}/tax-ids/{tax_id_id}/check": {"body": None},
    "GET /parties/{party_id}/tax-ids/{tax_id_id}/checks": {"body": None},
    "POST /parties/{party_id}/tax-ids/{tax_id_id}/checks/{check_id}/acknowledge": {
        "body": {"note": "should not be possible"}
    },
    "POST /parties/{party_id}/tax-ids/{tax_id_id}/manual-confirmation": {
        "body": {"note": "should not be possible"}
    },
    # The policy is company-scoped by `X-Company-Id` like the rest of
    # Settings → Company: there is no id in the path, so the isolation is
    # that A's request can only ever read or write A's policy.
    "GET /company/tax/id-check-policy": {"body": None},
    "PATCH /company/tax/id-check-policy": {"body": {"recheck_interval_days": 30}},
    "POST /parties/{party_id}/tax-preview": {"body": {"supply_kind": "services"}},
    # A1. Twenty-three endpoints on `/catalog` and `/calc`, which is why
    # `_SCOPED_PREFIXES` had to learn about both. Every `{item_id}`,
    # `{category_id}`, `{unit_id}` and `{group_id}` below is substituted with
    # a row belonging to company B — a router that dropped its `company_id`
    # filter FINDS those rows, and anything but a 404 confirms they exist.
    "GET /catalog/units": {"body": None},
    "POST /catalog/units": {
        "body": {"key": "drehtag", "label_en": "Drehtag", "label_de": "Drehtag", "period_unit": "day"}
    },
    "PATCH /catalog/units/{unit_id}": {"body": {"label_en": "Stolen", "label_de": "Stolen"}},
    "GET /catalog/categories": {"body": None},
    "POST /catalog/categories": {"body": {"name": "Stolen", "kind": "fee"}},
    "PATCH /catalog/categories/{category_id}": {"body": {"name": "Stolen"}},
    "POST /catalog/categories/{category_id}/deactivate": {"body": None},
    "POST /catalog/categories/{category_id}/reactivate": {"body": None},
    "DELETE /catalog/categories/{category_id}": {"body": None},
    "GET /catalog/items": {"body": None},
    "POST /catalog/items": {"body": {"name_en": "Stolen", "name_de": "Stolen", "kind": "fee"}},
    "GET /catalog/items/{item_id}": {"body": None},
    "PATCH /catalog/items/{item_id}": {
        "body": {"name_en": "Stolen", "name_de": "Stolen", "kind": "fee"}
    },
    "PUT /catalog/items/{item_id}/rates": {
        "body": [{"rate_type": "bill", "period_unit": "day", "amount": "1.00"}]
    },
    "POST /catalog/items/{item_id}/deactivate": {"body": None},
    "POST /catalog/items/{item_id}/reactivate": {"body": None},
    # CAT-1. Ownership is part of the equipment item; another company's
    # item (or device, for an old /gear link) is a 404.
    "POST /catalog/items/{item_id}/ownership": {"body": {"quantity_owned": 1}},
    "PATCH /catalog/items/{item_id}/ownership": {"body": {"quantity_owned": 9}},
    "POST /catalog/items/{item_id}/ownership/retire": {"body": {"note": "Stolen"}},
    "GET /catalog/items/by-device/{device_id}": {"body": None},
    "GET /catalog/items/export.csv": {"body": None},
    "GET /catalog/items/{item_id}/people": {"body": None},
    # Crew & Roles rework: B's role must not show its holders or their bookings.
    "GET /catalog/items/{item_id}/bookings": {"body": None},
    # UI-2. B's item's picture. A real PNG, so a refusal cannot be about the
    # content; a 200 would mean A had just replaced B's picture.
    "POST /catalog/items/{item_id}/image": {
        "files": {"file": ("photo.png", _TINY_PNG, "image/png")}
    },
    "POST /catalog/items/{item_id}/image/remove": {"body": None},
    "GET /catalog/rental-factor-groups": {"body": None},
    "POST /catalog/rental-factor-groups": {"body": {"name": "Stolen"}},
    "PATCH /catalog/rental-factor-groups/{group_id}": {"body": {"name": "Stolen"}},
    "PUT /catalog/rental-factor-groups/{group_id}/factors": {
        "body": [{"days": 1, "factor": "1.0"}]
    },
    "GET /catalog/rental-factor-groups/{group_id}/factor": {
        "body": None,
        "query": {"days": 5},
    },
    # The two multipart endpoints. `files` rather than `body`, because a JSON
    # body would be refused as malformed multipart with a 422 — and a 422 is
    # not a 404, so the first test below would pass for entirely the wrong
    # reason while the second failed.
    "POST /catalog/items/import/preview": {
        "files": {"file": ("items.csv", b"sku;name_en;kind\nX-1;Stolen;fee\n", "text/csv")}
    },
    "POST /catalog/items/import": {
        "files": {"file": ("items.csv", b"sku;name_en;kind\nX-1;Stolen;fee\n", "text/csv")}
    },
    # A2. Projects and their production days. Every `{project_id}` and
    # `{day_id}` below is substituted with a row belonging to company B, so a
    # handler that dropped its `company_id` filter FINDS them — and a 200 on
    # `PATCH /projects/{id}` would mean A had just renamed B's production.
    "GET /projects": {"body": None},
    "POST /projects": {"body": {"name": "Stolen", "start_date": "2026-06-01"}},
    "GET /projects/{project_id}": {"body": None},
    "PATCH /projects/{project_id}": {"body": {"name": "Stolen"}},
    "POST /projects/{project_id}/status": {"body": {"status": "archived"}},
    "GET /projects/{project_id}/delete-check": {"body": None},
    "POST /projects/{project_id}/discard": {"body": {}},
    "GET /projects/{project_id}/days": {"body": None},
    "POST /projects/{project_id}/days": {
        "body": {"date": "2026-07-01", "type": "shoot"}
    },
    "POST /projects/{project_id}/days/range": {
        "body": {"from": "2026-07-01", "to": "2026-07-03", "type": "shoot"}
    },
    "PATCH /projects/{project_id}/days/{day_id}": {
        "body": {"location": "Stolen"}
    },
    "POST /projects/{project_id}/days/{day_id}/remove": {"body": None},
    # B2a. The calendar and its strips. `{block_id}` is a strip of B's, in
    # B's project; a handler that looked a strip up by id alone would move,
    # resize or remove B's shooting schedule.
    "GET /projects/{project_id}/calendar": {"body": None},
    "POST /projects/{project_id}/blocks": {
        "body": {"type": "shoot", "start_date": "2026-07-01", "end_date": "2026-07-02"}
    },
    "PATCH /projects/{project_id}/blocks/{block_id}": {"body": {"label": "Stolen"}},
    # Multi-stop projects. `{stop_id}` is B's stop of B's project; the move case
    # also names B's stop in the body, so a handler that checked only the path
    # would still move B's rows.
    "GET /projects/{project_id}/stops": {"body": None},
    "GET /projects/{project_id}/stops/figures": {"body": None},
    "GET /projects/{project_id}/numbers": {"body": None},
    "POST /projects/{project_id}/stops": {"body": {"name": "Stolen"}},
    "PATCH /projects/{project_id}/stops/{stop_id}": {"body": {"name": "Stolen"}},
    "POST /projects/{project_id}/stops/{stop_id}/retire": {"body": None},
    "POST /projects/{project_id}/stops/{stop_id}/restore": {"body": None},
    "POST /projects/{project_id}/stops/{stop_id}/duplicate": {"body": {"name": "Stolen"}},
    "POST /projects/{project_id}/stops/move": {
        "body": {"kind": "budget", "ids": ["00000000-0000-4000-8000-000000000001"], "confirm": True},
    },
    # TT1. The time tracker. `{entry_id}` is B's entry on B's project; the
    # entry and quote bodies name B's assignment too, so a handler that
    # checked only the path would still write B's hours.
    "GET /projects/{project_id}/time/day": {"body": None, "query": {"date": "2026-07-06"}},
    "GET /projects/{project_id}/time/summary": {"body": None},
    # YP1, the company year plan. A cell names a typed row inside `row_key`,
    # which test_year_plan.py covers; the case here types over an automatic one.
    "GET /year-plan": {"body": None, "query": {"year": "2027"}},
    "PUT /year-plan/settings": {"body": {"year": 2027, "currency": "EUR", "starting_balance": "1.00", "include_sent_quotes": False}},
    "POST /year-plan/entries": {"body": {"direction": "out", "label": "x", "currency": "EUR", "amount": "1.00", "frequency": "monthly", "first_month": "2027-01-01"}},
    "PUT /year-plan/entries/{year_plan_entry_id}": {"body": {"direction": "out", "label": "x", "currency": "EUR", "amount": "1.00", "frequency": "monthly", "first_month": "2027-01-01"}},
    "DELETE /year-plan/entries/{year_plan_entry_id}": {"body": None},
    "PUT /year-plan/cells": {"body": {"year": 2027, "currency": "EUR", "row_key": "invoices", "month": 1, "net": "1.00"}},
    "GET /projects/{project_id}/finance-access": {"body": None},
    "PUT /projects/{project_id}/finance-access": {"body": {"user_ids": []}},
    "GET /projects/{project_id}/time/overtime": {"body": None},
    "PUT /projects/{project_id}/time/entries": {
        "body": {"work_date": "2026-07-06", "start_time": "08:00:00", "end_time": "18:00:00"},
        "body_rows": {"assignment_id": "crew_assignment_in_b"},
    },
    "POST /projects/{project_id}/time/entries/{entry_id}/remove": {"body": None},
    # TT2. The overtime sheet. `{overtime_sheet_id}` / `{sheet_line_id}` are B's own sheet and its line on B's
    # project; the create body names B's stop, so a handler that checked only the path would still write there.
    "POST /projects/{project_id}/time/overtime/sheets": {"body": {"stop_id": None}},
    "GET /projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}": {"body": None},
    "PUT /projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/rate": {
        "body": {"hourly_rate": "50.00"}, "body_rows": {"assignment_id": "crew_assignment_in_b"},
    },
    "PUT /projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/exception": {
        "body": {"short_engagement": True}, "body_rows": {"assignment_id": "crew_assignment_in_b"},
    },
    "PUT /projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/lines/{sheet_line_id}": {"body": {"included": False}},
    "POST /projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/approve": {"body": None},
    "POST /projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/reopen": {"body": None},
    "POST /projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/discard": {"body": None},
    "GET /projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/invoices": {"body": None},
    "GET /projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/pdf": {"body": None},
    "POST /projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/invoice": {
        "body": {}, "body_rows": {"invoice_id": "invoice_in_b"},
    },
    "POST /projects/{project_id}/blocks/{block_id}/move": {
        "body": {"start_date": "2026-08-03"}
    },
    "POST /projects/{project_id}/blocks/{block_id}/resize": {
        "body": {"end_date": "2026-07-09"}
    },
    "PUT /projects/{project_id}/blocks/{block_id}/days": {
        "body": {"days": [{"date": "2026-07-06", "type": "travel"}]}
    },
    "POST /projects/{project_id}/blocks/{block_id}/duplicate": {
        "body": {"start_date": "2026-09-07"}
    },
    "POST /projects/{project_id}/blocks/{block_id}/remove": {"body": None},
    # A2's Budget. Twenty-four operations, every `{budget_id}`,
    # `{section_id}`, `{line_id}`, `{global_id}` and `{adjustment_id}`
    # substituted with a row belonging to company B — a handler that dropped
    # its `company_id` filter FINDS them, and a 200 on
    # `PATCH /budgets/{id}/lines/{id}` would mean A had just re-priced B's
    # production.
    "GET /projects/{project_id}/budgets": {"body": None},
    "POST /projects/{project_id}/budgets": {"body": {"name": "Stolen"}},
    "POST /projects/{project_id}/budgets/example": {"body": None},
    "GET /budgets/{budget_id}": {"body": None},
    "PATCH /budgets/{budget_id}": {"body": {"name": "Stolen"}},
    "GET /budgets/{budget_id}/calculated": {"body": None},
    "GET /budgets/{budget_id}/export.csv": {"body": None},
    "POST /budgets/{budget_id}/lock": {"body": {}},
    "POST /budgets/{budget_id}/unlock": {"body": {}},
    # B1.1 closing.
    "GET /budgets/{budget_id}/close-check": {"body": None},
    "POST /budgets/{budget_id}/close": {"body": {}},
    "POST /budgets/{budget_id}/reopen": {"body": {"reason": "Stolen"}},
    # B1.1 extras. `{line_id}` is B's own line, so a lookup by id alone
    # would FIND it.
    "POST /budgets/{budget_id}/extras": {
        "body": {"description": "Stolen", "unit_price": "1.00"}
    },
    "PATCH /budgets/{budget_id}/extras/{line_id}": {"body": {"description": "Stolen"}},
    "POST /budgets/{budget_id}/extras/{line_id}/accept": {"body": {}},
    "POST /budgets/{budget_id}/extras/{line_id}/decline": {"body": {"note": "Stolen"}},
    "POST /budgets/{budget_id}/set-primary": {"body": None},
    # UI-3 (D198): archive and restore — B's budget named while scoped to A.
    "POST /budgets/{budget_id}/archive": {"body": {}},
    "POST /budgets/{budget_id}/restore": {"body": None},
    "POST /budgets/{budget_id}/duplicate": {"body": {}},
    "POST /budgets/{budget_id}/sections": {"body": {"name": "Stolen"}},
    "PATCH /budgets/{budget_id}/sections/{section_id}": {
        "body": {"name": "Stolen"}
    },
    "POST /budgets/{budget_id}/sections/{section_id}/remove": {"body": None},
    # A nil UUID for the section, not a placeholder: `_send` substitutes
    # placeholders in the PATH only, and the budget lookup happens before
    # the section lookup — so this still proves the budget boundary, and a
    # malformed uuid in the body would have made it a 422 for the wrong
    # reason.
    "POST /budgets/{budget_id}/lines": {
        "body": {
            "section_id": "00000000-0000-0000-0000-000000000000",
            "description": "Stolen",
        }
    },
    "PATCH /budgets/{budget_id}/lines/{line_id}": {
        "body": {"description": "Stolen"}
    },
    "POST /budgets/{budget_id}/lines/{line_id}/duplicate": {"body": None},
    "POST /budgets/{budget_id}/lines/{line_id}/remove": {"body": None},
    "POST /budgets/{budget_id}/globals": {
        "body": {"key": "stolen", "label": "Stolen"}
    },
    "PATCH /budgets/{budget_id}/globals/{global_id}": {
        "body": {"label": "Stolen"}
    },
    "POST /budgets/{budget_id}/globals/{global_id}/remove": {"body": None},
    "POST /budgets/{budget_id}/adjustments": {
        "body": {
            "label": "Stolen",
            "type": "discount",
            "mode": "percent",
            "value": "5",
        }
    },
    "PATCH /budgets/{budget_id}/adjustments/{adjustment_id}": {
        "body": {"label": "Stolen"}
    },
    "POST /budgets/{budget_id}/adjustments/{adjustment_id}/remove": {
        "body": None
    },
    # B1.2: a budget's own production fee. Naming B's budget while scoped
    # to A must 404, or A could re-price B's quote.
    "PUT /budgets/{budget_id}/production-fee": {
        "body": {"enabled": True, "percent": "12", "kinds": []}
    },
    "POST /budgets/{budget_id}/production-fee/reset": {"body": None},
    # The two multipart endpoints, `files` rather than `body` for the reason
    # the catalog's import carries: a JSON body would be refused as malformed
    # multipart with a 422, and a 422 is not a 404.
    "POST /budgets/{budget_id}/import/preview": {
        "files": {
            "file": (
                "lines.csv",
                b"section_code;description\n1100;Stolen\n",
                "text/csv",
            )
        }
    },
    # `expected_digest` is a required query parameter; without it the 422 for
    # the missing field would arrive before the company check could 404.
    "POST /budgets/{budget_id}/import": {
        "query": {"expected_digest": "0000000000000000"},
        "files": {
            "file": (
                "lines.csv",
                b"section_code;description\n1100;Stolen\n",
                "text/csv",
            )
        }
    },
    # B1's cost planning. Every one names B's budget, and the ones that take
    # an entry id name B's own commitment or actual — so a handler that
    # looked an entry up by id alone would FIND a real row, rather than 404
    # for an id that names nothing.
    "GET /budgets/{budget_id}/tracking": {"body": None},
    "GET /budgets/{budget_id}/ledger": {"body": None},
    "GET /budgets/{budget_id}/duplicates": {"query": {"amount": "100.00"}},
    "GET /budgets/{budget_id}/commitments": {"body": None},
    "POST /budgets/{budget_id}/commitments": {
        "body": {"amount": "1.00", "commitment_date": "2026-06-01"},
        # A required id in the BODY, filled with B's section in `_send`. A
        # body without it is a 422 for the missing field, which arrives
        # before the company check could 404 — a refusal for the wrong
        # reason, and a green test proving nothing.
        "body_rows": {"section_id": "section_in_b"},
    },
    "PATCH /budgets/{budget_id}/commitments/{commitment_id}": {
        "body": {"notes": "Stolen"}
    },
    "POST /budgets/{budget_id}/commitments/{commitment_id}/close": {"body": {}},
    "POST /budgets/{budget_id}/commitments/{commitment_id}/cancel": {"body": {}},
    "POST /budgets/{budget_id}/commitments/{commitment_id}/void": {
        "body": {"reason": "Stolen"}
    },
    "GET /budgets/{budget_id}/actuals": {"body": None},
    "POST /budgets/{budget_id}/actuals": {
        "body": {"amount": "1.00", "incurred_on": "2026-06-01"},
        # A required id in the BODY, filled with B's section in `_send`. A
        # body without it is a 422 for the missing field, which arrives
        # before the company check could 404 — a refusal for the wrong
        # reason, and a green test proving nothing.
        "body_rows": {"section_id": "section_in_b"},
    },
    "PATCH /budgets/{budget_id}/actuals/{actual_id}": {"body": {"notes": "Stolen"}},
    "POST /budgets/{budget_id}/actuals/{actual_id}/void": {
        "body": {"reason": "Stolen"}
    },
    "PUT /budgets/{budget_id}/lines/{line_id}/etc": {"body": {"etc": "1.00"}},
    # B1.1 "Mark finished": B's own line and section, so a handler that
    # looked them up by id alone would FIND them.
    "POST /budgets/{budget_id}/lines/{line_id}/finish": {"body": {}},
    "POST /budgets/{budget_id}/lines/{line_id}/reopen": {"body": None},
    "POST /budgets/{budget_id}/sections/{section_id}/finish": {"body": None},
    "POST /budgets/{budget_id}/sections/{section_id}/reopen": {"body": None},
    "GET /budgets/{budget_id}/actuals/export.csv": {"body": None},
    "POST /budgets/{budget_id}/actuals/import/preview": {
        "files": {
            "file": (
                "actuals.csv",
                b"date;amount;section_code\n2026-06-01;1,00;1100\n",
                "text/csv",
            )
        }
    },
    "POST /budgets/{budget_id}/actuals/import": {
        "query": {"expected_digest": "0000000000000000"},
        "files": {
            "file": (
                "actuals.csv",
                b"date;amount;section_code\n2026-06-01;1,00;1100\n",
                "text/csv",
            )
        },
    },
    # B2b part 1. The crew list has no id in any path — a crew member is a
    # party, and `/parties/{party_id}` is where one is read by id — so the
    # header is the whole boundary here, which is what the first test walks.
    # The second sends each as a legitimate request and expects success.
    "GET /crew": {"body": None},
    "GET /crew/roles": {"body": None},
    "GET /crew/export.csv": {"body": None},
    "POST /crew": {"body": {"name": "Stolen", "roles": ["DoP"]}},
    "POST /crew/import/preview": {
        "files": {"file": ("crew.csv", b"name;roles\nStolen Person;Gaffer\n", "text/csv")}
    },
    "POST /crew/import": {
        "files": {"file": ("crew.csv", b"name;roles\nStolen Person;Gaffer\n", "text/csv")}
    },
    # R1. A person's roles: B's party and B's own role row, so a lookup by
    # id alone would FIND them; the create names B's labor item too.
    "GET /parties/{party_id}/crew-roles": {"body": None},
    "POST /parties/{party_id}/crew-roles": {
        "body": {},
        "body_rows": {"item_id": "labor_item_in_b"},
    },
    "PATCH /parties/{party_id}/crew-roles/{role_id}": {"body": {"notes": "Stolen"}},
    "POST /parties/{party_id}/crew-roles/{role_id}/remove": {"body": None},
    "POST /parties/{party_id}/crew-roles/from-tag": {"body": {"tag": "Gaffer"}},
    # B2c-1. Crew on B's calendar: B's project, strip and assignment, and
    # B's person's unavailability. Bodies name nil ids: the project or party
    # in the PATH is the boundary and is looked up first.
    # L1. Locations on B's strip and B's person: the project in the PATH is
    # the boundary; `{location_id}` on the remove is B's hospital.
    "POST /projects/{project_id}/blocks/{block_id}/days/location": {
        "body": {"dates": ["2026-07-06"], "location_id": None}
    },
    # L1b. B's project list, B's hotel guest and B's confirmation. Bodies
    # name B's own rows, so a handler that looked them up without the
    # company would find them.
    "GET /projects/{project_id}/locations": {"body": None},
    "POST /projects/{project_id}/locations": {"body": {}, "body_rows": {"location_id": "location_in_b"}},
    "POST /projects/{project_id}/locations/{location_id}/remove": {"body": None},
    "POST /projects/{project_id}/locations/{location_id}/stays": {
        "body": {"check_in": "2026-07-06", "check_out": "2026-07-07"},
        "body_rows": {"party_id": "party_in_b"},
    },
    "PATCH /projects/{project_id}/stays/{stay_id}": {"body": {"notes": "Stolen"}},
    "POST /projects/{project_id}/stays/{stay_id}/remove": {"body": None},
    "POST /projects/{project_id}/locations/{location_id}/attachments": {
        "files": {"file": ("booking.pdf", b"%PDF-1.4 stolen", "application/pdf")}
    },
    "POST /projects/{project_id}/locations/{location_id}/attachments/text": {"body": {"text": "Stolen"}},
    "GET /projects/{project_id}/attachments/{attachment_id}/download": {"body": None},
    "POST /projects/{project_id}/attachments/{attachment_id}/remove": {"body": None},
    # E-fixes. B's restaurant booking; the create names B's restaurant (a
    # hospital of B's in the path — the company is refused before the use).
    "POST /projects/{project_id}/locations/{location_id}/bookings": {
        "body": {"date": "2026-07-06", "booked_under": "Stolen"}
    },
    "PATCH /projects/{project_id}/bookings/{table_booking_id}": {"body": {"note": "Stolen"}},
    "POST /projects/{project_id}/bookings/{table_booking_id}/remove": {"body": None},
    "GET /projects/{project_id}/hospital-suggestions": {"body": None},
    "POST /projects/{project_id}/hospital-suggestions/add": {
        "body": {"osm_ref": "node/1", "name": "Stolen hospital", "latitude": "48.2", "longitude": "16.3"}
    },
    "GET /projects/{project_id}/crew": {"body": None},
    "POST /projects/{project_id}/blocks/{block_id}/crew": {
        "body": {"people": [{"party_id": "00000000-0000-0000-0000-000000000000"}]}
    },
    "PATCH /projects/{project_id}/crew/{assignment_id}": {"body": {"days": []}},
    "POST /projects/{project_id}/crew/{assignment_id}/status": {"body": {"status": "booked"}},
    "POST /projects/{project_id}/crew/{assignment_id}/remove": {"body": None},
    # CL1. Crew confirm links: the producer's side. `{assignment_id}` is B's.
    "GET /projects/{project_id}/crew-links": {"body": None},
    "POST /projects/{project_id}/crew/{assignment_id}/link": {"body": None},
    "POST /projects/{project_id}/crew/{assignment_id}/link/copied": {"body": {"what": "link"}},
    "POST /projects/{project_id}/crew/{assignment_id}/link/rotate": {"body": None},
    "POST /projects/{project_id}/crew/{assignment_id}/link/updates": {"body": {"on": True}},
    "POST /projects/{project_id}/crew/{assignment_id}/ask/compose": {"body": None},
    "POST /projects/{project_id}/crew/{assignment_id}/ask": {
        "body": {"to": ["anna@example.com"], "subject": "Are you free?", "body": "Please answer."}
    },
    "POST /projects/{project_id}/crew/status": {
        "body": {"status": "booked", "assignment_ids": ["00000000-0000-0000-0000-000000000000"]}
    },
    "GET /crew/availability": {"query": {"from": "2026-07-06", "to": "2026-07-12"}},
    "GET /crew/role-availability": {"query": {"from": "2026-07-06", "to": "2026-07-12"}},
    # R2. `{user_id}` is B's member Bo: scoped to A, a router that looked
    # him up without the company would find his login and his contact. Ada
    # is linked to a crew contact of A's, so her own `/me` routes are
    # legitimate requests that must succeed.
    "GET /team": {"body": None},
    "POST /team/{user_id}/crew": {"body": {"mode": "create"}},
    "POST /team/{user_id}/crew/stop": {"body": None},
    "POST /team/{user_id}/unlink": {"body": None},
    "POST /team/{user_id}/crew/roles/{role_id}/confirm": {"body": None},
    "GET /me/crew": {"body": None},
    "PUT /me/crew": {"body": {"is_crew": True}},
    "PUT /me/crew/roles": {"body": {"item_ids": []}},
    "GET /me/schedule": {"body": None},
    # CAL1. A person's calendar choices and feed address are per company;
    # `{project_id}` is B's project, which A must not be able to attach a choice to.
    "GET /me/calendar": {"body": None},
    "PUT /me/calendar/categories": {"body": {"categories": []}},
    "POST /me/calendar/feed": {"body": None},
    "POST /me/calendar/feed/revoke": {"body": None},
    # CAL2. Connected calendars are per person and company; `{connection_id}` is B's.
    "GET /me/calendar/connections": {"body": None},
    "POST /me/calendar/connections/google/start": {"body": None},
    "POST /me/calendar/connections/caldav/discover": {
        "body": {"server_url": "https://cal.example", "username": "me", "password": "pw"}
    },
    "POST /me/calendar/connections/caldav": {
        "body": {"username": "me", "password": "pw", "calendar_url": "https://cal.example/dav/me/work/", "name": "Work"}
    },
    "POST /me/calendar/connections/{connection_id}/credentials": {"body": {"password": "pw"}},
    "GET /me/calendar/import": {"body": None},
    "PATCH /me/calendar/connections/{connection_id}": {"body": {"use_for_busy": False}},
    "POST /me/calendar/connections/{connection_id}/sync": {"body": None},
    "DELETE /me/calendar/connections/{connection_id}": {"body": None},
    "GET /projects/{project_id}/calendar-sync": {"body": None},
    "PUT /projects/{project_id}/calendar-sync": {"body": {"mode": "none", "categories": []}},
    # B2c-2. Gear on B's calendar: B's project, strip, device and booking.
    # Bodies name nil device ids: the project in the PATH is the boundary.
    "GET /projects/{project_id}/gear": {"body": None},
    "POST /projects/{project_id}/blocks/{block_id}/gear": {
        "body": {"bookings": [{"device_id": "00000000-0000-0000-0000-000000000000"}]}
    },
    "POST /projects/{project_id}/blocks/{block_id}/gear/preview": {
        "body": {"bookings": [{"device_id": "00000000-0000-0000-0000-000000000000"}]}
    },
    "PATCH /projects/{project_id}/gear/{booking_id}": {"body": {"quantity": 2}},
    "POST /projects/{project_id}/gear/{booking_id}/status": {"body": {"status": "booked"}},
    "POST /projects/{project_id}/gear/{booking_id}/remove": {"body": {"dependents": "cancel"}},
    "POST /projects/{project_id}/gear/status": {
        "body": {"status": "booked", "booking_ids": ["00000000-0000-0000-0000-000000000000"]}
    },
    "GET /devices/{device_id}/availability": {"query": {"from": "2026-07-06", "to": "2026-07-12"}},
    "GET /devices/{device_id}/bookings": {"body": None},
    "GET /gear/availability": {"query": {"from": "2026-07-06", "to": "2026-07-12"}},
    "GET /parties/{party_id}/unavailability": {"body": None},
    "GET /parties/{party_id}/bookings": {"body": None},
    "POST /parties/{party_id}/unavailability": {
        "body": {"start_date": "2026-07-01", "end_date": "2026-07-02"}
    },
    "PATCH /parties/{party_id}/unavailability/{unavailability_id}": {"body": {"reason": "Stolen"}},
    "POST /parties/{party_id}/unavailability/{unavailability_id}/remove": {"body": None},
    # B2b part 2. Gear. `{device_id}` and `{device_unit_id}` are B's device
    # and one of its units, so a handler that looked either up by id alone
    # would FIND them — and a 200 on `/retire` would be A retiring B's
    # camera. (`{device_unit_id}` and not `{unit_id}`: that placeholder is
    # the catalog's unit of measure.)
    "GET /devices": {"body": None},
    "POST /devices": {"body": {"name": "Stolen device", "quantity_owned": 1}},
    "GET /devices/export.csv": {"body": None},
    "POST /devices/import/preview": {
        "files": {"file": ("gear.csv", b"name;quantity\nStolen lamp;1\n", "text/csv")}
    },
    "POST /devices/import": {
        "files": {"file": ("gear.csv", b"name;quantity\nStolen lamp;1\n", "text/csv")}
    },
    "GET /devices/{device_id}": {"body": None},
    "PATCH /devices/{device_id}": {"body": {"name": "Stolen"}},
    "POST /devices/{device_id}/archive": {"body": None},
    "POST /devices/{device_id}/reactivate": {"body": None},
    "POST /devices/{device_id}/units": {"body": {"serial_numbers": ["STOLEN-1"]}},
    "PATCH /devices/{device_id}/units/{device_unit_id}": {"body": {"notes": "Stolen"}},
    "POST /devices/{device_id}/units/{device_unit_id}/remove": {
        "body": {"status": "lost", "reason": "Stolen"}
    },
    "POST /devices/{device_id}/units/{device_unit_id}/reactivate": {"body": {}},
    # B2b-2 part 1. B's device: a set-up or a rate write found by id alone
    # would link B's device to a new item, or change B's price list.
    "POST /devices/{device_id}/rental/setup": {"body": None},
    "PUT /devices/{device_id}/rental": {"body": {"price_per_day": "1.00"}},
    # B2b-2 part 3. B's device and B's own dependency link; the hint names
    # B's second device as the one being added.
    "GET /devices/{device_id}/dependencies": {"body": None},
    "GET /devices/{device_id}/dependencies/hint": {
        "query_rows": {"associated_device_id": "second_device_in_b"},
    },
    "POST /devices/{device_id}/dependencies": {
        "body": {},
        "body_rows": {"associated_device_id": "second_device_in_b"},
    },
    "PATCH /devices/{device_id}/dependencies/{association_id}": {"body": {"note": "Stolen"}},
    "POST /devices/{device_id}/dependencies/{association_id}/remove": {"body": None},
    # B2b-2 part 4. B's device and B's own alternative row.
    "GET /devices/{device_id}/alternatives": {"body": None},
    "POST /devices/{device_id}/alternatives": {
        "body": {},
        "body_rows": {"alternative_device_id": "second_device_in_b"},
    },
    "PATCH /devices/{device_id}/alternatives/{alternative_id}": {"body": {"note": "Stolen"}},
    "POST /devices/{device_id}/alternatives/{alternative_id}/move": {"body": {"direction": "down"}},
    "POST /devices/{device_id}/alternatives/{alternative_id}/remove": {"body": None},
    # B2b-2 part 5. A real PNG, so a refusal cannot be about the content.
    "POST /devices/{device_id}/image": {
        "files": {"file": ("photo.png", _TINY_PNG, "image/png")}
    },
    "POST /devices/{device_id}/image/remove": {"body": None},
    # L1. B's location: a lookup by id alone would find it, and a 200 on
    # `/archive` would be A archiving B's studio. The parse endpoint reads
    # no row and still takes a company context.
    "GET /locations": {"body": None},
    "POST /locations": {"body": {"name": "Stolen studio"}},
    "POST /locations/coordinates": {"body": {"text": "48.2082, 16.3738"}},
    "POST /locations/resolve-link": {"body": {"url": "https://www.google.com/maps/@48.2082,16.3738,15z"}},
    "GET /locations/{location_id}": {"body": None},
    "PATCH /locations/{location_id}": {"body": {"notes": "Stolen"}},
    "GET /locations/{location_id}/usage": {"body": None},
    "POST /locations/{location_id}/verify": {"body": {}},
    "POST /locations/{location_id}/archive": {"body": None},
    "POST /locations/{location_id}/restore": {"body": None},
    # D1. B's theme, layout and image: a lookup by id alone would find each,
    # and a 200 on `/default`, `/archive` or `/remove` would be A changing
    # B's paper. The catalog, the check and the preview read no row of B's
    # by path and still take a company context; naming B's theme or image
    # in a preview BODY is in test_documents_api.py.
    "GET /documents/catalog": {"body": None},
    "GET /documents/themes": {"body": None},
    "POST /documents/themes": {"body": {"name": "Stolen theme"}},
    "GET /documents/themes/{theme_id}": {"body": None},
    "PATCH /documents/themes/{theme_id}": {"body": {"name": "Stolen"}},
    "POST /documents/themes/{theme_id}/duplicate": {"body": {}},
    "POST /documents/themes/{theme_id}/default": {"body": None},
    "POST /documents/themes/{theme_id}/archive": {"body": None},
    "POST /documents/themes/{theme_id}/restore": {"body": None},
    "POST /documents/themes/{theme_id}/favourite": {"body": {"doc_type": "quote"}},
    "POST /documents/theme-favourites/clear": {"body": {"doc_type": "quote"}},
    "GET /documents/layouts": {"body": None},
    "POST /documents/layouts": {"body": {"name": "Stolen sheet", "rows": []}},
    "POST /documents/layouts/check": {"body": {"rows": []}},
    "GET /documents/layouts/{layout_id}": {"body": None},
    "PATCH /documents/layouts/{layout_id}": {"body": {"name": "Stolen"}},
    "POST /documents/layouts/{layout_id}/duplicate": {"body": {}},
    "POST /documents/layouts/{layout_id}/archive": {"body": None},
    "POST /documents/layouts/{layout_id}/restore": {"body": None},
    "GET /documents/letter/catalog": {"body": None},
    "GET /documents/letter/layouts": {"body": None},
    "POST /documents/letter/layouts": {"body": {"name": "Stolen letter"}},
    "GET /documents/letter/layouts/{letter_id}": {"body": None},
    "PATCH /documents/letter/layouts/{letter_id}": {"body": {"name": "Stolen"}},
    "POST /documents/letter/layouts/{letter_id}/duplicate": {"body": {}},
    "POST /documents/letter/layouts/{letter_id}/archive": {"body": None},
    "POST /documents/letter/layouts/{letter_id}/restore": {"body": None},
    "POST /documents/letter/layouts/{letter_id}/use": {"body": {"doc_type": "quote"}},
    "GET /documents/letter/assignments": {"body": None},
    "POST /documents/letter/assignments/standard": {"body": {"doc_type": "quote"}},
    "POST /documents/letter/preview": {"body": {}},
    "POST /documents/letter/preview/pdf": {"body": {}},
    "GET /documents/mail/catalog": {"body": None},
    "GET /documents/mail/layouts": {"body": None},
    "POST /documents/mail/layouts": {"body": {"name": "Stolen mail"}},
    "GET /documents/mail/layouts/{mail_id}": {"body": None},
    "PATCH /documents/mail/layouts/{mail_id}": {"body": {"name": "Stolen"}},
    "POST /documents/mail/layouts/{mail_id}/duplicate": {"body": {}},
    "POST /documents/mail/layouts/{mail_id}/archive": {"body": None},
    "POST /documents/mail/layouts/{mail_id}/restore": {"body": None},
    "POST /documents/mail/layouts/{mail_id}/use": {"body": {"doc_type": "quote"}},
    "GET /documents/mail/assignments": {"body": None},
    "POST /documents/mail/assignments/standard": {"body": {"doc_type": "quote"}},
    "POST /documents/mail/preview": {"body": {}},
    "GET /documents/assets": {"body": None},
    # Not `_TINY_PNG`: its data stream is broken (Pillow refuses to decode
    # it), which the device case never noticed because it always expects
    # 404. This one is a LEGITIMATE upload for the second test and must be a
    # picture that decodes.
    "POST /documents/assets": {"files": {"file": ("logo.png", _decodable_png(), "image/png")}},
    "POST /documents/assets/{asset_id}/remove": {"body": None},
    "POST /documents/preview": {"body": {"rows": []}},
    "POST /documents/preview/pdf": {"body": {"rows": []}},
    # C1. B's call sheet and its revision 1: every route reaches the sheet by
    # id, so a lookup without the company would find it, and a 200 on
    # `/release` or `/mark-sent` would be A printing or logging B's paper.
    # The create names B's strip in the BODY under B's project.
    "GET /projects/{project_id}/call-sheets": {"body": None},
    "POST /projects/{project_id}/call-sheets": {"body": {}, "body_rows": {"block_id": "block_in_b"}},
    "GET /call-sheets/{sheet_id}": {"body": None},
    "PATCH /call-sheets/{sheet_id}": {"body": {"name": "Stolen"}},
    "PUT /call-sheets/{sheet_id}/rows": {"body": {"rows": []}},
    "POST /call-sheets/{sheet_id}/duplicate": {"body": {}},
    "POST /call-sheets/{sheet_id}/archive": {"body": None},
    "POST /call-sheets/{sheet_id}/discard": {"body": None},
    "POST /call-sheets/{sheet_id}/restore": {"body": None},
    "POST /call-sheets/{sheet_id}/overrides": {"body": {"block_id": "crew", "key": "x", "field": "call", "value": "08:00"}},
    "POST /call-sheets/{sheet_id}/overrides/reset": {"body": {"block_id": "crew", "key": "x"}},
    "POST /call-sheets/{sheet_id}/hide": {"body": {"block_id": "crew", "key": "x", "what": "row", "hidden": True}},
    "GET /call-sheets/{sheet_id}/resolved": {"body": None},
    "POST /call-sheets/{sheet_id}/preview": {"body": {}},
    "POST /call-sheets/{sheet_id}/preview/pdf": {"body": {}},
    "GET /call-sheets/{sheet_id}/changes": {"body": None},
    "POST /call-sheets/{sheet_id}/release": {"body": {}},
    "GET /call-sheets/{sheet_id}/revisions": {"body": None},
    "GET /call-sheets/{sheet_id}/revisions/{number}": {"body": None},
    "GET /call-sheets/{sheet_id}/revisions/{number}/pdf": {"body": None},
    "POST /call-sheets/{sheet_id}/revisions/{number}/mark-sent": {"body": {"via": "print", "recipients": "Stolen"}},
    "GET /call-sheets/{sheet_id}/revisions/{number}/email-draft": {"body": None},
    "POST /call-sheets/{sheet_id}/revisions/{number}/send-email": {"body": {"to": ["stolen@example.com"], "subject": "s", "body": "b"}},
    "GET /call-sheets/{sheet_id}/events": {"body": None},
    # C2: weather on call sheets.
    "POST /call-sheets/{sheet_id}/weather/refresh": {"body": None},
    "GET /projects/{project_id}/weather-settings": {"body": None},
    "PUT /projects/{project_id}/weather-settings": {"body": {"settings": {"detail": "day", "show": ["sky"], "outlook_days": 0}}},
    # CL1: approving a revision lets it mail itself to the crew; B's sheet must not be approvable, previewed or stopped by A.
    "GET /call-sheets/{sheet_id}/revisions/{number}/approve/preview": {"body": None},
    "POST /call-sheets/{sheet_id}/revisions/{number}/approve": {"body": {"send": "none"}},
    "POST /call-sheets/{sheet_id}/revisions/{number}/approve/stop": {"body": None},
    # Q1: quotes. `POST /quotes` names B's budget and customer in the BODY:
    # A must not quote B's budget, so it is a "must 404" case although its
    # path has no placeholder (`_targets_another_companys_row`).
    "GET /quotes": {"body": None},
    "POST /quotes": {"body": {}, "body_rows": {"budget_id": "budget_in_b", "party_id": "party_in_b"}},
    "GET /projects/{project_id}/quote-options": {"body": None, "query_rows": {"party_id": "party_in_b"}},
    "GET /quotes/{quote_id}": {"body": None},
    "PATCH /quotes/{quote_id}": {"body": {"title": "Stolen"}},
    "POST /quotes/{quote_id}/lines": {"body": {"name": "Stolen", "unit_price": "1"}},
    "PATCH /quotes/{quote_id}/lines/{line_id}": {"body": {"name": "Stolen"}},
    "POST /quotes/{quote_id}/lines/{line_id}/remove": {"body": {}},
    "PATCH /quotes/{quote_id}/groups/{group_id}": {"body": {"title": "Stolen"}},
    "POST /quotes/{quote_id}/adjustments": {"body": {"label": "Stolen", "type": "discount", "mode": "percent", "value": "5"}},
    "PATCH /quotes/{quote_id}/adjustments/{adjustment_id}": {"body": {"label": "Stolen"}},
    "POST /quotes/{quote_id}/adjustments/{adjustment_id}/remove": {"body": {}},
    "GET /quotes/{quote_id}/refresh-check": {"body": None},
    "POST /quotes/{quote_id}/refresh": {"body": {"confirm": True}},
    "GET /quotes/{quote_id}/preview": {"body": None},
    "GET /quotes/{quote_id}/draft.pdf": {"body": None},
    "GET /quotes/{quote_id}/finalize-check": {"body": None},
    "POST /quotes/{quote_id}/finalize": {"body": {}},
    "GET /quotes/{quote_id}/pdf": {"body": None},
    "POST /quotes/{quote_id}/mark-sent": {"body": {"note": "Stolen"}},
    # Q3: emailing a quote. Another company's quote is a 404 on both.
    "GET /quotes/{quote_id}/email-draft": {"body": None},
    "POST /quotes/{quote_id}/send-email": {"body": {"to": ["stolen@example.com"], "subject": "Stolen", "body": "Stolen"}},
    "POST /quotes/{quote_id}/accept": {"body": {}},
    "POST /quotes/{quote_id}/decline": {"body": {}},
    "POST /quotes/{quote_id}/withdraw": {"body": {"reason": "Stolen"}},
    "POST /quotes/{quote_id}/new-version": {"body": {}},
    "POST /quotes/{quote_id}/revise": {"body": {"reason": "Stolen"}},
    "POST /quotes/{quote_id}/discard": {"body": {}},
    # Q2: groups, removing, moving, picking, a budget from a quote; and the
    # New quote dialog's options when there is no project.
    "GET /quote-options": {"body": None, "query_rows": {"party_id": "party_in_b"}},
    "GET /quotes/{quote_id}/pick-options": {"body": None},
    "POST /quotes/{quote_id}/lines/pick": {"body": {"picks": [{"source": "item", "id": "00000000-0000-4000-8000-000000000001"}]}},
    "POST /quotes/{quote_id}/groups": {"body": {"title": "Stolen"}},
    "POST /quotes/{quote_id}/groups/{group_id}/remove": {"body": {"lines": "with_lines"}},
    "POST /quotes/{quote_id}/move": {"body": {"kind": "line", "id": "00000000-0000-4000-8000-000000000001", "index": 0}},
    "POST /quotes/{quote_id}/create-budget": {"body": {}},
    # I1: invoices and credit notes. One router builds both prefixes, so one
    # case list does: `_document_cases` writes the bodies once. `{doc_id}` is
    # B's invoice on `/invoices` and B's credit note on `/credit-notes` (see
    # `_send`); an invoice's id on the credit-note route would also answer 404,
    # but for the wrong reason, which is the silent failure this file exists
    # to prevent.
    "POST /quotes/{quote_id}/invoice": {"body": {}},
    **_document_cases("/invoices"),
    **_document_cases("/credit-notes"),
    "POST /invoices": {"body": {}, "body_rows": {"party_id": "party_in_b"}},
    "POST /invoices/{doc_id}/copy": {"body": {}},
    # P3b: Section B of a final invoice.
    "POST /invoices/{doc_id}/additions": {"body": {}},
    # D276: payment reminders. The two settings routes and the list name no row; the
    # draft and the send name B's invoice.
    "GET /dunning/overdue": {"body": None},
    "GET /invoices/{doc_id}/reminder-letter": {"body": None, "query": {"level": 1}},
    "POST /invoices/{doc_id}/reminder-letter/preview": {"body": {"level": 1, "pay_by": "2030-01-01"}},
    "GET /dunning/notices/{notice_id}/letter": {"body": None},
    "GET /invoices/{doc_id}/overtime-sheets": {"body": None},
    "GET /parties/{party_id}/letters": {"body": None},
    "POST /parties/{party_id}/letters": {"body": {"language": "de", "document_date": "2030-01-01", "subject": "s", "body": "b"}},
    "POST /parties/{party_id}/letters/preview": {"body": {"language": "de", "document_date": "2030-01-01", "subject": "s", "body": "b"}},
    "GET /letters/{letter_id}/pdf": {"body": None},
    "GET /letters/{letter_id}/email-draft": {"body": None},
    "POST /letters/{letter_id}/send-email": {"body": {"to": ["a@example.com"], "subject": "s", "body": "b"}},
    "GET /order-confirmations/{confirmation_id}/email-draft": {"body": None},
    "POST /order-confirmations/{confirmation_id}/send-email": {"body": {"to": ["a@example.com"], "subject": "s", "body": "b"}},
    "GET /delivery-notes/{delivery_note_id}/email-draft": {"body": None},
    "POST /delivery-notes/{delivery_note_id}/send-email": {"body": {"to": ["a@example.com"], "subject": "s", "body": "b"}},
    "GET /projects/{project_id}/equipment-list/emails": {"body": None},
    "GET /projects/{project_id}/equipment-list/email-draft": {"body": None},
    "POST /projects/{project_id}/equipment-list/send-email": {"body": {"to": ["a@example.com"], "subject": "s", "body": "b"}},
    "DELETE /letters/{letter_id}": {"body": None},
    # D284: deliverables and review rounds. B's project and B's deliverable.
    "GET /projects/{project_id}/deliverables": {"body": None},
    "POST /projects/{project_id}/deliverables": {"body": {"name": "Stolen"}},
    "PATCH /deliverables/{deliverable_id}": {"body": {"name": "Stolen"}},
    "POST /deliverables/{deliverable_id}/rounds": {"body": {"sent_on": "2030-01-01"}},
    "POST /deliverables/{deliverable_id}/rounds/{number}/close": {"body": {"outcome": "approved", "closed_on": "2030-01-02"}},
    "POST /deliverables/{deliverable_id}/delivered": {"body": {"delivered_on": "2030-01-02"}},
    # PO1: purchase orders. B's project, B's budget and B's order; A's own supplier is not B's.
    "GET /projects/{project_id}/purchase-orders": {"body": None},
    "GET /projects/{project_id}/purchase-order-texts": {"body": None, "query_rows": {"party_id": "party_in_b"}},
    "POST /projects/{project_id}/purchase-orders": {
        "body": {"budget_id": "00000000-0000-4000-8000-000000000001", "party_id": "00000000-0000-4000-8000-000000000002"},
        "body_rows": {"budget_id": "budget_in_b", "party_id": "party_in_b"},
    },
    "GET /projects/{project_id}/equipment-list": {"body": None},
    "GET /projects/{project_id}/delivery-note-draft": {"body": None},
    "GET /projects/{project_id}/delivery-notes": {"body": None},
    "POST /projects/{project_id}/delivery-notes": {
        "body": {"document_date": "2030-01-01", "lines": [{"name": "x", "quantity": "1"}]},
        "body_rows": {"party_id": "party_in_b"},
    },
    "POST /projects/{project_id}/delivery-notes/preview": {
        "body": {"document_date": "2030-01-01", "lines": [{"name": "x", "quantity": "1"}]},
        "body_rows": {"party_id": "party_in_b"},
    },
    "GET /delivery-notes/{delivery_note_id}/pdf": {"body": None},
    "POST /delivery-notes/{delivery_note_id}/cancel": {"body": {"reason": "Stolen"}},
    "GET /quotes/{quote_id}/order-confirmations": {"body": None},
    "POST /quotes/{quote_id}/order-confirmations": {"body": {"document_date": "2030-01-01"}},
    "POST /quotes/{quote_id}/order-confirmations/preview": {"body": {"document_date": "2030-01-01"}},
    "GET /order-confirmations/{confirmation_id}/pdf": {"body": None},
    "POST /order-confirmations/{confirmation_id}/cancel": {"body": {"reason": "Stolen"}},
    "GET /purchase-orders/{order_id}": {"body": None},
    "GET /purchase-orders/{order_id}/pdf": {"body": None},
    "GET /purchase-orders/{order_id}/email-draft": {"body": None},
    "POST /purchase-orders/{order_id}/send-email": {"body": {"to": ["a@b.example"], "subject": "x", "body": "y"}},
    "PUT /purchase-orders/{order_id}": {
        "body": {"party_id": "00000000-0000-4000-8000-000000000002", "order_date": "2030-01-02", "lines": []},
        "body_rows": {"party_id": "party_in_b"},
    },
    "POST /purchase-orders/{order_id}/issue": {"body": {}},
    "POST /purchase-orders/{order_id}/cancel": {"body": {"reason": "Stolen"}},
    # N1: notes and mentions. B's project and B's note.
    "GET /projects/{project_id}/notes": {"body": None},
    "GET /projects/{project_id}/notes/people": {"body": None},
    "POST /projects/{project_id}/notes": {"body": {"body": "Stolen"}},
    "PATCH /projects/{project_id}/notes/{note_id}": {"body": {"body": "Stolen"}},
    "POST /projects/{project_id}/notes/{note_id}/remove": {"body": None},
    # V1: the document vault. B's project, B's folder and B's document. `GET /vault/folders`,
    # `/vault/kinds`, `/vault/people`, `/vault/trash` and `/vault/search` name no row: they list the
    # caller's own, and A sees none of B's (asserted in test_vault.py).
    # RC1: receipts. `GET /receipts` and `POST /receipts` name no row of B's: A lists and adds its own (B's project in
    # the body is refused, asserted in test_receipts.py); everything with an id names B's receipt.
    "GET /receipts": {"body": None},
    "POST /receipts": {"files": {"file": ("a.pdf", b"%PDF-1.4\n")}, "data": {"amount": "1.00", "paid_by": "cash"}},
    "GET /receipts/{receipt_id}": {"body": None},
    "GET /receipts/{receipt_id}/link": {"body": None},
    "PATCH /receipts/{receipt_id}": {"body": {"note": "Stolen"}},
    "DELETE /receipts/{receipt_id}": {"body": None},
    "POST /receipts/{receipt_id}/book": {
        "body": {"budget_id": str(uuid.uuid4()), "section_id": str(uuid.uuid4()), "amount": "1.00", "incurred_on": "2026-01-01"},
    },
    "POST /receipts/{receipt_id}/attach": {"body": {"budget_id": str(uuid.uuid4()), "actual_id": str(uuid.uuid4())}},
    "POST /receipts/{receipt_id}/done": {"body": None},
    "POST /receipts/{receipt_id}/reopen": {"body": None},
    "GET /receipts/{receipt_id}/vat": {"body": None},
    "POST /receipts/{receipt_id}/paid-back": {"body": {"paid_back": True}},
    "GET /vault/folders": {"body": None},
    "POST /vault/open": {"body": None},
    # V4a: says whether the virus scanner is on and answering. It reads no company data at all (settings and a socket).
    "GET /vault/scanner": NO_COMPANY_CONTEXT,
    "GET /vault/kinds": {"body": None},
    "GET /vault/people": {"body": None},
    "GET /vault/trash": {"body": None},
    "GET /vault/search": {"body": None, "query": {"q": "secret"}},
    "GET /projects/{project_id}/vault": {"body": None},
    "POST /projects/{project_id}/vault/open": {"body": None},
    "GET /vault/folders/{folder_id}": {"body": None},
    "PATCH /vault/folders/{folder_id}": {"body": {"name": "Stolen"}},
    "DELETE /vault/folders/{folder_id}": {"body": None},
    "PUT /vault/folders/{folder_id}/access": {"body": {"restricted": True, "entries": []}},
    "POST /vault/folders": {"body": {"name": "Stolen"}, "body_rows": {"parent_id": "vault_folder_in_b"}},
    "POST /vault/folders/{folder_id}/files": {"files": {"file": ("a.pdf", b"%PDF-1.4\n")}, "data": {"kind": "other"}},
    "GET /vault/files/{file_id}": {"body": None},
    "PATCH /vault/files/{file_id}": {"body": {"notes": "Stolen"}},
    "DELETE /vault/files/{file_id}": {"body": None},
    "POST /vault/files/{file_id}/restore": {"body": None},
    "POST /vault/files/{file_id}/versions": {"files": {"file": ("a.pdf", b"%PDF-1.4\n")}},
    "PATCH /vault/files/{file_id}/versions/{version_no}": {"body": {"note": "Stolen"}},
    "GET /vault/files/{file_id}/link": {"body": None},
    "GET /vault/files/{file_id}/email-draft": {"body": None},
    "POST /vault/files/{file_id}/send-email": {"body": {"to": ["a@example.com"], "subject": "Stolen", "body": "Stolen"}},
    # V2: the kinds. B has its own, with ids A cannot name.
    "POST /vault/kinds": {"body": {"name": "Crew visa"}},
    "PATCH /vault/kinds/{kind_id}": {"body": {"has_expiry": False}},
    "DELETE /vault/kinds/{kind_id}": {"body": None},
    # N2: tasks and the daily reminder. B's project and B's task. `/tasks/mine`
    # names no row: it is the caller's own tasks, and A has none of B's.
    "GET /projects/{project_id}/tasks": {"body": None},
    "GET /projects/{project_id}/tasks/people": {"body": None},
    "POST /projects/{project_id}/tasks": {"body": {"title": "Stolen"}},
    "POST /projects/{project_id}/tasks/starter": {"body": None},
    "PATCH /projects/{project_id}/tasks/{task_id}": {"body": {"title": "Stolen"}},
    "POST /projects/{project_id}/tasks/{task_id}/done": {"body": None},
    "POST /projects/{project_id}/tasks/{task_id}/reopen": {"body": None},
    "POST /projects/{project_id}/tasks/{task_id}/remove": {"body": None},
    "GET /tasks/mine": {"body": None},
    # PL2: the same tasks by their own id, for projects and for none.
    "GET /tasks": {"body": None},
    "GET /tasks/people": {"body": None},
    "POST /tasks": {"body": {"title": "Stolen"}},
    "PATCH /tasks/{task_id}": {"body": {"title": "Stolen"}},
    "POST /tasks/{task_id}/done": {"body": None},
    "POST /tasks/{task_id}/reopen": {"body": None},
    "POST /tasks/{task_id}/remove": {"body": None},
    # PL1: what the planner offers and shows. Neither names a row.
    "GET /planner": {"body": None},
    # PL4: B's company entry, and nobody of B's on an entry of A's own.
    "GET /planner/entries/options": {"body": None},
    "GET /planner/entries/{company_entry_id}": {"body": None},
    "POST /planner/entries": {
        "body": {"title": "Stolen", "start_date": "2026-06-01", "end_date": "2026-06-01"},
    },
    "PATCH /planner/entries/{company_entry_id}": {
        "body": {"title": "Stolen", "start_date": "2026-06-01", "end_date": "2026-06-01"},
    },
    "POST /planner/entries/{company_entry_id}/move": {"body": {"days": 1}},
    "POST /planner/entries/{company_entry_id}/remove": {"body": None},
    "GET /planner/events": {"body": None, "query": {"start": "2026-06-01", "end": "2026-06-30"}},
    "GET /company/task-reminders": {"body": None},
    "PUT /company/task-reminders": {"body": {"time": "07:00:00", "lead_days": 1}},
    "GET /projects/{project_id}/task-reminders": {"body": None},
    "PUT /projects/{project_id}/task-reminders": {"body": {"lead_days": 3}},
    # D277: recurring invoices. The list names no row; a schedule and an invoice are B's.
    "GET /recurring-invoices": {"body": None},
    "POST /invoices/{doc_id}/recurring": {"body": {"every_months": 1, "first_run": "2030-01-01"}},
    "PATCH /recurring-invoices/{schedule_id}": {"body": {"every_months": 1, "next_run": "2030-01-01", "end_date": None, "is_active": True}},
    "GET /dunning/settings": {"body": None},
    "PUT /dunning/settings": {"body": {"level1_days": 1, "level2_days": 2, "level3_days": 3, "interest_rate": None}},
    "GET /invoices/{doc_id}/reminder-draft": {"body": None, "query": {"level": 1}},
    "POST /invoices/{doc_id}/send-reminder": {"body": {"level": 1, "to": ["stolen@example.com"], "subject": "s", "body": "b"}},
    # P3: billing plans hang off B's quote; `{item_id}` is only a well-formed id here.
    "GET /quotes/{quote_id}/billing-plan": {"body": None},
    "PUT /quotes/{quote_id}/billing-plan": {"body": {"items": [
        {"kind": "advance", "label": "Stolen", "percent": "50", "trigger": "manual"},
        {"kind": "final", "label": "Stolen", "trigger": "manual"},
    ]}},
    "PATCH /quotes/{quote_id}/billing-plan/items/{item_id}": {"body": {"label": "Stolen"}},
    "POST /quotes/{quote_id}/billing-plan/remove": {"body": {}},
    "POST /quotes/{quote_id}/billing-plan/split-by-stop": {"body": {"items": []}},
    "POST /quotes/{quote_id}/billing-plan/items/{item_id}/invoice": {"body": {}},
    "POST /invoices/{doc_id}/credit-note": {"body": {"reason": "Stolen"}},
    "POST /invoices/{doc_id}/payments": {"body": {"paid_on": "2026-12-01", "amount": "1.00"}},
    "POST /invoices/{doc_id}/payments/{payment_id}/void": {"body": {"reason": "Stolen"}},
    # Company-level texts: no row id, the header is the whole boundary.
    "GET /company/document-texts": {"body": None},
    "PUT /company/document-texts/{document_type}/{language}/{kind}": {"body": {"body": "Stolen"}},
    "POST /company/document-texts/preview": {"body": {"language": "de", "body": "Hallo {customer_name}"}},
    # DD2j: several saved texts per box. Changing and deleting name B's text; a
    # draft's list of texts names B's document.
    "POST /company/document-texts": {
        "body": {"document_type": "quote", "language": "de", "kind": "intro", "name": "Stolen", "body": "Stolen"}
    },
    "PATCH /company/document-texts/{text_id}": {"body": {"body": "Stolen"}},
    "DELETE /company/document-texts/{text_id}": {"body": None},
    "GET /quotes/{quote_id}/text-options": {"body": None},
    # Pure arithmetic, no stored row — and still a company endpoint.
    "POST /calc/preview": {
        "body": {
            "document": {
                "children": [{"id": "l1", "unit_price": "100.00", "quantity": "2"}]
            }
        }
    },
}

#: Placeholder -> the key in the `two_companies` fixture holding a row that
#: belongs to company B.
OTHER_COMPANY_ROWS = {
    "{membership_id}": "membership_in_b",
    "{bank_account_id}": "bank_account_in_b",
    "{series_id}": "series_in_b",
    "{project_id}": "project_in_b",
    "{day_id}": "day_in_b",
    "{block_id}": "block_in_b",
    "{stop_id}": "stop_in_b",
    "{budget_id}": "budget_in_b",
    "{section_id}": "section_in_b",
    "{line_id}": "line_in_b",
    "{global_id}": "global_in_b",
    "{adjustment_id}": "adjustment_in_b",
    "{tax_code_id}": "tax_code_in_b",
    "{tax_class_id}": "tax_class_in_b",
    "{party_id}": "party_in_b",
    "{tax_id_id}": "tax_id_in_b",
    "{check_id}": "check_in_b",
    "{item_id}": "item_in_b",
    "{category_id}": "category_in_b",
    "{unit_id}": "unit_in_b",
    "{group_id}": "group_in_b",
    "{commitment_id}": "commitment_in_b",
    "{actual_id}": "actual_in_b",
    "{device_id}": "device_in_b",
    "{device_unit_id}": "device_unit_in_b",
    "{association_id}": "association_in_b",
    "{alternative_id}": "alternative_in_b",
    "{role_id}": "crew_role_in_b",
    "{assignment_id}": "crew_assignment_in_b",
    "{unavailability_id}": "unavailability_in_b",
    "{booking_id}": "gear_booking_in_b",
    "{user_id}": "user_in_b",
    "{location_id}": "location_in_b",
    "{stay_id}": "stay_in_b",
    "{table_booking_id}": "booking_in_b",
    "{attachment_id}": "attachment_in_b",
    "{theme_id}": "theme_in_b",
    "{layout_id}": "layout_in_b",
    "{letter_id}": "letter_layout_in_b",
    "{mail_id}": "mail_layout_in_b",
    "{asset_id}": "asset_in_b",
    "{sheet_id}": "call_sheet_in_b",
    "{quote_id}": "quote_in_b",
    "{text_id}": "text_in_b",
    # I1: B's invoice (and, for `/credit-notes`, B's credit note: `_send`
    # swaps it in) and a payment recorded on B's invoice.
    "{doc_id}": "invoice_in_b",
    "{payment_id}": "payment_in_b",
    "{schedule_id}": "recurring_in_b",
    "{deliverable_id}": "deliverable_in_b",
    "{order_id}": "purchase_order_in_b",
    "{delivery_note_id}": "delivery_note_in_b",
    "{confirmation_id}": "confirmation_in_b",
    "{notice_id}": "notice_in_b",
    "{letter_id}": "letter_in_b",
    "{note_id}": "note_in_b",
    "{folder_id}": "vault_folder_in_b",
    "{receipt_id}": "receipt_in_b",
    "{file_id}": "vault_file_in_b",
    "{kind_id}": "vault_kind_in_b",
    # Not a row id: B's document has a version 1, so the number names a real version.
    "{version_no}": "vault_version_number_in_b",
    "{task_id}": "task_in_b",
    "{company_entry_id}": "company_entry_in_b",
    "{year_plan_entry_id}": "year_plan_entry_in_b",
    "{entry_id}": "time_entry_in_b",
    "{overtime_sheet_id}": "overtime_sheet_in_b",
    "{sheet_line_id}": "overtime_sheet_line_in_b",
    "{connection_id}": "connection_in_b",
    # Not a row id: a revision NUMBER. B's sheet has a revision 1, so the
    # number names a real revision — of a sheet A must not reach.
    "{number}": "revision_number_in_b",
}


def _scoped_operations() -> list[str]:
    from apps.api.main import app

    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    found = []
    for path, operations in schema["paths"].items():
        if not _is_company_scoped(path):
            continue
        for method in operations:
            found.append(f"{method.upper()} {path}")
    return sorted(found)


@pytest.fixture(autouse=True)
def _no_calendar_server_is_called(monkeypatch):
    """CAL2b's connect routes ask a calendar server on the network. This file is about
    companies, not CalDAV (that is `test_caldav_connect.py`, against a real server): the
    two calls to the server are answered here so the owner's legitimate request can succeed."""
    from apps.api.routers import calendar_connections
    from apps.api.services import caldav_client, caldav_discovery

    monkeypatch.setattr(
        calendar_connections.caldav_discovery, "discover",
        lambda *a, **k: [caldav_discovery.Found("Work", "https://cal.example/dav/me/work/")],
    )
    monkeypatch.setattr(caldav_client.CalDavClient, "check", lambda self, url: None)


@pytest.fixture(autouse=True)
def _a_google_client_is_set_up(monkeypatch):
    """CAL2's "connect Google" answers 409 on a server with no Google client; the
    owner's legitimate request here needs the client to exist."""
    from apps.api.config import settings

    monkeypatch.setattr(settings, "google_oauth_client_id", "id.example")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "secret")


def test_every_company_endpoint_has_an_isolation_case(client):
    """The guard that keeps this file honest.

    Without it, the parametrised tests below would keep passing while a new
    unscoped endpoint sat beside them untested — which is the failure mode
    that makes a security suite worse than none, because it reads as coverage.
    """
    operations = set(_scoped_operations())
    missing = sorted(operations - set(CASES))
    stale = sorted(set(CASES) - operations)

    assert not missing, (
        f"company endpoints with no isolation case: {missing}. Add one to "
        f"CASES in this file — or, if it genuinely has no company context, "
        f"mark it NO_COMPANY_CONTEXT and say why."
    )
    assert not stale, f"CASES names operations that no longer exist: {stale}"


def test_the_case_list_is_not_empty(client):
    """A filter that matched nothing would make the file above pass silently."""
    assert len(_scoped_operations()) >= 10


#: Only the operations that DO take a company context get the two checks.

_SCOPED_CASES = sorted(
    name for name, case in CASES.items() if case is not NO_COMPANY_CONTEXT
)


@pytest.fixture
def two_companies(pg_db):
    """Ada is an owner of A and nothing else. Bo owns B.

    Ada is deliberately an OWNER of her own company — the most privileged
    company role there is — so that every 404 below is about the company
    boundary and not about a permission she happens to lack.
    """
    make_superadmin(pg_db)
    ada = make_user(pg_db, "ada@example.com")
    bo = make_user(pg_db, "bo@example.com")
    company_a = make_company(pg_db, "Company A")
    company_b = make_company(pg_db, "Company B")
    grant(pg_db, company_a, ada, CompanyRole.owner)
    bo_in_b = grant(pg_db, company_b, bo, CompanyRole.owner)
    # A row of B's that is NOT a membership, so the scoped lookups in the
    # bank-accounts router are exercised against a real neighbour rather than
    # against an id that names nothing.
    # A's own number series, seeded: `POST /projects` has no placeholder in
    # its path, so the test below sends it as a LEGITIMATE request and
    # expects it to succeed — and a company with no `project` series answers
    # 409 with a sentence, which would read here as an isolation failure.
    number_series.seed_number_series(pg_db, company_id=company_a.id)
    pg_db.commit()
    bank_in_b = make_bank_account(pg_db, company_b, iban="AT61 1904 3002 3457 3201")
    # And a number series of B's, for the same reason: `/company/number-series/
    # {series_id}` looked up without a `company_id` filter FINDS this row, and
    # answering anything but 404 for it confirms it exists.
    series_in_b = make_number_series(pg_db, company_b, document_type="invoice")
    # And a tax code of B's: `PATCH /company/tax/codes/{id}` looked up without
    # a `company_id` filter would find it and rename it.
    tax_code_in_b = make_tax_code(pg_db, company_b, code="AT-20")
    tax_class_in_b = make_tax_class(pg_db, company_b, code=tax_code_in_b)
    # And a party of B's: every `/parties/{id}` endpoint looked up without a
    # `company_id` filter would FIND it, and answering anything but 404
    # confirms it exists.
    party_in_b = make_party(pg_db, company_b, name="Their customer")
    # And one of their tax identifiers, plus a check of it. Same reasoning
    # one level down: `/tax-ids/{id}` looked up without a company filter
    # would find B's row, and so would the check history under it.
    tax_id_in_b = make_party_tax_id(
        pg_db,
        company_b,
        party_in_b,
        kind="vat",
        value="DE111111111",
        country="DE",
        is_primary=True,
    )
    # And the catalog rows A1 added: an item, a category, a unit and a factor
    # group, all B's. Every `/catalog/...{id}` endpoint looked up without a
    # company filter would FIND them.
    unit_in_b = make_unit(pg_db, company_b)
    category_in_b = make_item_category(pg_db, company_b)
    group_in_b = make_rental_factor_group(pg_db, company_b)
    item_in_b = make_item(
        pg_db, company_b, category=category_in_b, unit=unit_in_b
    )
    # And A2's: a project of B's and one of its production days. A handler
    # that looked either up by id alone would find them, and `POST
    # .../days/{id}/remove` answering 200 would be A taking a day out of B's
    # shooting schedule.
    project_in_b = make_project(pg_db, company_b, client=party_in_b)
    day_in_b = make_project_day(pg_db, company_b, project_in_b)
    block_in_b = make_project_block(pg_db, company_b, project_in_b)
    stop_in_b = make_project_stop(pg_db, company_b, project_in_b)
    # And a budget of B's with one of everything in it, so each
    # `/budgets/...{id}` lookup has a real neighbour to find rather than an
    # id that names nothing.
    budget_in_b = make_budget(pg_db, company_b, project_in_b)
    section_in_b = make_budget_section(pg_db, company_b, budget_in_b)
    line_in_b = make_budget_line(pg_db, company_b, section_in_b)
    global_in_b = make_budget_global(pg_db, company_b, budget_in_b)
    adjustment_in_b = make_budget_adjustment(pg_db, company_b, budget_in_b)
    # And B1's: a commitment of B's and an actual settling it.
    commitment_in_b = make_budget_commitment(
        pg_db, company_b, budget_in_b, section_in_b, line=line_in_b
    )
    actual_in_b = make_budget_actual(
        pg_db, company_b, budget_in_b, section_in_b, commitment=commitment_in_b
    )
    # B2b: a device of B's and one of its units.
    device_in_b = make_device(pg_db, company_b)
    device_unit_in_b = make_device_unit(pg_db, company_b, device_in_b)
    # B2b-2: a second device of B's, which B's camera depends on.
    second_device_in_b = make_device(pg_db, company_b, name="Their battery")
    association_in_b = make_device_association(pg_db, company_b, device_in_b, second_device_in_b)
    alternative_in_b = make_device_alternative(pg_db, company_b, device_in_b, second_device_in_b)
    # R1: a labor item of B's and a role on B's party.
    labor_item_in_b = make_item(pg_db, company_b, sku="L-GAF", name_de="Gaffer", kind="labor")
    crew_role_in_b = make_crew_role(pg_db, company_b, party_in_b, labor_item_in_b, own_day_rate="400.00")
    # B2c-1: B's person on B's strip, and a period B's person is away.
    crew_assignment_in_b = make_crew_assignment(
        pg_db, company_b, project_in_b, block_in_b, party_in_b, dates=[block_in_b.start_date]
    )
    unavailability_in_b = make_crew_unavailability(
        pg_db, company_b, party_in_b, block_in_b.start_date, block_in_b.start_date
    )
    # B2c-2: B's camera booked on B's strip.
    gear_booking_in_b = make_gear_booking(
        pg_db, company_b, project_in_b, block_in_b, device_in_b, dates=[block_in_b.start_date]
    )
    check_in_b = PartyVatCheck(
        company_id=company_b.id,
        party_id=party_in_b.id,
        tax_id_id=tax_id_in_b.id,
        vat_id="DE111111111",
        country="DE",
        kind="vat",
        provider="vies",
        status="valid",
        response={},
    )
    pg_db.add(check_in_b)
    # R2: Bo is linked to a crew contact of B's, carrying B's role with a
    # self-reported twin; Ada to one of A's, so her own `/me` routes are
    # legitimate requests here.
    bo_contact_in_b = make_party(pg_db, company_b, type="person", name="Bo Crew", is_crew=True)
    bo_contact_in_b.user_id = bo.id
    ada_contact_in_a = make_party(pg_db, company_a, type="person", name="Ada Crew", is_crew=True)
    ada_contact_in_a.user_id = ada.id
    pg_db.commit()
    # L1: a hospital of B's — a kind every role in A that sees locations
    # sees, so a 404 is about the company and not about the hotel rule.
    location_in_b = make_location(pg_db, company_b, name="Their hospital", kind="hospital")
    # L1b: a hotel guest and a confirmation of B's, at B's hospital (the
    # kind does not matter to a stay row looked up by id).
    make_project_location(pg_db, company_b, project_in_b, location_in_b)
    stay_in_b = make_hotel_stay(
        pg_db, company_b, project_in_b, location_in_b, party_in_b,
        check_in=block_in_b.start_date, check_out=block_in_b.start_date + __import__("datetime").timedelta(days=1),
    )
    attachment_in_b = make_location_attachment(pg_db, company_b, project_in_b, location_in_b)
    # E-fixes: a table booking of B's (the row is looked up by id; the
    # restaurant use does not matter to that).
    from apps.api.models.location import RestaurantBooking

    booking_in_b = RestaurantBooking(
        company_id=company_b.id, project_id=project_in_b.id, location_id=location_in_b.id,
        date=block_in_b.start_date, booked_under="Their table",
    )
    pg_db.add(booking_in_b)
    pg_db.flush()
    # D1: B's (non-default) theme, a layout using it, and an image nothing uses.
    theme_in_b = make_document_theme(pg_db, company_b, name="Their style")
    layout_in_b = make_document_layout(pg_db, company_b, name="Their sheet", theme=theme_in_b)
    asset_in_b = make_document_asset(pg_db, company_b)
    # DD2: B's letter layout (its own kind; the sheet one above 404s there anyway).
    letter_layout_in_b = DocumentLayout(
        company_id=company_b.id, name="Their letter", name_key="their letter", kind="letter",
        page={"preset": "din5008_b"}, rows=default_layout("quote")["blocks"],
    )
    pg_db.add(letter_layout_in_b)
    # DD4: and B's email layout.
    mail_layout_in_b = DocumentLayout(
        company_id=company_b.id, name="Their mail", name_key="their mail", kind="email",
        rows=mail_engine.default_blocks(),
    )
    pg_db.add(mail_layout_in_b)
    pg_db.commit()
    # C1: B's call sheet on B's strip, with a released revision 1.
    from types import SimpleNamespace

    from apps.api.models.call_sheet import CallSheet, CallSheetRevision

    call_sheet_in_b = CallSheet(
        company_id=company_b.id, project_id=project_in_b.id, block_id=block_in_b.id, name="Their call sheet",
        language="en", days=[block_in_b.start_date.isoformat()], page={}, rows=[], overrides={},
    )
    pg_db.add(call_sheet_in_b)
    pg_db.flush()
    pg_db.add(
        CallSheetRevision(
            company_id=company_b.id, call_sheet_id=call_sheet_in_b.id, number=1, draft_version=1, snapshot={},
            pdf_key=f"callsheets/{company_b.id}/x/r1.pdf", pdf_sha256="0" * 64, pdf_bytes=10, changes=[],
        )
    )
    # Q1: B's draft quote on B's project, for B's customer.
    from apps.api.models.document import Document

    quote_in_b = Document(
        company_id=company_b.id, type="quote", project_id=project_in_b.id, chain_id=uuid.uuid4(),
        language="de", currency="EUR", party_id=party_in_b.id, recipient={}, title="Their quote",
    )
    pg_db.add(quote_in_b)
    # I1: B's invoice, B's credit note of it, and a payment on the invoice.
    invoice_in_b = Document(
        company_id=company_b.id, type="invoice", project_id=project_in_b.id, chain_id=uuid.uuid4(),
        language="de", currency="EUR", party_id=party_in_b.id, recipient={}, title="Their invoice",
    )
    pg_db.add(invoice_in_b)
    pg_db.flush()
    credit_note_in_b = Document(
        company_id=company_b.id, type="credit_note", project_id=project_in_b.id, chain_id=uuid.uuid4(),
        language="de", currency="EUR", party_id=party_in_b.id, recipient={}, title="Their credit note",
        source_document_id=invoice_in_b.id,
    )
    pg_db.add(credit_note_in_b)
    from apps.api.models.document import DocumentText

    text_in_b = DocumentText(
        company_id=company_b.id, document_type="quote", language="de", kind="intro",
        name="Theirs", body="Their words", is_main=True,
    )
    pg_db.add(text_in_b)
    from apps.api.models.document import DocumentPayment

    payment_in_b = DocumentPayment(
        company_id=company_b.id, document_id=invoice_in_b.id, paid_on=date(2026, 12, 1), amount=Decimal("1.00"),
    )
    pg_db.add(payment_in_b)
    # DD6c: and a reminder of it was sent with a letter.
    from apps.api.models.dunning import DunningNotice

    notice_in_b = DunningNotice(
        company_id=company_b.id, document_id=invoice_in_b.id, level=1, open_amount=Decimal("1.00"), days_overdue=3,
        recipients={}, letter_key="x", letter_sha256="0" * 64,
    )
    pg_db.add(notice_in_b)
    # DD6e: and a letter to their contact.
    from apps.api.models.letter import Letter

    letter_in_b = Letter(
        company_id=company_b.id, party_id=party_in_b.id, subject="Theirs", language="de",
        document_date=date(2030, 1, 1), snapshot={}, pdf_key="x", pdf_sha256="0" * 64, pdf_bytes=1,
    )
    pg_db.add(letter_in_b)
    # D277: B's invoice repeats; A must not reach the schedule.
    from apps.api.models.recurring import RecurringInvoice

    recurring_in_b = RecurringInvoice(
        company_id=company_b.id, source_document_id=invoice_in_b.id, every_months=1, next_run=date(2030, 1, 1),
    )
    pg_db.add(recurring_in_b)
    # D284: B's project has a deliverable with a round, so the round number names a real row.
    from apps.api.models.deliverable import Deliverable, DeliverableRound

    deliverable_in_b = Deliverable(company_id=company_b.id, project_id=project_in_b.id, name="Their film", status="in_review")
    pg_db.add(deliverable_in_b)
    pg_db.flush()
    pg_db.add(DeliverableRound(company_id=company_b.id, deliverable_id=deliverable_in_b.id, number=1, sent_on=date(2030, 1, 1), outcome="open"))
    # PO1: B has a draft purchase order on its own budget.
    from apps.api.models.purchase_order import PurchaseOrder

    purchase_order_in_b = PurchaseOrder(
        company_id=company_b.id, project_id=project_in_b.id, budget_id=budget_in_b.id, party_id=party_in_b.id,
        order_date=date(2030, 1, 1), status="draft",
    )
    pg_db.add(purchase_order_in_b)
    # DD6: and a delivery note.
    from apps.api.models.delivery_note import DeliveryNote

    delivery_note_in_b = DeliveryNote(
        company_id=company_b.id, project_id=project_in_b.id, party_id=party_in_b.id, number="LS-2030-0001",
        document_date=date(2030, 1, 1), snapshot={"rows": []}, pdf_key="x", pdf_sha256="0" * 64, pdf_bytes=1,
    )
    pg_db.add(delivery_note_in_b)
    # DD6b: and an order confirmation of their quote.
    from apps.api.models.order_confirmation import OrderConfirmation

    confirmation_in_b = OrderConfirmation(
        company_id=company_b.id, quote_id=quote_in_b.id, number="AB-2030-0001", document_date=date(2030, 1, 1),
        snapshot={}, pdf_key="x", pdf_sha256="0" * 64, pdf_bytes=1,
    )
    pg_db.add(confirmation_in_b)
    # N1: B's project has a note, so the note id names a real row.
    from apps.api.models.note import ProjectNote

    note_in_b = ProjectNote(company_id=company_b.id, project_id=project_in_b.id, body="Their secret note")
    pg_db.add(note_in_b)
    # V1: B's project has a folder holding a document with one version.
    from apps.api.models.vault import VaultFile, VaultFileVersion, VaultFolder

    vault_folder_in_b = VaultFolder(company_id=company_b.id, kind="project_root", name="Their documents", project_id=project_in_b.id)
    pg_db.add(vault_folder_in_b)
    pg_db.flush()
    vault_file_in_b = VaultFile(company_id=company_b.id, folder_id=vault_folder_in_b.id, name="their-secret.pdf", kind="permit")
    pg_db.add(vault_file_in_b)
    pg_db.flush()
    pg_db.add(
        VaultFileVersion(
            company_id=company_b.id, file_id=vault_file_in_b.id, version_no=1, s3_key="vault/x/file.pdf", sha256="0" * 64,
            size_bytes=9, content_type="application/pdf", original_name="their-secret.pdf",
        )
    )
    # V2: and a kind of document (a company's own).
    from apps.api.models.vault import VaultKind

    vault_kind_in_b = VaultKind(
        company_id=company_b.id, key="custom_b0000001", name="Their kind", is_system=False, has_expiry=True, reminder_days=[30], remind_after=True
    )
    pg_db.add(vault_kind_in_b)
    # RC1: and a receipt.
    from apps.api.models.receipt import Receipt

    receipt_in_b = Receipt(
        company_id=company_b.id, project_id=project_in_b.id, amount=Decimal("9.00"), currency="EUR", s3_key="receipts/x/file.pdf",
        sha256="1" * 64, size_bytes=9, content_type="application/pdf", original_name="their-receipt.pdf",
    )
    pg_db.add(receipt_in_b)
    # N2: and a task.
    from apps.api.models.task import ProjectTask

    task_in_b = ProjectTask(company_id=company_b.id, project_id=project_in_b.id, title="Their secret task", status="open")
    pg_db.add(task_in_b)
    from apps.api.models.company_entry import CompanyEntry

    company_entry_in_b = CompanyEntry(
        company_id=company_b.id, title="Their closed week", start_date=date(2026, 6, 1), end_date=date(2026, 6, 5)
    )
    pg_db.add(company_entry_in_b)
    # YP1: B types a rent into its year plan.
    from apps.api.models.year_plan import YearPlanEntry

    year_plan_entry_in_b = YearPlanEntry(
        company_id=company_b.id, direction="out", label="Their rent", currency="EUR", amount=Decimal("1.00"),
        frequency="monthly", first_month=date(2027, 1, 1),
    )
    pg_db.add(year_plan_entry_in_b)
    # TT1: B's person worked a day on B's strip.
    from datetime import time as _time

    from apps.api.models.time_entry import TimeEntry

    time_entry_in_b = TimeEntry(
        company_id=company_b.id, project_id=project_in_b.id, assignment_id=crew_assignment_in_b.id,
        work_date=block_in_b.start_date, start_time=_time(8, 0), end_time=_time(18, 0), worked_minutes=600,
    )
    pg_db.add(time_entry_in_b)
    pg_db.flush()
    # TT2: B has an overtime sheet with that day on it.
    from apps.api.models.overtime_sheet import OvertimeSheet, OvertimeSheetLine

    overtime_sheet_in_b = OvertimeSheet(
        company_id=company_b.id, project_id=project_in_b.id, title="Their overtime", status="draft",
        rules={"pack": "at"}, base_minutes=600, agreed_factor=Decimal("1.50"), currency="EUR",
    )
    pg_db.add(overtime_sheet_in_b)
    pg_db.flush()
    overtime_sheet_line_in_b = OvertimeSheetLine(
        company_id=company_b.id, sheet_id=overtime_sheet_in_b.id, time_entry_id=time_entry_in_b.id,
        assignment_id=crew_assignment_in_b.id, work_date=time_entry_in_b.work_date, person_name="Their person",
        worked_minutes=720, overtime_minutes=120, day_kind="weekday", surcharge_percent=Decimal("50"),
    )
    pg_db.add(overtime_sheet_line_in_b)
    # CAL2: B's person has a connected calendar.
    from apps.api.models.calendar_sync import CalendarConnection

    connection_in_b = CalendarConnection(
        company_id=company_b.id, user_id=bo.id, provider="caldav", account="b-user",
        calendar_url="https://calendar.b.example/dav/b-user/film/", secret_enc="not-a-real-secret",
    )
    pg_db.add(connection_in_b)
    pg_db.commit()
    return {
        "connection_in_b": connection_in_b,
        "time_entry_in_b": time_entry_in_b,
        "overtime_sheet_in_b": overtime_sheet_in_b,
        "overtime_sheet_line_in_b": overtime_sheet_line_in_b,
        "deliverable_in_b": deliverable_in_b,
        "purchase_order_in_b": purchase_order_in_b,
        "delivery_note_in_b": delivery_note_in_b,
        "confirmation_in_b": confirmation_in_b,
        "note_in_b": note_in_b,
        "vault_folder_in_b": vault_folder_in_b,
        "receipt_in_b": receipt_in_b,
        "vault_file_in_b": vault_file_in_b,
        "vault_kind_in_b": vault_kind_in_b,
        "task_in_b": task_in_b,
        "company_entry_in_b": company_entry_in_b,
        "year_plan_entry_in_b": year_plan_entry_in_b,
        "recurring_in_b": recurring_in_b,
        "quote_in_b": quote_in_b,
        "invoice_in_b": invoice_in_b,
        "credit_note_in_b": credit_note_in_b,
        "text_in_b": text_in_b,
        "payment_in_b": payment_in_b,
        "notice_in_b": notice_in_b,
        "letter_in_b": letter_in_b,
        "call_sheet_in_b": call_sheet_in_b,
        "revision_number_in_b": SimpleNamespace(id=1),
        "vault_version_number_in_b": SimpleNamespace(id=1),
        "theme_in_b": theme_in_b,
        "layout_in_b": layout_in_b,
        "letter_layout_in_b": letter_layout_in_b,
        "mail_layout_in_b": mail_layout_in_b,
        "asset_in_b": asset_in_b,
        "location_in_b": location_in_b,
        "stay_in_b": stay_in_b,
        "booking_in_b": booking_in_b,
        "attachment_in_b": attachment_in_b,
        "user_in_b": bo,
        "ada": ada,
        "bo": bo,
        "a": company_a,
        "b": company_b,
        "membership_in_b": bo_in_b,
        "bank_account_in_b": bank_in_b,
        "series_in_b": series_in_b,
        "tax_code_in_b": tax_code_in_b,
        "tax_class_in_b": tax_class_in_b,
        "party_in_b": party_in_b,
        "tax_id_in_b": tax_id_in_b,
        "check_in_b": check_in_b,
        "item_in_b": item_in_b,
        "category_in_b": category_in_b,
        "unit_in_b": unit_in_b,
        "group_in_b": group_in_b,
        "project_in_b": project_in_b,
        "day_in_b": day_in_b,
        "block_in_b": block_in_b,
        "stop_in_b": stop_in_b,
        "budget_in_b": budget_in_b,
        "section_in_b": section_in_b,
        "line_in_b": line_in_b,
        "global_in_b": global_in_b,
        "adjustment_in_b": adjustment_in_b,
        "commitment_in_b": commitment_in_b,
        "actual_in_b": actual_in_b,
        "device_in_b": device_in_b,
        "device_unit_in_b": device_unit_in_b,
        "second_device_in_b": second_device_in_b,
        "association_in_b": association_in_b,
        "alternative_in_b": alternative_in_b,
        "labor_item_in_b": labor_item_in_b,
        "crew_role_in_b": crew_role_in_b,
        "crew_assignment_in_b": crew_assignment_in_b,
        "unavailability_in_b": unavailability_in_b,
        "gear_booking_in_b": gear_booking_in_b,
    }


#: Path parameters that are words, not rows: the same in every company, so
#: they name nothing of B's, and a request carrying only these is a
#: legitimate one that must succeed in the caller's own company.
LITERAL_PATH_VALUES = {
    "{document_type}": "quote",
    "{language}": "de",
    "{kind}": "intro",
}


def _send(client, operation: str, headers: dict, case: dict, world: dict):
    method, path = operation.split(" ", 1)
    if path.startswith("/credit-notes"):
        # B's credit note, not B's invoice (see the I1 block in CASES).
        path = path.replace("{doc_id}", str(world["credit_note_in_b"].id))
    for placeholder, key in OTHER_COMPANY_ROWS.items():
        path = path.replace(placeholder, str(world[key].id))
    for placeholder, value in LITERAL_PATH_VALUES.items():
        path = path.replace(placeholder, value)
    if "files" in case:
        # A multipart endpoint. Sending `json=` to one gets a 422 for the
        # wrong reason — see the CSV import cases above.
        return client.request(
            method,
            path,
            headers=headers,
            files=case["files"],
            data=case.get("data"),
            params=case.get("query"),
        )
    body = case.get("body")
    if case.get("body_rows"):
        body = {
            **(body or {}),
            **{name: str(world[key].id) for name, key in case["body_rows"].items()},
        }
    params = case.get("query")
    if case.get("query_rows"):
        params = {
            **(params or {}),
            **{name: str(world[key].id) for name, key in case["query_rows"].items()},
        }
    return client.request(
        method,
        path,
        headers=headers,
        json=body,
        params=params,
    )


def _targets_another_companys_row(operation: str) -> bool:
    """B's row in the path — or, for a top-level create, in the body or query
    (Q1's `POST /quotes` names B's budget; nothing in its path does)."""
    if any(placeholder in operation for placeholder in OTHER_COMPANY_ROWS):
        return True
    case = CASES.get(operation)
    return isinstance(case, dict) and bool(case.get("body_rows") or case.get("query_rows"))


def test_every_placeholder_has_a_row_in_the_other_company(client):
    """The check that keeps the substitution honest.

    A path parameter with no entry in `OTHER_COMPANY_ROWS` leaves a literal
    `{bank_account_id}` in the URL. FastAPI then 404s it — for being an
    unparseable UUID, not for being another company's row — and the isolation
    test passes while proving nothing at all. This is the one failure mode of
    this file that would be completely silent.
    """
    import re

    placeholders = {
        match
        for operation in CASES
        for match in re.findall(r"\{[a-z_]+\}", operation)
    }
    missing = sorted(placeholders - set(OTHER_COMPANY_ROWS) - set(LITERAL_PATH_VALUES))
    assert not missing, (
        f"path parameters with no row in the other company: {missing}. Add one "
        f"to OTHER_COMPANY_ROWS and to the two_companies fixture, or the case "
        f"for that endpoint tests nothing."
    )


@pytest.mark.parametrize("operation", _SCOPED_CASES)
def test_pointing_the_header_at_another_company_is_404(
    pg_client, two_companies, operation
):
    world = two_companies
    response = _send(
        pg_client,
        operation,
        auth_headers(world["ada"], world["b"]),
        CASES[operation],
        world,
    )
    assert response.status_code == 404, (
        f"{operation} answered {response.status_code} for a company the caller "
        f"is not in: {response.text}"
    )


@pytest.mark.parametrize("operation", _SCOPED_CASES)
def test_naming_another_companys_row_while_correctly_scoped_is_404(
    pg_client, two_companies, operation
):
    """Scoped to A, reaching for a membership that belongs to B.

    For the operations with no `{membership_id}` this is the same request as
    a normal one and must SUCCEED — which is worth keeping in the same
    parametrisation rather than filtering out, because a scoping change that
    starts 404-ing legitimate traffic is a real regression and this is where
    it shows up.
    """
    world = two_companies
    case = CASES[operation]
    response = _send(
        pg_client,
        operation,
        auth_headers(world["ada"], world["a"]),
        case,
        world,
    )

    if _targets_another_companys_row(operation):
        assert response.status_code == 404, (
            f"{operation} reached a membership belonging to another company: "
            f"{response.status_code} {response.text}"
        )
    else:
        assert response.status_code < 400, (
            f"{operation} refused a legitimate request from a company owner: "
            f"{response.status_code} {response.text}"
        )


@pytest.mark.parametrize("operation", _SCOPED_CASES)
def test_a_company_that_does_not_exist_is_404(pg_client, two_companies, operation):
    """The same answer as a company that exists and is not yours.

    Asserted rather than assumed: if "unknown company" and "not your company"
    ever answered differently, the difference would be a membership oracle —
    ask about an id, and the status tells you whether it names a real
    business.
    """
    world = two_companies
    headers = auth_headers(world["ada"])
    headers["X-Company-Id"] = unrelated_company_id()
    response = _send(pg_client, operation, headers, CASES[operation], world)
    assert response.status_code == 404


def test_a_superadmin_is_not_a_member_of_every_company(pg_client, pg_db):
    """Installation authority is not company authority.

    The single most tempting shortcut in this whole layer, and the one that
    would make every other test in this file meaningless: a superadmin who
    implicitly reaches into any company turns the boundary into a suggestion.
    """
    root = make_superadmin(pg_db)
    company = make_company(pg_db, "Someone Else GmbH")

    response = pg_client.get("/company", headers=auth_headers(root, company))

    assert response.status_code == 404, (
        "a superadmin who is not a member read a company's record: "
        f"{response.text}"
    )


def test_a_member_of_one_company_sees_only_that_one_in_the_switcher(
    pg_client, two_companies
):
    world = two_companies
    response = pg_client.get("/companies", headers=auth_headers(world["ada"]))

    assert response.status_code == 200
    names = [entry["legal_name"] for entry in response.json()]
    assert names == ["Company A"]


def test_a_request_with_no_company_header_is_refused_but_says_why(
    pg_client, two_companies
):
    """400, not 404, and the difference is deliberate.

    A missing header is a broken client, not an authorisation question, and it
    reveals nothing about which companies exist. Answering 404 would send
    whoever is debugging it looking for a row that was never the problem.
    """
    world = two_companies
    response = pg_client.get("/company", headers=auth_headers(world["ada"]))

    assert response.status_code == 400
    assert "X-Company-Id" in response.json()["detail"]
