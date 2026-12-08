# FilmBill

Self-hosted billing, accounting and production-resource software for film,
photo and media production companies.

Quotes, invoices and credit notes with a single calculation engine; gap-free
numbering; versioned documents that are never overwritten; an archive built
around what a tax advisor actually asks for; and Rentman-grade equipment and
crew handling as a first-class part of the product rather than an add-on.

Built by [YON Studio OG](https://yon.studio) (Vienna) for its own productions,
and open source so anyone else can run it on their own server.

> **Status: early, in active development.** The platform foundation, contacts,
> tax, catalog, projects with budgets and cost tracking, a crew and gear
> calendar, call sheets, **quotes**, and (first slice) **invoices and credit
> notes** (created from a quote or from nothing, numbered gap-free when
> finalized, with a stored PDF, payments recorded by hand) are built. Sending
> documents by email, partial and advance invoices and the accounting journal
> are not built yet, and there has been no release: nothing here should be
> used for real bookkeeping. See
> [`docs/prompts/INDEX.md`](docs/prompts/INDEX.md) for what has been built and
> [`docs/SCOPE.md`](docs/SCOPE.md) for where it is going.

---

## Why it exists

Production companies sit between two kinds of software that both fit badly.
General accounting tools know nothing about shoot days, rental factors, gear
that is double-booked, or an invoice whose service period is three weeks in
the future. Rental and planning tools know all of that and then hand the
numbers off to something else, where they are retyped.

FilmBill is one system for both halves, with the accounting side taken as
seriously as the planning side: Decimal money end to end, an audit trail from
the first release, and documents that are versioned rather than edited.

## What is here today

**Platform**

- **Accounts and security** — password and magic-code sign-in, invites,
  first-run setup, TOTP or email two-factor with backup codes
- **Companies and users** — several companies per instance, roles and
  permissions, every business record scoped to its company
- **Notifications and email** — in-app and email, SMTP or SES configurable at
  runtime, a mail log
- **Branding and documents** — workspace name, logos and theme colours, a
  document design engine, PDF rendering through Gotenberg
- **Audit trail and number series** — every state change is recorded;
  gap-free numbering is assigned inside the finalize transaction

**Business**

- **Contacts** — customers, suppliers and people, with tax IDs and
  verification
- **Tax** — region packs with rates and rules as data, company-defined rates
- **Catalog and equipment** — one list of items with ownership, rental
  prices, dependencies and alternatives
- **Projects** — production days, budgets, committed and actual costs
- **Crew and gear planning** — a project calendar with crew assignments and
  gear bookings that warn about overbooking, locations and hotels
- **Call sheets** — an editable sheet with released revisions and a PDF
- **Quotes** — from a budget or from scratch, finalized with a gap-free
  number, stored DE/EN PDF, accept, decline, withdraw and versions

Money is `Decimal` throughout, finalized documents are never overwritten, and
one calculation engine does all the arithmetic.

## Quick start (development)

Requires Docker Desktop.

```bash
git clone git@github.com:OddOne1/filmbill.git
cd filmbill
cp .env.example .env
docker compose -f docker-compose.dev.yml up --build
```

Then open <http://localhost:3100> and complete the setup wizard to create the
first administrator.

| Service | URL |
|---|---|
| Web | <http://localhost:3100> |
| API docs | <http://localhost:8100/docs> |
| Mailpit (catches all outgoing mail) | <http://localhost:8125> |
| MinIO console | <http://localhost:9101> |
| Gotenberg | internal network only, no published port |

Every port is offset from FreeFrame's defaults so both stacks can run side by
side on one machine.

### Running the tests

```bash
# API — inside the image, which is the environment they are written against
docker compose -f docker-compose.dev.yml run --rm api python -m pytest -q

# Web
pnpm install
pnpm --filter web test
pnpm --filter web lint
pnpm --filter web typecheck
```

## Production

```bash
cp .env.example .env.prod          # then edit it
docker compose --env-file .env.prod -f docker-compose.prod.yml build --no-cache
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d
```

Build and up are always two separate commands, and every buildable service is
rebuilt together — a stale worker image next to a fresh API is a failure mode
this project has already paid for once.

Set `DOMAIN` and `ACME_EMAIL` for automatic Let's Encrypt certificates via
Traefik; without them it serves plain HTTP.

## Documentation

| | |
|---|---|
| [`docs/SCOPE.md`](docs/SCOPE.md) | Product scope, data model, and the decisions log |
| [`docs/prompts/INDEX.md`](docs/prompts/INDEX.md) | What has been built, phase by phase |
| [`CLAUDE.md`](CLAUDE.md) | The engineering contract this repository is held to |

## Licence

AGPL-3.0-or-later — see [`LICENSE`](LICENSE).

The platform modules (auth, users, notifications, email, settings, branding)
are derived from [FreeFrame](https://github.com/Techiebutler/freeframe), which
is MIT-licensed. That licence still applies to those portions and is kept in
[`LICENSES/MIT-FreeFrame.txt`](LICENSES/MIT-FreeFrame.txt); [`NOTICE`](NOTICE)
records the exact upstream commit and what was copied.

If you run a modified FilmBill as a network service, the AGPL requires you to
offer your users the source of your modified version.
