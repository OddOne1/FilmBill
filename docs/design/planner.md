# Planner: one calendar and task list across projects

**Status: approved. Mathias agreed all five questions in §6 (2026-12-29). PL1 built (D350, prompt 101), PL2 built (D351, prompt 102), PL3 built (D352, prompt 103), PL4 built (D353, prompt 104), calendar feed included; PL5 built (D354, prompt 105) without the week view with hours, which stays for later (§6, question 5).** Mathias's ask: an overall calendar and task manager that also works outside projects, where projects can be switched on to look at them, with equipment and personal bookings in one place. It adds to what exists and replaces nothing. Prompted by [mitracal.com](https://mitracal.com).

Confidence tags: **[Certain]** read in this repo or the named source; **[Likely]** strong reference; **[Guessing]** filling a gap.

## 0. The uncomfortable part first

* **The calendar screen is the small part. "Outside projects" is the real work.** A task, a crew booking and an equipment booking each require a project today (`project_id` is not nullable). **[Certain]**
* **Mitra is not something to plug in.** It is a TypeScript (Lit, Node) app by one author, at version 0.9.1. We would take ideas, not code. **[Certain]**
* mitracal.com itself was blocked from the build machine. What is said about Mitra comes from its source and docs on GitHub (`a11delavar/mitra`, AGPL-3.0, read 2026-12-28).

## 1. What exists today

* Dashboard Calendar widget with Company, Projects, People, Equipment and Mine (D297). One project or all of them, 62 days and 500 events per request. No Calendar page: on 2026-12-15 the answer was widgets first. **[Certain]**
* Tasks: a card on each project and the My tasks widget. No page over all projects. **[Certain]**
* Crew and equipment planners (people or items down the side, days across), each on its own screen. **[Certain]**
* Calendar feed and push to Google (D294, D295). Tasks are not in either. **[Certain]**

## 2. The page

A new sidebar item, **Planner**, with two tabs.

### 2.1 Calendar

```
Planner   [ Calendar | Tasks ]                [ Month | Timeline | List ]
┌──────────────────┬──────────────────────────────────────────────┐
│ Projects         │  < January 2027 >                            │
│  ■ Season 27  on │                                              │
│  ■ Spot XY    on │   month grid, one colour per project         │
│  ■ Podcast   off │                                              │
│ Show             │                                              │
│  project days    │                                              │
│  people          │                                              │
│  equipment       │                                              │
│  due dates       │                                              │
│  tasks           │                                              │
└──────────────────┴──────────────────────────────────────────────┘
```

* **Projects are switched on and off one by one**, plus "only this one" and "all". The choice is remembered per person.
* **Layers** follow today's permissions. A layer a person may not see is not listed. No money appears.
* **Month** is the grid we have. **Timeline** has one row per project, person or item and days across. **List** is the phone view.
* A click shows the facts and **Open project**. The first version changes nothing by dragging.

### 2.2 Tasks

* Every open task from every project, plus **general tasks** with no project.
* Filters: mine or everybody's, project, open or done. Grouped: overdue, today, this week, later, no date.
* From Mitra: tasks **without a date wait in a tray** beside the calendar; dragging one onto a day gives it a due date.

### 2.3 Entries without a project

One new thing, a **company entry**: title, first and last day, optional times, optional people and equipment. It covers "office closed", a meeting, maintenance, private use of a camera. People and equipment on an entry **count as not available**: the existing clash and overbooking warnings must read entries too, and warn without blocking, as now.

The alternative is to let the project be empty on the existing booking tables. It is not recommended: budgets, call sheets and project screens all assume a booking has a project. **[Likely]**

## 3. Ideas from Mitra

| Idea | Take it? |
|---|---|
| Tray of undated tasks, dragged onto the calendar | Yes, §2.2 |
| Show or hide each calendar, "only show this one" | Yes, as project switches |
| Time estimate on a task | Later, if wanted |
| Dependencies and subtasks | No for now; the notes and tasks design left subtasks out |
| Availability shading (usual working hours) | No; we have unavailability periods |
| Command palette, two-way CalDAV, AI connector | Palette exists; CalDAV is the calendar sync work; AI is out of scope here |

Mitra could also run **beside** FilmBill today and subscribe to FilmBill's calendar feed, read only. **[Likely]**, not tried.

## 4. Open-source tools

| Tool | Licence | What it would give | Fit |
|---|---|---|---|
| [EventCalendar](https://github.com/vkurko/calendar) | MIT | Week and timeline views with drag and drop; React package 5.24.4 (2026-12-27); one maintainer listed | **8/10** |
| Our own month grid and planner grid | ours | Month and day timeline; no clock-hour views | **7/10** |
| react-big-calendar | MIT | Month and week; weak rows per person or item **[Likely]** | **5/10** |
| FullCalendar | core MIT; timeline is Premium (paid, non-commercial or GPLv3) | Mature timeline; the GPLv3 choice needs a licence check against our AGPL-3.0 | **5/10** |
| [Mitra](https://github.com/a11delavar/mitra) | AGPL-3.0 | A whole separate app | **3/10** |
| [Open Scheduler](https://github.com/open-scheduler-hq/open-scheduler) | MIT | People and equipment timeline, Python and React; very new (0.1) | **3/10** |
| [LibreBooking](https://github.com/LibreBooking/librebooking) | GPL-3.0 | Equipment booking, a separate PHP app | **2/10** |

**Recommendation:** build the first slices with our own grids. Take EventCalendar when week hours or drag and drop are built, after a half-day trial of its look, phone behaviour and the two display languages.

## 5. Build order

| Slice | What | Needs |
|---|---|---|
| **PL1** | Planner page: Month and List, project switches, layers, remembered choice | no migration; the calendar request takes several projects; say "and N more" instead of cutting at 500 |
| **PL2** | Tasks tab and general tasks | migration: `project_tasks.project_id` may be empty; the daily reminder uses the company's setting for them |
| **PL3** | Timeline view | no migration |
| **PL4** | Company entries, counted in availability; also offered in the calendar feed | new tables, permission, audit |
| **PL5** | Drag to move, the tray, week view with hours if wanted | library decision (§4) |

Every slice works on a phone (rules P1–P12), has a cross-company 404 test for new routes, and raises the CI floors.

## 6. Questions (all agreed, 2026-12-29)

1. A **Planner** item in the sidebar, keeping the dashboard widgets? Recommended: yes.
2. One **company entry** for everything without a project, where booked people and equipment count as not available? Recommended: yes.
3. **General tasks** without a project, seen and ticked by the same people as project tasks, and entries visible to the whole team except the tax advisor? Recommended: yes.
4. **Order** PL1 to PL5 as above? Recommended: yes.
5. Are **whole days** enough at first, with clock-hour week views later? Recommended: yes.
