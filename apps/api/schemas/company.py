"""Request and response shapes for companies and memberships.

Money is not here yet — nothing in P0b-1 carries an amount — but the rule it
will follow is set by `default_currency` being a plain ISO code and by nothing
in this file inventing a numeric type. When amounts arrive (P0b-2) they
serialise as strings, via `core/money.py` (CLAUDE.md rule 1).
"""

import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from ..core.iban import InvalidIBAN, validate_iban
from ..core.countries import normalise_country
from ..core.money import Quantity
from ..models.company import CompanyRole


# ─── Accounting vocabularies ────────────────────────────────────────────────
#
# `Literal` rather than `str`, and that choice is worth one line: it is what
# puts `"ear" | "double_entry"` into the OpenAPI document and therefore into
# `apps/web/types/api.gen.ts`, so the selector on the Accounting screen is
# typed by the API rather than by a list somebody retyped. A `str` here would
# generate `string` and the two lists would start drifting the same afternoon.
#
# The two placeholder lists — charts of accounts and export formats — are
# deliberately NOT Literals. Their real options come from region packs
# (CLAUDE.md rule 7), so pinning today's stand-ins into the schema would make
# the region pack a schema change.

#: Einnahmen-Ausgaben-Rechnung, or double-entry bookkeeping.
BookkeepingMode = Literal["ear", "double_entry"]
#: Soll-Versteuerung (VAT owed when invoiced) or Ist-Versteuerung (when paid).
VatTiming = Literal["soll", "ist"]
#: Which date decides the period a document is archived under.
ArchiveDateBasis = Literal["invoice_date", "payment_date"]


class CompanyBase(BaseModel):
    """The editable face of a company. Shared by create and update.

    Every field except `legal_name` is optional in both directions, and the
    update schema below turns the rest optional too — a settings form that
    PATCHes one field must not be able to blank the other twenty by omitting
    them.
    """

    legal_name: str = Field(min_length=1, max_length=255)
    trading_name: Optional[str] = Field(default=None, max_length=255)
    legal_form: Optional[str] = Field(default=None, max_length=64)
    register_number: Optional[str] = Field(default=None, max_length=64)
    register_court: Optional[str] = Field(default=None, max_length=255)
    vat_id: Optional[str] = Field(default=None, max_length=32)
    tax_number: Optional[str] = Field(default=None, max_length=64)
    address_street: Optional[str] = Field(default=None, max_length=255)
    address_zip: Optional[str] = Field(default=None, max_length=32)
    address_city: Optional[str] = Field(default=None, max_length=255)
    #: ISO 3166-1 alpha-2, upper-cased on the way in so that "at" and "AT"
    #: cannot both exist as the key a region pack is looked up by.
    address_country: Optional[str] = Field(default=None, min_length=2, max_length=2)
    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=64)
    website: Optional[str] = Field(default=None, max_length=255)
    default_currency: str = Field(default="EUR", min_length=3, max_length=3)
    default_language: str = Field(default="de", min_length=2, max_length=5)
    fiscal_year_start_month: int = Field(default=1, ge=1, le=12)
    timezone: str = Field(default="UTC", max_length=64)

    @field_validator("default_currency")
    @classmethod
    def _upper(cls, value: Optional[str]) -> Optional[str]:
        return value.upper() if value else value

    @field_validator("address_country")
    @classmethod
    def _country(cls, value: Optional[str]) -> Optional[str]:
        return normalise_country(value)


class CompanyCreate(CompanyBase):
    pass


class CompanyUpdate(BaseModel):
    """Every field optional, including `legal_name`.

    Not `CompanyBase` with defaults: a PATCH needs to distinguish "not sent"
    from "sent as the default", and a subclass carrying `default_currency =
    "EUR"` would silently reset a company that trades in CHF whenever anyone
    saved the address form.
    """

    model_config = ConfigDict(extra="forbid")

    legal_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    trading_name: Optional[str] = Field(default=None, max_length=255)
    legal_form: Optional[str] = Field(default=None, max_length=64)
    register_number: Optional[str] = Field(default=None, max_length=64)
    register_court: Optional[str] = Field(default=None, max_length=255)
    vat_id: Optional[str] = Field(default=None, max_length=32)
    tax_number: Optional[str] = Field(default=None, max_length=64)
    address_street: Optional[str] = Field(default=None, max_length=255)
    address_zip: Optional[str] = Field(default=None, max_length=32)
    address_city: Optional[str] = Field(default=None, max_length=255)
    address_country: Optional[str] = Field(default=None, min_length=2, max_length=2)
    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=64)
    website: Optional[str] = Field(default=None, max_length=255)
    default_currency: Optional[str] = Field(default=None, min_length=3, max_length=3)
    default_language: Optional[str] = Field(default=None, min_length=2, max_length=5)
    fiscal_year_start_month: Optional[int] = Field(default=None, ge=1, le=12)
    timezone: Optional[str] = Field(default=None, max_length=64)
    #: Which company roles must have 2FA here. `tax_advisor` may be listed
    #: and is redundant — that role always requires it (§4).
    require_2fa_roles: Optional[list[CompanyRole]] = None
    #: Whether this company's tax advisor also gets reports and exports.
    tax_advisor_reports: Optional[bool] = None
    # ── Accounting (P0b-2) ───────────────────────────────────────────
    #
    # Stored, and read by nothing. See the model's own comment and
    # migration 0006: these are answers, not behaviour, until P6.
    bookkeeping_mode: Optional[BookkeepingMode] = None
    vat_timing: Optional[VatTiming] = None
    kleinunternehmer: Optional[bool] = None
    chart_of_accounts_template: Optional[str] = Field(default=None, max_length=64)
    export_format: Optional[str] = Field(default=None, max_length=64)
    archive_date_basis: Optional[ArchiveDateBasis] = None
    month_approval_enabled: Optional[bool] = None
    #: UI-2: `en` — items are named in English; `en+de` — a new item needs
    #: a German name too. Changing it never rewrites a stored name.
    item_name_languages: Optional[Literal["en", "en+de"]] = None
    #: D382: the maps printed on call sheets and used for hotel routes.
    map_provider: Optional[Literal["both", "google", "osm"]] = None
    #: Q1: how many days a new quote is valid for, and the managing
    #: directors printed in the document footer.
    quote_valid_days: Optional[int] = Field(default=None, ge=1, le=365)
    managing_directors: Optional[str] = Field(default=None, max_length=255)

    @field_validator("default_currency")
    @classmethod
    def _upper(cls, value: Optional[str]) -> Optional[str]:
        return value.upper() if value else value

    @field_validator("address_country")
    @classmethod
    def _country(cls, value: Optional[str]) -> Optional[str]:
        return normalise_country(value)


class CompanyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    legal_name: str
    trading_name: Optional[str] = None
    legal_form: Optional[str] = None
    register_number: Optional[str] = None
    register_court: Optional[str] = None
    vat_id: Optional[str] = None
    tax_number: Optional[str] = None
    address_street: Optional[str] = None
    address_zip: Optional[str] = None
    address_city: Optional[str] = None
    address_country: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    website: Optional[str] = None
    default_currency: str
    default_language: str
    fiscal_year_start_month: int
    timezone: str
    logo_s3_key: Optional[str] = None
    require_2fa_roles: list[CompanyRole] = []
    tax_advisor_reports: bool = False
    bookkeeping_mode: BookkeepingMode = "ear"
    vat_timing: VatTiming = "soll"
    kleinunternehmer: bool = False
    chart_of_accounts_template: Optional[str] = None
    export_format: Optional[str] = None
    archive_date_basis: ArchiveDateBasis = "invoice_date"
    month_approval_enabled: bool = False
    item_name_languages: str = "en"
    map_provider: str = "both"
    quote_valid_days: int = 30
    managing_directors: Optional[str] = None
    created_at: datetime
    archived_at: Optional[datetime] = None


class CompanySummary(BaseModel):
    """One entry in the company switcher.

    Carries the caller's own role and the permissions it implies, so the web
    app can render navigation without a second request per company. That list
    is presentation only — every endpoint runs its own `require()`, so a
    client that ignored it would just be a client whose extra menu entries
    all answer 404.
    """

    id: uuid.UUID
    legal_name: str
    trading_name: Optional[str] = None
    display_name: str
    default_currency: str
    role: CompanyRole
    permissions: list[str]
    #: When the caller's own access to this company lapses. NULL for the
    #: usual case; the switcher shows it for a tax advisor so an access that
    #: is about to end is not a surprise.
    expires_at: Optional[datetime] = None


class MemberResponse(BaseModel):
    """A membership, as the Members screen shows it."""

    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    name: str
    role: CompanyRole
    status: str
    granted_at: datetime
    expires_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    #: Whether this row grants anything right now. Computed rather than left
    #: to the client to derive from the two timestamps above, because "is
    #: this person in" is the question the screen asks and two clients
    #: deriving it separately is how they come to disagree.
    is_active: bool
    #: Whether this person must have 2FA because of a role they hold, and
    #: whether they actually have it. Shown together so an owner can see at a
    #: glance that the advisor they invited has not finished enrolling.
    two_factor_enabled: bool = False


class MemberCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    role: CompanyRole
    #: Used only when the address has no account yet, to address the invite.
    name: Optional[str] = Field(default=None, max_length=255)
    #: When this access should lapse. The reason the column exists: a tax
    #: advisor is engaged for a period, not forever.
    expires_at: Optional[datetime] = None


class MemberUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Optional[CompanyRole] = None
    #: Present-but-null means "clear the expiry"; absent means "leave it".
    #: Pydantic cannot express that difference in the type, so the router
    #: reads `model_fields_set` — see `update_member`.
    expires_at: Optional[datetime] = None


# ─── Bank accounts ──────────────────────────────────────────────────────────


class BankAccountBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: "Production account", "Payroll" — what a human picks it by. Optional:
    #: a company with one account has no need to name it.
    label: Optional[str] = Field(default=None, max_length=255)
    bic: Optional[str] = Field(default=None, max_length=16)
    bank_name: Optional[str] = Field(default=None, max_length=255)
    #: Whether this is the account that goes on a document unless something
    #: says otherwise. Exactly one per company holds it, enforced server-side
    #: in `company_service.set_default_bank_account` — never by the client,
    #: which cannot make two writes atomic.
    is_default: bool = False


class BankAccountCreate(BankAccountBase):
    #: Validated here rather than in the router, so every write path gets the
    #: same rule and the same message. Structure plus ISO 7064 MOD-97-10
    #: check digits, with no network call — see `core/iban.py` for what that
    #: does and does not prove.
    iban: str = Field(min_length=1, max_length=64)

    @field_validator("iban")
    @classmethod
    def _check_iban(cls, value: str) -> str:
        try:
            # Returns the NORMALISED value, which is what gets stored. Storing
            # what was typed instead would leave some rows spaced and some
            # compact, and every later comparison quietly wrong.
            return validate_iban(value)
        except InvalidIBAN as exc:
            raise ValueError(str(exc)) from None

    @field_validator("bic")
    @classmethod
    def _tidy_bic(cls, value: Optional[str]) -> Optional[str]:
        # Upper-cased and de-spaced, not validated. A BIC has a structure, but
        # it is optional on a SEPA transfer and refusing a slightly odd one
        # would block a save for a field the payment does not need.
        return value.replace(" ", "").upper() if value else value


class BankAccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: Optional[str] = Field(default=None, max_length=255)
    iban: Optional[str] = Field(default=None, max_length=64)
    bic: Optional[str] = Field(default=None, max_length=16)
    bank_name: Optional[str] = Field(default=None, max_length=255)
    #: Present-and-true promotes this account and demotes the current default
    #: in the same transaction. Present-and-FALSE is refused by the router:
    #: a company must keep a default, and "no default" is not a state any
    #: document renderer has an answer for.
    is_default: Optional[bool] = None

    _check_iban = field_validator("iban")(
        lambda cls, value: (
            None if value is None else BankAccountCreate._check_iban(value)
        )
    )


class BankAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: Optional[str] = None
    iban: str
    #: The same IBAN in groups of four, as it is printed on a bank statement.
    #: Served rather than formatted client-side so the app and a PDF cannot
    #: group it differently.
    iban_formatted: str
    bic: Optional[str] = None
    bank_name: Optional[str] = None
    is_default: bool
    created_at: datetime


class CompanyProductionFeeResponse(BaseModel):
    """The production fee a new budget starts with (B1.2). Kept off
    `CompanyResponse` on purpose: every member may read the company, and a
    fee is a price decision Staff do not see."""

    #: NULL — no preset; a new budget starts without a fee.
    percent: Optional[Quantity] = None
    #: Empty means everything.
    kinds: list[str] = Field(default_factory=list)


class CompanyProductionFeeWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: NULL clears the preset.
    percent: Optional[Quantity] = None
    kinds: list[str] = Field(default_factory=list)
