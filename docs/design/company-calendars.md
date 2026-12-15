# Company-wide calendars — design and open questions

**Status: Mathias answered all seven questions (2026-12-15, §9). COMP1 built (D297, prompt 77); COMP2 built (D298, prompt 78); COMP3 and COMP4 open.** Written from Mathias's ask: people who may see everything should get more calendars on the dashboard. A company-wide one with every project, a personal one with only what you are booked on, project calendars, and perhaps more company-wide ones: projects and general information, personal bookings, equipment bookings, and spaces. Builds on the dashboard calendar (DASH3, D289, `docs/design/dashboard.md`) and calendar sync (CAL1/CAL2, D294/D295, `docs/design/calendar-sync.md`). Per-item booking calendars on gear, crew and contacts belong to the thread "Rework crew and roles planning"; §6 says where the two meet.

Confidence tags: **[Certain]** read in this repo; **[Likely]** strong reference; **[Guessing]** filling a gap.

## 0. The uncomfortable part first

* **Spaces have no calendar yet, and the catalog item is the wrong place to start.** A space is a catalog item of kind `space_rental`; nothing can book it (D176, D179). **Mathias's answer changes the shape:** a space is a **location we control** (our own studio, office, warehouse), booked for a project by choosing it in the location selector on a strip or day. That fits what exists: strips and days already carry a `location_id` (`project_blocks`, `project_days`). So a space needs one flag on the location ("our space", a migration), no booking table, and its calendar is "which project uses it on which day", with a warning when two projects use it on the same day. **[Likely]**, to be confirmed against the Locations screens when COMP4 is designed. Because it needs that flag, COMP1 leaves it out.
* **"General information" has no data behind it.** Today the only company-level dates are invoice due dates and quote expiries. If you mean things you type in yourself (office closed, team meeting, a deadline with no project), that is a new table. **[Certain]**
* **Crew and equipment bookings are not visible to everybody.** Crew bookings need `parties.view`, gear bookings `devices.view` (D134, D111). So "a person who may see everything" is not one switch: each calendar shows only the layers its viewer may open, and an empty calendar says why (CLAUDE.md 17c). **[Certain]**

## 1. What exists today

* `GET /dashboard/calendar` (`services/dashboard_calendar.py`) returns at most 62 days of events from two layers: **days** (project days, for `projects.edit`; everybody else gets their own booked days from their crew contact) and **due** (invoice due dates, quote expiries). Options are one project or all, and the two layers on/off. Nothing is stored. **[Certain]**
* The **project calendar** (`/projects/{id}/calendar`, strips and days) and **My schedule** exist. A dashboard Calendar widget set to one project is the per-project calendar; the same widget can be added several times with different settings. **[Certain]**
* Calendar sync (CAL1, CAL2) works from **categories**: project phases and days, my bookings, due dates. One secret ICS address per person and company, and a push into one connected calendar. Hotels and gear are not categories yet. **[Certain]**
* Gear bookings (`gear_bookings` + days), crew bookings (`crew_assignments` + days), hotel stays and crew unavailability exist and are read live. **[Certain]**

## 2. The idea in one paragraph

A **calendar** is a named choice of layers and a scope, not a new data store. The Calendar widget gets one new setting, **Calendar**, with presets. Each preset is a fixed list of layers and a rule for who may see them. Everything is read live from the bookings, exactly as DASH3 does, so there is nothing to keep in sync and nothing to migrate for the first build. A person adds the widget as often as they like (a company one, an equipment one, their own), each with its own preset and size.

## 3. The calendars

| Preset | Layers | Who sees it | Source |
|---|---|---|---|
| **Company** | everything the viewer may open: project phases and days, crew bookings, equipment, due dates | the layers each person's permissions allow | all below |
| **Projects & info** | project phases and days, invoice due dates, quote expiries (and, if wanted, your own entries, Q3) | `projects.edit` for days; `invoices.view`, `quotes.view` for dates | exists (DASH3) |
| **People** | crew bookings of everybody, with call and wrap; declined and cancelled left out; `scheduled` drawn as tentative | `parties.view` | `crew_assignments` |
| **Equipment** | gear bookings by day, with item, quantity and project | `devices.view` | `gear_bookings` |
| **Spaces** | days where a strip or day uses one of our spaces (locations flagged "our space") | `projects.edit` | COMP4, needs the flag, see §0 |
| **Mine** | my own booked days | everybody with a crew contact | exists (`my_day`, My schedule) |
| **One project** | every layer of that project | as today | exists (project option) |

* **Not offered means not listed.** A preset a person cannot use is missing from the picker, as for dashboard widgets (dashboard design §4.3). A preset that is allowed but empty says "Nothing is booked in this period."
* **Crew see only their own people** (D287/D289 stand): without `parties.view` the People calendar is not offered and no colleague appears anywhere. **As built:** equipment needs `devices.view`, which staff already hold (D111's matrix), so staff do see the Equipment calendar; they see no rates, as nobody does on a calendar. If that is not wanted, it is one permission change.
* **Colour and legend:** each layer has a fixed colour and a legend under the grid, so a Company calendar with four layers stays readable. The colour never carries meaning alone: every entry also has a label and a kind icon. **[Guessing]** the colours.
* **Names or working titles.** Mathias wants to switch between role titles ("Audio Engineer") and names on lists and planners. The People calendar follows the same switch (a small toggle on the widget, remembered per widget). Staff without `parties.view` see no names either way.
* **Money never appears.** An entry is a date, a kind and facts (project, item, role, call time), like today. No rates, prices or budgets.
* **Limits stay:** at most 62 days and 500 events per request. **Not built in COMP1:** an "and N more" line (the server cuts silently at 500 for now) and the hotel layer (one entry per person and night would drown the Company calendar; it can come back as one bar per stay).

## 4. How it is built, in one place

One service, extended: `dashboard_calendar.events(...)` gains the layers `crew` and `gear`, each behind its own permission and each company-scoped, returning the same `Event` shape with a `kind`. `GET /dashboard/calendar` takes a `calendar` preset (the server turns it into layers and refuses a layer the person may not open), so **the page never decides who sees what**. The widget's saved settings hold only the preset name, so a renamed or translated label touches no stored data (dashboard design §7). A new layer is added in one place and appears in the widget, the project calendar's data and the sync categories together.

No migration for the first slice. A rule 6 test per new layer: company B's booking never shows in company A's calendar, and a person without the permission gets no events of that layer (not an empty-looking success).

## 5. Sync: the same calendars as feeds and push

The aim: any calendar on the dashboard can also be had in a person's own calendar app, with the same rules [Guessing: my reading, not a stated request].

* **New sync categories** (same resolver, `services/calendar_scope.py`): **equipment bookings**, **everybody's crew bookings** (planners, as `People`), **hotel stays**. They sit beside today's three, each behind the same permission as the dashboard layer, re-checked on every fetch. So the dashboard preset and the sync category cannot disagree.
* **One feed per calendar.** Today there is one secret ICS address per person and company. A person who follows four calendars wants them as four calendars in Google or Apple, each with its own colour and the option to hide one. **Recommendation:** keep the existing address (what you chose in the global settings) and let a person add **one more address per preset** (Company, People, Equipment, Projects & info). One migration: a `calendar` column on `calendar_feed_tokens`. Costs: more secret addresses to manage; the Calendars settings screen lists them with copy, regenerate and revoke, as now.
* **Push (CAL2) stays one calendar** per connection for now (the person's primary Google calendar). Putting each preset into its own Google calendar comes with "choose which calendar" in the CalDAV connect step, which is already the next item there. **[Likely]** Google's per-provider lag for feeds (12–24 hours) is unchanged, so for equipment and crew bookings, which change often, push is the answer, not the feed.
* **Busy times in (CAL3)** are unaffected: a person's own calendar still only reports intervals, and the collision still lands on the person's crew row.

## 6. Where this meets "Rework crew and roles planning"

That thread owns the per-item **Bookings** tab on equipment items, on crew roles and on contacts with the crew tag, built to look like the planner. This one owns the **month/agenda calendar on the dashboard**. They must not read bookings in two different ways, or an item's tab and the Equipment calendar will disagree.

* **Proposal:** the crew and gear layers in §4 take an optional filter (`party_id`, `device_id`/`item_id`, `project_id`), so the per-item Bookings tabs can read the **same service** instead of their own query. The first slice of this build ships the layers; the other thread consumes them or keeps its existing planner queries, and both tell the other which.
* **Agreed with that thread (2026-12-15, PR 89 is theirs):** their existing endpoints (`GET /crew/availability`, `GET /devices/{id}/bookings`, `GET /devices/{id}/availability`) keep their response shapes; their new routes (`/parties/{id}/bookings`, `/catalog/items/{id}/bookings`, a role-by-day capacity count) become thin wrappers over the shared service. So each crew and gear event carries, besides date and kind: status (scheduled or booked), role item id and name, project, strip, day type, an overbooked warning, and crew unavailability periods as their own layer. They build on it once COMP1 is merged and only do their rename slice until then.
* **Two views, one data.** The planner view (rows = people or items, columns = days) is the other thread's. The month view is this one. A later "Calendar" page in the sidebar could show both with a switch; not proposed now (Q5).
* **Names or working titles** is decided once, in that thread, and this one follows it.

## 7. The build, in steps (each its own PR, merged on green CI)

| Step | What | Needs |
|---|---|---|
| **COMP1** ✅ built | Presets, `crew` / `gear` layers, widget setting, legend, names/titles toggle (`hotels` and "and N more" left out, §3) | no migration; tests for every layer, permission and cross-company 404 |
| **COMP2** ✅ built | Sync: the new categories (`crew`, `equipment`, opt-in), one feed address per calendar, settings screen | migration 0063: `calendar` on `calendar_feed_tokens` |
| **COMP3** | Manual company entries ("office closed", a meeting), only if Q3 says yes | new table `company_events`, permission, audit |
| **COMP4** | Spaces: "our space" flag on locations, the location selector offers them first, Spaces calendar, same-day warning | migration (one column on `locations`); D176/D179 amended |

Each step ends with the CI floors raised (CLAUDE.md 17e).

## 8. What is deliberately not here

* Dragging entries on the calendar to move a booking. The calendar reads; bookings are changed in their own screens.
* Editing finalized documents, or any outside service (weather, maps, holiday feeds).
* A shared team calendar that anyone can add anything to.
* A calendar for time-tracker hours.

## 9. Mathias's answers (2026-12-15)

1. **The list:** Mathias said to hold off on this for the next big build. **[Likely]** my reading: the list is fine, and Spaces waits for the next big build (COMP4) rather than being part of COMP1. He added that spaces are locations we control and must be bookable for projects, for example through the location selector (§0).
2. **Who sees what:** yes, permissions as they are; the detailed permission model is a later topic.
3. **General information:** derived data first (due dates, expiries); typed entries (COMP3) only if missed.
4. **Spaces after the calendars:** approved, as its own design (now smaller, §0).
5. **Widgets first, a Calendar page later:** approved.
6. **One feed address per calendar:** approved.
7. **People calendar default:** names for people allowed to see them, working titles for everybody else: approved.

Open: none that blocks COMP1.
