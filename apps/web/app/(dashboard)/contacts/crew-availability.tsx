'use client'

import * as React from 'react'
import Link from 'next/link'
import { ChevronLeft, ChevronRight, X } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'
import { addDays, todayIso, type IsoDate } from '@/lib/calendar-dates'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import { useUrlParam } from '@/lib/use-url-state'
import { PlannerGrid } from '@/components/shared/planner-grid'
import type { CrewAvailability, CrewAvailabilityDay, CrewAvailabilityPerson, ProjectPage } from '@/types'
import { DAY_TYPES } from '../projects/projects-chrome'
import { SCHEDULED_HATCH, typeColour, useCalendarWords } from '../projects/[id]/calendar/shared'
import type { MessageKey } from '@/lib/i18n/keys'

/**
 * The crew planner (B2c-1; Contacts → Crew → Availability and Catalog →
 * Crew & labour → Planner): people as rows, days as columns.
 *
 * UI-3 part 6 (D204): it reads like the calendar. A booked day is filled
 * with **the colour of that day's type** (a travel day inside a shoot strip
 * is travel-coloured), solid when booked and **hatched when scheduled**, as
 * on the calendar; "not available" is grey with a ×; a free day is empty.
 * Two bookings on one day split the cell into two coloured parts with a
 * small count. **No money and no other number in the grid**: the day-rate
 * column went (one rate per person was misleading — a person has a rate per
 * role). The roles are a short grey text, at most two and then "+N".
 *
 * Hover a cell for one line per booking ("1000m · Shoot · DoP · booked");
 * click it for every booking that day with a link to its strip. The detail
 * bar that used to sit under the grid is gone.
 *
 * Filters (role, name, project) are held in the address. Nothing is worked
 * out here: states, types and roles are the API's (`GET /crew/availability`).
 */

/** A booking status in the reader's language. */
function statusWord(t: TranslateFn, status: string | null | undefined): string | null | undefined {
  return status === 'booked' || status === 'scheduled' ? t(`sc.status.${status}` as MessageKey) : status
}
const SPANS = [7, 14, 31]

type Entry = CrewAvailabilityDay['entries'][number]

/** "DoP, Gaffer +2": at most two roles, then how many more. */
export function roleSummary(roles: string[]): string {
  if (roles.length <= 2) return roles.join(', ')
  return `${roles.slice(0, 2).join(', ')} +${roles.length - 2}`
}

/** One hover line per booking: "1000m · Shoot · DoP · booked". */
export function bookingLine(entry: Entry, t: TranslateFn, typeLabel: (type: string) => string): string {
  if (entry.kind === 'unavailable') return entry.reason ? t('ca.notAvailableReason', { reason: entry.reason }) : t('ca.notAvailable')
  return [entry.project_name, entry.day_type ? typeLabel(entry.day_type) : null, entry.role_name, statusWord(t, entry.status)]
    .filter(Boolean)
    .join(' · ')
}

function partClass(entry: Entry): string {
  if (entry.kind === 'unavailable') return 'bg-text-tertiary/40 text-text-secondary'
  return cn(typeColour(entry.day_type ?? 'shoot'), entry.status === 'scheduled' && SCHEDULED_HATCH)
}

export function CrewAvailabilityView({
  laborItems,
  canSeeRates,
  partyId,
  onClearPerson,
  roleKey = 'planner_role',
}: {
  laborItems: { item_id: string; name: string }[]
  canSeeRates: boolean
  /** Kept for the callers; the grid shows no money (UI-3 part 6). */
  currency?: string
  /** CAT-1: the same grid is Catalog → Crew & labour → Planner, opened on
   *  one person (a role's People tab: `?view=planner&role=…&person=…`). */
  partyId?: string
  onClearPerson?: () => void
  /** The address key of the role filter: `role` on the Catalog page (a
   *  role's People tab links there with it), `planner_role` on Contacts,
   *  whose crew list has a `role` of its own. */
  roleKey?: string
}) {
  const t = useT()
  const [from, setFrom] = React.useState<IsoDate>(() => todayIso())
  const [span, setSpan] = React.useState(7)
  const [roleParam, setRoleParam] = useUrlParam<string>(roleKey, '')
  const role = roleParam
  const [who, setWho] = useUrlParam<string>('who', '', { mode: 'replace' })
  const [projectId, setProjectId] = useUrlParam<string>('planner_project', '')
  const [maxRate, setMaxRate] = React.useState('')
  const [projects, setProjects] = React.useState<{ id: string; name: string }[]>([])
  const [data, setData] = React.useState<CrewAvailability | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [open, setOpen] = React.useState<{ person: CrewAvailabilityPerson; day: CrewAvailabilityDay; x: number; y: number } | null>(null)
  const to = addDays(from, span - 1)

  React.useEffect(() => {
    api
      .get<ProjectPage>('/projects?limit=200')
      .then((page) => setProjects(page.projects.map((p) => ({ id: p.id, name: p.name }))))
      .catch(() => setProjects([]))
  }, [])

  React.useEffect(() => {
    const params = new URLSearchParams({ from, to })
    if (role) params.set('role_item_id', role)
    if (canSeeRates && maxRate.trim()) params.set('max_rate', maxRate.trim().replace(',', '.'))
    if (projectId) params.set('project_id', projectId)
    if (partyId) params.set('party_id', partyId)
    if (who.trim()) params.set('search', who.trim())
    const handle = setTimeout(() => {
      api
        .get<CrewAvailability>(`/crew/availability?${params.toString()}`)
        .then((loaded) => {
          setData(loaded)
          setError(null)
        })
        .catch((err) => setError(err instanceof ApiError ? err.detail : t('ca.loadFailed')))
    }, 150)
    return () => clearTimeout(handle)
  }, [from, to, role, maxRate, projectId, canSeeRates, partyId, who, t])

  return (
    <div data-testid="crew-availability" className="mt-4">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <button type="button" aria-label={t('ca.earlier')} onClick={() => setFrom(addDays(from, -span))} className="rounded border border-border p-1">
          <ChevronLeft className="h-3.5 w-3.5" />
        </button>
        <input
          type="date"
          aria-label={t('ca.from')}
          data-testid="crew-availability-from"
          value={from}
          onChange={(event) => event.target.value && setFrom(event.target.value)}
          className="h-8 rounded-md border border-border bg-bg-secondary px-2"
        />
        <button type="button" aria-label={t('ca.later')} onClick={() => setFrom(addDays(from, span))} className="rounded border border-border p-1">
          <ChevronRight className="h-3.5 w-3.5" />
        </button>
        <select aria-label={t('ca.daysShown')} value={span} onChange={(event) => setSpan(Number(event.target.value))} className="h-8 rounded-md border border-border bg-bg-secondary px-1">
          {SPANS.map((n) => (
            <option key={n} value={n}>
              {t('ca.nDays', { count: n })}
            </option>
          ))}
        </select>
        <input
          type="search"
          aria-label={t('ca.name')}
          data-testid="crew-availability-search"
          value={who}
          onChange={(event) => setWho(event.target.value)}
          placeholder={t('ca.nameOrRole')}
          className="h-8 w-36 rounded-md border border-border bg-bg-secondary px-2"
        />
        <select
          aria-label={t('ca.role')}
          data-testid="crew-availability-role"
          value={role}
          onChange={(event) => setRoleParam(event.target.value)}
          className="h-8 rounded-md border border-border bg-bg-secondary px-1"
        >
          <option value="">{t('ca.allRoles')}</option>
          {laborItems.map((item) => (
            <option key={item.item_id} value={item.item_id}>
              {item.name}
            </option>
          ))}
        </select>
        {canSeeRates && (
          <input
            aria-label={t('ca.maxRateAria')}
            data-testid="crew-availability-max-rate"
            inputMode="decimal"
            value={maxRate}
            onChange={(event) => setMaxRate(event.target.value)}
            placeholder={t('ca.maxRate')}
            className="h-8 w-24 rounded-md border border-border bg-bg-secondary px-2"
          />
        )}
        <select
          aria-label={t('ca.project')}
          data-testid="crew-availability-project"
          value={projectId}
          onChange={(event) => setProjectId(event.target.value)}
          className="h-8 rounded-md border border-border bg-bg-secondary px-1"
        >
          <option value="">{t('ca.allProjects')}</option>
          {projects.map((project) => (
            <option key={project.id} value={project.id}>
              {project.name}
            </option>
          ))}
        </select>
        {partyId && (
          <button
            type="button"
            data-testid="crew-availability-one-person"
            onClick={() => onClearPerson?.()}
            className="rounded-full border border-border px-2 py-0.5 text-text-secondary hover:text-text-primary"
          >
            {t('ca.onePerson')}
          </button>
        )}
      </div>

      <Legend />

      {error && (
        <p role="alert" className="mt-3 text-sm text-status-error">
          {error}
        </p>
      )}
      {data && data.people.length === 0 && (
        <p data-testid="crew-availability-empty" className="mt-4 text-sm text-text-secondary">
          {t('ca.empty')}
        </p>
      )}
      {data && data.people.length > 0 && (
        <PlannerGrid
          dates={(data.people[0]?.days ?? []).map((day) => day.date)}
          rows={data.people}
          rowKey={(person) => person.party_id}
          rowLabel={t('ca.person')}
          rowTestId="crew-availability-row"
          rowHeader={(person) => (
            <span title={person.roles.join(', ') || undefined}>
              <Link href={`/contacts/${person.party_id}`} className="text-text-primary hover:underline">
                {person.name}
              </Link>
              {person.roles.length > 0 && (
                <span data-testid="crew-availability-roles" className="ml-1.5 text-[11px] text-text-tertiary">
                  {roleSummary(person.roles)}
                </span>
              )}
            </span>
          )}
          cell={(person, index) => (
            <CrewCell
              person={person}
              day={person.days[index]}
              onOpen={(x, y) => setOpen({ person, day: person.days[index], x, y })}
            />
          )}
        />
      )}
      {open && <DayPopup person={open.person} day={open.day} x={open.x} y={open.y} onClose={() => setOpen(null)} />}
    </div>
  )
}

function Legend() {
  const t = useT()
  const { typeLabel } = useCalendarWords()
  return (
    <div data-testid="crew-availability-legend" className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-text-tertiary">
      <span className="inline-flex items-center gap-1">
        <span className="h-2.5 w-3 rounded-sm bg-accent" /> {t('ca.legendBooked')}
      </span>
      <span className="inline-flex items-center gap-1">
        <span className={cn('h-2.5 w-3 rounded-sm bg-accent', SCHEDULED_HATCH)} /> {t('ca.legendScheduled')}
      </span>
      <span className="inline-flex items-center gap-1">
        <span className="flex h-2.5 w-3 items-center justify-center rounded-sm bg-text-tertiary/40 text-[8px] leading-none">×</span> {t('ca.legendNotAvailable')}
      </span>
      <span className="inline-flex items-center gap-1">
        <span className="h-2.5 w-3 rounded-sm border border-border" /> {t('ca.legendFree')}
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

function CrewCell({
  person,
  day,
  onOpen,
}: {
  person: CrewAvailabilityPerson
  day: CrewAvailabilityDay
  onOpen: (x: number, y: number) => void
}) {
  const t = useT()
  const { typeLabel, dayLabel } = useCalendarWords()
  const lines = day.entries.map((entry) => bookingLine(entry, t, typeLabel))
  const many = day.entries.length > 1
  return (
    <button
      type="button"
      data-testid="crew-availability-cell"
      data-state={day.state}
      data-clash={day.clash ? 'true' : undefined}
      title={lines.length ? lines.join('\n') : t('ca.free')}
      aria-label={t('ca.cellAria', { name: person.name, day: dayLabel(day.date, true), lines: lines.length ? lines.join('; ') : t('ca.free') })}
      onClick={(event) => {
        const rect = event.currentTarget.getBoundingClientRect()
        onOpen(rect.left, rect.bottom)
      }}
      className={cn(
        'relative flex h-5 w-6 overflow-hidden rounded-sm',
        day.entries.length === 0 && 'border border-border/70',
      )}
    >
      {day.entries.map((entry, index) => (
        <span
          key={index}
          data-testid="crew-cell-part"
          data-type={entry.kind === 'unavailable' ? 'unavailable' : entry.day_type ?? ''}
          data-status={entry.kind === 'unavailable' ? 'unavailable' : entry.status ?? ''}
          className={cn('flex h-full flex-1 items-center justify-center text-[9px] leading-none', partClass(entry))}
        >
          {entry.kind === 'unavailable' && !many ? '×' : null}
        </span>
      ))}
      {many && (
        <span
          data-testid="crew-cell-count"
          aria-hidden="true"
          className="absolute right-0 top-0 rounded-bl-sm bg-black/55 px-0.5 text-[8px] leading-tight text-white"
        >
          {day.entries.length}
        </span>
      )}
    </button>
  )
}

/** Every booking on the day that was clicked, with the way to its strip. */
function DayPopup({
  person,
  day,
  x,
  y,
  onClose,
}: {
  person: CrewAvailabilityPerson
  day: CrewAvailabilityDay
  x: number
  y: number
  onClose: () => void
}) {
  const t = useT()
  const { typeLabel, dayLabel } = useCalendarWords()
  const panel = React.useRef<HTMLDivElement>(null)
  React.useEffect(() => {
    panel.current?.focus()
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose()
    const onDown = (event: MouseEvent) => {
      if (panel.current && !panel.current.contains(event.target as Node)) onClose()
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener('mousedown', onDown)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('mousedown', onDown)
    }
  }, [onClose])
  const left = typeof window === 'undefined' ? x : Math.min(x, window.innerWidth - 336)
  return (
    <div
      ref={panel}
      tabIndex={-1}
      role="dialog"
      aria-label={t('ca.dialogAria', { name: person.name, day: dayLabel(day.date, true) })}
      data-testid="crew-day-popup"
      style={{ left: Math.max(8, left), top: y + 4 }}
      className="fixed z-50 w-80 rounded-md border border-border bg-bg-primary p-3 text-xs shadow-lg outline-none"
    >
      <div className="flex items-start justify-between gap-2">
        <p className="font-medium text-text-primary">
          {person.name} · {dayLabel(day.date, true)}
        </p>
        <button type="button" aria-label={t('ca.close')} onClick={onClose} className="text-text-tertiary hover:text-text-primary">
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
      {day.entries.length === 0 ? (
        <p className="mt-2 text-text-secondary">{t('ca.nothing')}</p>
      ) : (
        <ul className="mt-2 divide-y divide-border">
          {day.entries.map((entry, index) => (
            <li key={index} data-testid="crew-popup-entry" className="flex items-start gap-2 py-1.5">
              <span className={cn('mt-0.5 h-3 w-3 shrink-0 rounded-sm', partClass(entry))} />
              {entry.kind === 'unavailable' ? (
                <span className="text-text-secondary">{entry.reason ? t('ca.notAvailableColon', { reason: entry.reason }) : t('ca.notAvailable')}</span>
              ) : (
                <span className="min-w-0 flex-1">
                  <span className="block text-text-primary">
                    {entry.project_name} · {entry.strip_name}
                  </span>
                  <span className="block text-text-secondary">
                    {[entry.day_type ? typeLabel(entry.day_type) : null, entry.role_name ?? t('ca.noRoleGiven'), statusWord(t, entry.status)]
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                  {entry.project_id && entry.block_id && (
                    <Link
                      data-testid="crew-popup-strip-link"
                      href={`/projects/${entry.project_id}?tab=calendar&strip=${entry.block_id}`}
                      className="text-accent hover:underline"
                    >
                      {t('ca.openStrip')}
                    </Link>
                  )}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {day.clash && (
        <p className="mt-2 text-status-warning">{t('ca.clash', { name: person.name })}</p>
      )}
    </div>
  )
}
