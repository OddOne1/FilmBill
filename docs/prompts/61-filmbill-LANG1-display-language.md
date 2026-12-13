# 61 — LANG1: switch the whole app between English and German

Written by Claude from Mathias's request of 2026-12-10 ("the option to switch the whole app between English and German", "something each user can change on their own, not something the admin determines for everyone"). All of CLAUDE.md applies.

**Why.** The screens are English only. The team and many customers work in German. Document language (quotes, invoices) already exists and is separate (D243).

## Slice 1 (this prompt): infrastructure and shell
1. **Self-built i18n, no new dependency** (standing rule: open source or self-built). Catalogues `en.json` / `de.json`, `useT()`, `{name}` placeholders, plurals through `Intl.PluralRules`. Only the active language is sent to the browser.
2. **Per user.** Stored in the user's own `preferences.language`; mirrored in the cookie `fb_locale` so the server renders the first paint in the right language and sets `<html lang>`. Without a choice: the browser's `Accept-Language`, else English. A new browser adopts the profile's language after login. No admin or company setting exists, on purpose.
3. **Shell translated:** sidebar, top bar and breadcrumbs, user menu, notification bell and popup, command palette, company switcher, settings navigation and tabs, Appearance (with the new Language setting), the dashboard.
4. **Formats:** `useIntlLocale()` (`de-AT`, `en-GB`); relative times in German.
5. **Du or Sie:** Sie by default; a per-user toggle (German only) in Appearance, asked as a joke question; `key@du` variants in `de.json`; cookie `fb_formality` + `preferences.formality`.
6. **API:** every request carries `Accept-Language`.

## Slice 2: sign-in and first contact
Login (every step), setup wizard, invitation, account gate, reset-address form, password meter, backup codes, code boxes, language links on the sign-in card.

## Next slices (one PR each, screen by screen)
Profile and notifications; Projects (list, detail, calendar, call sheets); Quotes; Invoices and credit notes; Contacts and crew; Catalog and gear; Company settings (General, Bank, Accounting, Tax, Number series, Document texts, Team, Audit log); Admin and Branding and Design. Then **API messages** (errors, warnings) answered in the request's language, and date/number formats on every screen. See `docs/engineering/translating.md`.

## Tests
Catalogue parity (every English key in German, same placeholders, nothing left untranslated); language choice and `Accept-Language` resolution; the provider (profile sync once, no refresh loop when the cookie matches, `Accept-Language` on requests); the Appearance switch (cookie, refresh, PATCH body); the shell rendered in German through the real catalogue. Mutation checks: ignoring the cookie fails `prefers the saved choice over the browser`; dropping the cookie guard in the sync fails two provider tests.

## Slice 3: profile, two-factor, notifications

Profile page, two-factor settings, code-confirm dialog, avatar cropper, notifications list and notification settings. Keys `profile.*`, `tfa.*`, `cc.*`, `cropper.*`, `notifs.*`; text already in the catalogue is reused (`auth.*`, `bemail.*`, `setup.*`). English wording is unchanged, so the existing English tests still pass.

## Slice 4: projects, list and page shell

Project list, page header and tabs, Overview, Delete project, notices, shared DeleteDialog. Keys `projects.*`, `budgets.*`, `common.delete/close/retry`. Status and day-type words come from `useProjectLabels()`; day types in a count ("3 shoot") use the `projects.dayLc.*` keys because German nouns keep their capital.

## Slice 5: quote and invoice lists

Pages, lists, filters, create dialogs, status and reason words. Keys `quotes.*`, `invoices.*`, `docs.*` (shared column and field words). Reasons are read through `useQuoteWords()` / `useInvoiceWords()`.

## Slice 6: the quote screen

`quote-detail.tsx` in full except what it embeds from other files (lines, dialogs, email, billing plan). Keys `quote.*`. The history's dates use the interface locale.

## Slice 7: the quote dialogs

`quote-dialogs.tsx`. Keys `qd.*`; the refresh list uses `qd.lostEdits_one/_other`.

## Slice 7b: billing plan, email window, line editor

`billing-plan.tsx` (`bp.*`), `quote-email.tsx` (`qe.*`, noun mapped, gender-neutral German), `quote-lines.tsx` (`ql.*`). `quote-tree.ts` takes a `say` function for its refusal sentences instead of writing English itself.

## Slice 8: the invoice screen

`invoice-detail.tsx` (`inv.*`), `invoice-dialogs.tsx` (`ivd.*`), `invoice-additions.tsx` (`iva.*`), `overdue-tab.tsx` (`ov.*`), `recurring.tsx` (`rec.*`). Reminder = "Mahnung". `everyLabel(months, t)`.

## Slice 9: contacts

The contacts list, the new-contact panel, quick add, crew tab and import, the hierarchy view and the contact page (all tabs) in German. Keys `ct.*` and `cd.*`. Test: `app/(dashboard)/contacts/__tests__/contacts-german.test.tsx`. Not yet German: `crew-availability.tsx` (needs the calendar's day-type words).

## Slice 10: project calendar, Crew and Gear

The calendar tab (month grid, new-strip form, booked days, strip panel with location section), the Crew and Gear sections of a strip and the Crew and Gear tabs, the shared `InheritedTime` field and the crew planner in German. Keys `dt.*`, `cal.*`, `sp.*`, `sl.*`, `sc.*`, `sg.*`, `pc.*`, `pg.*`, `it.*`, `ca.*`. `useCalendarWords()` gives the day-type words, strip names, counts line and locale-aware dates. "Strip" = "Abschnitt". Test: `projects/__tests__/calendar-german.test.tsx`.

## Slice 11: Locations

The project's Locations tab (sections, guests with nights, restaurant bookings, booking confirmations, the hospital finder), the location form, the location picker and the map-link merge dialog in German. Keys `pl.*` (tab), `lf.*` (form), `lp.*` (picker), `lm.*` (merge dialog). `usesText(uses, t)`, `usageText(use, t)` and `placeUseWord(use, t)` take the translate function. Test: `projects/__tests__/locations-german.test.tsx`.

## Slice 12: call sheets

The project's call sheet list, the new-sheet window, the editor's toolbar, warnings, revisions, events, release and mark-as-sent windows, and the data panel under a selected block (`bound-data.tsx`). Keys `cs.*` (list, window, editor) and `cb.*` (data panel). `shortDay(iso, locale)` takes the screen's language. The layout designer inside the editor (`components/design/*`) is shared with Settings → Design and follows with the settings slice; the sheet's PDF follows its own language (D243), not this setting. Test: `components/callsheet/__tests__/call-sheets-german.test.tsx`.

## Slice 13: deliverables and the budget list

The project's Deliverables tab (card, rounds, the four windows) and the Budgets tab (list, new budget, archive window). Keys `dl.*` and `bl.*`. `WORDS` and `STATUS_LABEL` in `deliverables-tab.tsx` stay as the English constants; the screen uses the catalogue. The budget sheet itself (`budgets/[budgetId]/*`, about 5000 lines) is the next slices. Tests: `deliverables-german.test.tsx`, `budgets-german.test.tsx`.

## Slice 14: the budget screens

Everything under `projects/[id]/budgets/[budgetId]/`: the page and top sheet (`bg.*`), fee (`bf.*`), CSV import (`bi.*`), close (`bc.*`), glossary (`gl.*`, `lib/budget-glossary.ts`), item kinds (`ik.*`, `iks.*`, `lib/item-kinds.ts`), cost tracking (`bt.*`), quick cost (`qc.*`), extras (`bx.*`), globals (`gp.*`), adjustments (`ap.*`), the sheet editor (`bs.*`) and the Costs tab (`cost.*`). Exported English constants stay (`STATE_SENTENCE`, `PHASE_LABELS`, `IMPORT_LABELS` now maps to keys); helpers that build text take `t` (`adjustmentScope(row, section, currency, t?)`, `phaseText`, `kindLabel`, `kindShortLabel`). A new section, sub-section or line made while the screen is German is stored with its German name. Vocabulary: Position (line), Abschnitt (section), Einzelkosten (unit cost), Bestellung / Eingangsrechnung (commitment / actual). Tests: `budget-sheet-german.test.tsx` and the earlier slice tests.

## Slice 15: my schedule and my crew profile

`/my/schedule` (`mys.*`) and `/my/crew-profile` (`myc.*`). Day-type words come from `useProjectLabels()`, dates from `useIntlLocale()`; English keeps the browser's own date format on the day lines. Test: `my/__tests__/my-german.test.tsx`.

## Vocabulary decision: strip = Zeitraum

Mathias chose "Zeitraum" (2026-12-11) for the calendar's strip. A budget section stays "Abschnitt", so the two words no longer collide. All strip keys (`cal.*`, `sp.*`, `sl.*`, `sc.*`, `sg.*`, `pc.*`, `pg.*`, `dt.*`, `ca.*`, `pl.*`, `lf.*`, `cs.*`, `cb.*`) say Zeitraum.

## Slice 16: catalog list and shared helpers

The five catalog tabs and their list, the new-item form, the item name fields, the gear no-access/read-only notices, the owned-device counts sentence, the gear planner (traffic-light words via `lightWord(light, t)`; the English `LIGHT_WORD` map stays) and the shared catalogue picker window. German for item kinds reuses `ik.*`. `AMBIGUOUS_AMOUNT` stays for the files not yet translated; new code uses `ambiguousAmountText(t)`. Tests: `catalog/__tests__/catalog-german.test.tsx`, `lib/__tests__/device-counts.test.ts`.

## Slice 17: catalog item page, gear tabs and Settings pages

The item page and every tab under it (`cit.*`, `cpp.*`, `cip.*`, `og.*`, `ut.*`, `dp.*`, `alt.*`, `bkg.*`, `dpk.*`) and the Settings pages (`cgp.*` categories, `cun.*` units, `crf.*` rental factors, `cim.*`/`gim.*` import and export, `calc.*` the engine page). Period units reuse `ql.unit.*`, item kinds reuse `ik.*` through `kindLabel`. `CodeText` (`components/shared/code-text.tsx`) turns backtick spans in a translated sentence into `<code>`, so the CSV column lists stay translatable. Vocabulary: Exemplar (a serial-numbered unit of a device), Abhängigkeiten, Alternativen, Zeitbasis (a rate's period; "Zeitraum" is only the calendar strip), Mietfaktoren. Tests: `catalog/__tests__/catalog-settings-german.test.tsx`, `components/shared/__tests__/code-text.test.tsx`.

## Slice 18: company settings

Every screen under Settings → Company: General (with the change-country window and the default production fee), Bank accounts, Accounting, Number series, Document texts, Team (and the crew cell), Audit log, New company and Tax (Codes, Test a case, ID checks). `SaveRow` now translates its own words, so every settings form says "Gespeichert." the same way. Pattern placeholders such as `{YYYY}` and `{SEQ}` stay in the messages as written: they are what the server substitutes, and the catalogue test requires the same placeholders in both languages. `CodeText` (backticks) and a small `RichText` in the tax page (bold and code) keep the sentences whole for translators. Month names come from `Intl` in the reader's language (Jänner in German for Austria). Tests: `settings/company/__tests__/company-german.test.tsx` and `tax-german.test.tsx`.

## Slice 19: admin, branding and design

Admin (users, bulk invite, reset and require two-factor, services, company security, mail settings and mail log: `adm.*`, `ml.*`, `es.*`), Branding (`br.*`) and the whole Design screen (themes, layouts, asset library, the layout editor, blocks and sheet-block settings: `dz.*`). New shared `SlotText` (`components/shared/slot-text.tsx`) puts one element (a bold name) into a translated sentence at a marker. Names that the API sends in English (palette entries, text styles, block types) are translated web-side in `components/design/words.ts`, falling back to the API's own label for names it does not know. Helpers that returned English now take `t`: `keyboardBlocked`, `widthBlocked`, `widthLabel`, `paletteEntries`, `mailKindLabel`, `mailStatusLabel`, `serverDefaultsQuestion`. Vocabulary: Disposition (call sheet), Theme (document theme) versus Farbschema (the app's colour scheme in Branding). Texts the API produces (mail-in-effect labels, layout check problems, preview warnings) stay English until the API-messages slice. Tests: `settings/__tests__/admin-german.test.tsx`, `settings/branding/__tests__/branding-german.test.tsx`, `components/settings/__tests__/email-german.test.tsx`, `components/design/__tests__/design-german.test.tsx`, `components/shared/__tests__/slot-text.test.tsx`.

Known trap for the API-messages slice: the bulk-invite dialog detects "already registered" by searching the English API message. Switch it to the status code before the API messages are translated.

### Slice 19 follow-up (Mathias's test, 2026-12-11)

- **Appearance is part of Profile.** `AppearanceSection` (`components/settings/appearance-section.tsx`) sits beside the profile on a wide window (two columns from `xl`) and below it on a narrow one. `/settings/appearance` redirects to `/settings/profile#appearance`; the settings navigation and command palette lost/changed their entry.
- **Branding is a tab of Admin** (`BrandingSection`, `components/settings/branding-section.tsx`, installation administrators only). `/settings/branding` redirects to `/settings/admin?tab=branding`. A draft that is not saved is lost when the tab is left, as it was when leaving the old page.
- **du/Sie question** is set larger, and the Sie answer is Viennese-posh instead of plain: "Aber ich bitte Sie – wir wurden einander ja nicht einmal vorgestellt".

## Slice 20: the API's own sentences

Mathias's test showed English hints on the German quote screen ("This quote was withdrawn. Make a new version instead."): those sentences come from the API, not from the web app. The API now reads `Accept-Language` (`core/i18n.py`, `LanguageMiddleware`, outermost) and answers in German when the catalogue (`core/messages/de.json`, 118 sentences) has the sentence: the reasons behind disabled buttons on the quote, invoice, Zahlungsplan, recurring-invoice and call-sheet screens, and the 409/422 messages of quotes, invoices, payments and Zahlungspläne. The German is written without Sie and du, so it needs no formality header. A sentence not in the catalogue stays English. Still English: contact, catalog, budget, project, stop, call sheet, tax and admin messages, validation errors, and the "Email already registered" text the bulk-invite dialog matches on. Test: `apps/api/tests/test_api_language.py` (parsing, catalogue rules, and the real app over Postgres in both languages; mutation-checked by removing the middleware and the error handler).

## Slice 21: number formats

Amounts, money and quantities (`lib/money.ts`, more than eighty call sites that pass no locale) now follow the language of the screen instead of the browser's: `I18nProvider` stores the number locale (`lib/i18n/active-locale.ts`; browser only, because a module variable on the server would be shared by every request) and `formatAmount/formatMoney/formatQuantity` use it when no locale is passed. German numbers use `de-DE`, so 1.234,50 like the PDFs the API makes; `de-AT` groups with a space and puts the € in front, so dates keep `de-AT` and numbers do not. The planner grid's weekday letters follow the language too. Tests: `lib/__tests__/money-locale.test.tsx`, `components/shared/__tests__/planner-grid-german.test.tsx`. Not changed: the English screens' dates in the audit log and team page still use the browser's own format on purpose.

## Slice 22: the rest of the shell and more of the API's German

Web: the dashboard error page, its not-found page and the dismiss button of a notification (`shell.*`). API: the German catalogue grew to about 250 sentences, taken from the places people hit most: sign-in and invitation errors, users and admin, contacts (name rules, hierarchy), locations (phone/email/coordinates, usage), budgets (archive rules), deliverables and rounds, gear and crew planning (strip = Zeitraum), owned devices. Sentences built from English fragments (plurals, lists of names) were left English on purpose: they need to be restructured into whole sentences first, as the translating guide says. `localised`/`translate` pick the entry with the most literal text first, so "{say} is listed twice for this person" wins over "{say} is listed twice for {device_name}". `POST /users/invite` now answers **409** when the address is already registered; the bulk-invite dialog counts by that status instead of by the English sentence (the fix for the known trap from slice 19). Still English: the tax, calculation and CSV-import messages, validation errors from the framework, anything with `{x}` plural pieces.
