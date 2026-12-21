"""The wire shapes for the stops of a project (multi-stop projects)."""

import datetime as dt
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..models.project import STOP_STATUSES

StopStatus = Literal["planning", "confirmed", "done", "cancelled"]
MoveKind = Literal["strip", "budget", "document"]

assert set(StopStatus.__args__) == set(STOP_STATUSES), (
    "schemas/project_stop.py lists different stop statuses from models/project.py"
)


class StopCounts(BaseModel):
    strips: int
    budgets: int
    quotes: int
    #: Invoices and credit notes.
    invoices: int
    call_sheets: int


class StopResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    position: int
    status: str
    client_party_id: Optional[uuid.UUID] = None
    #: Resolved for the screen; empty means the project's customer applies.
    client_name: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool
    #: Derived from the stop's strips; both None while it has none.
    start_date: Optional[dt.date] = None
    end_date: Optional[dt.date] = None
    counts: StopCounts
    created_at: dt.datetime
    updated_at: dt.datetime


class StopList(BaseModel):
    stops: list[StopResponse]
    #: What the project calls its stops, as stored (None = the app's default).
    stop_label: Optional[str] = None
    stop_label_plural: Optional[str] = None
    #: Project-level things that exist and could move into a first stop, so the
    #: dialog can say "2 budgets, 1 quote" without a second request.
    project_level: StopCounts


class MoveIntoNew(BaseModel):
    """The first-stop choices: what already on the project moves into the new stop."""

    model_config = ConfigDict(extra="forbid")

    strips: bool = False
    budgets: bool = False
    quotes: bool = False
    invoices: bool = False


class StopCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    status: StopStatus = "planning"
    client_party_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None
    move: Optional[MoveIntoNew] = None


class StopUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    status: Optional[StopStatus] = None
    client_party_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None
    position: Optional[int] = Field(default=None, ge=0)


class StopDuplicate(BaseModel):
    """Start a new stop from an existing one. `start_date` is where the first
    strip of the copy begins; required when the stop has strips."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    start_date: Optional[dt.date] = None


class StopMoveRequest(BaseModel):
    """Preview a move, or carry it out.

    `confirm` is false by default: a request without it changes nothing and
    returns the plan, which is what the confirmation window shows. The second,
    explicit request with `confirm: true` is the move.
    """

    model_config = ConfigDict(extra="forbid")

    kind: MoveKind
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    #: None = project level.
    to_stop_id: Optional[uuid.UUID] = None
    confirm: bool = False
    reason: Optional[str] = Field(default=None, max_length=500)


class StopMoveItem(BaseModel):
    kind: str
    id: uuid.UUID
    label: str
    from_stop_id: Optional[uuid.UUID] = None
    to_stop_id: Optional[uuid.UUID] = None
    #: A finalized document: its content is not touched by the move.
    finalized: bool = False
    #: Travels with a row that was asked for (another version, a credit note).
    follows: bool = False
    #: Already listed where it is going, so nothing changes for it.
    unchanged: bool = False


class StopMoveResponse(BaseModel):
    moved: bool
    to_stop_id: Optional[uuid.UUID] = None
    to_stop_name: Optional[str] = None
    items: list[StopMoveItem]
    notes: list[str]
    changed: int


# ─── Figures (slice 3) ──────────────────────────────────────────────────────

from ..core.money import Money  # noqa: E402


class FigureBudget(BaseModel):
    """What the stop's counted budget says. `budget_id` is None when the stop
    has no budget: the screen says "no budget", never 0."""

    budget_id: Optional[uuid.UUID] = None
    budget_name: Optional[str] = None
    #: How many active budgets the stop has. More than one means the newest
    #: is counted and the screen says so.
    budget_count: int = 0
    #: The quote as locked (net) and with accepted extras (net).
    baseline_net: Optional[Money] = None
    net_with_extras: Optional[Money] = None
    estimate_cost: Optional[Money] = None
    extras_proposed: Money
    extras_accepted: Money
    committed_open: Optional[Money] = None
    actual: Optional[Money] = None
    remaining: Optional[Money] = None
    forecast_cost: Optional[Money] = None
    forecast_margin: Optional[Money] = None


class FigureQuotes(BaseModel):
    count: int
    quoted_net: Money
    accepted_net: Money


class FigureInvoices(BaseModel):
    count: int
    invoiced_net: Money
    credited_net: Money
    invoiced_gross: Money
    paid: Money
    open: Money
    overdue: Money


class FigureSold(BaseModel):
    """What was promised to the customer ("verkauft"), net.

    Quotes count first. A budget that was sold without a quote counts at its
    locked price, once, and only when no quote was made from it (`source` says
    which). Accepted extras are billed on top of either (Mathias, 2026-12-18)."""

    #: "quotes" | "budget" | "none". "none" = nothing sold yet: the screen
    #: says "No quote yet", and every figure below is None, never 0.
    source: Literal["quotes", "budget", "none"]
    quoted_net: Money
    from_budget_net: Money
    extras_agreed_net: Optional[Money] = None
    #: Quoted (or from budget) plus accepted extras. None when `source` is "none".
    total_net: Optional[Money] = None


class FigureBilled(BaseModel):
    """What was invoiced, net of credit notes, and what is left to invoice."""

    invoiced_net: Money
    credited_net: Money
    #: Invoiced less credit notes.
    billed_net: Money
    paid: Money
    open: Money
    overdue: Money
    #: Sold less billed, never below 0. None when nothing is sold or the
    #: extras cannot be seen by this role (then the number would be wrong).
    to_bill_net: Optional[Money] = None
    #: Billed more than was sold: the screen says so instead of a negative.
    billed_above_sold: bool = False


class FigureMargin(BaseModel):
    """Margin as money and as a share of sold. Each is None unless every part
    it is built from is visible to this role and exists."""

    #: Sold less forecast cost (EFC): the headline.
    forecast_net: Optional[Money] = None
    forecast_percent: Optional[Money] = None
    #: Billed less spent so far: the cash-style number under the headline.
    so_far_net: Optional[Money] = None
    so_far_percent: Optional[Money] = None


class FigureStatus(BaseModel):
    """How the stop is doing, decided on the server so the screen never
    compares money. `over`: forecast cost above the cost estimate. `watch`:
    spent at 90 % of the estimate or more. `ok`: neither. `none`: there is
    no budget to judge by (or the role may not see it)."""

    level: Literal["ok", "watch", "over", "none"]
    #: Forecast less estimate when `over`.
    over_by: Optional[Money] = None
    #: Spent as a share of the estimate; None without an estimate.
    spent_percent: Optional[Money] = None


class StopFigures(BaseModel):
    """One stop's figures, or the project level's (`stop_id` None)."""

    stop_id: Optional[uuid.UUID] = None
    name: Optional[str] = None
    budget: Optional[FigureBudget] = None
    quotes: Optional[FigureQuotes] = None
    invoices: Optional[FigureInvoices] = None
    sold: Optional[FigureSold] = None
    billed: Optional[FigureBilled] = None
    margin: Optional[FigureMargin] = None
    status: FigureStatus = FigureStatus(level="none")


class ProjectFigures(BaseModel):
    currency: str
    stops: list[StopFigures]
    project_level: StopFigures
    #: Everything summed: the stops and the project level.
    total: StopFigures
    #: The project-level quote(s) beside the sum of the stops' quotes. Both
    #: are estimates by design (decision 1); the difference is shown, never
    #: enforced.
    overall_quoted_net: Optional[Money] = None
    stops_quoted_net: Optional[Money] = None
    difference_net: Optional[Money] = None


class StopDuplicateResponse(BaseModel):
    stop: StopResponse
    strips: int
    budgets: int
    notes: list[str]
