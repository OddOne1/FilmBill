# 62 — DEL1: delete what was never issued

Written by Claude from Mathias's message of 2026-12-10: "currently there is no way to delete an invoice, a quote, a project, a callsheet even if it hasn't been fixed". Decision record: SCOPE D277.

## What is built
1. **Draft quote, invoice, credit note:** `POST /quotes|invoices|credit-notes/{id}/discard`, button **Delete draft…** with a confirmation window. Soft (`is_active`), audited as `<type>.discarded`; a draft revision (version 2+) is removed for real so Revise can reuse the version. Finalized: 409 that names the way out (credit note / withdraw).
2. **Call sheet:** `POST /call-sheets/{id}/discard` for a sheet that was never released (migration 0051 lets its events go; history stays append-only once released). A released sheet: Archive / Restore on the editor.
3. **Project:** `GET /projects/{id}/delete-check` and `POST /projects/{id}/discard`. Blocked by finalized documents, released call sheets, booked costs, another project's draft on one of its budgets; otherwise everything in it goes in one transaction (`services/purge.py`, foreign-key walk, `KNOWN_PROJECT_TABLES` trap test). Otherwise: **Archive instead**.
4. Shared web window `components/ui/delete-dialog.tsx`.

## Not built
Deleting finalized documents (never; BAO §132). A "Trash" with restore for deleted drafts. Deleting contacts, budgets on their own, crew or gear bookings.
