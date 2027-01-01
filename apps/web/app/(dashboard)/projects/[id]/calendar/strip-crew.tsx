'use client'

import { TeamChip } from '@/components/shared/team-chip'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import { InheritedTime } from '@/components/shared/inherited-time'
import * as React from 'react'
import Link from 'next/link'
import { AlertTriangle, Check, ChevronDown, ChevronRight, UserPlus, X } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { cn } from '@/lib/utils'
import { datesBetween, dayLabel as dayLabelIn, type IsoDate } from '@/lib/calendar-dates'
import type { MessageKey } from '@/lib/i18n/keys'
import { useCalendarWords } from './shared'
import { CrewLinkBar } from '@/components/crew-links/crew-link-controls'
import { AskEveryone } from '@/components/crew-links/ask-everyone'
import { useCrewLinks } from '@/components/crew-links/use-crew-links'
import type {
  CalendarStrip,
  CrewAssignment,
  CrewAssignmentsCreated,
  CrewAvailability,
  CrewAvailabilityPerson,
  CrewClash,
  CrewLinkChip,
  CrewRoleSuggestions,
  RoleAvailability,
  CrewStripCounts,
  PartyPage,
  ProjectCrewStrip,
} from '@/types'

/**
 * The strip's Crew section (B2c-1; UI-2 made it one row per person).
 *
 * The same component on the calendar's strip panel and on Project → Crew.
 * At the top an **Add person** search field: typing (or just focusing it)
 * opens a dropdown of crew people with what the strip's dates look like for
 * each — choosing one adds them as scheduled at once and puts the cursor in
 * their note field. Then one row per person: name, role, days, status, one
 * note field, a **green check** (Mark booked) and a **red cross** (Cancel).
 *
 * The cross means "they said no" (`declined`) while somebody is scheduled,
 * and "confirmed, then withdrawn" (`cancelled`, after asking) once booked.
 * Declined and cancelled people sit dimmed under **Not on this strip**, with
 * Restore. Nothing is deleted. No checkboxes and no bulk button: each person
 * is accepted or cancelled on their own (the API's bulk route stays).
 *
 * Clashes are the API's, with its sentence, and never stop a save. Without
 * `projects.edit` it is read-only and says why (17c). Without `budgets.view`
 * no rate is drawn and the picker offers no rate sort or filter.
 */

export function crewCountsText(counts: CrewStripCounts | null | undefined, t: TranslateFn): string {
  if (!counts) return ''
  const parts: string[] = []
  if (counts.booked) parts.push(t('cal.nBooked', { count: counts.booked }))
  if (counts.scheduled) parts.push(t('cal.nScheduled', { count: counts.scheduled }))
  return parts.join(' · ')
}

const STATUS_CHIP: Record<string, string> = {
  scheduled: 'bg-status-warning/15 text-status-warning',
  booked: 'bg-status-success/15 text-status-success',
  declined: 'bg-bg-tertiary text-text-tertiary line-through',
  cancelled: 'bg-bg-tertiary text-text-tertiary',
}

/** "12–14 Mar", "30 Mar – 2 Apr", "12 Mar" — the days a person works. */
export function daysRangeText(dates: IsoDate[], t: TranslateFn, locale = 'en-GB'): string {
  const dayLabel = (date: IsoDate) => dayLabelIn(date, false, locale)
  if (dates.length === 0) return t('cal.noDays')
  const sorted = [...dates].sort()
  const first = sorted[0]
  const last = sorted[sorted.length - 1]
  if (first === last) return dayLabel(first)
  const [d1, m1] = dayLabel(first).split(' ')
  const [d2, m2] = dayLabel(last).split(' ')
  return m1 === m2 ? `${d1}–${d2} ${m2}` : `${dayLabel(first)} – ${dayLabel(last)}`
}

const OPEN = new Set(['scheduled', 'booked'])

/** A status in the reader's language. */
function statusWord(t: TranslateFn, status: string): string {
  return ['scheduled', 'booked', 'declined', 'cancelled'].includes(status)
    ? t(`sc.status.${status}` as MessageKey)
    : status
}

export function StripCrew({
  projectId,
  strip,
  crew,
  canEdit,
  canSeeRates,
  currency,
  onChanged,
  embedded = false,
}: {
  projectId: string
  strip: CalendarStrip
  /** This strip's entry of `GET /projects/{id}/crew?include_cancelled=true`;
   *  null while loading. */
  crew: ProjectCrewStrip | null
  canEdit: boolean
  canSeeRates: boolean
  currency: string
  onChanged: () => Promise<void> | void
  /** Inside a card that already names the strip (Project → Crew): no rule
   *  above it and no "Crew" heading of its own. */
  embedded?: boolean
}) {
  const t = useT()
  const [warnings, setWarnings] = React.useState<CrewClash[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [focusId, setFocusId] = React.useState<string | null>(null)
  const [laborItems, setLaborItems] = React.useState<{ item_id: string; name: string }[]>([])
  const links = useCrewLinks(projectId)
  // The mail server answers a moment after Send; look again once it has.
  const refreshLinks = React.useCallback(async () => {
    await links.refresh()
    setTimeout(() => void links.refresh(), 6000)
  }, [links])

  // Booking somebody changes what their chip says ("not booked yet", the emails
  // switch), so look at the links again whenever a status on the strip moves.
  const statuses = (crew?.assignments ?? []).map((a) => `${a.id}:${a.status}`).join()
  const seenStatuses = React.useRef(statuses)
  const refreshChips = links.refresh
  React.useEffect(() => {
    if (seenStatuses.current === statuses) return
    seenStatuses.current = statuses
    void refreshChips()
  }, [statuses, refreshChips])

  React.useEffect(() => {
    setWarnings([])
    setFocusId(null)
  }, [strip.id])

  React.useEffect(() => {
    api
      .get<CrewRoleSuggestions>('/crew/roles')
      .then((roles) => setLaborItems(roles.labor_items ?? []))
      .catch(() => setLaborItems([]))
  }, [])

  const assignments = crew?.assignments ?? []
  const onStrip = assignments.filter((a) => OPEN.has(a.status))
  const gone = assignments.filter((a) => !OPEN.has(a.status))

  const act = async <T,>(call: () => Promise<T>, failure: string): Promise<T | null> => {
    setBusy(true)
    setError(null)
    try {
      const result = await call()
      await onChanged()
      return result
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : failure)
      return null
    } finally {
      setBusy(false)
    }
  }

  return (
    <section
      data-testid="strip-crew"
      aria-label={embedded ? t('sc.crewOn', { name: strip.label ?? strip.type }) : t('sc.title')}
      className={embedded ? 'mt-2' : 'mt-5 border-t border-border pt-4'}
    >
      <div className="flex items-center gap-2">
        {!embedded && <h3 className="text-sm font-medium text-text-primary">{t('sc.title')}</h3>}
        <span data-testid="strip-crew-counts" className="text-xs text-text-tertiary">
          {crewCountsText(crew?.counts, t) || (crew ? t('sc.nobodyYet') : '')}
        </span>
      </div>
      {!canEdit && (
        <p data-testid="strip-crew-read-only" className="mt-1 text-xs text-text-tertiary">
          {t('sc.readOnly')}
        </p>
      )}

      {canEdit && (
        <CrewPicker
          projectId={projectId}
          strip={strip}
          taken={new Set(onStrip.map((a) => a.party_id))}
          declined={new Set(gone.filter((a) => a.status === 'declined').map((a) => a.party_id))}
          laborItems={laborItems}
          canSeeRates={canSeeRates}
          currency={currency}
          onAdded={async (created) => {
            await onChanged()
            setWarnings(created.clashes)
            setFocusId(created.assignments[0]?.id ?? null)
          }}
        />
      )}

      {warnings.length > 0 && <ClashList clashes={warnings} testId="strip-crew-warnings" />}
      {error && (
        <p role="alert" className="mt-2 text-xs text-status-error">
          {error}
        </p>
      )}

      {crew && onStrip.length === 0 && (
        <p className="mt-2 text-xs text-text-secondary">
          {canEdit ? t('sc.nobodyEdit') : t('sc.nobody')}
        </p>
      )}

      <ul className="mt-2 space-y-1">
        {onStrip.map((assignment) => (
          <CrewRow
            key={assignment.id}
            projectId={projectId}
            strip={strip}
            assignment={assignment}
            chip={links.chipFor(assignment.id)}
            refreshLinks={refreshLinks}
            laborItems={laborItems}
            canEdit={canEdit}
            canSeeRates={canSeeRates}
            currency={currency}
            busy={busy}
            act={act}
            focusNote={focusId === assignment.id}
          />
        ))}
      </ul>

      {canEdit && onStrip.length > 0 && (
        <div className="flex flex-wrap items-start gap-x-2">
          <AskEveryone projectId={projectId} assignments={onStrip} chipFor={links.chipFor} onDone={refreshLinks} />
          <AskEveryone mode="outcome" projectId={projectId} assignments={onStrip} chipFor={links.chipFor} onDone={refreshLinks} />
        </div>
      )}

      {gone.length > 0 && (
        <details data-testid="strip-crew-gone" className="mt-2 text-xs">
          <summary className="cursor-pointer text-text-secondary">{t('sc.gone', { count: gone.length })}</summary>
          <ul className="mt-1 space-y-1">
            {gone.map((assignment) => (
              <li
                key={assignment.id}
                data-testid="strip-crew-gone-row"
                data-status={assignment.status}
                className="flex flex-wrap items-center gap-2 rounded border border-border/40 px-2 py-1 opacity-60"
              >
                <span className="text-text-primary">{assignment.party_name}</span>
                {assignment.role_name && <span className="text-text-secondary">{assignment.role_name}</span>}
                <span data-testid="strip-crew-status" className={cn('rounded px-1.5 py-0.5 text-2xs', STATUS_CHIP[assignment.status])}>
                  {statusWord(t, assignment.status)}
                </span>
                {assignment.status_note && <span className="text-text-tertiary">{assignment.status_note}</span>}
                {canEdit && (
                  <button
                    type="button"
                    data-testid="strip-crew-restore"
                    disabled={busy}
                    onClick={() =>
                      void act(
                        () => api.post<CrewAssignment>(`/projects/${projectId}/crew/${assignment.id}/status`, { status: 'scheduled', note: null }),
                        t('sc.restoreFailed'),
                      )
                    }
                    className="ml-auto rounded border border-border px-2 py-0.5 text-text-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                  >
                    {t('sc.restore')}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}

/** One person on the strip: the row, and behind the name the days, role
 *  and hotel. */
function CrewRow({
  projectId,
  strip,
  assignment,
  chip,
  refreshLinks,
  laborItems,
  canEdit,
  canSeeRates,
  currency,
  busy,
  act,
  focusNote,
}: {
  projectId: string
  strip: CalendarStrip
  assignment: CrewAssignment
  chip: CrewLinkChip | null
  refreshLinks: () => void | Promise<void>
  laborItems: { item_id: string; name: string }[]
  canEdit: boolean
  canSeeRates: boolean
  currency: string
  busy: boolean
  act: <T>(call: () => Promise<T>, failure: string) => Promise<T | null>
  focusNote: boolean
}) {
  const t = useT()
  const { typeLabel, intl } = useCalendarWords()
  const [open, setOpen] = React.useState(false)
  const [note, setNote] = React.useState('')
  const [confirming, setConfirming] = React.useState(false)
  const noteRef = React.useRef<HTMLInputElement>(null)
  const booked = assignment.status === 'booked'
  const name = assignment.party_name
  const dates = assignment.days.map((day) => day.date)

  React.useEffect(() => {
    if (focusNote) noteRef.current?.focus()
  }, [focusNote])

  const send = (wanted: 'booked' | 'declined' | 'cancelled') =>
    act(
      () =>
        api.post<CrewAssignment>(`/projects/${projectId}/crew/${assignment.id}/status`, {
          status: wanted,
          note: note.trim() || null,
        }),
      t('sc.statusFailed'),
    ).then((result) => {
      if (result) {
        setNote('')
        setConfirming(false)
      }
    })

  return (
    <li data-testid="strip-crew-row" data-status={assignment.status} className="rounded border border-border/60 px-2 py-1.5">
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          data-testid="strip-crew-name"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="inline-flex min-w-0 items-center gap-1 text-left text-sm text-text-primary hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
        >
          {open ? <ChevronDown className="h-3 w-3 shrink-0" aria-hidden="true" /> : <ChevronRight className="h-3 w-3 shrink-0" aria-hidden="true" />}
          <span className="truncate">{name}</span>
        </button>
        {assignment.is_team_member && <TeamChip />}
        <span className="truncate text-xs text-text-secondary">
          {assignment.role_name ? `${assignment.role_name} · ` : ''}
          <span data-testid="strip-crew-days-summary">
            {daysRangeText(dates, t, intl)}
            {dates.length > 1 ? t('sc.nDays', { count: dates.length }) : ''}
          </span>
        </span>
        {assignment.clashes.length > 0 && (
          <span
            data-testid="strip-crew-clash"
            title={assignment.clashes.map((c) => c.message).join('\n')}
            className="inline-flex items-center gap-0.5 rounded bg-status-warning/15 px-1 text-2xs text-status-warning"
          >
            <AlertTriangle className="h-3 w-3" aria-hidden="true" /> {t('sc.clash')}
          </span>
        )}
        <span data-testid="strip-crew-status" className={cn('rounded px-1.5 py-0.5 text-2xs', STATUS_CHIP[assignment.status])}>
          {statusWord(t, assignment.status)}
        </span>
        {canEdit && (
          <div className="ml-auto flex items-center gap-1">
            <input
              ref={noteRef}
              data-testid="strip-crew-note"
              aria-label={t('sc.noteFor', { name })}
              value={note}
              onChange={(event) => setNote(event.target.value)}
              placeholder={booked ? t('sc.reasonPh') : t('sc.confirmedPh')}
              className="h-7 w-56 max-w-full rounded-md border border-border bg-bg-secondary px-2 text-xs"
            />
            {booked ? (
              <span data-testid="strip-crew-booked-mark" className="inline-flex h-7 items-center px-1 text-2xs text-text-tertiary">
                {t('sc.status.booked')}
              </span>
            ) : (
              <button
                type="button"
                data-testid="strip-crew-book"
                aria-label={t('sc.markBooked')}
                title={t('sc.markBooked')}
                disabled={busy}
                onClick={() => void send('booked')}
                className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-status-success/40 text-status-success hover:bg-status-success/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50"
              >
                <Check className="h-4 w-4" aria-hidden="true" />
              </button>
            )}
            <button
              type="button"
              data-testid="strip-crew-cross"
              aria-label={t('sc.cancel')}
              title={booked ? t('sc.cancelBooking') : t('sc.saidNo')}
              disabled={busy}
              onClick={() => (booked ? setConfirming(true) : void send('declined'))}
              className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-status-error/40 text-status-error hover:bg-status-error/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        )}
      </div>
      <CrewLinkBar projectId={projectId} assignment={assignment} chip={chip} canEdit={canEdit} onChanged={refreshLinks} />
      {confirming && (
        <div role="alertdialog" aria-label={t('sc.cancelName', { name })} data-testid="strip-crew-confirm" className="mt-2 flex flex-wrap items-center gap-2 rounded bg-status-error/10 px-2 py-1.5 text-xs">
          <span className="text-text-primary">
            {t('sc.cancelText', { name, days: daysRangeText(dates, t, intl) })}
          </span>
          <button
            type="button"
            data-testid="strip-crew-confirm-cancel"
            disabled={busy}
            onClick={() => void send('cancelled')}
            className="rounded bg-status-error px-2 py-1 font-medium text-white disabled:opacity-50"
          >
            {t('sc.cancelBtn')}
          </button>
          <button type="button" data-testid="strip-crew-confirm-keep" onClick={() => setConfirming(false)} className="rounded border border-border px-2 py-1">
            {t('sc.keep')}
          </button>
        </div>
      )}
      {open && (
        <AssignmentEditor
          projectId={projectId}
          strip={strip}
          assignment={assignment}
          laborItems={laborItems}
          canEdit={canEdit}
          canSeeRates={canSeeRates}
          currency={currency}
          busy={busy}
          act={act}
        />
      )}
    </li>
  )
}

/** L1b. Where this person sleeps during this strip — their hotel stays.
 *  E-fixes: edited where the person is — check-in and check-out are date
 *  fields here (the same stay and save as the Locations tab), the hotel's
 *  name opens it on the Locations tab, and the Route goes both ways, or the
 *  API's sentence says why there is none. Dates only: no check-in times. */
function CrewHotels({
  projectId,
  assignment,
  canEdit,
  busy,
  act,
}: {
  projectId: string
  assignment: CrewAssignment
  canEdit: boolean
  busy: boolean
  act: <T>(call: () => Promise<T>, failure: string) => Promise<T | null>
}) {
  const t = useT()
  const { dayLabel } = useCalendarWords()
  const stays = assignment.hotel_stays ?? []
  const save = (stayId: string, body: Record<string, string>) =>
    act(() => api.patch(`/projects/${projectId}/stays/${stayId}`, body), t('sc.stayFailed'))
  return (
    <div data-testid="strip-crew-hotel" className="space-y-1 text-xs text-text-secondary">
      <span>{t('sc.hotel')}</span>
      {stays.length === 0 && (
        <span data-testid="strip-crew-hotel-none" className="ml-2 text-text-tertiary">
          {t('sc.hotelNone')}
        </span>
      )}
      {stays.map((stay) => (
        <div key={stay.stay_id} data-testid="strip-crew-stay" className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
          <Link
            data-testid="strip-crew-hotel-link"
            href={`/projects/${projectId}?tab=locations#location-${stay.hotel.id}-hotel`}
            className="text-text-primary hover:underline"
          >
            {stay.hotel.name}
          </Link>
          {!stay.hotel.is_active && (
            <span data-testid="strip-crew-hotel-archived" className="rounded bg-bg-tertiary px-1 text-2xs text-text-tertiary">
              {t('sc.archived')}
            </span>
          )}
          {canEdit ? (
            <>
              <label className="inline-flex items-center gap-1">
                {t('sc.in')}
                <input
                  type="date"
                  aria-label={t('sc.checkIn', { hotel: stay.hotel.name })}
                  defaultValue={stay.check_in}
                  key={`in-${stay.check_in}`}
                  disabled={busy}
                  onBlur={(e) => e.target.value && e.target.value !== stay.check_in && void save(stay.stay_id, { check_in: e.target.value })}
                  className="h-6 rounded border border-border bg-bg-secondary px-1"
                />
              </label>
              <label className="inline-flex items-center gap-1">
                {t('sc.out')}
                <input
                  type="date"
                  aria-label={t('sc.checkOut', { hotel: stay.hotel.name })}
                  defaultValue={stay.check_out}
                  key={`out-${stay.check_out}`}
                  disabled={busy}
                  onBlur={(e) => e.target.value && e.target.value !== stay.check_out && void save(stay.stay_id, { check_out: e.target.value })}
                  className="h-6 rounded border border-border bg-bg-secondary px-1"
                />
              </label>
            </>
          ) : (
            <span className="text-text-tertiary">
              {dayLabel(stay.check_in, false)} – {dayLabel(stay.check_out, false)}
            </span>
          )}
          <span className="text-text-tertiary">
            {t('sc.nights', { count: stay.nights })}
          </span>
          <StayRoutes routeTo={stay.route_link} routeBack={stay.route_back_link} missing={stay.route_missing} testId="strip-crew" />
        </div>
      ))}
    </div>
  )
}

/** Hotel → location and Location → hotel, as the API built them; else its
 *  sentence why not (rule 17c: never silent). */
export function StayRoutes({
  routeTo,
  routeBack,
  missing,
  testId,
}: {
  routeTo?: string | null
  routeBack?: string | null
  missing?: string | null
  testId: string
}) {
  const t = useT()
  if (!routeTo && !routeBack) {
    return missing ? (
      <span data-testid={`${testId}-route-missing`} className="text-2xs text-text-tertiary">
        {missing}
      </span>
    ) : null
  }
  return (
    <span className="inline-flex gap-2">
      {routeTo && (
        <a data-testid={`${testId}-route`} href={routeTo} target="_blank" rel="noopener noreferrer" className="text-accent hover:underline">
          {t('sc.routeTo')}
        </a>
      )}
      {routeBack && (
        <a data-testid={`${testId}-route-back`} href={routeBack} target="_blank" rel="noopener noreferrer" className="text-accent hover:underline">
          {t('sc.routeBack')}
        </a>
      )}
    </span>
  )
}

export function ClashList({ clashes, testId }: { clashes: CrewClash[]; testId?: string }) {
  return (
    <ul data-testid={testId} className="mt-2 space-y-1">
      {clashes.map((clash, index) => (
        <li
          key={`${clash.party_id}-${clash.assignment_id ?? clash.unavailability_id ?? index}`}
          className="flex gap-1.5 rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1 text-xs text-status-warning"
        >
          <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
          <span>{clash.message}</span>
        </li>
      ))}
    </ul>
  )
}

/** Behind the name: clashes, the confirmed-how note, rate, role, the days
 *  with call and wrap of their own, and the hotel. */
function AssignmentEditor({
  projectId,
  strip,
  assignment,
  laborItems,
  canEdit,
  canSeeRates,
  currency,
  busy,
  act,
}: {
  projectId: string
  strip: CalendarStrip
  assignment: CrewAssignment
  laborItems: { item_id: string; name: string }[]
  canEdit: boolean
  canSeeRates: boolean
  currency: string
  busy: boolean
  act: <T>(call: () => Promise<T>, failure: string) => Promise<T | null>
}) {
  const t = useT()
  const { typeLabel, dayLabel, weekdayLetter } = useCalendarWords()
  const base = `/projects/${projectId}/crew/${assignment.id}`
  const dates = datesBetween(strip.start_date, strip.end_date)
  const stripDays = new Map(strip.days.map((day) => [day.date, day]))
  const ownDays = new Map(assignment.days.map((day) => [day.date, day]))
  /** What an empty field shows: the API's inherited time for a day the
   *  person has; for a day just ticked, the day's effective time (which is
   *  what they will inherit), with its source. */
  const inheritedOf = (date: IsoDate, key: 'call' | 'wrap') => {
    const mine = ownDays.get(date)
    if (mine) {
      return key === 'call'
        ? { time: mine.inherited_call_time, source: mine.inherited_call_source }
        : { time: mine.inherited_wrap_time, source: mine.inherited_wrap_source }
    }
    const day = stripDays.get(date)
    return key === 'call'
      ? { time: day?.effective_call_time, source: day?.effective_call_source }
      : { time: day?.effective_wrap_time, source: day?.effective_wrap_source }
  }
  const initial = React.useMemo(
    () => new Map(assignment.days.map((day) => [day.date, { call: day.call_time?.slice(0, 5) ?? '', wrap: day.wrap_time?.slice(0, 5) ?? '' }])),
    [assignment.days],
  )
  const [days, setDays] = React.useState(initial)
  React.useEffect(() => setDays(initial), [initial])

  const toggle = (date: IsoDate, on: boolean) => {
    const next = new Map(days)
    if (on) next.set(date, { call: '', wrap: '' })
    else next.delete(date)
    setDays(next)
  }
  const setTime = (date: IsoDate, key: 'call' | 'wrap', value: string) => {
    const next = new Map(days)
    next.set(date, { ...(next.get(date) ?? { call: '', wrap: '' }), [key]: value })
    setDays(next)
  }
  const saveDays = () =>
    act(
      () =>
        api.patch<CrewAssignment>(base, {
          // Only days inside the strip: after a strip was shortened, a day
          // left outside it is dropped on the next save, not resent.
          days: Array.from(days.entries())
            .filter(([date]) => date >= strip.start_date && date <= strip.end_date)
            .sort(([a], [b]) => (a < b ? -1 : 1))
            .map(([date, t]) => ({ date, call_time: t.call || null, wrap_time: t.wrap || null })),
        }),
      t('sc.daysFailed'),
    )

  const editable = canEdit

  return (
    <div data-testid="strip-crew-editor" className="mt-2 space-y-2 border-t border-border/60 pt-2 text-xs">
      {assignment.clashes.length > 0 && <ClashList clashes={assignment.clashes} testId="strip-crew-row-clashes" />}
      {assignment.status_note && (
        <p className="text-text-secondary">
          {assignment.status === 'booked' ? t('sc.confirmed') : t('sc.note')}
          {assignment.status_note}
          {assignment.booked_by_name ? ` (${assignment.booked_by_name})` : ''}
        </p>
      )}
      {canSeeRates && assignment.day_rate && (
        <p data-testid="strip-crew-rate" className="text-text-secondary">
          {t('sc.dayRate', { amount: formatMoney(assignment.day_rate, currency) })}
        </p>
      )}
      <label className="block text-text-secondary">
        {t('sc.role')}{' '}
        <select
          data-testid="strip-crew-role"
          disabled={!editable || busy}
          value={assignment.role_item_id ?? ''}
          onChange={(event) =>
            void act(
              () => api.patch<CrewAssignment>(base, { role_item_id: event.target.value || null }),
              t('sc.roleFailed'),
            )
          }
          className="ml-1 h-7 rounded-md border border-border bg-bg-secondary px-1"
        >
          <option value="">{t('sc.noRole')}</option>
          {laborItems.map((item) => (
            <option key={item.item_id} value={item.item_id}>
              {item.name}
            </option>
          ))}
        </select>
      </label>

      <fieldset data-testid="strip-crew-days">
        <legend className="text-text-secondary">{t('sc.days')}</legend>
        <ul className="mt-1 space-y-0.5">
          {dates.map((date) => {
            const day = stripDays.get(date)
            const on = days.has(date)
            return (
              <li key={date} className="flex flex-wrap items-center gap-1.5">
                <input
                  type="checkbox"
                  aria-label={t('sc.worksOn', { date: dayLabel(date, true) })}
                  data-testid="strip-crew-day"
                  data-date={date}
                  disabled={!editable}
                  checked={on}
                  onChange={(event) => toggle(date, event.target.checked)}
                />
                <span className="w-20 text-text-primary">
                  {weekdayLetter(date)} {dayLabel(date)}
                </span>
                <span className="w-12 text-text-tertiary">{day ? typeLabel(day.type) : t('sc.noDay')}</span>
                {/* Start and end wrap to the next line together, not one by one. */}
                {on && (
                  <span className="flex flex-wrap items-center gap-1.5">
                    {(['call', 'wrap'] as const).map((key) => {
                        const from = inheritedOf(date, key)
                        return (
                          <InheritedTime
                            key={key}
                            label={t(key === 'call' ? 'sc.callOn' : 'sc.wrapOn', { date: dayLabel(date, true) })}
                            testId={`strip-crew-${key}`}
                            own={days.get(date)?.[key] || null}
                            inherited={from.time}
                            source={from.source}
                            canEdit={editable}
                            onChange={(value) => setTime(date, key, value ?? '')}
                          />
                        )
                      })}
                  </span>
                )}
              </li>
            )
          })}
        </ul>
        {editable && (
          <button
            type="button"
            data-testid="strip-crew-save-days"
            disabled={busy}
            onClick={() => void saveDays()}
            className="mt-1 rounded border border-border px-2 py-0.5"
          >
            {t('sc.saveDays')}
          </button>
        )}
      </fieldset>

      {assignment.hotel_visible && <CrewHotels projectId={projectId} assignment={assignment} canEdit={editable} busy={busy} act={act} />}
    </div>
  )
}

/** What the strip's dates look like for one person, in the picker's words:
 *  free / booked here / clash with <project> / unavailable. */
export function pickerAvailability(person: CrewAvailabilityPerson, onThisStrip: boolean, t: TranslateFn): { text: string; state: string } {
  if (onThisStrip) return { text: t('sc.here'), state: 'here' }
  const projects = new Set<string>()
  let unavailable = 0
  for (const day of person.days) {
    for (const entry of day.entries) {
      if (entry.kind === 'unavailable') unavailable += 1
      else if (entry.project_name) projects.add(entry.project_name)
    }
  }
  const parts: string[] = []
  if (projects.size) parts.push(t('sc.clashWith', { projects: Array.from(projects).join(', ') }))
  if (unavailable) parts.push(t('sc.unavailable', { count: unavailable }))
  if (parts.length === 0) return { text: t('sc.free'), state: 'free' }
  return { text: parts.join(' · '), state: projects.size ? 'clash' : 'unavailable' }
}

/** At most this many rows show at a time; an empty search shows exactly
 *  these first ones by the chosen sort, never the whole company. */
export const PICKER_ROWS = 8
/** How many a typed search may bring back (the dropdown scrolls). */
const PICKER_SEARCH_LIMIT = 50

const SORTS: { key: string; needsRates?: boolean }[] = [
  { key: 'free_first' },
  { key: 'name' },
  { key: 'rate', needsRates: true },
  { key: 'booked_first' },
]

function CrewPicker({
  projectId,
  strip,
  taken,
  declined,
  laborItems,
  canSeeRates,
  currency,
  onAdded,
}: {
  projectId: string
  strip: CalendarStrip
  taken: Set<string>
  /** Said no on this strip: still their row (Restore it), not a new one. */
  declined: Set<string>
  laborItems: { item_id: string; name: string }[]
  canSeeRates: boolean
  currency: string
  onAdded: (created: CrewAssignmentsCreated) => Promise<void> | void
}) {
  const t = useT()
  const [search, setSearch] = React.useState('')
  const [role, setRole] = React.useState('')
  const [maxRate, setMaxRate] = React.useState('')
  const [availableOnly, setAvailableOnly] = React.useState(false)
  const [sort, setSort] = React.useState('free_first')
  const [open, setOpen] = React.useState(false)
  const [active, setActive] = React.useState(0)
  const [data, setData] = React.useState<CrewAvailability | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [others, setOthers] = React.useState<PartyPage['parties'] | null>(null)
  // Crew & Roles rework: each role in the filter says how many of its people
  // are free for the WHOLE strip, out of how many hold it. Only a hint — if
  // it cannot be read the roles are just named.
  const [roleFree, setRoleFree] = React.useState<Record<string, { free: number; capacity: number }>>({})
  const container = React.useRef<HTMLDivElement>(null)
  const listId = `crew-picker-list-${strip.id}`

  React.useEffect(() => {
    if (!open) return
    let gone = false
    api
      .get<RoleAvailability>(`/crew/role-availability?from=${strip.start_date}&to=${strip.end_date}`)
      .then((loaded) => {
        if (gone) return
        setRoleFree(
          Object.fromEntries(
            loaded.roles.filter((row) => row.item_id).map((row) => [row.item_id as string, { free: row.free_throughout, capacity: row.capacity }]),
          ),
        )
      })
      .catch(() => {
        if (!gone) setRoleFree({})
      })
    return () => {
      gone = true
    }
  }, [open, strip.start_date, strip.end_date])

  const load = React.useCallback(async () => {
    const params = new URLSearchParams({ from: strip.start_date, to: strip.end_date, sort })
    if (role) params.set('role_item_id', role)
    if (canSeeRates && maxRate.trim()) params.set('max_rate', maxRate.trim().replace(',', '.'))
    if (search.trim()) params.set('search', search.trim())
    if (availableOnly) params.set('available_only', 'true')
    params.set('limit', String(search.trim() ? PICKER_SEARCH_LIMIT : PICKER_ROWS))
    try {
      setData(await api.get<CrewAvailability>(`/crew/availability?${params.toString()}`))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('sc.loadFailed'))
    }
  }, [strip.start_date, strip.end_date, role, maxRate, search, availableOnly, canSeeRates, sort, t])

  React.useEffect(() => {
    if (!open) return
    const handle = setTimeout(() => void load(), 150)
    return () => clearTimeout(handle)
  }, [load, open])

  React.useEffect(() => {
    if (!open) return
    const away = (event: MouseEvent) => {
      if (container.current && !container.current.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', away)
    return () => document.removeEventListener('mousedown', away)
  }, [open])

  // An empty search never shows more than the first PICKER_ROWS, whatever
  // came back.
  const people = data ? (search.trim() ? data.people : data.people.slice(0, PICKER_ROWS)) : []

  React.useEffect(() => setActive(0), [data])

  const choose = async (person: CrewAvailabilityPerson) => {
    if (taken.has(person.party_id) || declined.has(person.party_id) || busy) return
    setBusy(true)
    setError(null)
    try {
      const created = await api.post<CrewAssignmentsCreated>(`/projects/${projectId}/blocks/${strip.id}/crew`, {
        people: [role ? { party_id: person.party_id, role_item_id: role } : { party_id: person.party_id }],
      })
      setOpen(false)
      setSearch('')
      await onAdded(created)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('sc.addFailed'))
    } finally {
      setBusy(false)
    }
  }

  const findOthers = async () => {
    if (!search.trim()) return
    try {
      const page = await api.get<PartyPage>(`/parties?search=${encodeURIComponent(search.trim())}&type=person`)
      setOthers(page.parties.filter((party) => !party.is_crew))
    } catch {
      setOthers([])
    }
  }

  const markCrew = async (partyId: string) => {
    try {
      await api.patch(`/parties/${partyId}`, { is_crew: true })
      setOthers((current) => (current ?? []).filter((party) => party.id !== partyId))
      await load()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('sc.markCrewFailed'))
    }
  }

  const onKey = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Escape') {
      setOpen(false)
      return
    }
    if (!open && (event.key === 'ArrowDown' || event.key === 'Enter')) {
      setOpen(true)
      return
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setActive((index) => Math.min(index + 1, Math.max(people.length - 1, 0)))
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActive((index) => Math.max(index - 1, 0))
    } else if (event.key === 'Enter' && people[active]) {
      event.preventDefault()
      void choose(people[active])
    }
  }

  return (
    <div ref={container} data-testid="crew-picker" className="relative mt-2 text-xs" onFocus={() => setOpen(true)}>
      <input
        data-testid="crew-picker-search"
        role="combobox"
        aria-label={t('sc.addPerson')}
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={open && people[active] ? `${listId}-${people[active].party_id}` : undefined}
        value={search}
        onChange={(event) => {
          setSearch(event.target.value)
          setOthers(null)
          setOpen(true)
        }}
        onKeyDown={onKey}
        placeholder={t('sc.addPersonPh')}
        className="h-8 w-full rounded-md border border-border bg-bg-primary px-2 text-sm"
      />
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <label className="inline-flex items-center gap-1 text-text-secondary">
          {t('sc.sort')}
          <select
            data-testid="crew-picker-sort"
            value={sort}
            onChange={(event) => setSort(event.target.value)}
            className="h-6 rounded-md border border-border bg-bg-primary px-1"
          >
            {SORTS.filter((entry) => !entry.needsRates || canSeeRates).map((entry) => (
              <option key={entry.key} value={entry.key}>
                {t(`sc.sort.${entry.key}` as MessageKey)}
              </option>
            ))}
          </select>
        </label>
        <select
          data-testid="crew-picker-role"
          aria-label={t('sc.role')}
          value={role}
          onChange={(event) => setRole(event.target.value)}
          className="h-6 rounded-md border border-border bg-bg-primary px-1"
        >
          <option value="">{t('sc.anyRole')}</option>
          {laborItems.map((item) => (
            <option key={item.item_id} value={item.item_id}>
              {roleFree[item.item_id] ? t('sc.roleFree', { name: item.name, ...roleFree[item.item_id] }) : item.name}
            </option>
          ))}
        </select>
        {canSeeRates && (
          <input
            data-testid="crew-picker-max-rate"
            aria-label={t('sc.maxRate')}
            inputMode="decimal"
            value={maxRate}
            onChange={(event) => setMaxRate(event.target.value)}
            placeholder={t('sc.maxRate')}
            className="h-6 w-36 rounded-md border border-border bg-bg-primary px-2"
          />
        )}
        <button
          type="button"
          data-testid="crew-picker-available"
          aria-pressed={availableOnly}
          onClick={() => setAvailableOnly(!availableOnly)}
          className={cn(
            'h-6 rounded-md border px-2',
            availableOnly ? 'border-accent bg-accent/10 text-text-primary' : 'border-border text-text-secondary',
          )}
        >
          {t('sc.availableOnly')}
        </button>
      </div>

      {open && (
        <div data-testid="crew-picker-dropdown" className="absolute left-0 right-0 z-20 mt-1 rounded-md border border-border bg-bg-primary p-1 shadow-lg">
          {error && (
            <p role="alert" className="p-2 text-status-error">
              {error}
            </p>
          )}
          {data === null ? (
            !error && <p className="p-2 text-text-secondary">{t('sc.loading')}</p>
          ) : people.length === 0 ? (
            <p data-testid="crew-picker-empty" className="p-2 text-text-secondary">
              {t('sc.empty')}
            </p>
          ) : (
            <ul id={listId} role="listbox" aria-label={t('sc.crewPeople')} className="max-h-[22rem] overflow-y-auto">
              {people.map((person, index) => {
                const saidNo = declined.has(person.party_id)
                const here = taken.has(person.party_id) || saidNo
                const state = saidNo
                  ? { text: t('sc.saidNoHere'), state: 'declined' }
                  : pickerAvailability(person, here, t)
                return (
                  <li
                    key={person.party_id}
                    id={`${listId}-${person.party_id}`}
                    role="option"
                    aria-selected={index === active}
                    aria-disabled={here}
                    data-testid="crew-picker-row"
                    onMouseDown={(event) => {
                      event.preventDefault()
                      void choose(person)
                    }}
                    onMouseEnter={() => setActive(index)}
                    className={cn(
                      'cursor-pointer rounded px-2 py-1.5',
                      index === active && 'bg-bg-secondary',
                      here && 'cursor-default opacity-60',
                    )}
                  >
                    <span className="flex items-center gap-1.5 text-sm text-text-primary">
                      {person.name}
                      {person.is_team_member && <TeamChip />}
                    </span>
                    <span className="flex flex-wrap gap-x-2 text-text-tertiary">
                      <span>{person.roles.join(', ') || t('sc.noRoleShort')}</span>
                      {data.rates_visible && (
                        <span data-testid="crew-picker-rate">{person.rate ? formatMoney(person.rate, currency) : '—'}</span>
                      )}
                      <span
                        data-testid="crew-picker-availability"
                        data-state={state.state}
                        className={cn(state.state === 'free' ? 'text-status-success' : state.state === 'here' ? '' : 'text-status-warning')}
                      >
                        {state.text}
                      </span>
                    </span>
                  </li>
                )
              })}
            </ul>
          )}
          {data && data.total > people.length && (
            <p data-testid="crew-picker-more" className="px-2 pt-1 text-text-tertiary">
              {t('sc.showing', { shown: people.length, total: data.total })}
            </p>
          )}
          <div className="mt-1 border-t border-border px-2 pt-1">
            <button
              type="button"
              data-testid="crew-picker-others"
              disabled={!search.trim()}
              onClick={() => void findOthers()}
              className="inline-flex items-center gap-1 text-text-secondary hover:text-text-primary disabled:opacity-50"
              title={search.trim() ? undefined : t('sc.typeFirstTitle')}
            >
              <UserPlus className="h-3.5 w-3.5" /> {t('sc.notInCrew')}
            </button>
            {!search.trim() && <span className="ml-2 text-text-tertiary">{t('sc.typeFirst')}</span>}
          </div>
          {others !== null && (
            <div data-testid="crew-picker-not-crew" className="mt-1 border-t border-border px-2 pt-1">
              {others.length === 0 ? (
                <p className="text-text-secondary">{t('sc.noOther')}</p>
              ) : (
                <ul className="space-y-0.5">
                  {others.map((party) => (
                    <li key={party.id} className="flex items-center gap-2">
                      <Link href={`/contacts/${party.id}`} className="text-text-primary hover:underline">
                        {party.name}
                      </Link>
                      <span className="text-text-tertiary">{t('sc.notMarked')}</span>
                      <button type="button" onClick={() => void markCrew(party.id)} className="rounded border border-border px-1.5 py-0.5">
                        {t('sc.markCrew')}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
