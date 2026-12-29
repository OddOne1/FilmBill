import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from .config import settings
from .routers import (
    admin,
    audit,
    auth,
    budget_tracking,
    budgets,
    calc,
    call_sheets,
    catalog,
    companies,
    crew,
    crew_assignments,
    crew_links,
    crew_links_public,
    time_tracking,
    notes,
    receipts,
    vault,
    tasks,
    calendar_connections,
    calendar_sync,
    devices,
    documents,
    email_settings,
    events,
    files,
    gear_bookings,
    health,
    locations,
    notifications,
    dashboard,
    planner,
    planner_entries,
    finance,
    year_plan,
    number_series,
    parties,
    project_calendar,
    project_stops,
    project_locations,
    projects,
    deliverables,
    delivery_notes,
    letters,
    order_confirmations,
    purchase_orders,
    dunning,
    invoices,
    quotes,
    recurring,
    setup,
    site_settings,
    tax,
    team,
    users,
)
from .services.s3_service import ensure_bucket_exists
from .middleware.global_rate_limit import GlobalRateLimitMiddleware
from .middleware.setup_guard import SetupGuardMiddleware
from .middleware.account_gate import AccountGateMiddleware
from .middleware.no_cache_errors import NoCacheErrorsMiddleware
from .core.i18n import LanguageMiddleware, translate

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Waits for object storage and returns False rather than raising if it
    # never answers — see services/s3_service.ensure_bucket_exists for why a
    # degraded start beats a crash loop. The return value is deliberately not
    # acted on here: the function has already logged, and there is nothing
    # this layer could usefully do with it that is not worse than starting.
    ensure_bucket_exists()
    yield

_disable_docs = os.getenv("DISABLE_DOCS", "").lower() in ("true", "1", "yes")

app = FastAPI(
    title="FilmBill API",
    description="Billing, accounting and production-resource API for film, photo and media production companies",
    version="0.1.0",
    lifespan=lifespan,
    contact={"name": "FilmBill", "url": "https://github.com/OddOne1/filmbill"},
    license_info={"name": "AGPL-3.0-or-later"},
    docs_url=None if _disable_docs else "/docs",
    redoc_url=None if _disable_docs else "/redoc",
    openapi_url=None if _disable_docs else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        settings.frontend_url,
        "http://localhost:3100",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GlobalRateLimitMiddleware)
# added BEFORE SetupGuardMiddleware, which by Starlette's
# front-insertion rule makes it the INNER of the two. That order is the
# intended one: an instance with no superadmin at all should answer "not set
# up yet", not "your account setup is incomplete", and the outer guard
# short-circuits before this one ever looks at a token.
app.add_middleware(AccountGateMiddleware)
app.add_middleware(SetupGuardMiddleware)
# Added LAST on purpose. Starlette's add_middleware inserts at the front of
# the stack, so the last one added is the OUTERMOST: this therefore sees the
# final status of every response, including the 429s the rate limiter
# returns and anything the setup guard short-circuits before a route is ever
# reached. Added earlier in this list, it would miss exactly those.
app.add_middleware(NoCacheErrorsMiddleware)
# Outermost of all: the language is read from Accept-Language before anything
# else runs, so every sentence below it, middleware answers included, can be
# in the language of the person who asked (core/i18n.py).
app.add_middleware(LanguageMiddleware)


@app.exception_handler(StarletteHTTPException)
async def _localised_http_exception(request, exc: StarletteHTTPException):
    """Every HTTP error's sentence in the request's language, when the catalogue
    has it; unchanged otherwise."""
    if isinstance(exc.detail, str):
        exc.detail = translate(exc.detail)
    return await http_exception_handler(request, exc)

# Registered here and nowhere else. tests/test_openapi_surface.py pins the
# resulting tag set and the full path list against a committed snapshot, so
# adding a router is a deliberate, reviewable act rather than something that
# widens the public API by accident.
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(setup.router)
app.include_router(companies.router)
app.include_router(number_series.router)
app.include_router(parties.router)
app.include_router(crew.router)
app.include_router(crew_assignments.router)
app.include_router(crew_links.router)
app.include_router(crew_links_public.router)
app.include_router(time_tracking.router)
app.include_router(notes.router)
app.include_router(vault.router)
app.include_router(receipts.router)
app.include_router(tasks.router)
app.include_router(calendar_sync.router)
app.include_router(calendar_connections.router)
app.include_router(team.router)
app.include_router(devices.router)
app.include_router(gear_bookings.router)
app.include_router(locations.router)
app.include_router(project_locations.router)
app.include_router(documents.router)
app.include_router(call_sheets.router)
app.include_router(projects.router)
app.include_router(project_calendar.router)
app.include_router(project_stops.router)
app.include_router(budgets.router)
app.include_router(budget_tracking.router)
app.include_router(quotes.router)
app.include_router(dunning.router)
app.include_router(recurring.router)
app.include_router(deliverables.router)
app.include_router(purchase_orders.router)
app.include_router(delivery_notes.router)
app.include_router(letters.router)
app.include_router(order_confirmations.router)
app.include_router(invoices.invoices_router)
app.include_router(invoices.credit_notes_router)
app.include_router(catalog.router)
app.include_router(calc.router)
app.include_router(tax.router)
app.include_router(audit.router)
app.include_router(admin.router)
app.include_router(notifications.router)
app.include_router(dashboard.router)
app.include_router(planner.router)
app.include_router(planner_entries.router)
app.include_router(finance.router)
app.include_router(year_plan.router)
app.include_router(events.router)
app.include_router(site_settings.router)
app.include_router(email_settings.router)
app.include_router(files.router)
app.include_router(health.router)
