# CS2: project call sheets as fill-in forms

Mathias (2027-01-01): "When creating a callsheet there are also a lot of ui conflicts with overlapping panels. Also in a project i only want to fill in blanks, change informations if needed, but not actually reorder the whole call sheet again". Then: "keep a way to add one extra section and be able to add it where the user wants", easier to move on the preview itself than in a list of frames.

**Built (D376):** `components/callsheet/sheet-form.tsx` (sections in print order, content fields only), `sheet-form-ops.ts`, `place-overlay.tsx` (drag handle and arrows on the preview, for added sections only), a Save button and unsaved-changes guard, a day section added by the API when a day is ticked, an "Add weather" button, the sheet-editing mode removed from the Design layout editor, and canvas blocks and free containers that no longer stick out.

**Tried:** the web tests for the call sheet, design, i18n and project screens; the API call sheet tests against real Postgres and Redis; Chromium in German at 390, 1280, 1440 and 2000 px (form, placing by drag and arrow, save, New call sheet dialog, Design canvas).

**Not tried:** Safari (the overlay reads the preview frame), the real Gotenberg.

**Known:** warnings that come from the server (no logo, no call time) are English in the German screen, as before.
