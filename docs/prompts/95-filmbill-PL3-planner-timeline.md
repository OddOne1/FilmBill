# PL3: the Planner's timeline

Third slice of the Planner (design: `docs/design/planner.md`, order agreed 2026-12-29). Decision D344.

## Built
- View switch Month | Timeline | List (`?view=timeline`), rows by project, person or equipment (`?rows=`).
- `components/planner/planner-timeline.tsx` on the existing `PlannerGrid`; no new library, no new request.
- `subject_id` on calendar events (the person when names are visible, the device), so rows are not merged by name.

## Not built
- Warnings and blocking: the timeline only shows. Clash warnings stay where they are.
- Days of other months, hours, dragging (PL5), company entries (PL4).
