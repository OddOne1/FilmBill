# OT5 — Surcharges are decided per project only

Mathias (2027-01-01, on OT4): "there also needs to be an option to charge overtime, but no weekend rates, i want to be able to enable and disable one thing at a time and i don't care about a 3 day exception, this isn't useable for me as we have each different rule per project, not per shoot or per day."

**Done (D382):** the per-person "short engagement" tick is removed (screen, API route, sheet line column, migration 0108). The three project switches already worked independently; a test now covers all eight combinations, and that with weekend off a Sunday's overtime is ordinary overtime.

**Unchanged:** price edits and leaving a day out on a draft sheet. A draft sheet made while the tick existed keeps its left-out lines; discard it and create it again.
