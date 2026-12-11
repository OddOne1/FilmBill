# P70 — DASH5: dashboard fixes after the first test

Mathias tested the dashboard on 2026-12-11 and asked for six changes (decision D291):

1. My schedule: every entry is a clickable bubble to that project's calendar; "Open my schedule" still goes to `/my/schedule`.
2. Remove the Shortcuts widget (backend registry and defaults, web widget, catalogue keys). Stored `shortcuts` entries are dropped on read.
3. Customize mode: the whole widget header is the drag handle.
4. Very wide screens: no `max-w` around the grid.
5. Bug: the Size setting did nothing. Cause: the `md:col-span-*` classes lived in `lib/dashboard/layout.ts`, outside Tailwind's `content` list. Fix: they live in `components/dashboard/widget-frame.tsx`; `widths.test.ts` compiles the real stylesheet from the real config (tests excluded, because a test quoting the class would hide the bug). Default widgets are all Small.
6. A widget scoped to one project shows "Calendar – PROJECT" (`dashboard.widgetForProject`).

No migration, no new route, no schema change.
