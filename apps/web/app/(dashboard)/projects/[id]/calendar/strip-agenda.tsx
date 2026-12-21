'use client'

import * as React from 'react'
import type { CalendarStrip } from '@/types'
import { cn } from '@/lib/utils'
import type { IsoDate } from '@/lib/calendar-dates'
import { useT } from '@/components/shared/i18n-provider'
import { typeColour, useCalendarWords } from './shared'

/**
 * The strips of the month as a list: the phone's answer to a month grid whose
 * bars are 40 px wide (rule P5). The grid stays above it for the overview; this
 * is what you read and tap. One row per strip that touches the month, in date
 * order, each a 44 px button that opens the same side panel as a bar does.
 * Shown from 768 px down only (`md:hidden`), so a desktop screen is unchanged.
 */
export function StripAgenda({
  month,
  strips,
  onOpen,
}: {
  month: string
  strips: CalendarStrip[]
  onOpen: (strip: CalendarStrip, date: IsoDate) => void
}) {
  const t = useT()
  const words = useCalendarWords()
  const inMonth = strips
    .filter((strip) => strip.start_date.slice(0, 7) <= month && strip.end_date.slice(0, 7) >= month)
    .sort((a, b) => a.start_date.localeCompare(b.start_date) || a.end_date.localeCompare(b.end_date))
  if (inMonth.length === 0) return null
  return (
    <section data-testid="strip-agenda" className="mt-3 md:hidden" aria-label={t('cal.agenda')}>
      <h3 className="px-1 text-xs font-medium text-text-tertiary">{t('cal.agenda')}</h3>
      <ul className="mt-1 divide-y divide-border rounded-md border border-border">
        {inMonth.map((strip) => (
          <li key={strip.id}>
            <button
              type="button"
              data-testid="strip-agenda-item"
              onClick={() => onOpen(strip, strip.start_date)}
              className="flex min-h-11 w-full items-center gap-3 px-3 py-2 text-left"
            >
              <span aria-hidden className={cn('h-8 w-1.5 shrink-0 rounded-full', typeColour(strip.type))} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-text-primary">{words.stripName(strip)}</span>
                <span className="block truncate text-xs text-text-secondary">
                  {strip.start_date === strip.end_date
                    ? words.dayLabel(strip.start_date)
                    : `${words.dayLabel(strip.start_date)} – ${words.dayLabel(strip.end_date)}`}
                  {strip.location ? ` · ${strip.location}` : ''}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
