'use client'

import * as React from 'react'
import Link from 'next/link'
import useSWR from 'swr'
import { api } from '@/lib/api'
import { toUtc } from '@/lib/calendar-dates'
import { useCompanyStore } from '@/stores/company-store'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import type { MySchedule } from '@/types'
import { WidgetError, WidgetLoading } from '../widget-states'

/** My own booked and scheduled days, soonest first. Crew see only their own;
 *  the endpoint serves nothing about other people. */
export function MyScheduleWidget({ settings }: { settings: Record<string, string | number> }) {
  const t = useT()
  const locale = useIntlLocale()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const rows = typeof settings.rows === 'number' ? settings.rows : 5
  const { data, error, mutate } = useSWR<MySchedule>(companyId ? ['/me/schedule', companyId] : null, ([path]: [string]) =>
    api.get<MySchedule>(path),
  )

  if (error) return <WidgetError onRetry={() => mutate()} />
  if (!data) return <WidgetLoading />
  if (!data.available) return <p className="text-sm text-text-tertiary">{t('dashboard.scheduleNotCrew')}</p>
  if (data.upcoming.length === 0) return <p className="text-sm text-text-tertiary">{t('dashboard.scheduleEmpty')}</p>

  const format = (iso: string) =>
    toUtc(iso).toLocaleDateString(locale, { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
  return (
    <div className="space-y-2">
      <ul className="divide-y divide-border">
        {data.upcoming.slice(0, rows).map((entry) => (
          <li key={entry.assignment_id} className="py-2">
            <span className="block text-sm font-medium text-text-primary">{entry.project_name}</span>
            <span className="block text-xs text-text-secondary">
              {entry.first_date === entry.last_date
                ? format(entry.first_date)
                : `${format(entry.first_date)} – ${format(entry.last_date)}`}
              {entry.role_name ? ` · ${entry.role_name}` : ''}
            </span>
          </li>
        ))}
      </ul>
      <Link href="/my/schedule" className="text-xs text-accent hover:underline">
        {t('dashboard.scheduleAll')}
      </Link>
    </div>
  )
}
