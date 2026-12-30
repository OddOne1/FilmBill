"""The public API surface is exactly what P0a is supposed to expose.

This is the acceptance check for "nothing media-related survived", and it is
deliberately NOT a grep for media words. A grep over source files passes on a
comment and fails on an unrelated variable name; FreeFrame's own history has
four separate false passes from checks of that shape (CLAUDE.md rule 11).

What is checked instead is the API the app actually serves, read from
`app.openapi()`:

  1. the set of operation TAGS is exactly the kept set, and
  2. every route, method by method, matches a committed snapshot.

Both halves are needed. Routers for notifications, site-settings and
email-settings declare NO prefix — their paths are spelled out per route — so
a prefix- or tag-only check would miss a whole router coming back. And the
tag check alone would miss a media endpoint re-added under a kept tag.

To change the surface on purpose: run this file's `__main__` (see the bottom)
to regenerate the snapshot, and say in the commit why the API grew.
"""

from pathlib import Path

from fastapi.openapi.utils import get_openapi

SNAPSHOT = Path(__file__).resolve().parent / "snapshots" / "openapi_paths.txt"

#: Every tag this API is allowed to expose.
#:
#: Derived from what survived the port, not from a wish list. Two notes for
#: whoever compares this against the P0a prompt, which anticipated a slightly
#: different set:
#:
#:   * `branding` is absent. FreeFrame's `branding` router was entirely
#:     PROJECT branding and watermarking — both media. The Branding *page*,
#:     which SCOPE §1 keeps 1:1, is powered by `/site-settings`, and that tag
#:     is here.
#:   * `me` is absent. FreeFrame's `me` router served `/me/assets` and
#:     `/me/folders` and nothing else. `/me/notifications` lives on, under
#:     the `notifications` tag, exactly where it was.
#:   * `files` is new: the object proxy that replaces `hls_proxy`, keeping
#:     avatars and brand images reachable without making the bucket
#:     browser-facing (CLAUDE.md rule 16).
EXPECTED_TAGS = {
    #: YP1. The company year plan: money in and out per month.
    "year-plan",
    #: RC1. Receipts: upload, list, book as a cost.
    "receipts",
    #: V1. The document vault: folders, access lists, documents and their versions.
    "vault",
    "admin",
    #: P0b-3. Settings → Company → Audit log, read-only. A tag of its own
    #: because there will be more of it (a document's own history page in
    #: P2), and because "is there a write endpoint on audit_events" should be
    #: answerable by looking at one tag.
    "audit",
    "auth",           # includes every /auth/2fa/* endpoint
    #: A1. The stateless calculation preview — one POST, no stored state.
    #: A tag of its own and not `catalog`, because the engine is the thing
    #: A2's budget sheet and every document from P2 on will ask, and
    #: "what can compute money" should be answerable from one tag. It is
    #: `/calc/...` rather than `/company/.../calc` because it reads no
    #: company-scoped row at all; the membership check is still there, so
    #: `test_company_isolation` had to learn about the path (see that file).
    #: A2. The Budget sheet: sections, lines, globals, adjustments, the
    #: calculated view and the CSV. A tag of its own rather than `projects`,
    #: because "what can read a cost rate" has to be answerable from one
    #: tag — budgets expose cost and margin and are closed to staff, which
    #: is the one permission boundary in A2 that is not about editing.
    "budgets",
    #: DASH1. The person's own dashboard layout, and the data its widgets
    #: show (to-dos, calendar, budget overview in later steps). A tag of its
    #: own because every route under it is about the signed-in person's page.
    "dashboard",
    #: PL1. The planner page: what can be switched on, and what happens when.
    "planner",
    #: FIN1. The finance overview: revenue, cost and margin per category,
    #: item, person, customer and project. Read only, behind `reports.view`.
    "finance",
    #: CAL1. Calendar sync: which categories go into the person's calendar,
    #: the per-project choice and the secret ICS feed address. A tag of its
    #: own because it is the one place a route is reachable WITHOUT a login
    #: (the feed, which is hidden from the schema and guarded by the token).
    "calendar",
    "calc",
    #: A1. The price list: items, categories, units and rental factor
    #: tables. A top-level PATH rather than `/company/...` for the same
    #: reason `/parties` is one — a price list is not a company setting —
    #: and the same consequence: `test_company_isolation._is_company_scoped`
    #: has to know about `/catalog`, or eighteen endpoints would be
    #: invisible to the suite that proves cross-company isolation.
    "catalog",
    #: P0b-1. Two path shapes under one tag: `/companies` (plural) for the
    #: two operations with no company context — listing yours, creating one —
    #: and `/company/...` (singular) for everything that acts inside the
    #: company named by `X-Company-Id`. tests/test_company_isolation.py
    #: derives its case list from exactly this tag, so an endpoint added here
    #: without an isolation case fails that file.
    "companies",
    #: B2b. Gear: devices and the serial numbers of their units. Its own tag
    #: because it is its own permission (`devices.*`), and because "what can
    #: change how many cameras we own" should be answerable from one tag.
    #: The crew list is under `parties`: a crew member is a party.
    "devices",
    "email-settings",
    "events",
    "files",
    "health",
    #: L1. Locations: shoot, hotel, hospital, other. Its own tag because it
    #: is its own permission (`locations.*`), and because "what can tell
    #: somebody where the crew sleeps" should be answerable from one tag.
    "locations",
    # D1: document themes, layouts, images and the preview.
    "documents",
    # C1. Call sheets: a project's sheets, their data, preview, release.
    "call-sheets",
    # Q1: quotes made from a budget, numbered at finalize, and the company's
    # intro and closing texts for them (/company/document-texts).
    "quotes",
    # I1: invoices and credit notes, one router on two prefixes.
    "invoices",
    "credit-notes",
    "notifications",
    #: P0b-3. Settings → Company → Number series. A tag of its own rather
    #: than `companies`, because this is one subject with four endpoints and
    #: P1 onwards will add to it; the cross-company isolation suite selects on
    #: the `/company/...` PATH rather than on the tag, so a new tag under that
    #: path cannot escape it (see tests/test_company_isolation.py).
    "number-series",
    #: P1b. Customers, suppliers, partners and the people in them. A tag of
    #: its own, and a top-level PATH rather than `/company/...`, because a
    #: customer list is not a company setting — which is exactly why
    #: `test_company_isolation._is_company_scoped` had to learn about
    #: `/parties`: fourteen endpoints would otherwise have been invisible to
    #: the suite that proves cross-company isolation.
    "parties",
    #: A2. Projects and their production days. A top-level path for the same
    #: reason `/parties` and `/catalog` are — a production is not a company
    #: setting — with the same consequence for
    #: `test_company_isolation._is_company_scoped`, which had to learn about
    #: `/projects` or ten endpoints would have been invisible to the suite
    #: that proves cross-company isolation.
    "projects",
    #: P1a. Settings → Company → Tax: codes, classes, read-only rules and the
    #: proposal preview. Its own tag because the tax engine is one subject
    #: that P2 (document and line tax), P5 (the advisor's archive) and P6
    #: (the UVA/UStVA mapping) all add to, and because "what can change a
    #: rate" should be answerable from one tag. The isolation suite selects on
    #: the `/company/...` PATH, not the tag, so these cannot escape it.
    "tax",
    #: R2. Team members as crew: the Team page's crew column (`/team…`,
    #: `company.members.manage`) and a member's own crew profile and schedule
    #: (`/me/crew…`, `/me/schedule`). Its own tag because "what can link a
    #: login to a contact" should be answerable from one tag; the isolation
    #: suite learned all three paths.
    "team",
    "setup",
    "site-settings",
    "users",
}


def _schema():
    from apps.api.main import app

    return get_openapi(
        title=app.title,
        version=app.version,
        routes=app.routes,
    )


def _operations(schema) -> list:
    """Sorted "METHOD /path" lines — one per operation.

    Method-level rather than path-level: a new DELETE on a path that already
    has a GET is a real widening of the API that a path-only list would not
    notice.
    """
    lines = []
    for path, operations in schema["paths"].items():
        for method in operations:
            lines.append(f"{method.upper()} {path}")
    return sorted(lines)


def _tags(schema) -> set:
    found = set()
    for operations in schema["paths"].values():
        for operation in operations.values():
            found.update(operation.get("tags", []))
    return found


def test_the_tag_set_is_exactly_the_kept_set(client):
    tags = _tags(_schema())

    assert tags == EXPECTED_TAGS, (
        f"unexpected: {sorted(tags - EXPECTED_TAGS)}; "
        f"missing: {sorted(EXPECTED_TAGS - tags)}"
    )


def test_every_route_matches_the_committed_snapshot(client):
    """The allowlist proper.

    A router registered by accident — or re-registered after being dropped —
    shows up here as an unexpected block of paths, whatever tag it carries.
    """
    assert SNAPSHOT.exists(), f"missing snapshot: {SNAPSHOT}"

    expected = [l for l in SNAPSHOT.read_text().splitlines()
                if l.strip() and not l.startswith("#")]
    actual = _operations(_schema())

    added = sorted(set(actual) - set(expected))
    removed = sorted(set(expected) - set(actual))
    assert not added and not removed, (
        f"API surface changed.\n  added:   {added}\n  removed: {removed}\n"
        f"If this is intended, regenerate {SNAPSHOT.name} and say why in the "
        f"commit."
    )


def test_the_snapshot_is_not_empty(client):
    """A truncated or unwritten snapshot would make the check above pass for
    an app that serves nothing."""
    actual = _operations(_schema())

    assert len(actual) > 30, f"only {len(actual)} operations — did the app load?"


def test_no_route_is_left_untagged(client):
    """An untagged operation is invisible to the tag allowlist above, which
    would let a whole router in unnoticed."""
    untagged = [
        f"{method.upper()} {path}"
        for path, operations in _schema()["paths"].items()
        for method, operation in operations.items()
        if not operation.get("tags")
    ]

    assert not untagged, f"operations with no tag: {untagged}"


if __name__ == "__main__":
    # Regenerate the snapshot. Deliberately a separate, manual action: if the
    # test rewrote it on failure, it would ratify every accidental change.
    import os
    from unittest.mock import MagicMock, patch

    os.environ.setdefault("DATABASE_URL", "postgresql://u:p@localhost:5432/x")
    os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
    os.environ.setdefault("JWT_SECRET", "regenerate-snapshot-only")

    with patch("apps.api.services.s3_service.ensure_bucket_exists"), \
         patch("apps.api.services.s3_service.get_s3_client", return_value=MagicMock()):
        lines = _operations(_schema())

    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text(
        "# The complete FilmBill API surface, one line per operation.\n"
        "# Regenerate with: python -m apps.api.tests.test_openapi_surface\n"
        "# See that file for why this is a snapshot rather than a grep.\n"
        + "\n".join(lines)
        + "\n"
    )
    print(f"wrote {len(lines)} operations to {SNAPSHOT}")
