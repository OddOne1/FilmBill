'use client'

import * as React from 'react'
import { useAuthStore } from '@/stores/auth-store'
import { usePageTitle } from '@/hooks/use-page-title'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import { Dashboard } from '@/components/dashboard/dashboard'

function getGreeting(t: TranslateFn): string {
  const hour = new Date().getHours()
  if (hour < 12) return t('dashboard.greetingMorning')
  if (hour < 17) return t('dashboard.greetingAfternoon')
  return t('dashboard.greetingEvening')
}

/**
 * The dashboard: a greeting and the person's own widgets (DASH1, docs/design/
 * dashboard.md). Which widgets, in which order and how wide is stored per
 * person and per company; the default for a role is shown until they change
 * it with Customize.
 */
export default function HomePage() {
  const t = useT()
  usePageTitle(t('dashboard.title'))
  const { user } = useAuthStore()

  return (
    <div className="p-6 space-y-6 max-w-6xl">
      <h1 className="text-xl font-semibold text-text-primary">
        {getGreeting(t)},{' '}
        <span className="text-accent">
          {user?.first_name ?? user?.name?.split(' ')[0] ?? t('dashboard.fallbackName')}
        </span>
      </h1>
      <Dashboard />
    </div>
  )
}
