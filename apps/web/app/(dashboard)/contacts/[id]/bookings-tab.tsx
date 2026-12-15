'use client'

import * as React from 'react'
import Link from 'next/link'
import { AlertTriangle } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { datesBetween, dayLabel } from '@/lib/calendar-dates'
import { cn } from '@/lib/utils'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { BookingTimeline, useTimelineRange, type TimelineBooking } from '@/components/shared/booking-timeline'
import type { PartyBookings } from '@/types'
import { UnavailabilitySection } from './unavailability'

/**
 * A crew person's Bookings tab (Crew & Roles rework, slice 3): the planner's
 * look for one person — one line per booking in the day-type colours, grey
 * bars for the person's own "not available" periods — and under it the dated
 * list and the "Not available" periods with their add/remove controls, which
 * moved here from Basics because this is where they show. Read from
 * `GET /parties/{id}/bookings`; nothing is worked out here.
 */
export function PartyBookingsTab({ partyId, partyName, canEdit }: { partyId: string; partyName: string; canEdit: boolean }) {
  const t = useT()
  const locale = useIntlLocale()
  const [data, setData] = React.useState<PartyBookings | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [reload, setReload] = React.useState(0)

  React.useEffect(() => {
    let gone = false
    api
      .get<PartyBookings>(`/parties/${partyId}/bookings`)
      .then((loaded) => {
        if (!gone) {
          setData(loaded)
          setError(null)
        }
      })
      .catch((err) => {
        if (!gone) setError(err instanceof ApiError ? err.detail : t('pbk.loadFailed'))
      })
    return () => {
      gone = true
    }
  }, [partyId, reload, t])

  const bars = React.useMemo<TimelineBooking[] | null>(() => {
    if (!data) return null
    const bookings = data.bookings.map<TimelineBooking>((booking) => ({
      key: booking.id,
      label: booking.project_name,
      sublabel: [booking.strip_name, booking.role_name].filter(Boolean).join(' · '),
      href: `/projects/${booking.project_id}`,
      status: booking.status,
      dates: booking.dates,
      dayTypes: booking.day_types ?? [],
      warning: booking.clashes?.[0]?.message ?? null,
    }))
    const away = data.unavailability.map<TimelineBooking>((period) => ({
      key: `away-${period.id}`,
      label: t('ca.notAvailable'),
      sublabel: period.reason ?? undefined,
      status: 'unavailable',
      dates: datesBetween(period.start_date, period.end_date),
      dayTypes: [],
    }))
    return [...bookings, ...away]
  }, [data, t])
  const range = useTimelineRange(bars)

  if (error) {
    return (
      <p role="alert" className="text-sm text-status-error">
        {error}
      </p>
    )
  }
  if (!data || !bars) return <p className="text-sm text-text-secondary">{t('pbk.loading')}</p>

  return (
    <div data-testid="party-bookings">
      {data.bookings.length === 0 && (
        <p data-testid="party-bookings-empty" className="text-sm text-text-secondary">
          {t('pbk.empty', { name: partyName })}
        </p>
      )}
      <BookingTimeline bookings={bars} range={range} />

      {data.bookings.length > 0 && (
        <>
          <h3 className="mt-6 text-sm font-medium text-text-secondary">{t('btl.listTitle')}</h3>
          <table data-testid="party-booking-list" className="mt-2 w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-tertiary">
                <th className="py-2 pr-3 font-medium">{t('bkg.dates')}</th>
                <th className="py-2 pr-3 font-medium">{t('bkg.project')}</th>
                <th className="py-2 pr-3 font-medium">{t('bkg.strip')}</th>
                <th className="py-2 pr-3 font-medium">{t('pbk.role')}</th>
                <th className="py-2 pr-3 font-medium">{t('bkg.status')}</th>
              </tr>
            </thead>
            <tbody>
              {data.bookings.map((booking) => (
                <tr key={booking.id} data-testid="party-booking-row" className="border-b border-border/60">
                  <td className="py-2 pr-3 text-text-secondary">
                    {booking.dates.length === 0
                      ? t('bkg.noDays')
                      : booking.dates.length === 1
                        ? dayLabel(booking.dates[0], true, locale)
                        : t('bkg.range', {
                            from: dayLabel(booking.dates[0], false, locale),
                            to: dayLabel(booking.dates[booking.dates.length - 1], true, locale),
                            count: booking.dates.length,
                          })}
                  </td>
                  <td className="py-2 pr-3">
                    <Link href={`/projects/${booking.project_id}`} className="text-text-primary hover:underline">
                      {booking.project_name}
                    </Link>
                  </td>
                  <td className="py-2 pr-3 text-text-secondary">{booking.strip_name}</td>
                  <td className="py-2 pr-3 text-text-secondary">{booking.role_name ?? t('pbk.noRole')}</td>
                  <td className="py-2 pr-3">
                    <span
                      className={cn(
                        'rounded px-1.5 py-0.5 text-2xs',
                        booking.status === 'booked' ? 'bg-status-success/15 text-status-success' : 'bg-status-warning/15 text-status-warning',
                      )}
                    >
                      {booking.status === 'booked' ? t('bkg.booked') : t('bkg.scheduled')}
                    </span>
                    {booking.clashes && booking.clashes.length > 0 && (
                      <span title={booking.clashes[0].message} className="ml-1 inline-flex items-center gap-0.5 text-2xs text-status-error">
                        <AlertTriangle className="h-3 w-3" aria-hidden="true" /> {t('pbk.clash')}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <UnavailabilitySection partyId={partyId} partyName={partyName} canEdit={canEdit} onChanged={() => setReload((n) => n + 1)} />
    </div>
  )
}
