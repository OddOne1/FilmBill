/**
 * The display language of the app — pure functions, no React, no browser.
 *
 * Self-built on purpose (standing rule: everything FilmBill uses is open
 * source or ours). The whole feature is a catalogue per language, a lookup
 * and `{name}` placeholders; `Intl` (part of the platform) does plural
 * choice, numbers and dates. A library would add a dependency to keep in
 * step with Next for what is about eighty lines.
 *
 * NOT the document language. A quote or invoice is written in German or
 * English by its own setting (D243); that choice belongs to the document and
 * the customer. This is the language of the *screens*, and it belongs to the
 * person looking at them — each user sets their own, never an admin for
 * everybody.
 */

export const LOCALES = ['en', 'de'] as const
export type Locale = (typeof LOCALES)[number]

export const DEFAULT_LOCALE: Locale = 'en'

/** Browser cookie that carries the choice to the server, so the first
 *  paint is already in the right language and `<html lang>` is right. */
export const LOCALE_COOKIE = 'fb_locale'

/** The key in `user.preferences` where the choice is stored per user. */
export const LOCALE_PREFERENCE_KEY = 'language'

/**
 * How German addresses the person: `sie` (formal, the default) or `du`.
 * Chosen per user, like the language. Only German has it; a message that
 * differs between the two is written twice, `key` for Sie and `key@du` for du.
 */
export const FORMALITIES = ['sie', 'du'] as const
export type Formality = (typeof FORMALITIES)[number]
export const DEFAULT_FORMALITY: Formality = 'sie'
export const FORMALITY_COOKIE = 'fb_formality'
export const FORMALITY_PREFERENCE_KEY = 'formality'

export function isFormality(value: unknown): value is Formality {
  return typeof value === 'string' && (FORMALITIES as readonly string[]).includes(value)
}

/** The suffix of a message's du wording in `de.json`. */
export const DU_SUFFIX = '@du'

/** Each language written in itself, so it can be found by someone who
 *  cannot read the current one. Not translated, on purpose. */
export const LOCALE_NAMES: Record<Locale, string> = {
  en: 'English',
  de: 'Deutsch',
}

export function isLocale(value: unknown): value is Locale {
  return typeof value === 'string' && (LOCALES as readonly string[]).includes(value)
}

/**
 * The first language of an `Accept-Language` header that the app has.
 * `de-AT,de;q=0.9,en;q=0.8` → `de`. Anything unknown falls through to the
 * next entry, and nothing matching gives `null`.
 */
export function matchAcceptLanguage(header: string | null | undefined): Locale | null {
  if (!header) return null
  const ranked = header
    .split(',')
    .map((part) => {
      const [tag, ...params] = part.trim().split(';')
      const q = params.map((p) => p.trim()).find((p) => p.startsWith('q='))
      const weight = q ? Number.parseFloat(q.slice(2)) : 1
      return { tag: tag.trim().toLowerCase(), weight: Number.isNaN(weight) ? 0 : weight }
    })
    .filter((entry) => entry.tag && entry.weight > 0)
    .sort((a, b) => b.weight - a.weight)
  for (const { tag } of ranked) {
    const primary = tag.split('-')[0]
    if (isLocale(primary)) return primary
  }
  return null
}

/**
 * Which language a request is shown in: the person's saved choice (cookie),
 * else what their browser asks for, else English.
 */
export function resolveLocale(
  cookieValue: string | null | undefined,
  acceptLanguage: string | null | undefined,
): Locale {
  if (isLocale(cookieValue)) return cookieValue
  return matchAcceptLanguage(acceptLanguage) ?? DEFAULT_LOCALE
}

/** The BCP-47 tag `Intl` should format numbers and dates with. A Vienna
 *  company reads euros as `1.234,50 €` in German and `€1,234.50` in
 *  English. */
export function intlLocale(locale: Locale): string {
  return locale === 'de' ? 'de-AT' : 'en-GB'
}

export type Messages = Record<string, string>
export type MessageParams = Record<string, string | number>

const PLURAL_SUFFIXES = ['zero', 'one', 'two', 'few', 'many', 'other'] as const

function fill(template: string, params?: MessageParams): string {
  if (!params) return template
  return template.replace(/\{(\w+)\}/g, (whole, name: string) =>
    name in params ? String(params[name]) : whole,
  )
}

/**
 * Look a message up.
 *
 * A key with plural forms is written `thing_one` / `thing_other` in the
 * catalogue and asked for as `thing` with a `count`; the language's own
 * `Intl.PluralRules` picks the form (German has two, so would a language
 * with more). A key that is missing returns the key itself — visibly wrong,
 * never blank and never a crash — and the catalogue test makes sure that
 * cannot happen for a key the code uses.
 */
export function translate(
  locale: Locale,
  messages: Messages,
  key: string,
  params?: MessageParams,
  formality: Formality = DEFAULT_FORMALITY,
): string {
  // In German with du chosen, a message's `@du` wording wins when it has one;
  // every other message reads the same in both.
  const find = (k: string): string | undefined =>
    (locale === 'de' && formality === 'du' ? messages[k + DU_SUFFIX] : undefined) ?? messages[k]
  if (params && typeof params.count === 'number') {
    const form = new Intl.PluralRules(locale).select(params.count)
    const plural = find(`${key}_${form}`) ?? find(`${key}_other`)
    if (plural !== undefined) return fill(plural, params)
  }
  const message = find(key)
  return message === undefined ? key : fill(message, params)
}

/** The placeholders (`{name}`) a message uses — for the catalogue test. */
export function placeholdersOf(message: string): string[] {
  return Array.from(message.matchAll(/\{(\w+)\}/g), (m) => m[1]).sort()
}

export { PLURAL_SUFFIXES }
