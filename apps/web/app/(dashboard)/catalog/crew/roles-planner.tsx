'use client'

import * as React from 'react'
import Link from 'next/link'
import { api, ApiError } from '@/lib/api'
import { addDays, todayIso, type IsoDate } from '@/lib/calendar-dates'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import { PlannerGrid } from '@/components/shared/planner-grid'
import { TimelineLegend, TimelineRangeControls } from '@/components/shared/booking-timeline'
import { SCHEDULED_HATCH, typeColour, useCalendarWords } from '../../projects/[id]/calendar/shared'
import type { RoleAvailability, RoleAvailabilityRow } from '@/types'

/**
 * The roles planner (Crew & Roles rework, slice 5): the people planner's
 * other face. One row per role title (Audio Engineer, DoP, Editor …), days
 * across, and in each cell **how many are booked out of how many hold the
 * role** ("2/3"), coloured by the kind of day like the project calendar and
 * hatched while everybody on it is only scheduled. The role's name opens its
 * Bookings tab, which says who. A last row, "No role", holds bookings made
 * without one. Nothing is counted here: `GET /crew/role-availability` does
 * it, from the same grid as the people planner.
 */
export function RolesPlanner({ search }: { search: string }) {
  const t = useT()
  const { typeLabel, dayLabel } = useCalendarWords()
  const [from, setFrom] = React.useState<IsoDate>(() => todayIso())
  const [span, setSpan] = React.useState(14)
  const [data, setData] = React.useState<RoleAvailability | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const to = addDays(from, span - 1)

  React.useEffect(() => {
    let gone = false
    const params = new URLSearchParams({ from, to })
    if (search.trim()) params.set('search', search.trim())
    api
      .get<RoleAvailability>(`/crew/role-availability?${params.toString()}`)
      .then((loaded) => {
        if (!gone) {
          setData(loaded)
          setError(null)
        }
      })
      .catch((err) => {
        if (!gone) setError(err instanceof ApiError ? err.detail : t('rpl.loadFailed'))
      })
    return () => {
      gone = true
    }
  }, [from, to, search, t])

  return (
    <div data-testid="roles-planner" className="mt-4">
      <TimelineRangeControls range={{ from, span, setFrom, setSpan }} />
      <TimelineLegend />
      {error && (
        <p role="alert" className="mt-3 text-sm text-status-error">
          {error}
        </p>
      )}
      {data && data.roles.length === 0 && (
        <p data-testid="roles-planner-empty" className="mt-4 text-sm text-text-secondary">
          {t('rpl.empty')}
        </p>
      )}
      {data && data.roles.length > 0 && (
        <PlannerGrid
          dates={data.roles[0].days.map((day) => day.date)}
          rows={data.roles}
          rowKey={(row: RoleAvailabilityRow) => row.item_id ?? 'no-role'}
          rowLabel={t('rpl.role')}
          rowTestId="roles-planner-row"
          rowHeader={(row) =>
            row.item_id ? (
              <span>
                <Link href={`/catalog/${row.item_id}?tab=bookings`} className="text-text-primary hover:underline">
                  {row.name}
                </Link>
                <span className="ml-1.5 text-[11px] text-text-tertiary">{t('rpl.people', { count: row.capacity })}</span>
              </span>
            ) : (
              <span className="text-text-secondary">{t('rpl.noRole')}</span>
            )
          }
          cell={(row, index) => {
            const day = row.days[index]
            const taken = day.booked + day.scheduled
            const words = row.item_id
              ? t('rpl.cellTitle', { role: row.name, taken, capacity: row.capacity, available: day.available })
              : t('rpl.noRoleCellTitle', { taken })
            const type = day.day_type
            return (
              <span
                data-testid="roles-planner-cell"
                data-taken={taken}
                data-available={day.available}
                data-type={taken > 0 ? (type ?? '') : ''}
                title={type && taken > 0 ? `${words} · ${typeLabel(type)}` : words}
                aria-label={t('rpl.cellAria', { role: row.item_id ? row.name : t('rpl.noRole'), day: dayLabel(day.date, true), count: taken })}
                className={cn(
                  'flex h-5 w-8 items-center justify-center rounded-sm text-[10px] leading-none',
                  taken === 0
                    ? 'border border-border/70 text-text-tertiary'
                    : cn('text-white', typeColour(type ?? 'shoot'), day.booked === 0 && SCHEDULED_HATCH),
                )}
              >
                {row.item_id ? (taken > 0 || row.capacity > 0 ? `${taken}/${row.capacity}` : '') : taken}
              </span>
            )
          }}
          cellWidth="w-8"
        />
      )}
    </div>
  )
}
