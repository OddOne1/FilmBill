import { DEFAULT_FORMALITY, DEFAULT_LOCALE, type Formality, type Locale, type Messages } from './index'

/**
 * What a component rendered WITHOUT a provider reads.
 *
 * Production never sets it — the root layout always mounts the provider, so
 * no catalogue is bundled for a case that cannot happen. The test setup
 * registers English, so a component test needs no wrapper to see real words.
 *
 * Its own module with no imports of ours beyond the pure helpers: the test
 * setup loads it before every test file, and anything heavier (the API
 * client, a store) would be loaded for real before a test's own `vi.mock`
 * could replace it.
 */
export interface I18nValue {
  locale: Locale
  messages: Messages
  formality: Formality
  /** Set by the provider only; see `useHideAmounts`. */
  hideAmounts?: boolean
}

let fallback: I18nValue = { locale: DEFAULT_LOCALE, messages: {}, formality: DEFAULT_FORMALITY }

export function registerFallbackMessages(locale: Locale, messages: Messages): void {
  fallback = { locale, messages, formality: DEFAULT_FORMALITY }
}

export function getFallback(): I18nValue {
  return fallback
}
