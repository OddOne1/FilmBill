# Overtime sheet (TT2) — design

Status: proposal, built on the defaults below. Replaces the TT1 "draft quote per stop" overtime flow.
Asked by Mathias, 2026-12-17: the time tracker only records hours; if the project allows overtime charges, a **sheet of overtimes per day** is calculated by Austrian or German law (by where the company sits); **only after that sheet is approved** do the charges go onto the final invoice of the project or of a stop.

## What is true about the law (confidence)

- [Likely] Austria (AZG): normal working time 8 h/day and 40 h/week, overtime surcharge 50 %, absolute limit 12 h/day (60 h/week).
- [Likely] Germany (ArbZG §3): 8 h/day, up to 10 h with averaging; **no statutory overtime surcharge** (it comes from contract or collective agreement); limit 10 h/day.
- [Guessing] The Austrian film collective agreement (KV Filmschaffende, §9–§11) may replace these numbers: Sunday/holiday surcharges, and overtime that is already covered by an over-payment. I could not open wko.at from this environment, so I did not read it.
- [Guessing] Sunday/holiday surcharge 100 % in Austria, 0 % by statute in Germany.

So every number lives in a **rules file** (`apps/api/overtime_rules/at.yaml`, `de.yaml`), marked `confirmed: false`, never in code. A KV that differs is a one-line edit of that file, and each sheet stores a copy of the rules it was calculated with.

## Flow

1. **Project settings (per project):** *Track working hours* on/off; *Base hours per day* (8, 10, 12 or your own number); *Overtime is charged* on/off (off = all-in). With tracking off, the Time tab is hidden and nothing below happens.
2. **Time tab:** only records hours (unchanged). It shows overtime per day as information.
3. **Overtime sheet** (per project, or per stop on a multi-stop project): "Create sheet" collects every day with hours beyond the base. One row per person, day and surcharge: worked, overtime, day type (weekday / Sunday / public holiday by the company's country), surcharge from the rules, hourly price, amount. Days over the legal daily limit are flagged. A row can be left out; the price per person is editable.
4. **Approve.** An approved sheet is locked (reopen is possible until it is on an invoice; both audited). The sheet needs a price for every included person.
5. **Add to invoice.** Only an approved sheet can be added, to a **draft invoice** of that project and stop: on the final invoice of a billing plan it goes into "Changes and additions", on any other draft invoice into plain lines. One invoice line per person and surcharge. The sheet then shows the invoice and is final.

## Rules of calculation (data, guessed where marked)

- Overtime = minutes beyond the project's base hours, per person and day. [as TT1]
- Charge = overtime hours × hourly price × (1 + surcharge). Surcharge = the larger of the law's overtime surcharge (Austria since OT3: +50 % for the first 2 overtime hours after the project's daily hours, then +100 %, +100 % from 22:00 to 06:00; SCOPE D374), the rest-day surcharge on a Sunday/holiday, and the project's agreed factor (default 1.5). So a contract that pays more than the law wins, the law is the floor.
- Hourly price suggestion: the role's hourly bill rate, else its day rate ÷ base hours. The surcharge is always added on top.
- Rounding only through the money module; the sheet total is the sum of the invoice lines.
- Without a company country, or with one that has no rules file, no sheet can be made, and the message says so.

## Night and weekend surcharges (OT4, D381)

Besides overtime the sheet charges night hours inside the normal day, Saturday hours and the Sunday/holiday surcharge on the day price. The numbers are in `region_packs/overtime/at.yaml` (KV Filmschaffende §10-§11). Each project switches overtime, night and weekend/holidays on or off by itself; all-in switches all three off. The three switches work in every combination and are the only way to leave a group out: there is no rule per shoot, day or person (D383).

## Known limits (not built)

Weekly limits (40 h) and averaging periods; weekly-pay rules; the substitute rest day for Sunday work; the short day on 24/31 December; rest between shifts; "over-payment covers the overtime" (Überzahlung); a separate approver (anyone who may edit quotes may approve); company-level rule editing in the UI.

## Removed

`POST /projects/{id}/time/overtime/quote` and the draft overtime quote. Overtime already put on a quote under TT1 stays excluded from sheets.

## Answers (Mathias, 2026-12-18)

1. Overtime is usually paid **by law**, sometimes pre-agreed: a new project's agreed factor now defaults to 1.00 (the law decides).
2. Approval: the producer / production manager or any admin (= `quotes.edit`: owner, admin, producer). "Not fully thought through" yet.
3. More than 12 h reported: a **notice** to owners, admins and producers (once per day crossing the limit), **charging stays allowed**.

## Questions for Mathias (still open)

1. Does the film KV set different numbers than AZG? Usually by law, so only if a production agrees otherwise; then set the agreed factor on that project.
2. Answered 2027-01-01 (OT4, D381): night, Saturday, Sunday and holiday surcharges are on the sheet, each group switched per project.
