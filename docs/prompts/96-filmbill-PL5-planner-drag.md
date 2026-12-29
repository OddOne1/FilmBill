# PL5: drag and drop in the Planner

Fifth slice of the Planner (design: `docs/design/planner.md`, order agreed 2026-12-29). Decision D345.

## Built
- Month view: drag a task (due date) or a company entry (all of it) to another day; tray of undated tasks.
- `POST /planner/entries/{id}/move`; task events carry the task's id in `subject_id`.
- `components/planner/planner-month.tsx` with `@dnd-kit` (already a dependency; MIT).

## Not built
- Dragging project days or bookings (asked on a card; default no).
- A week view with hours, and with it a calendar library (design §4).

## Testing note
jsdom has no layout, so the unit tests call the real `DndContext`'s `onDragEnd`. The pointer drag itself was
run in Chromium against a local stack (mouse); touch and keyboard were not tried.
