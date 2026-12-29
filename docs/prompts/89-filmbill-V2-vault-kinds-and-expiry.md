# 89 — V2: kinds of document and expiry reminders

Written by Claude from `docs/design/document-vault.md` §3 and §6, and the coordinator's brief of 2026-12-29. Migration 0093. All of CLAUDE.md applies.

1. **`vault_kinds`**: the ten kinds seeded per company on first use; a company changes how each is watched, makes its own, puts its own away. A file's `kind` stays a key.
2. **`vault_expiry_notices`** + hourly beat job `vault_expiry.run` (maintenance queue). In-app notices only, in the company's own day, one per person, version, date and step; a late document gets only its tightest step; **only people who can open the folder** are told (`Access._level_for`). A corrected date restarts the steps.
3. **No longer needed** on a file; an editable owner (who is told), owner/admin only.
4. **Shoot check**: a project document that ends before the project's (or stop's) last shoot day says so (`ends_before_shoot`).
5. **Web**: Settings → Documents, kind menus from the API, a `?file=` address that opens a document (the notice link), amber chips, the `vault` bell icon.
6. **Fix (V1)**: the file sheet treated the *last* version in the API's list as current; the API lists newest first, so a document with two versions had its dates edited on the oldest. A test with two versions now covers it (and fails with the old line).

Not built: mail for reminders, a dashboard widget, calendar entries, per-person notification setting for documents.
