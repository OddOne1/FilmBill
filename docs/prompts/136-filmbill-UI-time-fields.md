# UI-T1 — day form and time fields

Mathias (2027-01-01), with screenshots of the day form in German, light look: "in the bright layout it's hard to tell when a time or text has been entered or not plus when starting entering hours i personally would want to continue writing the minutes, but currently it stops after entering the first two digits." The screenshots also show "Zurücksetzen" cut off beside Beginnzeit and running out of the card beside Endzeit.

**Built (D378):** `components/ui/time-input.tsx` used by the day and crew times, the strip's default times, restaurant booking times and the daily reminder time; light-look placeholder colour in `globals.css`; the words beside an inherited time wrap as one piece. German overflow also fixed on the document text tabs, the planner's side list, the month grid's start/end marks and several cut-off field hints.

**Cause of the stop:** the field saved on an 800 ms pause and was redrawn with the saved value, which drops the focus. Whether Safari also did something of its own could not be checked (no Safari in the sandbox); the new field does not depend on it.

**Also (after #174):** the call sheet's time boxes (`TimeField`) use the same component, and the Approve window's date-and-time field is now a date field and a time field.

**Not changed:** the time tracker's own boxes (already plain text with the same reading of "0930"), date fields.
