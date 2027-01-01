# DD10: the layout editor after Mathias's first test

Asked (2027-01-01, with screenshots): "why are these not in line? The dropdown doesn't work for me, also it should be at the top. I don't need the preview selector and the language selector should be right above the preview itself and should only appear if both languages appear, otherwise it should automatically preview the language the layout is building for." (His remarks about the settings menu, spacing and fonts went to another thread.)

**Found:** the "used for" dropdown was switched off while the layout had unsaved changes. A switched-off select looks almost like a working one, so it read as broken. Reproduced in Playwright's WebKit; on a freshly opened layout it worked.

**Built (D384, web only):**
- "Use this layout for" is the first thing in the editor and works with unsaved changes. The choice is saved straight away; only the list of what uses what is read again, so the unsaved page stays.
- No "Preview as". The preview follows what the layout is used for; with several, the eye on a line picks the one shown. A layout used for nothing previews as a quote.
- The preview language is chosen directly above the preview, and only when the shown document uses the layout in both languages (or not at all yet). The letterhead choice sits beside it.
- Name, theme and the buttons are in one line. The same changes for the email editor (it had the same two selectors and the same lock) and, where they apply, the call sheet editor.
