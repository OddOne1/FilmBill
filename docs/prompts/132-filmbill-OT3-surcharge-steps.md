# OT3 — Austrian film overtime: 50 % / 100 % steps and night

Mathias (2027-01-01): "§9 Zi. 4: Arbeitnehmer erhalten für die ersten 2 Stunden nach Beendigung der täglichen Normalarbeitszeit einen 50%-igen Zuschlag, danach einen 100%-igen Zuschlag zum Stundenlohn. Überstunden während der Nachtarbeitszeit werden mit einem Zuschlag von 100 % zum Stundenlohn vergütet."
Asked where the 2 hours start, he chose **the project's daily hours** (not the 8 h normal day).

**Built (D374):** rules-file fields `overtime_first_minutes`, `overtime_later_surcharge_percent`, `night_start`, `night_end`, `night_overtime_surcharge_percent` (set in `at.yaml`, absent in `de.yaml`); `overtime_rules.overtime_portions`; one sheet line per day **and surcharge** (migration 0105); the rules sentence on the sheet screen says the steps and the night window; the worked hours of a split day show once.

**Assumed:** night is 22:00–06:00 (search excerpts of the KV Filmschaffende; wko.at could not be opened); overtime is the last part of the shift, so the break counts as taken before it; +100 % on Sundays and holidays is still a guess, so `confirmed` stays false.

**Unchanged:** sheets made before this update keep their figures. A draft one is recalculated by discarding it and creating it again.

**Not built:** the +50 % for night hours inside the normal day, Saturday and weekly-pay (Wochengage) rules, weekly limits.
