'use client'

import * as React from 'react'
import Link from 'next/link'
import useSWR from 'swr'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { addDays, monthGridFor, shiftMonth, toUtc, todayIso } from '@/lib/calendar-dates'
import { useCompanyStore } from '@/stores/company-store'
import { useIntlLocale, useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { DashboardCalendarEvent, DashboardCalendarResponse } from '@/types'
import { WidgetError } from '../widget-states'

const DAY_TYPE: Record<string, MessageKey> = {
  prep: 'dashboard.dayPrep',
  shoot: 'dashboard.dayShoot',
  travel: 'dashboard.dayTravel',
  wrap: 'dashboard.dayWrap',
  post: 'dashboard.dayPost',
  office: 'dashboard.dayOffice',
}

/** The dot colour of an event: what kind of thing it is, never its text. */
function dot(event: DashboardCalendarEvent): string {
  if (event.kind === 'invoice_due') return 'bg-status-error'
  if (event.kind === 'quote_expires') return 'bg-status-warning'
  return event.day_type === 'shoot' ? 'bg-accent' : 'bg-text-tertiary'
}

/** One entry of the day list, written in the person's language. */
export function eventText(t: TranslateFn, event: DashboardCalendarEvent): string {
  const type = event.day_type ? t(DAY_TYPE[event.day_type] ?? 'dashboard.dayShoot') : ''
  switch (event.kind) {
    case 'day':
      return t('dashboard.calDay', { project: event.label, type })
    case 'my_day':
      return t('dashboard.calMyDay', { project: event.label, type })
    case 'invoice_due':
      return t('dashboard.calInvoiceDue', { subject: event.label })
    case 'quote_expires':
      return t('dashboard.calQuoteExpires', { subject: event.label })
  }
}

/**
 * A month with a dot for what happens on each day, and the list of the chosen
 * day below. The server decides what this person may see (project days for
 * planners, their own days for everybody else, due dates of the documents
 * they may open); the widget only draws it.
 */
export function CalendarWidget({ settings }: { settings: Record<string, string | number> }) {
  const t = useT()
  const locale = useIntlLocale()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const project = typeof settings.project === 'string' && settings.project !== 'all' ? settings.project : null
  const showDays = settings.days !== 'off'
  const showDue = settings.due !== 'off'

  const today = todayIso()
  const [month, setMonth] = React.useState(today.slice(0, 7))
  const [selected, setSelected] = React.useState<string | null>(today)
  const weeks = monthGridFor(month)
  const start = weeks[0][0]
  const end = weeks[weeks.length - 1][6]

  const { data, error, mutate } = useSWR<DashboardCalendarResponse>(
    companyId ? ['/dashboard/calendar', companyId, project, showDays, showDue, start] : null,
    ([path, , projectId, days, due, from]: [string, string, string | null, boolean, boolean, string]) => {
      const query = new URLSearchParams({ start: from, end: addDays(from, 41), days: String(days), due: String(due) })
      if (projectId) query.set('project_id', projectId)
      return api.get<DashboardCalendarResponse>(`${path}?${query.toString()}`)
    },
    { keepPreviousData: true },
  )

  if (error) return <WidgetError onRetry={() => mutate()} />

  const byDate = new Map<string, DashboardCalendarEvent[]>()
  for (const event of data?.events ?? []) byDate.set(event.date, [...(byDate.get(event.date) ?? []), event])
  const chosen = selected ? byDate.get(selected) ?? [] : []

  const dateFormat = new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' })
  const monthTitle = new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(toUtc(`${month}-01`))
  const weekdayShort = new Intl.DateTimeFormat(locale, { weekday: 'short', timeZone: 'UTC' })

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-1">
        <h3 className="mr-auto text-sm font-medium text-text-primary" aria-live="polite">
          {monthTitle}
        </h3>
        <button
          type="button"
          onClick={() => setMonth(shiftMonth(month, -1))}
          aria-label={t('dashboard.calPrevious')}
          className="flex h-7 w-7 items-center justify-center rounded text-text-secondary hover:bg-bg-hover"
        >
          <ChevronLeft className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={() => {
            setMonth(today.slice(0, 7))
            setSelected(today)
          }}
          className="rounded px-2 py-1 text-xs text-text-secondary hover:bg-bg-hover"
        >
          {t('dashboard.calToday')}
        </button>
        <button
          type="button"
          onClick={() => setMonth(shiftMonth(month, 1))}
          aria-label={t('dashboard.calNext')}
          className="flex h-7 w-7 items-center justify-center rounded text-text-secondary hover:bg-bg-hover"
        >
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>

      <div className="grid grid-cols-7 gap-px text-center text-[11px] text-text-tertiary" aria-hidden>
        {weeks[0].map((date) => (
          <span key={date}>{weekdayShort.format(toUtc(date))}</span>
        ))}
      </div>
      <div className="grid grid-cols-7 gap-px">
        {weeks.flat().map((date) => {
          const events = byDate.get(date) ?? []
          const inMonth = date.slice(0, 7) === month
          return (
            <button
              key={date}
              type="button"
              onClick={() => setSelected(date)}
              aria-pressed={selected === date}
              aria-label={
                events.length === 0
                  ? t('dashboard.calDayEmpty', { date: dateFormat.format(toUtc(date)) })
                  : t('dashboard.calDayLabel', { date: dateFormat.format(toUtc(date)), count: events.length })
              }
              className={cn(
                'flex h-10 flex-col items-center justify-center gap-0.5 rounded text-xs',
                inMonth ? 'text-text-primary' : 'text-text-tertiary/60',
                date === today && 'font-semibold ring-1 ring-accent',
                selected === date ? 'bg-accent-muted' : 'hover:bg-bg-hover',
              )}
            >
              <span>{Number(date.slice(8, 10))}</span>
              <span className="flex h-1.5 gap-0.5" aria-hidden>
                {events.slice(0, 3).map((event, index) => (
                  <span key={index} className={cn('h-1.5 w-1.5 rounded-full', dot(event))} />
                ))}
              </span>
            </button>
          )
        })}
      </div>

      <div aria-live="polite">
        {selected && (
          <p className="mb-1 text-xs font-medium text-text-secondary">{dateFormat.format(toUtc(selected))}</p>
        )}
        {!selected ? (
          <p className="text-xs text-text-tertiary">{t('dashboard.calChooseDay')}</p>
        ) : !data ? null : chosen.length === 0 ? (
          <p className="text-xs text-text-tertiary">{t('dashboard.calNothing')}</p>
        ) : (
          <ul className="space-y-1">
            {chosen.map((event, index) => {
              const text = eventText(t, event)
              return (
                <li key={`${event.kind}-${event.label}-${index}`} className="text-sm">
                  {event.link ? (
                    <Link href={event.link} className="hover:text-accent">
                      {text}
                    </Link>
                  ) : (
                    text
                  )}
                  {event.detail && <span className="block text-xs text-text-tertiary">{event.detail}</span>}
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </div>
  )
}
