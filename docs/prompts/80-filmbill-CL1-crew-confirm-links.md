# 80 — CL1: Crew confirm links, slice 1 (API)

Written by Claude from Mathias's messages of 2026-12-18 and 2026-12-20 ("continue all open topics"). Design: `docs/design/crew-confirm-links.md`; decision D300. All of CLAUDE.md applies. Mathias's 12 questions were not answered: every default in the design is built and recorded as `[Guessing]`.

1. **Migration 0066.** `crew_links` (one live link per assignment, token stored as hash and encrypted), `crew_link_events` (UPDATE and TRUNCATE refused by trigger; DELETE only through the cascade from a deleted project), `notificationtype` gains `crew`.
2. **Service.** `services/crew_link_service.py` (terms, the terms hash, state, answer, change request, updates, calendar entry, chips) and `services/crew_link_email_service.py` (wording in English and German, one message per address, the link must stay in the text). The status moves through `crew_assignment_service.set_status` with an `Actor` that has no user.
3. **Public routes** (`routers/crew_links_public.py`, no login, under `/confirm/{token}`): read, answer, change request, updates on/off, `job.ics`. A read never changes anything. Wrong address 404, 30 in ten minutes 429, answers limited to 10 an hour per link.
4. **Producer routes** (`routers/crew_links.py`, `projects.edit` + `parties.view`): chips, make/copy/rotate the link, compose and send the email. Mail kind `crew_link` in the mail log.
5. **Tests.** `tests/test_crew_links.py`, real PostgreSQL and a real SMTP server: GET is a read, answers go through the booking path, stale answers are refused, expiry, cancellation, rotation, rate limits, headers, calendar entry parsed by `icalendar`, the real worker sends one message per address, cross-company. Isolation cases and the surface snapshot updated.

Not built (later slices): the web page `/c/[token]`, the producer's chips and Ask window, approved call sheets with automatic updates, the reminder button.

**Assumptions to confirm** ([Guessing]): yes books straight away; the link lasts 7 days past the last day; German wording uses Sie; the page shows only role, strip, days, call/wrap, place and the producer's contact.
