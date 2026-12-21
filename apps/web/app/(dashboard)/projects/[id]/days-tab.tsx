'use client'

import * as React from 'react'
import { ChevronLeft, ChevronRight, Loader2, Plus } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { cn } from '@/lib/utils'
import {
  maxDate,
  minDate,
  monthGridFor,
  shiftMonth,
  todayIso,
  type IsoDate,
} from '@/lib/calendar-dates'
import type { BlockChange, BlockCreate, CalendarStrip, CrewStripCounts, GearStripCounts, Project, ProjectCalendar, ProjectCrew, ProjectGear } from '@/types'
import { usePermissions } from '@/hooks/use-permissions'
import { useT } from '@/components/shared/i18n-provider'
import { StopCell } from '@/components/stops/stop-picker'
import { matchesStop, STOP_NONE, stopWords, type StopWords } from '@/lib/stops'
import type { ProjectStop } from '@/types'
import { useUrlParam, writeUrlParams } from '@/lib/use-url-state'
import { DAY_TYPES } from '../projects-chrome'
import { BookedDays, CreateStripForm, DayStripsList } from './calendar/calendar-parts'
import { MonthGrid } from './calendar/month-grid'
import { StripAgenda } from './calendar/strip-agenda'
import { StripPanel, type StripActions } from './calendar/strip-panel'
import { StripCrew } from './calendar/strip-crew'
import { StripGearSummary } from './calendar/strip-gear'
import { typeColour, useCalendarWords } from './calendar/shared'

/**
 * The Calendar tab (called Days until UI-3): the project calendar (B2a).
 *
 * UI-3 part 5 (D202): the open strip and the month are held in the address
 * (`?tab=calendar&strip=<id>&month=2026-12`), so a reload lands on the same
 * place. Opening a strip pushes a history entry (Back closes it again);
 * stepping through months replaces it (Back does not walk every month).
 * Calendar and Booked days fit together at 1512 × 900: the month toolbar,
 * the counts and the legend share one row, and the six weeks are a little
 * shorter than before — still six, always (UI-1).
 *
 * A month grid with the project's strips drawn across their days — always
 * six weeks (`monthGrid`, UI-1), so it never changes height — the booked
 * days of the whole project in a compact strip directly under it and at its
 * width (click one to jump to its month), and a side
 * panel for the strip that is open — with the day that was clicked open for
 * editing. Every day is edited here: its type, location, start and end time
 * and notes. (The old per-day table was dropped at Mathias's request,
 * 2026-11-25: the calendar is the one place days are edited.)
 *
 * **Every count on this screen is the API's** (`counts`, `strip.counts`).
 * The budget's `days:<type>` globals are counted by the server from the
 * same rows with the distinct-date rule, and a screen that counted for
 * itself would disagree with them the first time two strips overlapped.
 */

interface PendingResize {
  strip: CalendarStrip
  start: IsoDate
  end: IsoDate
  detail: string
}

export function DaysTab({
  project,
  canEdit,
  onChanged,
  stops = [],
  words,
  stopFilter = '',
}: {
  project: Project
  canEdit: boolean
  onChanged: () => void
  /** Multi-stop projects: the stops, the word for one, the `?stop=` filter. */
  stops?: ProjectStop[]
  words?: StopWords
  stopFilter?: string
}) {
  const t = useT()
  const stopWord = words ?? stopWords(project, t)
  const { typeLabel, countsSentence, monthLabel } = useCalendarWords()
  const [calendar, setCalendar] = React.useState<ProjectCalendar | null>(null)
  // The month in the address wins; without one, the month the calendar
  // opens on by itself (the open strip's, today's, or the first planned).
  const [monthParam, setMonthParam] = useUrlParam<string>('month', '', { mode: 'replace' })
  const [defaultMonth, setDefaultMonth] = React.useState<string | null>(null)
  const month = /^\d{4}-\d{2}$/.test(monthParam) ? monthParam : defaultMonth
  const setMonth = (next: string) => setMonthParam(next)
  const [stripParam] = useUrlParam<string>('strip', '')
  const selectedId = stripParam || null
  const setSelectedId = React.useCallback((id: string | null) => writeUrlParams({ strip: id }), [])
  const stripAtLoad = React.useRef(selectedId)
  stripAtLoad.current = selectedId
  // B2c-1: crew on the strips. Needs parties.view as well (D111: staff see
  // the calendar, not who is on it).
  const { can, active } = usePermissions()
  const canSeeCrew = can('projects.view') && can('parties.view')
  const canSeeRates = can('budgets.view')
  const [crew, setCrew] = React.useState<ProjectCrew | null>(null)
  const loadCrew = React.useCallback(async () => {
    if (!canSeeCrew) return
    try {
      setCrew(await api.get<ProjectCrew>(`/projects/${project.id}/crew?include_cancelled=true`))
    } catch {
      // The calendar works without the crew; the panel says so.
      setCrew(null)
    }
  }, [canSeeCrew, project.id])
  React.useEffect(() => {
    void loadCrew()
  }, [loadCrew])
  // B2c-2: gear on the strips. projects.view and devices.view (staff too).
  const canSeeGear = can('projects.view') && can('devices.view')
  const [gear, setGear] = React.useState<ProjectGear | null>(null)
  const loadGear = React.useCallback(async () => {
    if (!canSeeGear) return
    try {
      setGear(await api.get<ProjectGear>(`/projects/${project.id}/gear?include_cancelled=true`))
    } catch {
      // The calendar works without the gear; the panel says so.
      setGear(null)
    }
  }, [canSeeGear, project.id])
  React.useEffect(() => {
    void loadGear()
  }, [loadGear])
  const gearCounts = React.useMemo(() => {
    const map: Record<string, GearStripCounts> = {}
    for (const entry of gear?.strips ?? []) map[entry.block_id] = entry.counts
    return map
  }, [gear])
  const crewCounts = React.useMemo(() => {
    const map: Record<string, CrewStripCounts> = {}
    for (const entry of crew?.strips ?? []) map[entry.block_id] = entry.counts
    return map
  }, [crew])
  /** The day a click on a strip landed on: the panel opens with it. */
  const [focusDate, setFocusDate] = React.useState<IsoDate | null>(null)
  const [pick, setPick] = React.useState<{ from: IsoDate; to: IsoDate } | null>(null)
  const [creating, setCreating] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [dayOpen, setDayOpen] = React.useState<IsoDate | null>(null)
  const [pending, setPending] = React.useState<PendingResize | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [message, setMessage] = React.useState<string | null>(null)
  const today = React.useMemo(() => todayIso(), [])
  const gridTop = React.useRef<HTMLDivElement>(null)

  const load = React.useCallback(async () => {
    try {
      const fetched = await api.get<ProjectCalendar>(`/projects/${project.id}/calendar`)
      setCalendar(fetched)
      setError(null)
      setDefaultMonth((current) => {
        if (current) return current
        const wanted = stripAtLoad.current
        const opened = wanted ? fetched.strips.find((strip) => strip.id === wanted) : null
        return opened ? opened.start_date.slice(0, 7) : initialMonth(fetched, today)
      })
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('dt.loadFailed'))
    }
  }, [project.id, today, t])

  React.useEffect(() => {
    void load()
  }, [load])

  /** Put the API's answer on screen: the strip as it now is, the project's
   *  counts as the API counted them. Nothing is recomputed here. */
  const apply = React.useCallback((change: BlockChange) => {
    setCalendar((current) => {
      if (!current) return current
      let strips = current.strips
      if (change.strip) {
        const next = change.strip
        strips = next.is_active
          ? strips.some((strip) => strip.id === next.id)
            ? strips.map((strip) => (strip.id === next.id ? next : strip))
            : [...strips, next]
          : strips.filter((strip) => strip.id !== next.id)
      }
      return { ...current, strips, counts: change.counts ?? current.counts }
    })
    setMessage(change.detail)
  }, [])

  const run = React.useCallback<StripActions['run']>(
    async (call, failure) => {
      setError(null)
      setBusy(true)
      try {
        const change = await call()
        apply(change)
        onChanged()
        // A strip that moved may now clash, or stop clashing.
        void loadCrew()
        return change
      } catch (err) {
        setError(err instanceof ApiError ? err.detail : failure)
        return null
      } finally {
        setBusy(false)
      }
    },
    [apply, onChanged, loadCrew],
  )

  const resize = React.useCallback(
    async (strip: CalendarStrip, start: IsoDate, end: IsoDate, confirm = false) => {
      setError(null)
      try {
        const change = await api.post<BlockChange>(`/projects/${project.id}/blocks/${strip.id}/resize`, {
          start_date: start,
          end_date: end,
          confirm,
        })
        if (change.needs_confirm) {
          setPending({ strip, start, end, detail: change.detail })
          return
        }
        apply(change)
        onChanged()
      } catch (err) {
        setError(err instanceof ApiError ? err.detail : t('dt.resizeFailed'))
      }
    },
    [apply, onChanged, project.id, t],
  )

  const move = (strip: CalendarStrip, start: IsoDate) =>
    void run(
      () => api.post<BlockChange>(`/projects/${project.id}/blocks/${strip.id}/move`, { start_date: start }),
      t('dt.moveFailed'),
    )

  const create = async (plain: BlockCreate) => {
    // A strip made while one stop is shown belongs to that stop.
    const body: BlockCreate =
      stopFilter && stopFilter !== STOP_NONE ? { ...plain, stop_id: stopFilter } : plain
    const change = await run(
      () => api.post<BlockChange>(`/projects/${project.id}/blocks`, body),
      t('dt.createFailed'),
    )
    if (change?.strip) {
      setCreating(false)
      setPick(null)
      setSelectedId(change.strip.id)
    }
  }

  const strips = React.useMemo(
    () => (calendar?.strips ?? []).filter((strip) => matchesStop(stopFilter, strip.stop_id)),
    [calendar, stopFilter],
  )
  const selected = strips.find((strip) => strip.id === selectedId) ?? null
  const shownMonth = month ?? today.slice(0, 7)

  const actions: StripActions = {
    run,
    resize: (strip, start, end) => resize(strip, start, end),
    reload: load,
    onRemoved: () => setSelectedId(null),
    onError: setError,
  }

  const typesByDate = React.useMemo(() => {
    const map = new Map<IsoDate, string[]>()
    for (const strip of strips) for (const day of strip.days) map.set(day.date, [...(map.get(day.date) ?? []), day.type])
    return map
  }, [strips])

  return (
    <div className="mt-3">
      {calendar === null ? (
        <div className="mt-6 flex items-center gap-2 text-sm text-text-secondary">
          {error ? null : (
            <>
              <Loader2 className="h-4 w-4 animate-spin" /> {t('dt.loading')}
            </>
          )}
        </div>
      ) : (
        <>
          <div ref={gridTop} className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <button type="button" aria-label={t('dt.prev')} onClick={() => setMonth(shiftMonth(shownMonth, -1))} className="rounded-md border border-border p-1 hover:bg-bg-secondary">
              <ChevronLeft className="h-4 w-4" />
            </button>
            <button type="button" onClick={() => setMonth(today.slice(0, 7))} className="rounded-md border border-border px-2.5 py-0.5 text-sm hover:bg-bg-secondary">
              {t('dt.today')}
            </button>
            <button type="button" aria-label={t('dt.next')} onClick={() => setMonth(shiftMonth(shownMonth, 1))} className="rounded-md border border-border p-1 hover:bg-bg-secondary">
              <ChevronRight className="h-4 w-4" />
            </button>
            <h2 data-testid="calendar-month" className="ml-1 text-base font-semibold text-text-primary">
              {monthLabel(shownMonth)}
            </h2>
            <p data-testid="day-counts" className="ml-3 text-sm font-medium text-text-primary">
              {countsSentence(calendar.counts, DAY_TYPES) || t('dt.noDays')}
            </p>
            <div className="ml-auto flex items-center gap-3">
              <p className="flex flex-wrap gap-3 text-[11px] text-text-tertiary">
                {DAY_TYPES.map((type) => (
                  <span key={type} className="inline-flex items-center gap-1">
                    <span className={cn('h-2 w-3 rounded-sm', typeColour(type))} />
                    {typeLabel(type)}
                  </span>
                ))}
              </p>
              {canEdit ? (
                <button
                  type="button"
                  onClick={() => {
                    setCreating(true)
                    setPick(null)
                  }}
                  className="inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1 text-sm font-medium text-white"
                >
                  <Plus className="h-4 w-4" /> {t('dt.add')}
                </button>
              ) : (
                <span data-testid="calendar-read-only" className="text-xs text-text-tertiary">
                  {t('dt.readOnly')}
                </span>
              )}
            </div>
          </div>

          {canEdit && (creating || pick) && (
            <div className="mt-3">
              <CreateStripForm
                initial={pick}
                busy={busy}
                onCreate={(body) => void create(body)}
                onCancel={() => {
                  setCreating(false)
                  setPick(null)
                }}
              />
            </div>
          )}
          {message && (
            <p data-testid="calendar-message" className="mt-2 text-sm text-text-secondary">
              {message}
            </p>
          )}
          {error && (
            <p role="alert" className="mt-2 text-sm text-status-error">
              {error}
            </p>
          )}

          <div className="mt-2 flex flex-col gap-4 lg:flex-row lg:items-start">
            {/* The calendar's column: the grid, and the Booked days strip
                under it at the grid's own width (UI-1) — not under the side
                panel as well. */}
            <div data-testid="calendar-column" className="relative min-w-0 flex-1">
              <MonthGrid
                month={shownMonth}
                weeks={monthGridFor(shownMonth)}
                strips={strips}
                today={today}
                projectStart={project.start_date}
                projectEnd={project.end_date ?? null}
                canEdit={canEdit}
                selectedStripId={selectedId}
                pick={pick}
                onPickRange={(from, to) => {
                  setPick({ from, to })
                  setSelectedId(null)
                }}
                onPickDay={(date, extend) => {
                  setSelectedId(null)
                  setPick((current) =>
                    extend && current
                      ? { from: minDate(current.from, date), to: maxDate(current.to, date) }
                      : { from: date, to: date },
                  )
                }}
                onOpenStrip={(strip, date) => {
                  setSelectedId(strip.id)
                  setFocusDate(date)
                  setDayOpen(null)
                }}
                onMove={move}
                onResize={(strip, start, end) => void resize(strip, start, end)}
                onShowDay={setDayOpen}
                crewCounts={crewCounts}
                gearCounts={gearCounts}
              />
              <div className="mt-2 min-w-0">
                <BookedDays
                  typesByDate={typesByDate}
                  currentMonth={shownMonth}
                  onPick={(date) => {
                    setMonth(date.slice(0, 7))
                    gridTop.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
                  }}
                />
              </div>
              <StripAgenda
                month={shownMonth}
                strips={strips}
                onOpen={(strip, date) => {
                  setSelectedId(strip.id)
                  setFocusDate(date)
                  setDayOpen(null)
                }}
              />
              {/* Under the fold on purpose: the calendar and the Booked
                  days strip come first (UI-3 part 5). */}
              {canEdit && !creating && !pick && (
                <p data-testid="calendar-hint" className="mt-2 text-[11px] text-text-tertiary">
                  {t('dt.hint')}
                </p>
              )}
              {dayOpen && (
                <div className="absolute left-1/2 top-12 z-20 w-72 -translate-x-1/2">
                  <DayStripsList
                    date={dayOpen}
                    strips={strips.filter((strip) => strip.start_date <= dayOpen && strip.end_date >= dayOpen)}
                    onOpen={(strip) => {
                      setSelectedId(strip.id)
                      setFocusDate(dayOpen)
                      setDayOpen(null)
                    }}
                    onClose={() => setDayOpen(null)}
                  />
                </div>
              )}
            </div>
            {selected && (
              <StripPanel
                projectId={project.id}
                strip={selected}
                focusDate={focusDate}
                canEdit={canEdit}
                actions={actions}
                onClose={() => setSelectedId(null)}
              >
                {stops.some((stop) => stop.is_active) && selected.kind === 'strip' && (
                  <div data-testid="strip-stop" className="flex items-center gap-2 border-t border-border px-3 py-2 text-xs text-text-tertiary">
                    {stopWord.word}:
                    <StopCell
                      projectId={project.id}
                      kind="strip"
                      ids={[selected.id]}
                      title={selected.label ?? selected.start_date}
                      stopId={selected.stop_id}
                      stops={stops}
                      words={stopWord}
                      canMove={canEdit}
                      prominent
                      onMoved={async () => {
                        await load()
                        onChanged()
                      }}
                    />
                  </div>
                )}
                {canSeeCrew && selected.kind === 'strip' && (
                  <StripCrew
                    projectId={project.id}
                    strip={selected}
                    crew={crew?.strips.find((entry) => entry.block_id === selected.id) ?? null}
                    canEdit={canEdit}
                    canSeeRates={canSeeRates}
                    currency={active?.default_currency ?? 'EUR'}
                    onChanged={loadCrew}
                  />
                )}
                {canSeeGear && selected.kind === 'strip' && (
                  // UI-3 part 7: a summary and Book gear →; the gear is
                  // booked on Project → Gear, with this strip selected.
                  <StripGearSummary
                    projectId={project.id}
                    strip={selected}
                    gear={gear?.strips.find((entry) => entry.block_id === selected.id) ?? null}
                  />
                )}
              </StripPanel>
            )}
          </div>

        </>
      )}

      <ConfirmDialog
        open={pending !== null}
        onOpenChange={(open) => {
          if (!open) setPending(null)
        }}
        title={t('dt.confirmTitle')}
        description={pending?.detail}
        confirmLabel={t('dt.confirmBtn')}
        variant="danger"
        onConfirm={async () => {
          if (pending) await resize(pending.strip, pending.start, pending.end, true)
        }}
      />
    </div>
  )
}

/** Today's month while the project is running; otherwise the month of its
 *  first planned day, or of its start. */
function initialMonth(calendar: ProjectCalendar, today: IsoDate): string {
  const first = calendar.strips.reduce<IsoDate | null>((acc, strip) => (acc === null ? strip.start_date : minDate(acc, strip.start_date)), null)
  const last = calendar.strips.reduce<IsoDate | null>((acc, strip) => (acc === null ? strip.end_date : maxDate(acc, strip.end_date)), null)
  if (first && last && today >= first && today <= last) return today.slice(0, 7)
  return (first ?? calendar.project_start).slice(0, 7)
}

