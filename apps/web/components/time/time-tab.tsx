'use client'

import * as React from 'react'
import Link from 'next/link'
import { Check, ChevronLeft, ChevronRight, Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import { usePermissions } from '@/hooks/use-permissions'
import { writeUrlParams } from '@/lib/use-url-state'
import type { OvertimeGroup, OvertimeOpen, OvertimeQuoteResponse, Project, TimeDay, TimeDayRow, TimeSummary } from '@/types'
import { hm, isoDay, parseTime, shiftDay, shortTime } from './hours'

const BOX = 'h-8 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary disabled:opacity-60'

function startingDay(project: Project): string {
  const today = isoDay(new Date())
  if (today < project.start_date) return project.start_date
  if (project.end_date && today > project.end_date) return project.end_date
  return today
}

/**
 * Project → Time (TT1). One day at a time: everybody planned that day, a
 * start and an end each, and the hours and overtime next to it. **The screen
 * never calculates hours** (rule 2): it sends the times and shows the
 * minutes the API answers with. Below: the hours of a period per person, and
 * the overtime that is ready to be offered as a draft quote.
 */
export function TimeTab({
  project,
  canEdit,
}: {
  project: Project
  canEdit: boolean
}) {
  const t = useT()
  const { can } = usePermissions()
  const [day, setDay] = React.useState(() => startingDay(project))
  const [data, setData] = React.useState<TimeDay | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  // Bumped after every write so the totals and the overtime ask again.
  const [version, setVersion] = React.useState(0)

  const load = React.useCallback(async () => {
    try {
      setData(await api.get<TimeDay>(`/projects/${project.id}/time/day?date=${day}`))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('tt.loadFailed'))
    }
  }, [project.id, day, t])

  React.useEffect(() => {
    setData(null)
    void load()
  }, [load])

  const changed = async () => {
    await load()
    setVersion((n) => n + 1)
  }

  const openSettings = () => writeUrlParams({ tab: 'settings', strip: null })

  return (
    <div data-testid="time-tab" className="mt-5 space-y-8">
      <section aria-label={t('tt.title')} className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="mr-2 text-sm font-semibold text-text-primary">{t('tt.title')}</h2>
          <button
            type="button"
            aria-label={t('tt.prevDay')}
            title={t('tt.prevDay')}
            onClick={() => setDay((d) => shiftDay(d, -1))}
            className="rounded-md border border-border p-1.5 text-text-secondary hover:text-text-primary"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <input
            type="date"
            data-testid="time-day"
            aria-label={t('tt.dayPicker')}
            value={day}
            onChange={(event) => event.target.value && setDay(event.target.value)}
            className={BOX}
          />
          <button
            type="button"
            aria-label={t('tt.nextDay')}
            title={t('tt.nextDay')}
            onClick={() => setDay((d) => shiftDay(d, 1))}
            className="rounded-md border border-border p-1.5 text-text-secondary hover:text-text-primary"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => setDay(isoDay(new Date()))}
            className="rounded-md border border-border px-2.5 py-1 text-xs text-text-secondary hover:text-text-primary"
          >
            {t('tt.today')}
          </button>
        </div>

        <p data-testid="time-rule" className="text-xs text-text-secondary">
          {project.overtime_all_in
            ? t('tt.ruleAllIn')
            : t('tt.ruleHours', { hours: String(Number(project.base_hours)) })}{' '}
          <button type="button" onClick={openSettings} className="text-accent hover:underline">
            {t('tt.changeRule')}
          </button>
        </p>
        {!canEdit && (
          <p data-testid="time-readonly" className="text-xs text-text-secondary">
            {t('tt.readOnly')}
          </p>
        )}

        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
        {!data && !error && (
          <p className="flex items-center gap-2 text-sm text-text-secondary">
            <Loader2 className="h-4 w-4 animate-spin" /> {t('tt.loading')}
          </p>
        )}
        {data && data.rows.length === 0 && (
          <p data-testid="time-empty" className="text-sm text-text-secondary">
            {t('tt.empty')}
          </p>
        )}
        {data && data.rows.length > 0 && (
          <DayTable project={project} data={data} canEdit={canEdit} onChanged={changed} />
        )}
      </section>

      <SummarySection project={project} version={version} />

      {can('quotes.view') && (
        <OvertimeSection project={project} version={version} canQuote={can('quotes.edit')} />
      )}
    </div>
  )
}

// ─── The day ────────────────────────────────────────────────────────────────

function DayTable({
  project,
  data,
  canEdit,
  onChanged,
}: {
  project: Project
  data: TimeDay
  canEdit: boolean
  onChanged: () => Promise<void>
}) {
  const t = useT()
  const [filling, setFilling] = React.useState(false)
  const emptyWithPlan = data.rows.filter((row) => !row.entry && row.planned_call && row.planned_wrap)
  const [fillNote, setFillNote] = React.useState<string | null>(null)

  const fillAll = async () => {
    if (emptyWithPlan.length === 0) {
      setFillNote(t('tt.fillAllNothing'))
      return
    }
    setFilling(true)
    setFillNote(null)
    try {
      for (const row of emptyWithPlan) {
        await api.put(`/projects/${project.id}/time/entries`, {
          assignment_id: row.person.assignment_id,
          work_date: data.date,
          start_time: row.planned_call,
          end_time: row.planned_wrap,
        })
      }
    } catch (err) {
      setFillNote(err instanceof ApiError ? err.detail : t('tt.saveFailed'))
    } finally {
      setFilling(false)
      await onChanged()
    }
  }

  return (
    <div className="space-y-2">
      <div className="overflow-x-auto rounded-md border border-border">
        <table className="w-full text-sm">
          <thead className="bg-bg-secondary text-left text-xs text-text-secondary">
            <tr>
              <th className="px-3 py-2 font-medium">{t('tt.col.person')}</th>
              <th className="px-2 py-2 font-medium">{t('tt.col.start')}</th>
              <th className="px-2 py-2 font-medium">{t('tt.col.end')}</th>
              <th className="px-2 py-2 font-medium">{t('tt.col.break')}</th>
              <th className="px-2 py-2 text-right font-medium">{t('tt.col.worked')}</th>
              <th className="px-2 py-2 text-right font-medium">{t('tt.col.overtime')}</th>
              <th className="px-2 py-2 font-medium">{t('tt.col.note')}</th>
              <th className="px-2 py-2" />
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {data.rows.map((row) => (
              <EntryRow
                key={row.person.assignment_id}
                projectId={project.id}
                date={data.date}
                row={row}
                defaultBreak={data.default_break_minutes}
                canEdit={canEdit}
                onChanged={onChanged}
              />
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {canEdit && (
          <button
            type="button"
            data-testid="time-fill-all"
            disabled={filling}
            onClick={() => void fillAll()}
            className="rounded-md border border-border px-2.5 py-1 text-xs text-text-secondary hover:text-text-primary disabled:opacity-50"
          >
            {t('tt.fillAll')}
          </button>
        )}
        {fillNote && <span className="text-xs text-text-secondary">{fillNote}</span>}
        <span className="text-xs text-text-tertiary">{t('tt.overnightHint')}</span>
      </div>
    </div>
  )
}

function EntryRow({
  projectId,
  date,
  row,
  defaultBreak,
  canEdit,
  onChanged,
}: {
  projectId: string
  date: string
  row: TimeDayRow
  defaultBreak: number
  canEdit: boolean
  onChanged: () => Promise<void>
}) {
  const t = useT()
  const entry = row.entry
  const [start, setStart] = React.useState(shortTime(entry?.start_time))
  const [end, setEnd] = React.useState(shortTime(entry?.end_time))
  const [pause, setPause] = React.useState(entry ? String(entry.break_minutes) : '')
  const [note, setNote] = React.useState(entry?.note ?? '')
  const [state, setState] = React.useState<'idle' | 'saving' | 'saved'>('idle')
  const [problem, setProblem] = React.useState<string | null>(null)

  // What the server has is what the boxes show, after every reload.
  React.useEffect(() => {
    setStart(shortTime(entry?.start_time))
    setEnd(shortTime(entry?.end_time))
    setPause(entry ? String(entry.break_minutes) : '')
    setNote(entry?.note ?? '')
  }, [entry?.id, entry?.start_time, entry?.end_time, entry?.break_minutes, entry?.note]) // eslint-disable-line react-hooks/exhaustive-deps

  const planned = row.planned_call && row.planned_wrap ? { call: shortTime(row.planned_call), wrap: shortTime(row.planned_wrap) } : null

  const save = async (next: { start: string; end: string; pause: string; note: string }) => {
    setProblem(null)
    if (!next.start.trim() && !next.end.trim()) {
      if (entry) {
        setState('saving')
        try {
          await api.post(`/projects/${projectId}/time/entries/${entry.id}/remove`, {})
          setState('idle')
          await onChanged()
        } catch (err) {
          setState('idle')
          setProblem(err instanceof ApiError ? err.detail : t('tt.saveFailed'))
        }
      }
      return
    }
    if (!next.start.trim() || !next.end.trim()) {
      setProblem(t('tt.needBoth'))
      return
    }
    const startTime = parseTime(next.start)
    const endTime = parseTime(next.end)
    if (!startTime || !endTime || (next.pause.trim() !== '' && !/^\d+$/.test(next.pause.trim()))) {
      setProblem(t('tt.badTime'))
      return
    }
    const body: Record<string, unknown> = {
      assignment_id: row.person.assignment_id,
      work_date: date,
      start_time: startTime,
      end_time: endTime,
      note: next.note.trim() || null,
    }
    if (next.pause.trim() !== '') body.break_minutes = Number(next.pause)
    setState('saving')
    try {
      await api.put(`/projects/${projectId}/time/entries`, body)
      setState('saved')
      await onChanged()
    } catch (err) {
      setState('idle')
      setProblem(err instanceof ApiError ? err.detail : t('tt.saveFailed'))
    }
  }

  const blur = () => void save({ start, end, pause, note })
  const usePlan = () => {
    if (!planned) return
    setStart(planned.call)
    setEnd(planned.wrap)
    void save({ start: planned.call, end: planned.wrap, pause, note })
  }

  const quoted = !!entry && entry.overtime_minutes > 0 && entry.open_overtime_minutes < entry.overtime_minutes

  return (
    <tr data-testid="time-row">
      <td className="px-3 py-2 align-top">
        <div className="font-medium text-text-primary">{row.person.name}</div>
        <div className="text-xs text-text-secondary">
          {[row.person.role_name, row.person.stop_name].filter(Boolean).join(' · ')}
        </div>
        {planned && (
          <div className="text-xs text-text-tertiary">{t('tt.planned', { call: planned.call, wrap: planned.wrap })}</div>
        )}
      </td>
      <td className="px-2 py-2 align-top">
        <input
          aria-label={`${t('tt.col.start')} ${row.person.name}`}
          data-testid="time-start"
          disabled={!canEdit}
          inputMode="numeric"
          placeholder={planned?.call ?? '08:00'}
          value={start}
          onChange={(event) => setStart(event.target.value)}
          onBlur={blur}
          className={`${BOX} w-20`}
        />
      </td>
      <td className="px-2 py-2 align-top">
        <input
          aria-label={`${t('tt.col.end')} ${row.person.name}`}
          data-testid="time-end"
          disabled={!canEdit}
          inputMode="numeric"
          placeholder={planned?.wrap ?? '18:00'}
          value={end}
          onChange={(event) => setEnd(event.target.value)}
          onBlur={blur}
          className={`${BOX} w-20`}
        />
      </td>
      <td className="px-2 py-2 align-top">
        <input
          aria-label={`${t('tt.col.break')} ${row.person.name}`}
          data-testid="time-break"
          disabled={!canEdit}
          inputMode="numeric"
          placeholder={String(defaultBreak)}
          value={pause}
          onChange={(event) => setPause(event.target.value)}
          onBlur={blur}
          className={`${BOX} w-16`}
        />
      </td>
      <td data-testid="time-worked" className="px-2 py-2 text-right align-top tabular-nums text-text-primary">
        {entry ? hm(entry.worked_minutes) : '–'}
      </td>
      <td data-testid="time-overtime" className="px-2 py-2 text-right align-top tabular-nums">
        {entry && entry.overtime_minutes > 0 ? (
          <span className="text-status-warning">
            +{hm(entry.overtime_minutes)}
            {quoted && <span className="ml-1 text-xs text-text-tertiary">({t('tt.inQuote')})</span>}
          </span>
        ) : (
          <span className="text-text-tertiary">–</span>
        )}
      </td>
      <td className="px-2 py-2 align-top">
        <input
          aria-label={`${t('tt.col.note')} ${row.person.name}`}
          disabled={!canEdit}
          value={note}
          maxLength={500}
          onChange={(event) => setNote(event.target.value)}
          onBlur={() => entry && blur()}
          className={`${BOX} w-40`}
        />
      </td>
      <td className="px-2 py-2 align-top">
        <div className="flex flex-col items-start gap-1">
          {canEdit && planned && !entry && (
            <button
              type="button"
              data-testid="time-use-plan"
              title={t('tt.usePlanTitle')}
              onClick={usePlan}
              className="text-xs text-accent hover:underline"
            >
              {t('tt.usePlan')}
            </button>
          )}
          {state === 'saving' && <Loader2 className="h-3.5 w-3.5 animate-spin text-text-secondary" aria-label={t('tt.saving')} />}
          {state === 'saved' && <Check className="h-3.5 w-3.5 text-status-success" aria-label={t('tt.saved')} />}
          {problem && (
            <span role="alert" data-testid="time-problem" className="max-w-[16rem] text-xs text-danger">
              {problem}
            </span>
          )}
        </div>
      </td>
    </tr>
  )
}

// ─── Hours in a period ──────────────────────────────────────────────────────

function SummarySection({ project, version }: { project: Project; version: number }) {
  const t = useT()
  const [from, setFrom] = React.useState(project.start_date)
  const [to, setTo] = React.useState(project.end_date ?? isoDay(new Date()))
  const [data, setData] = React.useState<TimeSummary | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    let stale = false
    void (async () => {
      try {
        const result = await api.get<TimeSummary>(`/projects/${project.id}/time/summary?from=${from}&to=${to}`)
        if (!stale) {
          setData(result)
          setError(null)
        }
      } catch (err) {
        if (!stale) setError(err instanceof ApiError ? err.detail : t('tt.loadFailed'))
      }
    })()
    return () => {
      stale = true
    }
  }, [project.id, from, to, version, t])

  const total = (key: 'days' | 'worked_minutes' | 'overtime_minutes' | 'open_overtime_minutes') =>
    (data?.rows ?? []).reduce((sum, row) => sum + row[key], 0)

  return (
    <section data-testid="time-summary" aria-label={t('tt.summary.title')} className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-2 text-sm font-semibold text-text-primary">{t('tt.summary.title')}</h2>
        <label className="text-xs text-text-secondary">
          {t('tt.summary.from')}{' '}
          <input type="date" value={from} onChange={(e) => e.target.value && setFrom(e.target.value)} className={BOX} />
        </label>
        <label className="text-xs text-text-secondary">
          {t('tt.summary.to')}{' '}
          <input type="date" value={to} onChange={(e) => e.target.value && setTo(e.target.value)} className={BOX} />
        </label>
      </div>
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
      {data && data.rows.length === 0 && !error && (
        <p className="text-sm text-text-secondary">{t('tt.summary.empty')}</p>
      )}
      {data && data.rows.length > 0 && (
        <div className="overflow-x-auto rounded-md border border-border">
          <table className="w-full text-sm">
            <thead className="bg-bg-secondary text-left text-xs text-text-secondary">
              <tr>
                <th className="px-3 py-2 font-medium">{t('tt.col.person')}</th>
                <th className="px-2 py-2 text-right font-medium">{t('tt.summary.days')}</th>
                <th className="px-2 py-2 text-right font-medium">{t('tt.col.worked')}</th>
                <th className="px-2 py-2 text-right font-medium">{t('tt.col.overtime')}</th>
                <th className="px-2 py-2 text-right font-medium">{t('tt.summary.open')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.rows.map((row) => (
                <tr key={row.person.assignment_id} data-testid="time-summary-row">
                  <td className="px-3 py-1.5">
                    <span className="font-medium text-text-primary">{row.person.name}</span>{' '}
                    <span className="text-xs text-text-secondary">
                      {[row.person.role_name, row.person.stop_name].filter(Boolean).join(' · ')}
                    </span>
                  </td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{row.days}</td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{hm(row.worked_minutes)}</td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{row.overtime_minutes ? hm(row.overtime_minutes) : '–'}</td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{row.open_overtime_minutes ? hm(row.open_overtime_minutes) : '–'}</td>
                </tr>
              ))}
            </tbody>
            <tfoot className="border-t border-border bg-bg-secondary text-text-primary">
              <tr data-testid="time-summary-total">
                <td className="px-3 py-1.5 font-medium">{t('tt.summary.total')}</td>
                <td className="px-2 py-1.5 text-right tabular-nums">{total('days')}</td>
                <td className="px-2 py-1.5 text-right tabular-nums">{hm(total('worked_minutes'))}</td>
                <td className="px-2 py-1.5 text-right tabular-nums">{total('overtime_minutes') ? hm(total('overtime_minutes')) : '–'}</td>
                <td className="px-2 py-1.5 text-right tabular-nums">{total('open_overtime_minutes') ? hm(total('open_overtime_minutes')) : '–'}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </section>
  )
}

// ─── Overtime to charge ─────────────────────────────────────────────────────

function priceNumber(text: string): string | null {
  const cleaned = text.trim().replace(',', '.')
  return /^\d+(\.\d{1,2})?$/.test(cleaned) ? cleaned : null
}

function OvertimeSection({ project, version, canQuote }: { project: Project; version: number; canQuote: boolean }) {
  const t = useT()
  const [data, setData] = React.useState<OvertimeOpen | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [made, setMade] = React.useState<OvertimeQuoteResponse | null>(null)
  const [reload, setReload] = React.useState(0)

  React.useEffect(() => {
    let stale = false
    void (async () => {
      try {
        const result = await api.get<OvertimeOpen>(`/projects/${project.id}/time/overtime`)
        if (!stale) {
          setData(result)
          setError(null)
        }
      } catch (err) {
        if (!stale) setError(err instanceof ApiError ? err.detail : t('tt.ot.loadFailed'))
      }
    })()
    return () => {
      stale = true
    }
  }, [project.id, version, reload, t])

  return (
    <section data-testid="time-overtime-section" aria-label={t('tt.ot.title')} className="space-y-3">
      <h2 className="text-sm font-semibold text-text-primary">{t('tt.ot.title')}</h2>
      <p className="text-xs text-text-secondary">{t('tt.ot.help')}</p>
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
      {made && (
        <p data-testid="time-quote-made" role="status" className="text-sm text-status-success">
          {t('tt.ot.created')}{' '}
          <Link href={`/quotes/${made.quote_id}`} className="text-accent hover:underline">
            {t('tt.ot.open')}
          </Link>
        </p>
      )}
      {data && data.groups.length === 0 && !error && (
        <p data-testid="time-overtime-none" className="text-sm text-text-secondary">
          {project.overtime_all_in ? t('tt.ot.allIn') : t('tt.ot.none')}
        </p>
      )}
      {data?.groups.map((group) => (
        <OvertimeGroupCard
          key={group.stop_id ?? 'project'}
          project={project}
          group={group}
          factor={data.overtime_factor}
          canQuote={canQuote}
          onMade={(result) => {
            setMade(result)
            setReload((n) => n + 1)
          }}
        />
      ))}
    </section>
  )
}

function OvertimeGroupCard({
  project,
  group,
  factor,
  canQuote,
  onMade,
}: {
  project: Project
  group: OvertimeGroup
  factor: string
  canQuote: boolean
  onMade: (result: OvertimeQuoteResponse) => void
}) {
  const t = useT()
  // Only what the person changed is kept here; a person who appears later starts ticked, with the suggestion.
  const [ticked, setTicked] = React.useState<Record<string, boolean>>({})
  const [rates, setRates] = React.useState<Record<string, string>>({})
  const rateOf = (p: OvertimeGroup['people'][number]) => rates[p.person.assignment_id] ?? p.hourly_rate ?? ''
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const chosen = group.people.filter((p) => ticked[p.person.assignment_id] !== false)
  const missingRate = chosen.some((p) => priceNumber(rateOf(p)) === null)
  // Why the button is dead, in a sentence (rule 17c).
  const blocked = !canQuote
    ? t('tt.ot.cantEdit')
    : !group.customer_id
      ? t('tt.ot.noCustomer')
      : chosen.length === 0
        ? t('tt.ot.pickOne')
        : missingRate
          ? t('tt.ot.rateMissing')
          : null

  const create = async () => {
    setBusy(true)
    setError(null)
    try {
      const result = await api.post<OvertimeQuoteResponse>(`/projects/${project.id}/time/overtime/quote`, {
        stop_id: group.stop_id ?? null,
        lines: chosen.map((p) => ({
          assignment_id: p.person.assignment_id,
          hourly_rate: priceNumber(rateOf(p)),
        })),
      })
      onMade(result)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('tt.ot.failed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div data-testid="time-overtime-group" className="rounded-md border border-border p-3">
      <div className="flex flex-wrap items-baseline gap-2">
        <h3 className="text-sm font-medium text-text-primary">{group.stop_name ?? t('tt.ot.projectLevel')}</h3>
        {group.customer_name && <span className="text-xs text-text-secondary">{t('tt.ot.customer', { name: group.customer_name })}</span>}
      </div>
      <table className="mt-2 w-full text-sm">
        <thead className="text-left text-xs text-text-secondary">
          <tr>
            <th className="w-8 py-1" />
            <th className="py-1 font-medium">{t('tt.ot.person')}</th>
            <th className="py-1 text-right font-medium">{t('tt.ot.hours')}</th>
            <th className="py-1 pl-4 font-medium">{t('tt.ot.rate')}</th>
          </tr>
        </thead>
        <tbody>
          {group.people.map((p) => {
            const id = p.person.assignment_id
            return (
              <tr key={id} data-testid="time-overtime-person" className="align-top">
                <td className="py-1.5">
                  <input
                    type="checkbox"
                    aria-label={p.person.name}
                    checked={ticked[id] !== false}
                    onChange={(event) => setTicked((prev) => ({ ...prev, [id]: event.target.checked }))}
                  />
                </td>
                <td className="py-1.5">
                  <div className="text-text-primary">{p.person.name}</div>
                  <div className="text-xs text-text-secondary">
                    {[p.person.role_name, t('tt.ot.days', { days: p.days.map((d) => `${d.date.slice(8)}.${d.date.slice(5, 7)}. ${hm(d.minutes)}`).join(', ') })]
                      .filter(Boolean)
                      .join(' · ')}
                  </div>
                </td>
                <td className="py-1.5 text-right tabular-nums">{hm(p.minutes)}</td>
                <td className="py-1.5 pl-4">
                  <input
                    aria-label={`${t('tt.ot.rate')} ${p.person.name}`}
                    data-testid="time-overtime-rate"
                    inputMode="decimal"
                    value={rateOf(p)}
                    onChange={(event) => setRates((prev) => ({ ...prev, [id]: event.target.value }))}
                    className={`${BOX} w-24 text-right`}
                  />
                  <div className="mt-0.5 text-xs text-text-tertiary">
                    {p.rate_source === 'hour'
                      ? t('tt.ot.rateHour')
                      : p.rate_source === 'day'
                        ? t('tt.ot.rateDay', { hours: String(Number(project.base_hours)), factor: String(Number(factor)) })
                        : t('tt.ot.rateNone')}
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button
          type="button"
          data-testid="time-overtime-create"
          disabled={busy || !!blocked}
          title={blocked ?? undefined}
          onClick={() => void create()}
          className="inline-flex items-center gap-2 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {busy ? t('tt.ot.creating') : t('tt.ot.create')}
        </button>
        {blocked && (
          <span data-testid="time-overtime-blocked" className="text-xs text-text-secondary">
            {blocked}
          </span>
        )}
        {error && (
          <span role="alert" className="text-xs text-danger">
            {error}
          </span>
        )}
      </div>
    </div>
  )
}
