# Notes, comments and tasks — design

**Status: proposal. Nothing is built.** From Mathias's brief (2026-12-18): notes and comments per project, per stop and per day, with @mentions that send a notification; a task list per project with an owner and a due date (permits, insurance, location contracts); and all of it, new and old, must work well on a phone. Full chat was considered and dropped: the crew already lives in WhatsApp and Signal, and notes with mentions give most of the value for a fraction of the work. Items marked **[Certain]** were read in the code, **[Likely]** is a strong inference, **[Guessing]** is a choice the brief did not make.

## The uncomfortable part first
- **[Certain] The app has no phone layout.** The shell is a fixed sidebar (192 px, or 52 px collapsed) with the page pushed right by a matching margin (`dashboard-shell.tsx`, `sidebar.tsx`), and the page height is `h-screen` (100vh), which in Safari on an iPhone is taller than the visible screen. On a 390 px phone the content gets about 200 px. Notes and tasks cannot "work well on a phone" until the shell does, so the phone shell is **slice 0**. It is **not built in this thread**: it belongs to the separate thread "Make every screen work on a phone", and notes and tasks are built on top of it.
- **[Certain] "All functions, new and old" is a separate, large job.** Forty-six web files use a responsive class at all; the budget editor, the planners, the quote editor and every table were built for a desktop. This design fixes the shell and builds notes and tasks properly; making the old screens good on a phone is an audit-and-fix sweep (§6), not a side effect.
- **[Certain] There is no push.** No service worker, no web manifest. A phone only hears about a mention by email or when the app is open. Real push is possible (§6), but not free.

## 1. What a person sees

**Project → Notes** (new tab). One list, newest at the bottom like a chat, with a text box fixed at the bottom of the screen. A chip row above the list filters the scope: **All · Project · each stop · each day** (days only appear once they have a note). The text box has a scope picker beside it (default: whatever the chips show). Every note shows the author, the time, its scope as a small tag ("Stop: Graz", "Day: 14 Mar") and, if edited, "edited". A note can have **replies** one level deep, so a thread stays readable; replies are not nested further.

**Notes where the work is.** A stop's screen and a day's panel in the calendar show a small "3 notes" button that opens the same list already filtered to that stop or day. A stop's list also shows the notes of its own days ("Notes in this stop"), so someone looking at Graz sees what was said about Graz Tuesday.

**@mentions.** Typing `@` opens a short list of people who may read this note; picking one inserts their name. On a phone keyboard `@` is awkward, so the text box also has an **@ button** that opens the same list as a bottom sheet. A mention notifies the person (§3). Names are stored as the person's id, so a renamed colleague is still found, and a person who later leaves shows as "former team member".

**Tasks: Project → Tasks** (new tab) and a **My tasks** dashboard widget. A task is a row: a checkbox, the title, who owns it, when it is due, and an optional stop. Open tasks first, overdue in red at the top, done tasks collapsed under "Done (12)". A quick-add line at the top takes a title; owner defaults to *you*, due date is optional, and the due-date field offers *Today · Tomorrow · Next Friday · Pick a date* chips before the calendar. Tapping a row opens the task: details text, owner, due date, stop, and the note it came from if any.

**From a note to a task.** Every note has "Make this a task": the note's text becomes the title, the owner and due date are asked, and the task keeps a link back to the note. This is the bridge between talking and doing, and the reason notes and tasks are designed together.

## 2. Data

All tables are company-scoped (`company_id`, `scoped()` helpers, rule 6), added by Alembic migrations (rule 9). Next free migration number on main is 0065; renumber on rebase and keep one head.

**`project_notes`**: `id`, `company_id`, `project_id` (always set), `stop_id` (nullable), `day_id` (nullable), `day_date` (nullable copy of the day's date), `parent_id` (nullable, a reply; the parent must be a top-level note of the same project), `author_id` (user), `body` (text, 4000 characters), `management_only` (bool), `created_at`, `edited_at`, `deleted_at`.
* At most one of `stop_id` and `day_id` (check constraint). A day belongs to a strip belongs to a stop, so the stop is *derived* for a day note, never stored twice. **[Likely]** days can disappear when a strip is removed: then `day_id` becomes null and the note stays on the project with "was on 14 Mar" from `day_date`, instead of being lost. A reply takes its parent's scope.
* **Plain text** with line breaks and links made clickable. No rich text, no editor library: less to break on a phone, nothing to add to the open-source list. A mention is stored in the body as `@[<user id>]` and the API sends the body already split into text and mention pieces, so the web page does no parsing of its own.
* **Deleting is soft** (`deleted_at`): the thread keeps its shape, the note shows "This note was removed", the text is no longer sent to anyone. Only the author, an owner or an admin may remove a note. Editing keeps no history **[Guessing]**; it is a conversation, not a document, so CLAUDE.md rule 3 (finalized documents) does not apply. Notes are **never printed on any document, never put on a call sheet, never emailed to the customer**; the only way a note leaves the app is a notification to a team member.

**`note_mentions`**: `note_id`, `user_id`, `notified_at`. One row per person per note. It is what makes "notify once, even if the note is edited" and "who was told" answerable.

**`tasks`**: `id`, `company_id`, `project_id`, `stop_id` (nullable), `title` (255), `details` (text, nullable), `owner_user_id`, `due_date` (nullable), `status` (`open` or `done`), `done_at`, `done_by`, `created_by`, `created_at`, `source_note_id` (nullable), `reminded_due_on`, `reminded_overdue_on` (dates, so each reminder goes out once).
* **One owner per task** (the brief says "an owner"). Several people on one thing = several tasks, or a note with mentions. Owners are team members with a login, because the owner is notified; a location manager who is only a contact is named in the details.
* **Links are real foreign keys, not a type-and-id pair.** `docs/design/dashboard.md` §6b sketched `linked_type` + `linked_id`. That is superseded here: a pair like that has no integrity (a deleted document leaves a dangling task) and every reader has to scope it by hand. Linking a task to a quote, an invoice or a call sheet later is one nullable column each, added when a screen needs it.
* Status is only open or done, and a done task can be reopened. **[Guessing]** A permit that is "applied for, waiting for the authority" is an open task with a note; a third status is not worth a state machine.

**Project delete.** Both tables hold working material of the project and must go with it: add `project_notes`, `note_mentions` and `tasks` to `KNOWN_PROJECT_TABLES` (`project_service.py`), or the delete test that compares the model's tables to that list fails, which is the point of that list.

## 3. Mentions and notifications

* **Who can be mentioned:** a company member who can read *that* note. A note on a project needs `projects.view` (everyone but the tax advisor). A `management_only` note is visible to owner, admin, accountant and producer, so staff cannot be mentioned on it, and the picker does not offer them. The server refuses a mention of someone who cannot read the note (422, a sentence naming the person), never silently drops it.
* **What happens:** a new `NotificationType` value **`note`** (and **`task`** for §4), each an Alembic enum migration on purpose, as the enum's own comment demands. The notification says who, where and the first line: "Anna mentioned you on Graz · Tuesday 14 Mar" with the note's text, linking to `/projects/<id>?tab=notes&note=<id>`, which opens the Notes tab scrolled to the note on a phone too.
* **Preferences.** `notification_prefs.CATEGORIES` is empty today and its comment says categories arrive with the events they describe, in the same change as their control on the settings page. So this adds `mentions` and `tasks` there and to Settings → Notifications (all on · in-app only · off), and every send goes through `should_create_notification`. A control that gates nothing is worse than none (the module's own lesson). Digest frequencies still do not exist and are treated as instant (existing behaviour).
* **Email.** `email_service.send_mention_notification` exists but is FreeFrame's (assets and comments). It is rewritten, not reused: FilmBill words, the recipient's display language (de/en), the same Celery email worker and mail log as quote and call sheet mails, one mail per mention, link only, and **the note text in the mail only when the note is not `management_only`** (mail is outside the app's access control). Replies notify the author of the note replied to and everyone mentioned in the reply.
* **Never notify** the author about their own mention, nor the same person twice for the same note. An edit that adds a mention notifies only the *added* person.
* **Refresh, no websockets.** The open Notes tab re-fetches every 30 seconds and on returning to the tab (SWR), and the bell already polls **[Likely]**. No presence, no typing indicator, no read receipts. If this ever feels slow, that is the case for push, not for building chat.

## 4. Tasks: reminders and where they show

* **Assigned to you** (by someone else): a `task` notification, same preferences category, same email rules.
* **Due tomorrow** and **overdue**: one notification each per task, sent by a daily beat job at 07:00 in the company's time zone **[Likely]** (the company has a time zone; the job uses it, not the server's). Done, reopened-with-a-new-date and re-assigned tasks reset their reminders. A task with no due date never reminds.
* **My tasks widget** on the dashboard: my open tasks across all projects, overdue first, with a checkbox and a quick-add line. It is separate from the existing "Needs attention" widget on purpose (D288): one is the app telling you, the other is people telling each other. Staff see this widget too: it shows only their own tasks.
* **Project → Tasks** shows everything on the project for those allowed to see it.
* **Starter lists** (slice N3): a company can keep named task templates ("Shoot abroad", "Studio day") with items like *Filming permit · −21 days from first shoot day*, *Production insurance certificate · −14*, *Location contract signed · −10*. "Add starter tasks" on a project's Tasks tab fills the list with real dates computed from the project's first day, to be edited like any task. Templates are company data (rule 7), not code. Whether he wants this is question 6.

## 5. Who may do what

| Key | Holders | Notes |
|---|---|---|
| `notes.view`, `notes.edit` | everyone with `projects.view` (owner, admin, accountant, producer, staff) | write = post, reply, edit and remove **your own**; admin and owner may remove any. `management_only` notes are hidden from staff by the query itself, not by the page. |
| `tasks.view` | owner, admin, accountant, producer see all tasks of a project; **staff see only tasks they own or created** | SCOPE §11.1: staff have "own tasks". |
| `tasks.edit` | owner, admin, producer, accountant create, assign, reschedule, delete | **staff can create a task for themselves and tick off tasks they own**, nothing else. The accountant is on the list because insurance and tax papers are theirs. |

* Tax advisor: none of it, every route answers 404 (the rule everywhere, D76).
* A project or note of another company is 404 on every route, and each of the two routers gets the cross-company test (rule 6), plus one for "staff cannot read a `management_only` note or another person's task".
* Audit: **task created, assigned, done, reopened and deleted** write audit events (a permit being ticked off is a state change someone may ask about later); notes write none.

## 6. The phone

Mathias uses Safari, which is the strictest browser here, so the rules below are written for it.

**Slice 0 — phone shell (web only, no migration). Owned by the thread "Make every screen work on a phone"; listed here as the list of what notes and tasks rely on, so the two stay compatible.**
* Below the `md` breakpoint (768 px) the sidebar is not drawn; a **menu button** in the header opens it as a drawer over the page, closing on navigation. The 192/52 px margin applies from `md` up. The header keeps only the essentials on a phone: menu, search, the bell, the person.
* **`h-dvh` instead of `h-screen`** on the shell (Tailwind 3.4.17 has it **[Certain]**), so the address bar and keyboard stop pushing content off screen.
* **Inputs are at least 16 px** on phones (below that, Safari zooms the page on focus and stays zoomed). Buttons, rows and checkboxes get a **44 px** minimum touch target. The `lg` button already is 44 px.
* **Dialogs become full-screen sheets** below `md` (one change to the shared Radix dialog wrapper, which every dialog inherits).
* The page already has `viewport` set; `viewport-fit=cover` and safe-area padding are added so the composer is not under the home bar.
* **Rule for every new screen from here on:** no table wider than the screen; below `md` a table becomes a list of cards; no hover-only controls; no drag-only actions (the dashboard already has Move earlier/later buttons for exactly this reason).

**How notes and tasks use it.** The note composer is fixed to the bottom above the keyboard; the Notes list is one column; the scope chips scroll sideways; `@` has its own button; the mention list and the task editor are bottom sheets. Task rows are 44 px tall with the checkbox on the left, so the thumb ticks it; the due date uses the phone's own date picker (`<input type="date">`) behind the *Today / Tomorrow / Next Friday* chips; no swipe gestures (hidden and easy to trigger by accident).

**The old screens — a sweep, after slice 0 (the same phone thread).** That thread opens every route at 390 × 844 in the pre-installed Playwright Chromium, records a screenshot and one measurable number each (does the page scroll sideways: `document.documentElement.scrollWidth > window.innerWidth`), ranks the routes by how often a producer or crew member would use them on a phone (**My schedule, call sheet, notes, tasks, the dashboard, a quote's status and send window** first; the budget editor and planners last, honestly marked "desktop-first, read-only on a phone" where a good phone version would be a redesign), and fixes in that order. It leaves behind a test that visits the key routes at phone width and asserts a **positive marker** (the route's main heading is visible *and* there is no sideways scroll), per CLAUDE.md 17b, not an absence-of-error check. It cannot catch Safari's own quirks; a final check on a real iPhone is Mathias's, listed in the manual checklist.

**Notifications on the phone.** Email works today. **Web Push** (an open standard: RFC 8030 and VAPID, RFC 8292; server library `pywebpush`, MPL-2.0) needs a service worker and a web manifest, and **[Likely]** on an iPhone only works after the person adds FilmBill to the Home Screen (iOS 16.4 and later). It also needs the server reachable over HTTPS, which the Cloudflare tunnel provides. It is the natural next step after notes exist, and a separate slice (N4) with its own question, because it also makes FilmBill installable like an app. Not needed for notes to be useful.

## 7. Open-source check (standing rule)
Nothing new. Plain text and our own mention parsing (no editor library), existing SMTP + Celery for mail, existing Radix + Tailwind for sheets, Postgres. Web Push, if built, uses an open standard and an MPL-2.0 library; no Google/Apple push service is needed beyond the one the browser itself talks to **[Likely]** (a browser's push endpoint is run by the browser vendor; that is part of the standard, not an SDK we embed).

## 8. Slices

| Slice | What | Migration | Needs |
|---|---|---|---|
| **N0** | Phone shell (§6), **built by the phone thread, not this one** | none | nothing; first |
| **N1** | Notes: tables, API, Project → Notes tab, stop and day buttons, mentions, bell + email, notification settings | yes (notes, mentions, enum value) | N0 merged |
| **N2** | Tasks: table, API, Project → Tasks tab, My tasks widget, reminders job, audit | yes (tasks, enum value) | N0 merged; can run beside N1 |
| **N3** | "Make this a task" from a note, starter lists | yes (templates) | N1, N2 |
| **N4** | Web Push + installable app | yes (push subscriptions) | question 7 |
| **P1** | Phone sweep of the old screens (the phone thread's own PRs) | none | N0 |

Each slice ends with its tests: a mention creates exactly one notification for exactly the mentioned person (not the author, not twice); a mention of someone who cannot read the note is refused; `all_off` suppresses the notification **and** the mail; the real Celery mail task runs and the mail log has the row (CLAUDE.md 17b: assert that the component with its own connection actually ran); the daily reminder job is registered in `beat_schedule` and its name matches a registered task (`test_celery_wiring.py` exists for this); a project delete leaves no note or task behind; cross-company 404 per router. German strings ship in the same change (the display language is a standing rule). Phase-closing commit raises both CI floors (17e).

## 9. Questions for Mathias
Each has a recommended answer; "yes to all" is a valid reply.

1. **Who may read notes?** Recommended: everyone on the team except the tax advisor (so staff and crew-with-a-login can be told things), with a **"Management only"** switch on a note for money and contract talk.
2. **Can staff write?** Recommended: staff post and reply to notes, and create and tick off **their own** tasks; only producers and above create tasks for others.
3. **One owner per task, a due date optional, owner defaults to the person creating it?** Recommended yes. Your brief says "owner and due date"; a hard "due date required" makes quick capture slow, so the screen asks for it and offers chips but does not force it.
4. **Mention groups** ("@producers", "@everyone on this project")? Recommended: people only at first.
5. **Reminders:** *due tomorrow* and *overdue*, once each, 07:00 in the company's time zone, in the app and by email as each person's notification settings say? Recommended yes.
6. **Starter task lists?** If yes, please write the ten or so things you would put on a standard list (permits, insurance, location contracts …) and how long before the first shoot day each is due.
7. **Push on the phone** (needs adding FilmBill to the Home Screen on iPhone): a later slice, or leave mail only? Recommended: later, after notes have been used for a while.
8. **Photos and files in notes** (a recce photo of a location, a scanned permit)? Recommended: not in N1; they belong to the document vault you named (item 4), where the access rules per folder are designed once, and notes can then link to a vault file.

## 10. Not in this design
Chat, direct messages, channels, typing and read indicators, rich text, emoji reactions, sub-tasks, recurring tasks, task comments (a task's discussion is a note with a link), Gantt views, linking tasks to documents or contacts (one column each, later), email-in replies to notes, and the document vault, crew confirm link and budget-vs-actual (items 3 to 5 of the same list, each its own design).
