# Translating a screen (display language)

The screens come in English and German; each person chooses their own in
Settings → Appearance (D275). This is **not** the document language of a quote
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

## The API's own sentences

A sentence the API sends (why a button is off, why an action was refused) is
shown to a person as it arrives, so it must be in their language too. The web
app already sends the language as `Accept-Language`; `apps/api/core/i18n.py`
reads it once per request.

- English stays the source text and the default. A sentence with no German
  entry comes back in English; a missing translation is never a missing message.
- The German is in `apps/api/core/messages/de.json`: the English template as the
  key, the German as the value, `{placeholders}` identical on both sides. It is
  written **without Sie or du** (infinitives and passive), so one wording serves
  both forms of address and the API does not need to know which one was chosen.
- Two ways to use it: `tr("Template {x}.", x=...)` where the code builds the
  sentence, and `translate(text)` for a sentence that is already built. The error
  handler in `main.py` runs `translate` over every HTTP error's `detail`, and
  `@localised` does it for a function that returns a sentence (the `*_refusal`
  functions).
- Words that stand in a placeholder (a document's type or status) are translated
  through `words` in the same file.
- Build a sentence **whole**, never from English pieces: two full sentences
  translate; "{which} of the plan…" with `which` computed in English does not.
- `tests/test_api_language.py` checks the catalogue (placeholders, no Sie/du,
  every entry matched by its own template) and the real app answering in German.
