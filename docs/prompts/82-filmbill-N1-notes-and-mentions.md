# 82 — N1: Notes and @mentions

Written by Claude from Mathias's answers of 2026-12-18. Design: `docs/design/notes-and-tasks.md`; decision D303. All of CLAUDE.md applies. Built on the phone shell (PH1) and the Documents sub tabs (PH5).

1. **Migration 0068.** `project_notes` (project, stop or day, parent, author, body, management_only, soft delete), `note_mentions`, enum values `note` and `task`.
2. **API.** `routers/notes.py`, `services/note_service.py`: list (project / stop with its days / day), people who may be mentioned, create, edit (author), remove (author, owner, admin). Permission keys `notes.view`, `notes.edit`.
3. **Telling people.** In-app `Notification` (type `note`) and a mail through `tasks/email_tasks.send_notification_email`, each gated by the new `mentions` preference category. Management-only text never in a mail.
4. **Web.** Project → Documents → Notes: scope chips, thread list, composer fixed under it with an @ button and a picker, scope picker, "Management only", reply, edit, remove; Settings → Notifications gets the Mentions control. English and German. Phone: 44 px targets, 16 px text, composer above the home bar.
5. **Tests.** Real PostgreSQL and a real SMTP server through the real worker; four mutation checks each show a FAIL line. Cross-company case for every route. Web: the picker, the stored `@[id]` text, refusals shown in the server's words.

Not built: Notes button on a stop's screen and a day's panel, mention groups, files (vault).
