# 80 — CL1: Crew confirm links, slice 1 (API)

Written by Claude from Mathias's messages of 2026-12-18 and 2026-12-20 ("continue all open topics"). Design: `docs/design/crew-confirm-links.md`; decision D301. All of CLAUDE.md applies. Mathias's 12 questions were not answered: every default in the design is built and recorded as `[Guessing]`.

1. **Migration 0067.** `crew_links` (one live link per assignment, token stored as hash and encrypted), `crew_link_events` (UPDATE and TRUNCATE refused by trigger; DELETE only through the cascade from a deleted project), `notificationtype` gains `crew`.
2. **Service.** `services/crew_link_service.py` (terms, the terms hash, state, answer, change request, updates, calendar entry, chips) and `services/crew_link_email_service.py` (wording in English and German, one message per address, the link must stay in the text). The status moves through `crew_assignment_service.set_status` with an `Actor` that has no user.
3. **Public routes** (`routers/crew_links_public.py`, no login, under `/confirm/{token}`): read, answer, change request, updates on/off, `job.ics`. A read never changes anything. Wrong address 404, 30 in ten minutes 429, answers limited to 10 an hour per link.
4. **Producer routes** (`routers/crew_links.py`, `projects.edit` + `parties.view`): chips, make/copy/rotate the link, compose and send the email. Mail kind `crew_link` in the mail log.
5. **Tests.** `tests/test_crew_links.py`, real PostgreSQL and a real SMTP server: GET is a read, answers go through the booking path, stale answers are refused, expiry, cancellation, rotation, rate limits, headers, calendar entry parsed by `icalendar`, the real worker sends one message per address, cross-company. Isolation cases and the surface snapshot updated.

Slices 2–3 (web): the public page `/c/[token]` and the producer's chips, Ask window, Copy link and Ask everyone.

Slice 4 (migration 0068, decision D303): approved call sheets. `call_sheet_approvals` and `call_sheet_deliveries`, permission `callsheets.approve`, `GET/POST .../revisions/{n}/approve(/preview|/stop)`, `POST /projects/{id}/crew/{assignment_id}/link/updates`, the crew page's call sheet section (PDF after a yes, "Got it"), the Approve window and badges on the call sheet screen, Celery `callsheet_approvals.run` (delayed, `apply_async(countdown)`) and `.run_due` (every 5 minutes, catches what a restart lost).

Change after Mathias's answers (2026-12-23, decision D317): a yes books nobody. New page state `available`; `scheduled` bookings stay so until the producer books; booking sends the approved call sheet (`catch_up_booked` on the single and bulk status routes); a producer's decline or removal shows "You are not booked for this job". No migration.

Outcome emails (2026-12-23, decision D318, migration 0075): "you're booked" and "not this time", from the crew row or for several at once, text shown before sending.

Not built: automatic reminders (backlog L3; the manual Remind button exists).

**Assumptions to confirm** ([Guessing]): the link lasts 7 days past the last day; German wording uses Sie; the page shows only role, strip, days, call/wrap, place and the producer's contact.
