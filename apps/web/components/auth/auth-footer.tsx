'use client'

import { useLocale, useSetLocale, useT } from '@/components/shared/i18n-provider'
import { LOCALES, LOCALE_NAMES } from '@/lib/i18n'
import { cn } from '@/lib/utils'

/**
 * The line under the sign-in card, with the language links.
 *
 * Somebody who cannot read the current language must be able to change it
 * BEFORE signing in, so the choice sits here, each language written in
 * itself. Signed out it is kept in the cookie only; once signed in the
 * profile's saved language takes over (see I18nProvider).
 */
export function AuthFooter() {
  const t = useT()
  const locale = useLocale()
  const setLocale = useSetLocale()

  return (
    <div className="relative mt-8 flex flex-col items-center gap-2">
      <div className="flex items-center gap-3 text-2xs" data-testid="auth-language">
        {LOCALES.map((option) => (
          <button
            key={option}
            type="button"
            lang={option}
            aria-pressed={locale === option}
            onClick={() => void setLocale(option)}
            className={cn(
              'transition-colors',
              locale === option
                ? 'font-medium text-text-secondary'
                : 'text-text-tertiary hover:text-text-secondary',
            )}
          >
            {LOCALE_NAMES[option]}
          </button>
        ))}
      </div>
      <p className="text-2xs text-text-tertiary">{t('auth.footer')}</p>
    </div>
  )
}
