"""Who may do what — as data, in one table.

This file's previous version said it would be rewritten in P0b and what it
would become. This is that rewrite: the global role ladder is still here
because the installation still has one, and everything else is new.

**Two ladders, not one.**

  * `User.role` — superadmin / superuser / user — runs the *installation*.
    Users, mail, site settings. It grants nothing inside any company.
  * `CompanyMembership.role` — owner / admin / accountant / producer / staff
    / tax_advisor — is authority inside ONE company, and lives nowhere but
    that table.

A superadmin who is not a member of a company gets the same 404 for its data
that a stranger gets. That is not an oversight to be smoothed over later: an
installation administrator is frequently a hosting provider, and "can restart
the server" is not "can read the invoices".

**Why a dict and not `if role == ...`.**

`PERMISSIONS` is the whole authorisation model in one screen. A reviewer can
answer "what can an accountant do" by reading one literal, and adding a
capability is a line here rather than a condition somewhere in a router. The
map is deliberately seeded with keys no endpoint uses yet — every phase from
P4 on will need `documents.finalize` and `ledger.view`, and writing them down
now is what stops each of those phases inventing its own spelling and its own
role list. An unused key costs nothing and is the point.

**Why 404 and not 403** — see `middleware/company.py`. It is enforced there,
at the dependency, so no endpoint has to remember it.
"""

from typing import Iterable, Optional

from ..models.company import Company, CompanyMembership, CompanyRole, CompanyScoped
from ..models.user import User, UserGlobalRole

# ─── The installation ladder ────────────────────────────────────────────────


def is_superadmin(user: User | None) -> bool:
    """The instance administrator: user management, site and mail settings."""
    return user is not None and user.role == UserGlobalRole.superadmin


def is_superuser_or_above(user: User | None) -> bool:
    """Looser than is_superadmin — anyone except a plain `user`.

    The only gate between the two today is who may invite people
    (routers/users.py::invite_user).
    """
    return user is not None and user.role in (
        UserGlobalRole.superadmin,
        UserGlobalRole.superuser,
    )


# ─── The company ladder ─────────────────────────────────────────────────────

_ALL: set[CompanyRole] = set(CompanyRole)
_OWNER_ADMIN: set[CompanyRole] = {CompanyRole.owner, CompanyRole.admin}
_BOOKS: set[CompanyRole] = {CompanyRole.owner, CompanyRole.admin, CompanyRole.accountant}
_PRODUCTION: set[CompanyRole] = {
    CompanyRole.owner,
    CompanyRole.admin,
    CompanyRole.accountant,
    CompanyRole.producer,
}
#: Who may CHANGE a party. `_PRODUCTION` without the accountant: a party's
#: address and VAT ID are snapshotted onto documents, so editing one is a
#: structural act. A set of its own rather than an expression at the use
#: site, so that `PERMISSIONS` stays readable as a table.
_PARTY_EDIT: set[CompanyRole] = {
    CompanyRole.owner,
    CompanyRole.admin,
    CompanyRole.producer,
}
#: Who may READ a project and its production days: `_PRODUCTION` plus staff,
#: i.e. everybody except the tax advisor. The same set as `_CATALOG_VIEW` and
#: deliberately its own name — the two are the same list today and are two
#: different decisions, and collapsing them would mean widening one by
#: widening the other. See `projects.view` below.
_PROJECT_VIEW: set[CompanyRole] = _PRODUCTION | {CompanyRole.staff}

#: Who may READ the price list. `_PRODUCTION` plus staff — i.e. every member
#: except the tax advisor. See `catalog.view` below for why staff are in
#: this one set and in no other.
_CATALOG_VIEW: set[CompanyRole] = _PRODUCTION | {CompanyRole.staff}

#: Who may READ the gear list: `_PRODUCTION` plus staff — everybody except
#: the tax advisor. Its own name for the reason `_PROJECT_VIEW` and
#: `_CATALOG_VIEW` have theirs: the same list today, a different decision.
_DEVICE_VIEW: set[CompanyRole] = _PRODUCTION | {CompanyRole.staff}

#: L1. Who may READ locations: the same list as `_PROJECT_VIEW`, its own
#: name for the same reason the three above have theirs.
_LOCATION_VIEW: set[CompanyRole] = _PRODUCTION | {CompanyRole.staff}

#: D1. Who sees the document designs: everybody but the tax advisor, who
#: reads the books and has no business with a call sheet's look. Who edits
#: them: the people who make the paper go out — owner, admin, producer.
_DESIGN_VIEW: set[CompanyRole] = _PRODUCTION | {CompanyRole.staff}

#: V1. Who opens a vault folder that is NOT restricted, with edit rights:
#: everybody who works with the books or runs a production. Staff and the tax
#: advisor are not in it: they open only what is shared with them by name.
VAULT_BASELINE_ROLES: set[CompanyRole] = set(_PRODUCTION)

#: Every permission this system knows about, and which roles hold it.
#:
#: Keys are dotted and read noun-first (`company.settings.edit`, not
#: `edit_company_settings`) so that related capabilities sort together and a
#: whole area is greppable by prefix.
#:
#: A key that is absent from this map is held by NOBODY — `has_permission`
#: reads a missing key as an empty set rather than as "unrestricted". A typo
#: in a `require()` call therefore locks an endpoint down instead of opening
#: it, which is the direction a typo should fail in.
PERMISSIONS: dict[str, set[CompanyRole]] = {
    # ── Used by an endpoint in this prompt ──────────────────────────
    #: See the company at all: its name, its settings as read-only, its
    #: existence in the switcher. Every member has it, including the tax
    #: advisor, who otherwise could not tell whose archive they are looking
    #: at.
    "company.view": _ALL,
    "company.settings.edit": _OWNER_ADMIN,
    "company.members.manage": _OWNER_ADMIN,
    # ── Seeded for later phases, deliberately unused today ──────────
    #: P0b-2. Who may change how documents are numbered. Owner/admin only:
    #: a number series is the thing CLAUDE.md rule 5 makes gap-free, and
    #: re-pointing one is not an accounting task, it is a structural one.
    "number_series.manage": _OWNER_ADMIN,
    #: Deleting a document that already has a number: a withdrawn quote, or a
    #: finalized invoice that was never sent (D286). Owner and admin only, and
    #: every use is audited. A sent invoice is never deleted (§11 UStG).
    "documents.delete_finalized": _OWNER_ADMIN,
    #: The audit trail. **Owner, Admin and the tax advisor, read-only**
    #: (Mathias, 2026-10-20). There is no write permission for it and there
    #: cannot be: the table refuses UPDATE and DELETE at the database level
    #: (see models/audit.py), and no endpoint writes an audit row directly —
    #: rows appear only as a side effect of the change they describe.
    #:
    #: The seeded placeholder was `_BOOKS`, which included the accountant.
    #: The decision narrows that and widens it in the other direction: the
    #: TAX ADVISOR gets it, because reconstructing what happened to a
    #: document is exactly what an external advisor is handed the archive to
    #: do, and the accountant does not. If that reads oddly later, it is a
    #: decision and not an oversight — see docs/SCOPE.md §16 (D43).
    #:
    #: The advisor reading this log is also why IBANs are MASKED in
    #: `changes` (services/audit.py): bank accounts need
    #: `company.settings.edit` to read, and `audit.view` must not be a way
    #: round that gate.
    "audit.view": _OWNER_ADMIN | {CompanyRole.tax_advisor},
    #: P1b. Customers, suppliers, partners and the people in them.
    #:
    #: **View is `_PRODUCTION`** — owner, admin, accountant, producer — which
    #: is the set that already exists for `documents.finalize`, and the
    #: reasoning is the same: a producer sends the invoice, so a producer has
    #: to be able to see who it goes to. The accountant reads them because
    #: reconciling a payment means knowing which customer it came from.
    #:
    #: **Edit drops the accountant** (`_PARTY_EDIT`): a party's address and
    #: VAT ID end up snapshotted on a document, so changing one is a
    #: structural act rather than a bookkeeping one — the same line
    #: `company.settings.edit` and `number_series.manage` draw.
    #:
    #: **Staff and the tax advisor hold neither.** Staff have no business
    #: with the customer list, and the advisor's access is the ARCHIVE
    #: (D23/D43): finalized documents, where the recipient is already
    #: snapshotted on the document they are reading. Giving them the live
    #: party list would widen an outside party's access beyond what they were
    #: handed the archive to do.
    #:
    #: [Guessing] — the matrix is the prompt's proposal with the accountant
    #: kept on view, and it is recorded as a decision rather than a
    #: certainty (SCOPE D58).
    "parties.view": _PRODUCTION,
    "parties.edit": _PARTY_EDIT,
    #: A1. The price list: items, categories, units, rental factor tables,
    #: and the stateless calculation preview.
    #:
    #: **View is everyone but the tax advisor** — `_CATALOG_VIEW`, which is
    #: `_PRODUCTION` plus staff. Staff are in it and are in nothing else,
    #: which is the one place this matrix departs from the party sets above:
    #: a gaffer looking up what a 2.5-ton truck costs per day is reading a
    #: price list, not reading the customers. The catalog carries no personal
    #: data and no document; the worst a leaked day rate does is tell
    #: somebody inside the company what the company charges.
    #:
    #: **Edit is `_PARTY_EDIT`** — owner, admin, producer. The accountant is
    #: out for the same reason they are out of `parties.edit`: a rate and a
    #: `default_tax_class` are snapshotted onto a document the moment it is
    #: finalized (rule 4), so changing one is a structural act with a
    #: downstream effect, not bookkeeping.
    #:
    #: **The tax advisor holds neither**, consistent with D23/D43: their
    #: access is the archive, where the price that was used is already
    #: snapshotted on the document in front of them.
    #:
    #: `POST /calc/preview` is gated on `catalog.view` and not on an
    #: `edit`-level key on purpose: it writes nothing, it is the arithmetic
    #: behind a screen anybody planning a shoot needs, and A2's budget sheet
    #: is built on it.
    #:
    #: [Guessing] — the A1 prompt proposed exactly these two sets and
    #: Mathias has not confirmed them. Recorded as a decision with the flag
    #: attached (SCOPE D73), not as a certainty.
    "catalog.view": _CATALOG_VIEW,
    "catalog.edit": _PARTY_EDIT,
    #: A2. Projects and their production days.
    #:
    #: **View is `_PRODUCTION` plus staff** — `_PROJECT_VIEW`, i.e. everybody
    #: except the tax advisor. A gaffer who is booked on a shoot has to be
    #: able to see which days it runs and where it is; that is the same
    #: reasoning `catalog.view` is wide on, and a project's dates and
    #: locations are not commercial information. The BUDGET is where the
    #: commercial information lives, and staff do not hold that key — see
    #: `budgets.view` below.
    #:
    #: **Edit is `_PARTY_EDIT`** — owner, admin, producer. The accountant is
    #: out for the third time and for the same reason: a project's client and
    #: its dates end up on documents, so changing one is a structural act.
    #:
    #: **The tax advisor holds neither**, consistent with D23/D43: their
    #: access is the archive of finalized documents.
    #:
    #: [Guessing] — these are the A2 prompt's proposal with staff kept on
    #: view, and they are recorded as a decision with the flag attached
    #: (SCOPE D76) rather than as a certainty.
    "projects.view": _PROJECT_VIEW,
    "projects.edit": _PARTY_EDIT,
    #: N1. Notes on a project, a stop or a day: read and written by everybody
    #: who may open the project (staff included, so a crew member with a login
    #: can be told something). Writing means posting, replying and editing or
    #: removing your own; an owner or admin may remove any. A note marked
    #: "management only" is hidden from staff by the query itself.
    "notes.view": _PROJECT_VIEW,
    "notes.edit": _PROJECT_VIEW,
    #: N2. Tasks of a project. Everybody who may open the project reads them
    #: and writes them: adds a task, ticks or reopens ANY task (the screen
    #: says who did, the creator is told), changes or deletes their own.
    #: `tasks.manage` changes or deletes anybody's: the people who run
    #: the production.
    "tasks.view": _PROJECT_VIEW,
    "tasks.edit": _PROJECT_VIEW,
    "tasks.manage": _PRODUCTION,
    # PL4: company entries ("Office closed"). Everybody but the tax advisor
    # sees them; whoever books crew and equipment adds and changes them,
    # because an entry makes people and equipment unavailable.
    "entries.view": _PROJECT_VIEW,
    "entries.edit": _PARTY_EDIT,
    #: V1. The document vault. `vault.view` is every role, because a folder
    #: can be shared by name with staff or the tax advisor; what a person
    #: actually opens is decided per folder (`services/vault_service.Access`),
    #: never by this key alone. `vault.edit` gates every write route (staff
    #: hold it so that a folder shared with them by name can take an upload);
    #: the folder says how far. `vault.manage` decides who may open a
    #: restricted folder, and reads the trash: owner and admin only (Mathias,
    #: 2026-12-18; producers or production managers may get it later, which is
    #: this one line).
    "vault.view": _ALL,
    "vault.edit": _PRODUCTION | {CompanyRole.staff},
    "vault.manage": _OWNER_ADMIN,
    #: A2. The Budget sheet: sections, lines, globals, adjustments and the
    #: calculated view.
    #:
    #: **Staff hold NEITHER key, and that is the point of having two keys
    #: rather than reusing `projects.*`.** Every budget endpoint serves
    #: `unit_cost`, `cost`, `margin` and `margin_percent` — what the company
    #: pays its crew and what it makes on them. A crew-safe view of a budget
    #: (quantities and dates, no money) is a later slice; until it exists the
    #: honest answer is that staff cannot open a budget at all, and
    #: `test_budgets_api.py` asserts that no budget endpoint returns a cost
    #: or a margin field to a staff user.
    #:
    #: **View includes the accountant**, unlike `catalog.edit` and
    #: `parties.edit`: reading what a production is planned to cost is
    #: exactly bookkeeping work. Edit is `_PARTY_EDIT` again.
    #:
    #: [Guessing], recorded as SCOPE D77.
    #: B2b. Gear: devices and the serial numbers of their units.
    #:
    #: **View includes staff** (`_DEVICE_VIEW`): the crew needs to know what
    #: exists before anything is booked. **Edit is `_PARTY_EDIT`** — owner,
    #: admin, producer — the people who buy and plan gear.
    #:
    #: **A purchase price is cost information**, so a device response carries
    #: it only for a role that also holds `budgets.view` (staff do not);
    #: everybody else gets `price_visible: false` and no price. The gate is
    #: the existing key rather than a third one, because "may this person see
    #: what things cost us" is already a decision this matrix has made.
    #:
    #: [Guessing] — the B2b prompt's proposal, not yet confirmed by Mathias.
    "devices.view": _DEVICE_VIEW,
    "devices.edit": _PARTY_EDIT,
    #: L1. Locations: where a day is shot, where crew sleep, the emergency
    #: hospital.
    #:
    #: **View is `_LOCATION_VIEW`** — everybody who can see projects, staff
    #: included: a gaffer has to know where the shoot is. **Except hotels**:
    #: a hotel says where a crew member sleeps, so a location of kind
    #: `hotel` additionally needs the permission that shows crew today
    #: (`parties.view`, D111 — `services/location_service.HOTEL_PERMISSION`).
    #: A hotel the caller may not see is absent from lists and answers 404.
    #:
    #: **Edit is `_PARTY_EDIT`** — owner, admin, producer, the people who
    #: plan a production.
    "locations.view": _LOCATION_VIEW,
    "locations.edit": _PARTY_EDIT,
    "design.view": _DESIGN_VIEW,
    "design.edit": _PARTY_EDIT,
    #: C1. Call sheets. **Both keys are owner, admin, producer.** A call
    #: sheet is crew information — names, phone numbers, call times, where
    #: people sleep — so it follows the crew line (D111, D134): staff do not
    #: see it, and neither does the accountant or the tax advisor, who have
    #: no business with who is on set when. Viewing includes downloading a
    #: released PDF; editing includes releasing a revision and marking it
    #: sent. A missing key answers 404, like every other.
    "callsheets.view": _PARTY_EDIT,
    "callsheets.edit": _PARTY_EDIT,
    #: CL1. Approving a released revision lets it go out by itself to the crew who said
    #: yes by link. Same people as `callsheets.edit` today, so nothing changes until a
    #: company narrows it; its own key because it mails people and cannot be recalled.
    "callsheets.approve": _PARTY_EDIT,
    #: RC1. Uploading receipts and changing your own: everybody who works on a
    #: production, crew included (Mathias, 2026-12-23). Booking them and ticking
    #: them as paid back is `budgets.edit`. Not the tax advisor, who writes nothing.
    "costs.capture": _PROJECT_VIEW,
    #: RC1b. Opening the receipts screens and seeing your own: every role.
    "receipts.view": _ALL,
    #: RC1b. Seeing every receipt of the company. The people who see budgets, and
    #: the tax advisor, view only (Mathias, 2026-12-29).
    "receipts.view_all": _PRODUCTION | {CompanyRole.tax_advisor},
    "budgets.view": _PRODUCTION,
    "budgets.edit": _PARTY_EDIT,
    #: Q1. Quotes: the same people who see a budget's prices see its quotes
    #: (owner, admin, accountant, producer); the same people who edit a
    #: budget write and finalize them (owner, admin, producer). The
    #: accountant reads and downloads but does not write: a quote is a
    #: commercial offer, not bookkeeping — the line `budgets.edit` draws.
    #: Finalizing also needs `documents.finalize`. Staff and the tax advisor
    #: hold neither: every quote route is a 404 to them.
    "quotes.view": _PRODUCTION,
    "quotes.edit": _PARTY_EDIT,
    #: I1. Invoices and credit notes follow the quote's line: the people who
    #: see a budget's prices read them (owner, admin, accountant, producer);
    #: the people who edit a budget write drafts, mark sent and issue credit
    #: notes (owner, admin, producer). **Recording a payment is its own key**,
    #: and the accountant holds it: reconciling money is their job, while
    #: changing what was invoiced is not. Finalizing needs
    #: `documents.finalize`. Staff and the tax advisor hold none of them.
    "invoices.view": _PRODUCTION,
    "invoices.edit": _PARTY_EDIT,
    "payments.record": _PRODUCTION,
    #: P5. The archive of finalized documents. The tax advisor's entire
    #: reason for existing in this system.
    "archive.view": _BOOKS | {CompanyRole.tax_advisor},
    "archive.download": _BOOKS | {CompanyRole.tax_advisor},
    #: P4/P5. Turning a draft into a document with a number on it, and
    #: superseding one that already has (CLAUDE.md rule 3). A producer can,
    #: because in a production company the producer is who sends the
    #: invoice; staff cannot.
    "documents.finalize": _PRODUCTION,
    "documents.revise": _PRODUCTION,
    #: P6. The books themselves.
    "ledger.view": _BOOKS,
    #: P6. The company's own analysis of itself. The tax advisor is NOT in
    #: these sets — see TAX_ADVISOR_OPTIONAL below, which can add them per
    #: company.
    "reports.view": _BOOKS,
    #: FIN1. The Finance page itself. `reports.view` shows every project;
    #: a producer holds this key only and sees the projects whose finances
    #: an owner, admin or accountant shared with them, one by one
    #: (`project_finance_access`). Not in TAX_ADVISOR_OPTIONAL: the advisor
    #: gets the whole page through `reports.view`, or nothing.
    "finance.view": _BOOKS | {CompanyRole.producer},
    #: YP1. The company year plan: fixed costs, salaries, the bank balance.
    #: Owner, admin and accountant, to read and to change (Mathias,
    #: 2026-12-29). Not for producers, not in TAX_ADVISOR_OPTIONAL.
    "yearplan.manage": _BOOKS,
    "exports.download": _BOOKS,
}

#: Permissions a `tax_advisor` holds only where the company has opted in, via
#: `Company.tax_advisor_reports`.
#:
#: Kept OUT of `PERMISSIONS` rather than added to it with a condition
#: attached, so the literal above stays readable as an unconditional
#: statement. The conditional grant is one branch, in one function, named.
TAX_ADVISOR_OPTIONAL: frozenset[str] = frozenset({"reports.view", "exports.download"})


def roles_with(permission: str) -> set[CompanyRole]:
    """Which roles hold `permission` unconditionally. Empty for unknown keys."""
    return PERMISSIONS.get(permission, set())


def has_permission(
    permission: str, role: CompanyRole, company: Optional[Company] = None
) -> bool:
    """Whether `role` in `company` may do `permission`.

    `company` is optional only so that a caller reasoning about roles in the
    abstract (a test matrix, a docs page) need not invent one. Pass it
    wherever a real request is being decided — without it the conditional
    tax-advisor grant cannot be evaluated and reads as denied, which is the
    right way for a missing argument to fail.
    """
    if role in roles_with(permission):
        return True
    if (
        role == CompanyRole.tax_advisor
        and permission in TAX_ADVISOR_OPTIONAL
        and company is not None
        and bool(company.tax_advisor_reports)
    ):
        return True
    return False


def permissions_for(role: CompanyRole, company: Optional[Company] = None) -> list[str]:
    """Every permission `role` holds here, sorted.

    Served to the web app so navigation can render only what the person can
    reach (§3). Presentation only: each endpoint enforces its own
    `require()`, so a client that ignored this list would simply be a client
    whose extra menu entries all 404.
    """
    return sorted(
        key for key in PERMISSIONS if has_permission(key, role, company)
    )


# ─── Company scoping ────────────────────────────────────────────────────────


class ScopeError(RuntimeError):
    """`scoped()` was handed a query it cannot make safe.

    A programming error, not a request error, and it is raised rather than
    silently passed through: a query that cannot be scoped must not run at
    all. Surfacing as a 500 is correct — a leak that returns another
    company's rows with a 200 is the outcome this whole module exists to
    prevent, and a crash in development is how it gets found.
    """


def scoped(query, membership):
    """Constrain `query` to one company. The only way a business query runs.

    Takes the `Membership` context from `middleware/company.py` (duck-typed
    on `.company_id` rather than imported, to keep this module free of the
    FastAPI layer) and applies the filter to every entity the query selects.

    Refuses anything that is not `CompanyScoped`. That refusal is the load-
    bearing part: it means a router cannot route a query through here, pass
    review because the call is present, and still be unscoped because the
    model never had a `company_id`.
    """
    descriptions = getattr(query, "column_descriptions", None) or []
    entities = []
    for description in descriptions:
        entity = description.get("entity")
        if entity is not None and entity not in entities:
            entities.append(entity)

    if not entities:
        raise ScopeError(
            "scoped() needs a query over mapped entities; got a query with "
            "no entity to constrain."
        )

    for entity in entities:
        if not issubclass(entity, CompanyScoped):
            raise ScopeError(
                f"{entity.__name__} is not CompanyScoped, so it cannot be "
                f"company-scoped. Add the mixin (and a migration) or do not "
                f"route this query through scoped()."
            )
        query = query.filter(entity.company_id == membership.company_id)

    return query


def active_memberships(db, user: User) -> list[CompanyMembership]:
    """Every membership `user` currently holds, across all companies.

    ONE query — this runs on every login (see
    `site_settings_service.two_factor_required_for`) as well as behind the
    company switcher. The expiry test is applied in Python rather than in SQL
    so that `CompanyMembership.is_active` stays the single definition of
    "active"; the index does the work that matters, and a person is in a
    handful of companies, not thousands.
    """
    rows = (
        db.query(CompanyMembership)
        .filter(
            CompanyMembership.user_id == user.id,
            CompanyMembership.revoked_at.is_(None),
        )
        .all()
    )
    return [row for row in rows if row.is_active()]


def active_membership_in(db, user: User, company_id) -> Optional[CompanyMembership]:
    """`user`'s active membership in one company, or None.

    None covers every way of not having access — no row, revoked, expired,
    or a company that does not exist — because the caller must answer all
    four identically (404) and a richer return type would invite it not to.
    """
    row = (
        db.query(CompanyMembership)
        .filter(
            CompanyMembership.user_id == user.id,
            CompanyMembership.company_id == company_id,
            CompanyMembership.revoked_at.is_(None),
        )
        .first()
    )
    return row if row is not None and row.is_active() else None


def roles_requiring_2fa(companies: Iterable[Company]) -> set[CompanyRole]:
    """The union of every company's `require_2fa_roles`, plus tax_advisor.

    `tax_advisor` is added unconditionally and cannot be configured away:
    the role exists to hand a company's books to someone who does not work
    there, and every install should be safe by default rather than safe once
    an admin has found the setting.
    """
    required: set[CompanyRole] = {CompanyRole.tax_advisor}
    for company in companies:
        for value in company.require_2fa_roles or []:
            try:
                required.add(CompanyRole(value))
            except ValueError:
                # A role name that no longer exists — left over from a
                # renamed enum value, say. Ignored rather than raised: a
                # stale entry in a settings list must not make logins fail.
                continue
    return required
