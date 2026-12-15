# 75 — CT1: Contacts — roles & rates fix, no "Crew roles" field, Save last, Date added, per-user column order

Written by Claude from Mathias's message of 2026-12-15. Web only; no migration, no API change. All of CLAUDE.md applies.

1. **Regression.** Roles & rates on a contact asked `/catalog/items?kind=labor&limit=500`; the API allows `limit` ≤ 200, so it answered 422, the page swallowed it and said "The catalog has no labor items yet". Now pages through at 200, and says so when the load fails (17c). The old test mock accepted any query, which is why nothing caught it (17b); the new mock enforces the API's limit.
2. **"Crew roles" chip field removed** from the contact page (edit and read-only) and from the Add person dialog on the Hierarchy tab. Nothing is migrated automatically: existing tags stay on the contact (still in the Tags column, still carried through on save), and Roles & rates already offers "Use 'x' as a role" for every tag that matches a labor item, one click each. The Crew tab's quick add keeps its own roles box.
3. **Save sits under Roles & rates** (it was above it, inside the fields).
4. **Contacts list:** new "Date added" column (`created_at`, already in the API); every column can be moved left/right (arrows in the Columns menu, or drag the header) as well as shown/hidden. Saved per user in `user.preferences["contacts.columns"]` = `{order, hidden}` (existing `PATCH /auth/me/preferences`), mirrored in the browser's storage. The profile wins.

Not built: other lists' column choices; reordering the Crew tab (it has its own table).
