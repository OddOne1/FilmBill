'use client'

import * as React from 'react'
import { useRouter } from 'next/navigation'
import { api, setActiveLanguage } from '@/lib/api'
import { setActiveIntlLocale } from '@/lib/i18n/active-locale'
import { readHideAmounts, subscribeHideAmounts, writeHideAmounts } from '@/lib/hide-amounts'
import { setAmountsHidden } from '@/lib/money'
import {
  DEFAULT_FORMALITY,
  FORMALITY_COOKIE,
  FORMALITY_PREFERENCE_KEY,
  LOCALE_COOKIE,
  LOCALE_PREFERENCE_KEY,
  intlLocale,
  isFormality,
  isLocale,
  translate,
  type Formality,
  type Locale,
  type MessageParams,
  type Messages,
} from '@/lib/i18n'
import { getFallback, type I18nValue } from '@/lib/i18n/fallback'
import type { MessageKey } from '@/lib/i18n/keys'
import { useAuthStore } from '@/stores/auth-store'
import type { User } from '@/types'

const I18nContext = React.createContext<I18nValue | null>(null)

const ONE_YEAR_SECONDS = 60 * 60 * 24 * 365

function writeCookie(name: string, value: string): void {
  document.cookie = `${name}=${value}; path=/; max-age=${ONE_YEAR_SECONDS}; samesite=lax`
}

function readCookie(name: string): string | null {
  const match = document.cookie.split('; ').find((entry) => entry.startsWith(`${name}=`))
  return match ? match.slice(name.length + 1) : null
}

const writeLocaleCookie = (locale: Locale) => writeCookie(LOCALE_COOKIE, locale)
const readLocaleCookie = () => readCookie(LOCALE_COOKIE)

/**
 * Mounted once, in the root layout, with the language the SERVER decided on
 * and that language's catalogue — so the first paint is already right, with
 * no flash of English.
 *
 * Changing language is a round trip on purpose (cookie, then
 * `router.refresh()`): the layout re-renders on the server with the new
 * catalogue and this provider receives it as props, while every piece of
 * client state on the page stays where it was.
 */
export function I18nProvider({
  locale,
  messages,
  formality = DEFAULT_FORMALITY,
  children,
}: {
  locale: Locale
  messages: Messages
  /** du or Sie, German only. */
  formality?: Formality
  children: React.ReactNode
}) {
  // "Hide amounts". The server never knows the choice, so it draws with
  // amounts shown and the browser corrects that straight after hydration,
  // before any amount has been fetched.
  const hideAmounts = React.useSyncExternalStore(
    subscribeHideAmounts,
    readHideAmounts,
    () => false,
  )
  // Part of the value on purpose: a new object is what makes every component
  // that reads the language (all that format an amount do) draw again.
  const value = React.useMemo(
    () => ({ locale, messages, formality, hideAmounts }),
    [locale, messages, formality, hideAmounts],
  )
  // Set during render, like the number locale below: the children format as
  // they render, after this line.
  setAmountsHidden(hideAmounts)
  // For what is not formatted text: fields and document previews are blurred
  // by globals.css.
  React.useEffect(() => {
    document.documentElement.toggleAttribute('data-hide-amounts', hideAmounts)
  }, [hideAmounts])
  // Browser only. The API client is never called while rendering on the
  // server, so nothing there reads this; and it is set during render rather
  // than in an effect because children's effects (their first fetches) run
  // BEFORE this component's.
  if (typeof window !== 'undefined') {
    setActiveLanguage(locale)
    // Numbers: German amounts are written 1.234,50 like the PDFs the API
    // makes. `de-AT` would group with a space (and put the € in front), so
    // numbers use `de-DE`; dates keep `de-AT` (useIntlLocale).
    setActiveIntlLocale(locale === 'de' ? 'de-DE' : intlLocale(locale))
  }

  return (
    <I18nContext.Provider value={value}>
      <LocaleSync />
      {children}
    </I18nContext.Provider>
  )
}

/**
 * The saved choice follows the person to another browser or device: once the
 * profile has loaded, the language stored on it wins over what this browser
 * assumed (the same rule as the theme). Acts only when the stored value
 * CHANGES — and not at all when the cookie already says it — so a browser that
 * refuses cookies cannot be sent into a refresh loop.
 */
function LocaleSync() {
  const router = useRouter()
  const { locale, formality } = useI18n()
  const saved = useAuthStore((state) => state.user?.preferences?.[LOCALE_PREFERENCE_KEY])
  const savedFormality = useAuthStore(
    (state) => state.user?.preferences?.[FORMALITY_PREFERENCE_KEY],
  )

  React.useEffect(() => {
    if (!isLocale(saved) || saved === locale) return
    if (readLocaleCookie() === saved) return
    writeLocaleCookie(saved)
    router.refresh()
    // `locale` is deliberately not a dependency: it changes AFTER this ran.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saved])

  // The same rule for du / Sie.
  React.useEffect(() => {
    if (!isFormality(savedFormality) || savedFormality === formality) return
    if (readCookie(FORMALITY_COOKIE) === savedFormality) return
    writeCookie(FORMALITY_COOKIE, savedFormality)
    router.refresh()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [savedFormality])

  return null
}

function useI18n(): I18nValue {
  return React.useContext(I18nContext) ?? getFallback()
}

/** The current display language. */
export function useLocale(): Locale {
  return useI18n().locale
}

/** du or Sie (always `sie` outside German, where it makes no difference). */
export function useFormality(): Formality {
  return useI18n().formality
}

/** Whether amounts are hidden, and the switch for it. */
export function useHideAmounts(): [boolean, (hidden: boolean) => void] {
  return [useI18n().hideAmounts ?? false, writeHideAmounts]
}

/** The tag to hand to `Intl` for numbers and dates (`de-AT`, `en-GB`). */
export function useIntlLocale(): string {
  return intlLocale(useI18n().locale)
}

export type TranslateFn = (key: MessageKey, params?: MessageParams) => string

/**
 * `const t = useT()` then `t('nav.dashboard')`. A key that does not exist in
 * `messages/en.json` is a type error; one that does not exist in
 * `de.json` fails the catalogue test.
 */
export function useT(): TranslateFn {
  const { locale, messages, formality } = useI18n()
  return React.useCallback(
    (key, params) => translate(locale, messages, key, params, formality),
    [locale, messages, formality],
  )
}

/**
 * Change the language for the signed-in person: the cookie (so the next
 * render is right at once), the profile (so it follows them), then a refresh.
 * A failed save leaves the browser in the new language and the profile in the
 * old — the person still gets what they asked for on this screen.
 */
export function useSetLocale(): (next: Locale) => Promise<void> {
  const router = useRouter()
  const setUser = useAuthStore((state) => state.setUser)

  return React.useCallback(
    async (next) => {
      writeLocaleCookie(next)
      // Before the request answers, so LocaleSync sees the cookie already
      // matching and does not refresh a second time.
      const current = useAuthStore.getState().user
      if (current) {
        setUser({
          ...current,
          preferences: { ...(current.preferences ?? {}), [LOCALE_PREFERENCE_KEY]: next },
        })
      }
      router.refresh()
      // Signed out (the login page's language links): the cookie is the whole
      // choice; there is no profile to save it on yet.
      if (!current) return
      try {
        await api.patch<User>('/auth/me/preferences', { [LOCALE_PREFERENCE_KEY]: next })
      } catch {
        // see above
      }
    },
    [router, setUser],
  )
}

/** Choose du or Sie for the signed-in person; same shape as `useSetLocale`. */
export function useSetFormality(): (next: Formality) => Promise<void> {
  const router = useRouter()
  const setUser = useAuthStore((state) => state.setUser)

  return React.useCallback(
    async (next) => {
      writeCookie(FORMALITY_COOKIE, next)
      const current = useAuthStore.getState().user
      if (current) {
        setUser({
          ...current,
          preferences: { ...(current.preferences ?? {}), [FORMALITY_PREFERENCE_KEY]: next },
        })
      }
      router.refresh()
      try {
        await api.patch<User>('/auth/me/preferences', { [FORMALITY_PREFERENCE_KEY]: next })
      } catch {
        // the browser has the new choice; the profile catches up on the next change
      }
    },
    [router, setUser],
  )
}
