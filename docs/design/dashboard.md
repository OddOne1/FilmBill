# Dashboard — design and open questions

**Status: approved 2026-12-10, being built in steps** (see §0 and §10). Written from Mathias's brief: a dashboard that is more than three buttons, that every user can adjust (calendars, project overviews, open to-dos and so on), and that works in English and German. Items marked **[Guessing]** are proposals, not decisions; **[Likely]** has a reason written next to it. The decisions are in `docs/SCOPE.md` D287.

## 0. What Mathias decided (2026-12-10)
* **The three widgets that matter first: To-dos, Calendar and Budget overview**, each for **one project or the whole company**.
* **Every person and every company has their own dashboard**, fully configurable as widgets.
* For the open questions the recommendations stand: derived "Needs attention" to-dos first (manual tasks later, if still wanted), preset widths, **an item may be hidden for a week**, no named dashboards yet, company-wide defaults by an admin later, **crew see only their own items**.
* **Shortcuts was removed after the first test (D291):** the sidebar covers navigation, so the Shortcuts rows below are history. Sizes now work as written here, a widget set to one project carries its name in its title, and the page has no maximum width.
* **Changes to this text while building:** sizes are **Small, Medium, Large** (a third, two thirds, the whole row; "Full" and "Large" were the same on three columns). The "Quick actions" widget is called **Shortcuts**, because it links and does not create. A widget setting can be a **project** (or "all projects"); that is how To-dos, Calendar and Budget overview switch between one project and the whole company.

## 1. What exists today

* The dashboard (`apps/web/app/(dashboard)/page.tsx`) is a greeting and three shortcut cards (Notifications, Your profile, Branding). Its own comment says the real one was to arrive "with the documents it summarises". Those documents now exist (quotes, invoices, credit notes, billing plans, call sheets, crew and gear bookings), so the data is there.
* `users.preferences` is a JSON column, merged by `PATCH /auth/me/preferences`. It is per person, **not per company**.
* My schedule (`/my/schedule`), the notification list, the invoice and quote lists (status filters), the project calendar (`/projects/{id}/calendar`) and its month grid exist. There is **no company-wide calendar endpoint** and **no task table**, although SCOPE §11.2 describes tasks.
* Roles differ: the sidebar already hides entries by permission (`projects.view`, `quotes.view`, `invoices.view`, …). A tax advisor sees the dashboard only (the Archive entry is hidden until P5, D123).
* Dependencies today: no drag-and-drop or grid library.

## 2. The idea in one paragraph

The dashboard is a page of **widgets**. Each widget is one small, read-mostly summary that links into the real screen. Everybody starts from a **default layout for their role**. A **Customize** button switches the page into edit mode, where a person adds, removes, reorders and resizes widgets and sets a few options per widget. The layout is saved **per person and per company**. The server never trusts a layout for access: every widget reads through an endpoint that checks the permission itself.

## 3. Widgets, from data the app already has

"Source" says where the numbers come from. Money totals are always computed by the API (CLAUDE.md rule 2), never by the page.

| Widget | Shows | Source today | Needs | Who (permission) |
|---|---|---|---|---|
| **Needs attention** | A short list of things that need a person, newest urgency first (see §6a) | derived from documents, crew, call sheets, mail log | one new endpoint | by item kind |
| **Upcoming shoot days** | The next 7 / 14 / 30 days across projects: project, strip, day type, call time | project days and strips | company-wide read; staff see only their own days (reuse `/my/schedule`) | `projects.view`; staff: own |
| **My schedule** | My own booked and scheduled days | `/my/schedule` | nothing | everyone with a crew link |
| **Calendar** | Month or week with layers you switch on: shoot days, travel, my bookings, invoice due dates, quote expiries, gear out | project calendar, crew/gear bookings, `due_date`, `valid_until` | one company-wide calendar endpoint (`from`, `to`, layers) | per layer |
| **Projects** | Active projects: status, dates, quoted, invoiced, open | projects, documents | list with totals from the API | `projects.view` |
| **Open invoices** | Count and total of open and overdue invoices, the five oldest | invoice list, derived status | totals endpoint | `invoices.view` |
| **Payments due** | Invoices and billing-plan items due this week and next | `due_date`, `billing_plan_items.due_on` | one query | `invoices.view` |
| **Quotes waiting for an answer** | Sent quotes with no decision, expiring soonest first | quote list, `valid_until` | one query | `quotes.view` |
| **My drafts** | Unfinished quotes, invoices and call sheets, newest first | document and call sheet lists | one query | by type |
| **Crew & gear to confirm** | Bookings still "scheduled" that start within N days; declined ones | `crew_assignments`, `gear_bookings` | one query | `projects.view` |
| **Notifications** | Latest unread, mark read | `/me/notifications` | nothing | everyone |
| **Recent activity** | What changed lately in the company | `activity_log` / audit | one query, filtered by permission | owner, admin |
| **Mail problems** | Documents whose email failed | mail log | one query | `company.settings.edit` |
| **Money in** (later) | Payments received this month vs last | payments | totals endpoint | `reports.view` |
| **My to-dos** (later) | Manual tasks assigned to me (see §6b) | new `tasks` table | table + API | everyone |

Not proposed: weather, maps, news or any widget that calls an outside service. The standing rule (open source or self-built only) and privacy both say no, and none is needed for the job.

**[Likely]** a widget with nothing to show says so and offers the next step ("No invoices are overdue." / "No projects yet. Create your first project."). Widgets never render empty boxes.

## 4. How a person customizes

1. **Customize** (top right) turns the page into edit mode. Done / Cancel / **Reset to default** stay visible.
2. In edit mode each widget shows a drag handle, a **size menu** (Small, Medium, Large), a **settings** button where the widget has options (period, how many rows, which layers) and a **remove** button.
3. **Add widget** opens a panel listing the widgets the person may use, each with a name and one sentence. Widgets the person has no permission for are **not listed** (they could never show anything; CLAUDE.md 17c is met because there is no dead control). The same widget may be added twice with different settings (two project widgets for two productions).
4. **Reordering without a mouse:** every widget has Move earlier / Move later in its menu, so keyboard and screen-reader users, and the iPad, never depend on dragging.
5. Changes are kept in the page while editing and **saved once on Done**. Cancel throws them away. **[Guessing]** If the same person edits in two tabs, the last Done wins.
6. On a narrow screen the widgets stack in one column in the saved order. Sizes only matter from tablet width up.

### Layout model (the decision to confirm in Q3)
**Recommendation: an ordered list with preset widths**, on a three-column CSS grid (Small = 1 column, Medium = 2, Large = the whole row). No free x/y placement.

Why: it cannot create gaps or overlaps, it degrades to one column by itself, it is testable (the layout is just an array), and it is keyboard-accessible. The risk is that a person who wants a widget "exactly here, this tall" cannot. Free placement (`x, y, w, h`) can be added later without losing data, because the saved array order maps onto it.

## 5. Open-source library for the drag

Standing rule: open source or self-built only. Licences below are from memory, **[Guessing]** until the licence audit (open PR `docs/licences.md`) or the build checks the installed packages.

| Option | Licence | Fit |
|---|---|---|
| **`@dnd-kit/core` + `@dnd-kit/sortable`** | MIT [Likely] | Reordering with mouse, touch (long-press) and keyboard sensors, small, React 18. Our own CSS grid does the layout. **Recommended** with the ordered-list model. |
| `react-grid-layout` | MIT [Likely] | Free x/y/w/h grid with resize handles. Right choice only if Q3 answers "free placement". No keyboard moves; narrow screens need breakpoint layouts. |
| `gridstack` | MIT [Likely] | Owns its DOM, awkward inside React. Not proposed. |
| **Self-built**: Move earlier / later buttons only | ours | Always present as the accessible path (§4.4). If dnd-kit is ever refused, the dashboard still works. |

## 6. To-dos

SCOPE §11.2 already says what a task is (title, assignees, due date, linked object, status, comments) and names system-generated ones ("quote expires in 3 days", "invoice overdue"). The app has no task table. There are two different things people call a to-do, and the proposal splits them.

### 6a. Needs attention — derived, no new table (step 2)
Computed from what is already stored, on request. Examples, each a rule written as data in one place, each linking to the thing:
* An invoice is overdue (N days).
* A sent quote has had no answer for N days, or expires in N days.
* A draft quote or invoice has been untouched for N days.
* A draft invoice still has an assumed service date (migration 0047).
* A crew or gear booking is still "scheduled" and starts within N days; a person declined.
* A shoot day within N days has no released call sheet.
* A document email failed.
* A billing-plan item is due and has no invoice.

Properties: it is **always right** (nothing to keep in sync), it **empties itself** when the cause is fixed, and it cannot be ticked off by hand. **[Guessing]** a person can **snooze** one item for a week, stored per person; not in the first version unless Mathias wants it (Q5).

### 6b. Manual tasks — a real table (step 3)

> **Superseded by `docs/design/notes-and-tasks.md` (2026-12-18)** for the data model: tasks link to a project and stop with real foreign keys instead of `linked_type` + `linked_id`, have one owner, and are designed together with notes and mentions. The text below is kept as history.
New `tasks` table: `company_id`, title, notes, `assignee_user_id` (nullable), `due_date` (nullable), `status` (`open`, `done`), optional link (`linked_type` project / document / party / call sheet + `linked_id`), `created_by`, `completed_at`, `completed_by`. A notification type `task` when somebody assigns you one. Company-scoped with the usual cross-company 404 test (rule 6); finalized documents are untouched (a link is a pointer). Permissions: `tasks.view` / `tasks.edit`; staff see and tick off their own tasks (SCOPE §11.1: "own tasks"). Comments, recurring tasks and sub-tasks: not in the first cut **[Guessing]**.

The to-do widget shows my open tasks, overdue first, with a quick "add task" line and a checkbox. The "Needs attention" widget and the "My to-dos" widget stay separate on purpose: one is the app telling you, the other is you telling yourself or a colleague.

## 7. Storing layouts per user

New table `user_dashboards` (Alembic migration, never a reset):

| column | note |
|---|---|
| `id` | uuid |
| `user_id`, `company_id` | unique together: one layout per person per company |
| `layout` | JSON, see below |
| `schema_version` | integer, so the format can move on |
| `updated_at` | |

```json
{ "widgets": [
  { "id": "w1", "type": "open_invoices",  "size": "M", "settings": { "rows": 5 } },
  { "id": "w2", "type": "upcoming_shoots", "size": "L", "settings": { "days": 14 } }
] }
```

* **Order of the array is the order on the page.** `id` is a per-layout instance id so a widget can appear twice. Widget titles are **never stored**: the page looks the title up by `type`, so renaming or translating a widget needs no data change.
* **Why a table and not `users.preferences`:** preferences are per person and travel in every `/auth/me` response; a layout is per company (a person may be producer in one company and staff in another), can grow, and deserves a validator. [Likely]
* **No row until a person customizes.** The page shows the role's **default layout from code**, so improvements to the defaults reach everybody who never customized. Reset to default deletes the row.
* **Endpoints:** `GET /me/dashboard` (stored layout or the role default, plus the widget catalogue the person may use), `PUT /me/dashboard` (validates widget types, sizes, settings, a maximum of 24 widgets), `DELETE /me/dashboard` (reset). All scoped by the current user and active company; there is no way to name another user's id.
* **A saved layout never grants access.** If a role loses a permission, the widget is skipped when the page renders (and the server refuses its data). A type the server no longer knows is dropped on read and stays in the stored JSON until the next save. Unknown settings are ignored.
* **New widgets** appear in the Add widget panel but are not added to anybody's saved layout on their own.
* **Data endpoints:** one small endpoint per widget (`GET /dashboard/widgets/{type}`), each loaded with SWR on its own. A slow or failing widget shows its own error with a Retry and never blocks the others. Each endpoint checks its own permission and is company-scoped, so each needs the cross-company 404 test.

## 8. Default layouts by role (all [Guessing])

| Role | Default |
|---|---|
| Owner, admin | Needs attention · Open invoices · Quotes waiting · Upcoming shoot days · Projects · Calendar |
| Producer | Needs attention · Upcoming shoot days · Quotes waiting · My drafts · Projects · Shortcuts |
| Accountant | Open invoices · Payments due · Needs attention · Money in |
| Staff | My schedule · Notifications · My to-dos (once they exist) |
| Tax advisor | Notifications and a one-line note that the archive arrives in a later phase |

Everyone's Shortcuts card keeps today's three shortcuts, so nothing disappears.

## 9. English and German

Another thread is adding the language switch; this design follows whatever catalogue it lands. What the dashboard needs from it:

* **Every string is a key** (`dashboard.title.greeting_morning`, `dashboard.widget.open_invoices.title`, empty-state sentences, button labels, the Needs-attention item sentences). Today the greeting "Good morning" is hard-coded; it becomes a key too.
* **Sentences with numbers** use the catalogue's placeholders and plural forms ("3 invoices are overdue" / "Eine Rechnung ist überfällig"), never string concatenation.
* **Dates and money** are formatted from the UI language (`Intl`), not from fixed `en-GB`. Money still arrives from the API as a string; the page formats, it does not compute.
* **The UI language is not the document language.** A quote in German stays German when the screen is English. The Needs-attention sentences are UI text, so they follow the person's UI language.
* A message names whose problem it is and uses product words (CLAUDE.md 17f): "Invoice AR-2026-014 is overdue. Open it to record the payment." Guarded by a `tests/test_messages.py`-style check for the new dictionary.
* Layout JSON contains no translatable text (§7), so switching language never touches saved layouts.

The build should either wait for the translation mechanism or write the keys in the shape that thread decides. **[Guessing]** the second thread to merge adapts.

## 10. The build, in steps (each its own PR, merged on green CI)

| Step | What | State |
|---|---|---|
| **DASH1** | `user_dashboards` migration (0052), GET/PUT/DELETE `/dashboard`, widget registry, role defaults, edit mode (add, remove, size, move, drag, reset), dnd-kit, widgets Shortcuts, Notifications, My schedule | built |
| **DASH2** | **To-dos** (derived "Needs attention", hide for a week), a project setting so a widget can show one project or the whole company; migration 0057 | built |
| **DASH3** | **Calendar** with a company-wide calendar endpoint, layers, one project or the whole company | built |
| **DASH4** | **Budget overview**, one project or the whole company (money computed by the API only) | built |
| later | Open invoices, Payments due, Quotes waiting, Projects, Crew & gear to confirm, manual tasks, company default layout by an admin | only if wanted |

Each step ends with the CI floors raised (CLAUDE.md 17e). Tests assert behaviour: a layout saved and read back; a widget removed from a role's permissions disappears and its endpoint answers 404/403; user A cannot read user B's layout; company X's layout never appears in company Y; the Needs-attention list built from real database rows (an overdue invoice, an unanswered quote), not from a double; keyboard move changes the saved order.

## 11. What is deliberately not here
* Several named dashboards or tabs (a "Producing" and a "Finance" page). One page per person per company; the same widget can be added twice instead. (Q6)
* Sharing a layout with a colleague, or a team dashboard on a wall screen.
* Charts beyond a number and a short list. Reports are a separate area (`reports.view`).
* Outside services, including weather and map tiles.
* An ICS/calendar-subscription feed for the Calendar. Open standard, sensible later, not needed now.
* Changing finalized documents from the dashboard: widgets only link to them.

## 12. Open questions for Mathias

1. **Starting set.** Is the §3 list the right one? Which **three widgets** should every user see on opening, and which in the table would you never use?
2. **To-dos.** Do you want only the self-updating **Needs attention** list first (nothing to type, always right), or also **manual tasks** that you can assign to colleagues with a due date and a notification (§6b)? Recommendation: Needs attention first, manual tasks as a separate step.
3. **Layout freedom.** Ordered widgets in three preset widths (recommended, works on the iPad and with the keyboard), or free placement and resizing anywhere like a desktop (more flexible, more fiddly on a tablet, no keyboard moves)?
4. **One layout per company or per person everywhere.** A person who works in two companies: separate dashboards (recommended, roles differ) or one?
5. **Snooze.** Should a person be able to hide a "needs attention" item for a week, or must it stay until the cause is fixed?
6. **More than one dashboard.** One page per person is proposed. Do you want named dashboards (tabs) from the start?
7. **Company default.** Should an owner or admin be able to set the default layout for a role, instead of the built-in defaults of §8?
8. **Staff and crew.** Should crew see only their own days and tasks (proposed), or the whole production calendar?
