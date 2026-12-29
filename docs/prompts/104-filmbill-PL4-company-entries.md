# PL4: company entries

Fourth slice of the Planner (design: `docs/design/planner.md` §2.3, order agreed 2026-12-29). Decision D353.

## Built
- Tables `company_entries`, `company_entry_people`, `company_entry_gear` (migration 0098), audited.
- `/planner/entries` (read, create, change, remove, options); permissions `entries.view`, `entries.edit`.
- Availability: `crew_assignment_service.occupations` and `gear_booking_service.load` read entries, so every
  existing clash and overbooking warning counts them. Equipment holders may now have no project.
- Calendar feed: opt-in category `entries`, titles only.
- Planner: layer "Company entries", `Add entry`, a dialog that opens from any entry (`?entry=`).

## Not built
- Hours: entries are whole days.
- Entries on the dashboard calendar widget.
- Who may write entries was asked on a card (default: owners, admins, producers).
