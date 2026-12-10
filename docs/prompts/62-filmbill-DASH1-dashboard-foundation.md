# 62 — DASH1: the dashboard foundation (per-person widget layout)

Written by Claude from Mathias's request of 2026-12-10 ("a customizable dashboard that every user can adjust to their liking with calendars, project overviews, open to-dos") and his answers the same evening. Design: `docs/design/dashboard.md`; decision D275. All of CLAUDE.md applies.

## This step
1. **Storage.** `user_dashboards` (migration 0050): one row per person per company, `layout` JSONB (`{widgets: [{id, type, size, settings}]}`), no row until a person customizes.
2. **API.** `GET /dashboard` (layout or the role's default, plus the catalogue of widgets the person may add), `PUT /dashboard` (validates types, permissions, sizes, option values, at most 24 widgets), `DELETE /dashboard` (reset). Permission `company.view`; the person and company are always the caller's own.
3. **Page.** `Dashboard` component with Customize / Add widget / Reset / Cancel / Done; drag with `@dnd-kit`, Move earlier / later buttons, size and option selects, remove. Widgets: **Shortcuts**, **Notifications**, **My schedule**. Every string is a catalogue key (English and German).

## Next steps
DASH2 To-dos (derived "Needs attention", hide for a week) with a project setting; DASH3 Calendar; DASH4 Budget overview.
