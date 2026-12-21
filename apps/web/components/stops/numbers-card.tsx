'use client'

import * as React from 'react'
import { api } from '@/lib/api'
import { useT, useIntlLocale } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { Project, ProjectNumbers } from '@/types'

/**
 * The Overview's "Project in numbers" card (Mathias, 2026-12-21: "shoot days,
 * travel days, stops, amount of team members, all kinds of metrics ... a quick
 * glimpse of important or interesting stats").
 *
 * Only counts and dates, all counted by `GET /projects/{id}/numbers`; this
 * component adds nothing up. A part the person may not see is null in the
 * answer and is not drawn. A tile that would read 0 is left out (a card full
 * of zeros says nothing), except the shoot days, so an empty project says so
 * in a sentence instead of showing a blank frame.
 *
 * "You" is the person's own days on this project, from their own crew
 * contact; it is never anybody else's.
 */

interface Tile {
  key: string
  value: number
  label: MessageKey
  /** A second line under the label, already a sentence. */
  note?: string
}

function Stat({ tile }: { tile: Tile }) {
  const t = useT()
  return (
    <div data-testid={`num-${tile.key}`} className="rounded-md border border-border bg-bg-primary p-3">
      <div className="text-2xl font-semibold tabular-nums text-text-primary" data-testid="num-value">
        {tile.value}
      </div>
      <div className="text-sm text-text-secondary">{t(tile.label)}</div>
      {tile.note && <div className="mt-0.5 text-xs text-text-tertiary">{tile.note}</div>}
    </div>
  )
}

export function NumbersCard({ project }: { project: Project }) {
  const t = useT()
  const locale = useIntlLocale()
  const [data, setData] = React.useState<ProjectNumbers | null>(null)
  const [failed, setFailed] = React.useState(false)

  React.useEffect(() => {
    let cancelled = false
    api
      .get<ProjectNumbers>(`/projects/${project.id}/numbers`)
      .then((answer) => {
        if (cancelled) return
        setData(answer)
        setFailed(false)
      })
      .catch(() => !cancelled && setFailed(true))
    return () => {
      cancelled = true
    }
  }, [project.id, project.updated_at])

  if (failed) {
    return (
      <p role="alert" data-testid="numbers-failed" className="text-sm text-danger">
        {t('num.loadFailed')}
      </p>
    )
  }
  if (!data || !data.days) return null

  const day = (iso: string | null | undefined) =>
    iso ? new Date(`${iso}T00:00:00Z`).toLocaleDateString(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' }) : ''

  const { days, stops, team, gear, places } = data
  const tiles: Tile[] = []
  tiles.push({ key: 'shoot', value: days.shoot, label: 'num.shootDays' })
  if (days.travel) tiles.push({ key: 'travel', value: days.travel, label: 'num.travelDays' })
  const other = days.prep + days.wrap + days.post + days.office
  if (other) {
    tiles.push({
      key: 'other',
      value: other,
      label: 'num.otherDays',
      note: t('num.otherDaysNote', { prep: days.prep, wrap: days.wrap, post: days.post, office: days.office }),
    })
  }
  if (days.off) tiles.push({ key: 'off', value: days.off, label: 'num.daysOff' })
  if (days.span_days) {
    tiles.push({
      key: 'span',
      value: days.span_days,
      label: 'num.calendarDays',
      note: t('num.spanNote', { from: day(days.first_date), to: day(days.last_date) }),
    })
  }
  if (stops && stops.active + stops.cancelled > 0) {
    tiles.push({
      key: 'stops',
      value: stops.active,
      label: 'num.stops',
      note: stops.done ? t('num.stopsDone', { count: stops.done }) : undefined,
    })
  }
  if (team && team.people) {
    tiles.push({
      key: 'team',
      value: team.people,
      label: 'num.people',
      note: t('num.peopleNote', { booked: team.booked, scheduled: team.scheduled }),
    })
    tiles.push({ key: 'person-days', value: team.person_days, label: 'num.personDays' })
  }
  if (gear && gear.items) {
    tiles.push({
      key: 'gear',
      value: gear.items,
      label: 'num.gearItems',
      note: t('num.gearNote', { booked: gear.booked, scheduled: gear.scheduled }),
    })
  }
  if (places && places.locations) tiles.push({ key: 'locations', value: places.locations, label: 'num.locations' })
  if (places?.hotel_nights) {
    tiles.push({
      key: 'hotel',
      value: places.hotel_nights,
      label: 'num.hotelNights',
      note: t('num.hotelNote', { count: places.hotel_stays ?? 0 }),
    })
  }
  if (data.call_sheets) tiles.push({ key: 'call-sheets', value: data.call_sheets, label: 'num.callSheets' })

  const empty = days.total === 0

  return (
    <section data-testid="numbers-card" className="rounded-lg border border-border bg-bg-secondary p-4">
      <h2 className="mb-2 text-sm font-semibold text-text-primary">{t('num.title')}</h2>
      {empty ? (
        <p data-testid="numbers-empty" className="text-sm text-text-tertiary">
          {t('num.empty')}
        </p>
      ) : (
        <div className="grid grid-cols-2 gap-2 lg:grid-cols-4" data-testid="numbers-grid">
          {tiles.map((tile) => (
            <Stat key={tile.key} tile={tile} />
          ))}
        </div>
      )}
      {data.you && (
        <p data-testid="numbers-you" className="mt-3 text-sm text-text-primary">
          {t('num.you', {
            days: data.you.days,
            booked: data.you.booked_days,
            from: day(data.you.first_date),
            to: day(data.you.last_date),
          })}
        </p>
      )}
    </section>
  )
}
