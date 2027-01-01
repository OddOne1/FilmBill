# OT4 — Night, Saturday, Sunday and holiday surcharges, with a switch per project

Mathias (2027-01-01), after OT3: build the weekend, holiday and night surcharges next; on **his own rates** (not the agreement's minimum fee); an overtime hour stays **day rate ÷ project hours**.
"weekend and night charges are all optional add-on charges, so in the case were a project is a all in contract, we can deactivate overtime, night or weekend charge individually".

**Built (D380)**, from KV Filmschaffende §10 and §11 (the 2026 text, read on wko.at):
- Night hours (22:00–06:00) inside the normal day +50 %; in a Saturday-to-Sunday, Sunday-to-Monday or after-holiday night +100 %. A night belongs to the evening it starts on.
- Saturday +100 % from the 5th working hour, from 15:00 at the latest.
- Sunday and public holiday +100 % on the day price, as its own line (quantity in days).
- One normal hour gets the larger of the night and the Saturday surcharge, not both.
- §10 Z 4 (no employment 3 days before and after): a tick per person on the sheet leaves the night and weekend surcharges out.
- Three switches per project: overtime, night, Saturday/Sunday/holiday. All on for a normal project. Choosing all-in switches all three off; each can be switched back on. The overtime switch is the existing all-in setting.
- The sheet, its PDF and the invoice name each surcharge. A person's price per day (for the Sunday surcharge) comes from the role's day rate, else the hourly price × project hours, and can be typed.

Migration: `charge_night`, `charge_weekend` on projects (off on projects already all-in); `kind` and `exception` on sheet lines.

**Readings to confirm:** all of the above defaults for the switches; +100 % on Sunday *overtime* (OT3) is our reading; `confirmed` stays false in `at.yaml`.

**Unchanged:** sheets made before this update keep their figures. Germany has no statutory night or weekend surcharge and is unchanged.

**Not built:** the paid substitute rest day for Sunday work, the 24/31 December short day, weekly-pay (Wochengage) rules, weekly limits, the extra paid break after an hour of overtime.
