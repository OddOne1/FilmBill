'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { datesBetween, type IsoDate } from '@/lib/calendar-dates'
import { useT } from '@/components/shared/i18n-provider'
import { BookingTimeline, useTimelineRange, type TimelineBooking } from '@/components/shared/booking-timeline'
import type { RoleBookings } from '@/types'

/**
 * A crew role's Bookings tab (Crew & Roles rework, slice 4): the planner
 * filtered to the people who hold the role, so it reads "who is free for a
 * DoP in these weeks". One line per booking, grouped by person, in the
 * day-type colours; grey for a person's own time off; a person with nothing
 * in the days shown keeps an empty line, so the holders are always all
 * there. Read from `GET /catalog/items/{id}/bookings`; nothing is worked out
 * here.
 */
export function RoleBookingsTab({ itemId, roleName }: { itemId: string; roleName: string }) {
  const t = useT()
  const [data, setData] = React.useState<RoleBookings | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    let gone = false
    api
      .get<RoleBookings>(`/catalog/items/${itemId}/bookings`)
      .then((loaded) => {
        if (!gone) {
          setData(loaded)
          setError(null)
        }
      })
      .catch((err) => {
        if (!gone) setError(err instanceof ApiError ? err.detail : t('rbk.loadFailed'))
      })
    return () => {
      gone = true
    }
  }, [itemId, t])

  // The lines, person by person (the API sends the people A–Z).
  const lines = React.useMemo(() => {
    if (!data) return null
    const out: { person: string; bar: TimelineBooking }[] = []
    for (const person of data.people) {
      for (const booking of data.bookings.filter((b) => b.party_id === person.party_id)) {
        out.push({
          person: person.party_id,
          bar: {
            key: booking.id,
            label: person.name,
            sublabel: [booking.project_name, booking.strip_name, booking.role_item_id === itemId ? null : booking.role_name]
              .filter(Boolean)
              .join(' · '),
            href: `/contacts/${person.party_id}`,
            status: booking.status,
            dates: booking.dates,
            dayTypes: booking.day_types ?? [],
            warning: booking.clashes?.[0]?.message ?? null,
          },
        })
      }
      for (const period of data.unavailability.filter((u) => u.party_id === person.party_id)) {
        out.push({
          person: person.party_id,
          bar: {
            key: `away-${period.id}`,
            label: person.name,
            sublabel: [t('ca.notAvailable'), period.reason].filter(Boolean).join(' · '),
            href: `/contacts/${person.party_id}`,
            status: 'unavailable',
            dates: datesBetween(period.start_date, period.end_date),
            dayTypes: [],
          },
        })
      }
    }
    return out
  }, [data, itemId, t])

  const opening = React.useMemo(() => lines?.map((l) => l.bar) ?? null, [lines])
  const range = useTimelineRange(opening)

  const bars = React.useMemo<TimelineBooking[]>(() => {
    if (!data || !lines) return []
    const inRange = (dates: IsoDate[]) => dates.some((d) => d >= range.from && d <= range.to)
    const busy = new Set(lines.filter((l) => inRange(l.bar.dates)).map((l) => l.person))
    // Keep each person's lines together, in the order of the people.
    return data.people.flatMap((person) => {
      const mine = lines.filter((l) => l.person === person.party_id).map((l) => l.bar)
      if (busy.has(person.party_id)) return mine
      return [
        {
          key: `free-${person.party_id}`,
          label: person.name,
          sublabel: t('rbk.nothingBooked'),
          href: `/contacts/${person.party_id}`,
          status: 'booked',
          dates: [],
          dayTypes: [],
          pinned: true,
        },
      ]
    })
  }, [data, lines, range.from, range.to, t])

  if (error) {
    return (
      <p role="alert" className="mt-5 text-sm text-danger">
        {error}
      </p>
    )
  }
  if (!data) return <p className="mt-5 text-sm text-text-secondary">{t('rbk.loading')}</p>
  if (data.people.length === 0) {
    return (
      <p data-testid="role-bookings-empty" className="mt-5 text-sm text-text-secondary">
        {t('rbk.noPeople', { role: roleName })}
      </p>
    )
  }
  return (
    <div data-testid="role-bookings">
      <BookingTimeline bookings={bars} range={range} />
    </div>
  )
}
