# Fix: a calendar entry opened a "page not found"

Asked (2027-01-02), Mathias, with screenshots: "apparently this calender entry just leads to 404 and not actually to the project."

**Cause:** `dashboard_calendar` linked shoot, crew and equipment entries to `/projects/{id}/calendar`. That is an address of the API; the web app has no such page. It hit the calendar widget (company, projects, people, equipment) and the Planner, which reads the same layers.

**Built (no migration):** those entries open the project's Kalender tab, on the entry's month, with its strip open (`?tab=calendar&month=YYYY-MM&strip=<id>`).

**Checked:** the other calendar addresses (due dates, My schedule, company entries, tasks, the subscribed calendar files) point at pages that exist. Two tests ask every entry of every dashboard calendar and of the Planner for its link and compare it with the web app's folders.
