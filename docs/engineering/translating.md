# Translating a screen (display language)

The screens come in English and German; each person chooses their own in
Settings → Appearance (D274). This is **not** the document language of a quote
or invoice (D243), which belongs to the document.

## How it works
- `apps/web/lib/i18n/messages/en.json` and `de.json`: flat `"area.key": "text"`
  catalogues. English is the reference; its keys are the type of every call.
- `const t = useT()` from `components/shared/i18n-provider`, then
  `t('nav.dashboard')`, `t('notifications.bellUnread', { count: 3 })`.
  A key missing from `en.json` is a **type error**; one missing from `de.json`
  fails `lib/i18n/__tests__/catalog.test.ts`.
- Plurals: write `files_one` / `files_other` and call `t('files', { count })`.
- Outside a component (a constant list of entries), store the **key**
  (`label: MessageKey`) and call `t(item.label)` where it is drawn.
- Numbers and dates: `useIntlLocale()` gives `de-AT` / `en-GB`; pass it to
  `formatMoney` and friends. Never hard-code `'en-GB'` in a new screen.
- The API client sends `Accept-Language` on every request.

## Rules for a screen PR
1. Every visible word moves to the catalogues: text, `aria-label`,
   `placeholder`, `title`, empty states, toasts, confirm dialogs.
2. Write the German in the same PR, in **Sie** (the default, Mathias
   2026-12-10). Where a message addresses the reader, add the du wording under
   the same key plus `@du` (`"userMenu.label": "Ihr Konto"`,
   `"userMenu.label@du": "Dein Konto"`); each person picks du or Sie in
   Settings → Appearance (German only). Prefer wording that needs no address
   at all; the catalogue test fails a Sie text that says *du* and the reverse.
3. The words a person sees stay the product's own (rule 17f): "Kontakte",
   not "Parteien"; "Angebot", "Rechnung", "Gutschrift".
4. Add or extend a test that renders the screen in German through
   `I18nProvider` with `de.json` and asserts German words, as
   `components/layout/__tests__/shell-german.test.tsx` does.
5. Not translated on purpose: names (companies, people, projects), anything
   typed by a user, the text of a stored document.
