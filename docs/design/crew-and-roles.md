# Crew & Roles — rework proposal

**Status: proposal. Slice 1 (the rename) is built; slices 2–5 wait for Mathias's answers.** Mathias's brief (2026-12-15): rename Crew & Labour to **Crew & Roles**; a list and a planner that both switch between **role titles** (Audio Engineer, DOP, Editor …) and **actual names**; every role and every person gets the same **Bookings** tab equipment items have, but looking more like the planner; contacts with *Crew* ticked get one too; each piece of equipment's booking page should work as that item's own calendar.

Confidence tags: **[Certain]** read in the code, **[Likely]** strong inference, **[Guessing]** a choice the brief did not make.

## The uncomfortable part first
- **[Certain]** The equipment item's Bookings tab is **not a calendar**. It is a plain table (`catalog/[id]/gear/bookings-tab.tsx`). "Make it the item's calendar" is new work, not a rename.
- **[Certain]** Roles have **no booking view at all**, and a person has none either: a person's days are only visible in the shared people planner, and their "Not available" periods sit on the Basics tab. So "the same Bookings tab on both" means three screens and two new endpoints, not one reused component.
- **[Certain]** The planner today only has **people** as rows. A role-title view needs a new answer from the API (how many people of this role are free or booked per day); it cannot be faked in the browser (rule 2: the web app computes nothing).

## What exists now
| Place | What it does |
|---|---|
| Catalog → *Crew & labour* (`/catalog/crew`) | List of roles (catalog items of kind `labor`: cost/day, rate/day, people count). List ⇄ Planner switch; the planner has people as rows. |
| Role page (`/catalog/[id]`) | Tabs Details · Rates · People. No Bookings. |
| Equipment item page | Tabs incl. Bookings: a dated table from `GET /devices/{id}/bookings`. Planner (Catalog → Equipment) has devices as rows. |
| Contacts → Crew | The same people planner (`CrewAvailabilityView`, shared grid `planner-grid.tsx`). |
| Contact page | Tabs Basics · Addresses · Contacts · Hierarchy · Tax · Banking. Roles & rates and *Not available* are on Basics. No Bookings. |
| Data | `crew_assignments` (person, strip, `role_item_id`, status scheduled/booked) with `crew_assignment_days`; `GET /crew/availability` already answers per person per day, with the booking's role and project. |

## Proposal

### 1. Naming
"Crew & Roles" (German "Crew & Rollen") in the Catalog tab, the item-kind label and everywhere a sentence says "labor item" for a person's work ("Choose a labor item…" → "Choose a role…"). The internal kind key `labor`, the API and the route `/catalog/crew` stay (rule 8b logic: UI words change, identifiers do not). **[Likely]** about 10 English and German strings.

### 2. One switch: Roles ⇄ People, on list and planner
A second toggle next to List/Planner: **Show: Roles | People**, held in the address (`?by=roles`), remembered per user.
- **List by roles** = today's list. **List by people** = crew contacts with their role chips and effective day rate (rates only with `budgets.view`, as now).
- **Planner by people** = today's planner (no change).
- **Planner by roles** = one row per role title. A cell shows **booked count of capacity** for that day ("2/3": two of the three people who hold this role are on a booking, the third is free or unavailable). Fill colour says how full the day is (empty, partly, all taken); hatched when every booking that day is still *scheduled*. Click a cell: the people and projects behind it. A booking counts under the role it was booked *as*. Bookings without a role fall into a row **No role**. **[Guessing]** all of this.
- The planner's filters (name, project, role) stay; the toggle just changes the rows.

### 3. One Bookings view, three places
A shared component, built once, used on the **equipment item**, the **role** and the **contact**:
1. A **timeline** on top: day header with range arrows and 7/14/31-day spans like today's planner, then one **bar per booking** across its days, labelled with the project, coloured by day type and hatched while *scheduled*, an overbooking marker where there is one. Grey bars for "Not available". This is "looks more like the planner" without 31 empty cells for a single row.
2. Below it the **dated list** that equipment has now (dates, project, strip, status) — kept, because it is how you read exact dates and click through to the strip.
- **Equipment item** (the item's "own calendar"): same view; for items with more than one unit, an extra line on top shows owned − booked per day. Reads the existing `/devices/{id}/bookings` and `/devices/{id}/availability`, so no new endpoint.
- **Contact** (only when *Crew* is ticked; hidden otherwise, no dead tab): bars per booking plus unavailability. **The "Not available" block moves here from Basics**, next to the grey bars it creates. New `GET /parties/{id}/bookings`.
- **Role**: the people holding the role stacked as lanes, so the tab reads "who is free for a DOP in these weeks". New `GET /catalog/items/{id}/bookings`. This is the planner filtered to the role, not a third thing.
- Permissions follow crew (D111): `parties.view` + `projects.view`; no rates anywhere on these views. Both new endpoints are company-scoped, 404 across companies, each with a test proving it (rule 6).

### 4. Data
**[Likely] No migration.** Everything reads `crew_assignments`, `crew_assignment_days`, unavailability and `gear_bookings`. One new aggregate for the roles planner (capacity per role per day); it counts people who hold the role and are active, and subtracts none for unavailability (that shows as "not free" in the click-through, not as lower capacity). **[Guessing]** — change in one place if you want unavailability to lower capacity.

### 5. Overlap with the other threads
The contacts-form fixes (remove the *Crew roles* line, move Save, the empty role dropdown) touch `contacts/[id]/page.tsx` and `crew-roles.tsx`, the same files the contact Bookings tab needs. To avoid conflicts, the contact slice waits until that PR is merged. Note for that thread: the screenshot shows "The catalog has no labor items yet" while the catalog lists 7 roles, so the role lookup itself is broken, not just the layout.

## Slices (each its own PR, merged on green CI)
1. **Rename** to Crew & Roles / Crew & Rollen, English and German. Small.
2. **Shared Bookings view + equipment item calendar.**
3. **Contact Bookings tab** (crew only), unavailability moved. Waits for the contacts-form PR.
4. **Role Bookings tab.**
5. **Roles ⇄ People switch** on list and planner, with the roles planner endpoint.

## Questions for Mathias (defaults in bold; I build the defaults if you just say "go")
1. Roles planner cell: **count "2/3" with fill colour**, or day-type colours like the people planner?
2. A booking made without a role: **its own "No role" row**, or leave it out of the roles view?
3. Move **Not available** from the contact's Basics tab to the new Bookings tab: **yes** / keep on Basics too.
4. Role planner capacity: **everyone who holds the role**, or only those not marked unavailable that day?
5. Equipment calendar: show **owned − booked per day** line for multi-unit items: **yes** / no.
