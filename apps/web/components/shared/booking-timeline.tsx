'use client'

import * as React from 'react'
import Link from 'next/link'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { cn } from '@/lib/utils'
import { addDays, datesBetween, todayIso, type IsoDate } from '@/lib/calendar-dates'
import { useT } from '@/components/shared/i18n-provider'
import { PlannerGrid } from '@/components/shared/planner-grid'
import { DAY_TYPES } from '@/app/(dashboard)/projects/projects-chrome'
import { SCHEDULED_HATCH, typeColour, useCalendarWords } from '@/app/(dashboard)/projects/[id]/calendar/shared'

/**
 * The Bookings timeline (Crew & Roles rework, slice 2): what the planner
 * looks like for ONE thing — an equipment item, later a role and a person.
 * One line per booking, days across, the same colours as the project
 * calendar and the people planner: the colour of the day's type, solid when
 * booked, hatched while scheduled. Nothing is computed here: the dates, the
 * day types, the statuses and the numbers are the API's.
 *
 * `capacity` adds a first line of numbers for things that exist in more than
 * one piece (an item with three units): how many are free on each day, red
 * when the day is overbooked.
 */

export type TimelineBooking = {
  key: string
  /** The line's name: the project. */
  label: string
  /** Smaller text beside it: the strip, "× 2". */
  sublabel?: string
  href?: string
  /** `booked`, `scheduled`, or `unavailable` (grey with a ×). */
  status: string
  dates: IsoDate[]
  /** The production day's type per date, parallel to `dates`. */
  dayTypes: (string | null)[]
  /** Shown in the day's cell when more than one. */
  quantity?: number
  /** Overbooked: the warning's words. */
  warning?: string | null
  /** Shown even when none of its days is in the range (a person who holds a
   *  role and is free: their line stays, empty). */
  pinned?: boolean
}

export type TimelineCapacity = {
  owned: number
  /** Free pieces per day (negative when overbooked). */
  available: Record<IsoDate, number>
}

export const TIMELINE_SPANS = [7, 14, 31]

/** The range a timeline shows, held by the caller because the caller may
 *  need to ask the API about the same days (the capacity line). */
export function useTimelineRange(bookings: TimelineBooking[] | null) {
  const [from, setFrom] = React.useState<IsoDate>(() => todayIso())
  const [span, setSpan] = React.useState(14)
  const settled = React.useRef(false)
  // Open on the first booking that is not over yet, so a booking next month
  // is not hidden behind an empty page; once the person moves, it stays.
  React.useEffect(() => {
    if (settled.current || !bookings) return
    settled.current = true
    const today = todayIso()
    const coming = bookings.flatMap((b) => b.dates).filter((d) => d >= today).sort()
    if (coming.length && coming[0] > addDays(today, span - 1)) setFrom(coming[0])
  }, [bookings, span])
  const to = addDays(from, span - 1)
  return { from, to, span, setFrom, setSpan }
}

type Row = { kind: 'capacity'; capacity: TimelineCapacity } | { kind: 'booking'; booking: TimelineBooking }

export function BookingTimeline({
  bookings,
  range,
  capacity,
}: {
  bookings: TimelineBooking[]
  range: ReturnType<typeof useTimelineRange>
  capacity?: TimelineCapacity | null
}) {
  const t = useT()
  const { typeLabel, dayLabel } = useCalendarWords()
  const { from, to, span, setFrom, setSpan } = range
  const dates = React.useMemo(() => datesBetween(from, to), [from, to])
  const inRange = React.useMemo(
    () => bookings.filter((b) => b.pinned || b.dates.some((d) => d >= from && d <= to)),
    [bookings, from, to],
  )
  const rows: Row[] = [
    ...(capacity ? [{ kind: 'capacity' as const, capacity }] : []),
    ...inRange.map((booking) => ({ kind: 'booking' as const, booking })),
  ]
  const statusWord = (status: string) =>
    status === 'booked' ? t('bkg.booked') : status === 'scheduled' ? t('bkg.scheduled') : status === 'unavailable' ? t('ca.notAvailable') : status

  return (
    <div data-testid="booking-timeline" className="mt-5">
      <TimelineRangeControls range={range} />

      <TimelineLegend />

      {inRange.length === 0 ? (
        <p data-testid="booking-timeline-empty" className="mt-4 text-sm text-text-secondary">
          {t('btl.noneInRange')}
        </p>
      ) : null}
      {rows.length > 0 && (
        <PlannerGrid
          dates={dates}
          rows={rows}
          rowKey={(row) => (row.kind === 'capacity' ? 'capacity' : row.booking.key)}
          rowLabel={t('btl.booking')}
          rowTestId="booking-timeline-row"
          rowHeader={(row) =>
            row.kind === 'capacity' ? (
              <span data-testid="booking-timeline-capacity-label" className="font-medium text-text-secondary">
                {t('btl.freeOf', { owned: row.capacity.owned })}
              </span>
            ) : (
              <span title={[row.booking.label, row.booking.sublabel].filter(Boolean).join(' · ')}>
                {row.booking.href ? (
                  <Link href={row.booking.href} className="text-text-primary hover:underline">
                    {row.booking.label}
                  </Link>
                ) : (
                  <span className="text-text-primary">{row.booking.label}</span>
                )}
                {row.booking.sublabel && <span className="ml-1.5 text-[11px] text-text-tertiary">{row.booking.sublabel}</span>}
              </span>
            )
          }
          cell={(row, index) => {
            const date = dates[index]
            if (row.kind === 'capacity') {
              const free = row.capacity.available[date]
              if (free === undefined) return null
              return (
                <span
                  data-testid="booking-timeline-capacity-cell"
                  data-free={free}
                  title={t('btl.freeTitle', { free, owned: row.capacity.owned })}
                  className={cn('flex h-5 w-6 items-center justify-center text-[11px]', free < 0 ? 'font-medium text-status-error' : free === 0 ? 'text-status-warning' : 'text-text-secondary')}
                >
                  {free}
                </span>
              )
            }
            const booking = row.booking
            const at = booking.dates.indexOf(date)
            if (at < 0) return <span className="block h-5 w-6 rounded-sm border border-border/40" />
            const type = booking.dayTypes[at] ?? null
            const unavailable = booking.status === 'unavailable'
            const words = [booking.label, type ? typeLabel(type) : null, statusWord(booking.status), booking.warning].filter(Boolean).join(' · ')
            return (
              <span
                data-testid="booking-timeline-cell"
                data-status={booking.status}
                data-type={unavailable ? 'unavailable' : (type ?? '')}
                title={words}
                aria-label={t('btl.cellAria', { name: booking.label, day: dayLabel(date, true), status: statusWord(booking.status) })}
                className={cn(
                  'relative flex h-5 w-6 items-center justify-center overflow-hidden rounded-sm text-[9px] leading-none text-white',
                  unavailable ? 'bg-text-tertiary/40 text-text-secondary' : cn(typeColour(type ?? 'shoot'), booking.status === 'scheduled' && SCHEDULED_HATCH),
                  booking.warning && 'ring-1 ring-status-error',
                )}
              >
                {unavailable ? '×' : booking.quantity && booking.quantity > 1 ? booking.quantity : null}
              </span>
            )
          }}
        />
      )}
    </div>
  )
}

export function TimelineLegend() {
  const t = useT()
  const { typeLabel } = useCalendarWords()
  return (
    <div data-testid="booking-timeline-legend" className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-text-tertiary">
      <span className="inline-flex items-center gap-1">
        <span className="h-2.5 w-3 rounded-sm bg-accent" /> {t('ca.legendBooked')}
      </span>
      <span className="inline-flex items-center gap-1">
        <span className={cn('h-2.5 w-3 rounded-sm bg-accent', SCHEDULED_HATCH)} /> {t('ca.legendScheduled')}
      </span>
      <span className="ml-2">{t('ca.legendColour')}</span>
      {DAY_TYPES.filter((type) => type !== 'off').map((type) => (
        <span key={type} className="inline-flex items-center gap-1">
          <span className={cn('h-2 w-2 rounded-full', typeColour(type))} />
          {typeLabel(type)}
        </span>
      ))}
    </div>
  )
}

/** The arrows, the first-day box and the number of days: shared by every
 *  planner-shaped view so they move the same way. */
export function TimelineRangeControls({ range }: { range: Pick<ReturnType<typeof useTimelineRange>, 'from' | 'span' | 'setFrom' | 'setSpan'> }) {
  const t = useT()
  const { from, span, setFrom, setSpan } = range
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <button type="button" aria-label={t('ca.earlier')} onClick={() => setFrom(addDays(from, -span))} className="rounded border border-border p-1">
        <ChevronLeft className="h-3.5 w-3.5" />
      </button>
      <input
        type="date"
        aria-label={t('ca.from')}
        data-testid="booking-timeline-from"
        value={from}
        onChange={(event) => event.target.value && setFrom(event.target.value)}
        className="h-8 rounded-md border border-border bg-bg-secondary px-2"
      />
      <button type="button" aria-label={t('ca.later')} onClick={() => setFrom(addDays(from, span))} className="rounded border border-border p-1">
        <ChevronRight className="h-3.5 w-3.5" />
      </button>
      <select aria-label={t('ca.daysShown')} value={span} onChange={(event) => setSpan(Number(event.target.value))} className="h-8 rounded-md border border-border bg-bg-secondary px-1">
        {TIMELINE_SPANS.map((n) => (
          <option key={n} value={n}>
            {t('ca.nDays', { count: n })}
          </option>
        ))}
      </select>
    </div>
  )
}
