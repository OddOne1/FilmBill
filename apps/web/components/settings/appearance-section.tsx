'use client'

import * as React from 'react'
import { Monitor, Moon, Sun, Check } from 'lucide-react'
import { cn } from '@/lib/utils'
import { useThemeStore, type Theme } from '@/stores/theme-store'
import { useFormality, useLocale, useSetFormality, useSetLocale, useT } from '@/components/shared/i18n-provider'
import { FORMALITIES, LOCALES, LOCALE_NAMES } from '@/lib/i18n'
import type { MessageKey } from '@/lib/i18n/keys'

const themes: {
  value: Theme
  label: MessageKey
  description: MessageKey
  icon: React.ElementType
}[] = [
  {
    value: 'dark',
    label: 'appearance.themeDark',
    description: 'appearance.themeDarkText',
    icon: Moon,
  },
  {
    value: 'light',
    label: 'appearance.themeLight',
    description: 'appearance.themeLightText',
    icon: Sun,
  },
  {
    value: 'system',
    label: 'appearance.themeSystem',
    description: 'appearance.themeSystemText',
    icon: Monitor,
  },
]

export function AppearanceSection() {
  const t = useT()
  const locale = useLocale()
  const setLocale = useSetLocale()
  const formality = useFormality()
  const setFormality = useSetFormality()
  const { theme, setTheme } = useThemeStore()

  return (
    <section id="appearance" aria-labelledby="appearance-title" className="space-y-8">
      <div className="space-y-1">
        <h2
          id="appearance-title"
          className="border-b border-border pb-2 text-sm font-semibold text-text-primary"
        >
          {t('appearance.title')}
        </h2>
        <p className="pt-1 text-xs text-text-tertiary">{t('appearance.subtitle')}</p>
      </div>

      {/* Language: a choice each person makes for themselves (stored on
          their own profile), never one an administrator makes for everybody. */}
      <div className="space-y-3" data-testid="language-setting">
        <h3 className="text-sm font-medium text-text-primary">{t('appearance.language')}</h3>
        <p className="text-xs text-text-tertiary">{t('appearance.languageText')}</p>
        <div role="radiogroup" aria-label={t('appearance.language')} className="flex gap-3">
          {LOCALES.map((option) => {
            const isActive = locale === option
            return (
              <button
                key={option}
                type="button"
                role="radio"
                aria-checked={isActive}
                lang={option}
                onClick={() => void setLocale(option)}
                className={cn(
                  'relative flex min-w-[8rem] items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm font-medium text-text-primary transition-all',
                  isActive
                    ? 'border-accent bg-accent/5 ring-1 ring-accent/30'
                    : 'border-border bg-bg-secondary hover:bg-bg-tertiary hover:border-border-focus',
                )}
              >
                {LOCALE_NAMES[option]}
                {isActive && (
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-accent text-white">
                    <Check className="h-3 w-3" />
                  </span>
                )}
              </button>
            )
          })}
        </div>

        {/* du or Sie: only German has the difference, so only German shows
            the question. Sie is the default; the question is a joke, the
            answer is the setting. */}
        {locale === 'de' && (
          <div className="pt-4" data-testid="formality-setting">
            <h3 className="text-base font-semibold text-text-primary">{t('appearance.formality')}</h3>
            <p className="mt-1.5 text-base leading-snug text-text-secondary">{t('appearance.formalityQuestion')}</p>
            <div role="radiogroup" aria-label={t('appearance.formality')} className="mt-3 flex flex-wrap gap-3">
              {FORMALITIES.map((option) => {
                const isActive = formality === option
                return (
                  <button
                    key={option}
                    type="button"
                    role="radio"
                    aria-checked={isActive}
                    onClick={() => void setFormality(option)}
                    className={cn(
                      'flex items-center justify-between gap-3 rounded-xl border px-5 py-4 text-base text-text-primary transition-all',
                      isActive
                        ? 'border-accent bg-accent/5 ring-1 ring-accent/30'
                        : 'border-border bg-bg-secondary hover:bg-bg-tertiary hover:border-border-focus',
                    )}
                  >
                    {option === 'du' ? t('appearance.formalityDu') : t('appearance.formalitySie')}
                    {isActive && (
                      <span className="flex h-5 w-5 items-center justify-center rounded-full bg-accent text-white">
                        <Check className="h-3 w-3" />
                      </span>
                    )}
                  </button>
                )
              })}
            </div>
          </div>
        )}
      </div>

      {/* Theme selector */}
      <div className="space-y-3">
        <h3 className="text-sm font-medium text-text-primary">{t('appearance.theme')}</h3>
        <div className="grid grid-cols-3 gap-3">
          {themes.map((option) => {
            const Icon = option.icon
            const isActive = theme === option.value
            return (
              <button
                key={option.value}
                onClick={() => setTheme(option.value)}
                className={cn(
                  'relative flex flex-col items-center gap-3 rounded-xl border p-4 transition-all text-center',
                  isActive
                    ? 'border-accent bg-accent/5 ring-1 ring-accent/30'
                    : 'border-border bg-bg-secondary hover:bg-bg-tertiary hover:border-border-focus',
                )}
              >
                {/* Preview */}
                <div
                  className={cn(
                    'w-full aspect-[4/3] rounded-lg border overflow-hidden flex flex-col',
                    option.value === 'dark' && 'bg-[#0e1630] border-[#2a3877]',
                    option.value === 'light' && 'bg-[#f4efe3] border-[#d9d0b6]',
                    option.value === 'system' && 'border-[#2a3877]',
                  )}
                >
                  {option.value === 'system' ? (
                    <div className="flex-1 flex">
                      <div className="flex-1 bg-[#0e1630]" />
                      <div className="flex-1 bg-[#f4efe3]" />
                    </div>
                  ) : (
                    <>
                      <div
                        className={cn(
                          'h-2.5 flex items-center gap-1 px-2',
                          option.value === 'dark' ? 'bg-[#172251]' : 'bg-[#fffdf7]',
                        )}
                      >
                        <div className={cn('h-1 w-1 rounded-full', option.value === 'dark' ? 'bg-[#8590bb]' : 'bg-[#d9d0b6]')} />
                        <div className={cn('h-1 w-1 rounded-full', option.value === 'dark' ? 'bg-[#8590bb]' : 'bg-[#d9d0b6]')} />
                        <div className={cn('h-1 w-1 rounded-full', option.value === 'dark' ? 'bg-[#8590bb]' : 'bg-[#d9d0b6]')} />
                      </div>
                      <div className="flex-1 flex gap-px p-1">
                        <div className={cn('w-1/4 rounded-sm', option.value === 'dark' ? 'bg-[#172251]' : 'bg-[#fffdf7]')} />
                        <div className="flex-1 flex flex-col gap-px p-0.5">
                          <div className={cn('h-1/2 rounded-sm', option.value === 'dark' ? 'bg-[#1e2b63]' : 'bg-[#f8f3e6]')} />
                          <div className={cn('h-1/2 rounded-sm', option.value === 'dark' ? 'bg-[#1e2b63]' : 'bg-[#f8f3e6]')} />
                        </div>
                      </div>
                    </>
                  )}
                </div>

                {/* Label */}
                <div>
                  <div className="flex items-center justify-center gap-1.5">
                    <Icon className="h-4 w-4 text-text-secondary" />
                    <span className="text-sm font-medium text-text-primary">{t(option.label)}</span>
                  </div>
                  <p className="text-2xs text-text-tertiary mt-0.5">{t(option.description)}</p>
                </div>

                {/* Active indicator */}
                {isActive && (
                  <div className="absolute top-2 right-2 flex h-5 w-5 items-center justify-center rounded-full bg-accent text-white">
                    <Check className="h-3 w-3" />
                  </div>
                )}
              </button>
            )
          })}
        </div>
      </div>
    </section>
  )
}
