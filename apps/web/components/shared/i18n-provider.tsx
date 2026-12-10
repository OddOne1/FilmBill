'use client'

import * as React from 'react'
import { useRouter } from 'next/navigation'
import { api, setActiveLanguage } from '@/lib/api'
import {
  LOCALE_COOKIE,
  LOCALE_PREFERENCE_KEY,
  intlLocale,
  isLocale,
  translate,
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

function writeLocaleCookie(locale: Locale): void {
  document.cookie = `${LOCALE_COOKIE}=${locale}; path=/; max-age=${ONE_YEAR_SECONDS}; samesite=lax`
}

function readLocaleCookie(): string | null {
  const match = document.cookie
    .split('; ')
    .find((entry) => entry.startsWith(`${LOCALE_COOKIE}=`))
  return match ? match.slice(LOCALE_COOKIE.length + 1) : null
}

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
  children,
}: {
  locale: Locale
  messages: Messages
  children: React.ReactNode
}) {
  const value = React.useMemo(() => ({ locale, messages }), [locale, messages])
  // Browser only. The API client is never called while rendering on the
  // server, so nothing there reads this; and it is set during render rather
  // than in an effect because children's effects (their first fetches) run
  // BEFORE this component's.
  if (typeof window !== 'undefined') setActiveLanguage(locale)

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
  const { locale } = useI18n()
  const saved = useAuthStore((state) => state.user?.preferences?.[LOCALE_PREFERENCE_KEY])

  React.useEffect(() => {
    if (!isLocale(saved) || saved === locale) return
    if (readLocaleCookie() === saved) return
    writeLocaleCookie(saved)
    router.refresh()
    // `locale` is deliberately not a dependency: it changes AFTER this ran.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saved])

  return null
}

function useI18n(): I18nValue {
  return React.useContext(I18nContext) ?? getFallback()
}

/** The current display language. */
export function useLocale(): Locale {
  return useI18n().locale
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
  const { locale, messages } = useI18n()
  return React.useCallback(
    (key, params) => translate(locale, messages, key, params),
    [locale, messages],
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
      try {
        await api.patch<User>('/auth/me/preferences', { [LOCALE_PREFERENCE_KEY]: next })
      } catch {
        // see above
      }
    },
    [router, setUser],
  )
}
