'use client'

import * as React from 'react'
import Link from 'next/link'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import { maskAmount } from '@/lib/money'
import { saveBlob } from '@/lib/save-file'
import type { InvoiceTarget, OvertimeOpen, Project, SheetDetail, SheetInvoiced } from '@/types'
import { hm } from './hours'

const BOX = 'h-8 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary disabled:opacity-60'

function priceNumber(text: string): string | null {
  const cleaned = text.trim().replace(',', '.')
  return /^\d+(\.\d{1,2})?$/.test(cleaned) ? cleaned : null
}

/** "50.00" → "50"; the API's percent without the empty decimals. */
const pct = (value: string) => String(Number(value))

/**
 * Project → Time → Overtime sheet (TT2). The time tracker above only records
 * hours. Here the overtime is **calculated by the API** with the rules of the
 * company's country (the screen does no hours or money arithmetic, rule 2),
 * checked by a person, approved, and only then added to a draft invoice.
 */
export function OvertimeSection({
  project,
  version,
  canEdit,
  canInvoice,
  onChanged,
}: {
  project: Project
  version: number
  canEdit: boolean
  canInvoice: boolean
  onChanged: () => void
}) {
  const t = useT()
  const [data, setData] = React.useState<OvertimeOpen | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [reload, setReload] = React.useState(0)
  const [openId, setOpenId] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState<string | null>(null)
  const [actionError, setActionError] = React.useState<string | null>(null)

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

  const create = async (stopId: string | null) => {
    setBusy(stopId ?? 'project')
    setActionError(null)
    try {
      const sheet = await api.post<SheetDetail>(`/projects/${project.id}/time/overtime/sheets`, { stop_id: stopId })
      setOpenId(sheet.id)
      setReload((n) => n + 1)
      onChanged()
    } catch (err) {
      setActionError(err instanceof ApiError ? err.detail : t('tt.ot.createFailed'))
    } finally {
      setBusy(null)
    }
  }

  const rules = data?.rules
  return (
    <section data-testid="time-overtime-section" aria-label={t('tt.ot.title')} className="space-y-3">
      <h2 className="text-sm font-semibold text-text-primary">{t('tt.ot.title')}</h2>
      <p className="text-xs text-text-secondary">{t('tt.ot.help')}</p>
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
      {data?.blocked_reason && (
        <p data-testid="time-overtime-blocked-reason" className="text-sm text-text-secondary">
          {data.blocked_reason}
        </p>
      )}
      {rules && (
        <div data-testid="time-overtime-rules" className="rounded-md border border-border p-3 text-xs text-text-secondary">
          <p>
            {rules.overtime_first_minutes && rules.overtime_later_surcharge_percent
              ? t('tt.ot.rulesSteps', {
                  name: rules.name,
                  first: String(rules.overtime_first_minutes / 60),
                  ot: pct(rules.overtime_surcharge_percent),
                  later: pct(rules.overtime_later_surcharge_percent),
                  rest: pct(rules.rest_day_surcharge_percent),
                  max: String(rules.max_daily_minutes / 60),
                })
              : t('tt.ot.rules', {
                  name: rules.name,
                  ot: pct(rules.overtime_surcharge_percent),
                  rest: pct(rules.rest_day_surcharge_percent),
                  max: String(rules.max_daily_minutes / 60),
                })}
            {rules.night_start && rules.night_end && rules.night_overtime_surcharge_percent && (
              <>
                {' '}
                {t('tt.ot.rulesNight', { from: rules.night_start, to: rules.night_end, night: pct(rules.night_overtime_surcharge_percent) })}
              </>
            )}
            {rules.night_surcharge_percent && (
              <>
                {' '}
                {t('tt.ot.rulesNightNormal', {
                  night: pct(rules.night_surcharge_percent),
                  weekend: pct(rules.night_weekend_surcharge_percent ?? rules.night_surcharge_percent),
                })}
              </>
            )}
            {rules.saturday_surcharge_percent && rules.saturday_from && (
              <>
                {' '}
                {t('tt.ot.rulesSaturday', {
                  sat: pct(rules.saturday_surcharge_percent),
                  hour: String((rules.saturday_after_minutes ?? 0) / 60 + 1),
                  from: rules.saturday_from,
                })}
              </>
            )}
            {rules.rest_day_rate_surcharge_percent && (
              <>
                {' '}
                {t('tt.ot.rulesRestDay', { rest: pct(rules.rest_day_rate_surcharge_percent) })}
              </>
            )}
          </p>
          {!rules.confirmed && (
            <p data-testid="time-overtime-unconfirmed" className="mt-1 text-status-warning">
              {t('tt.ot.unconfirmed')}
            </p>
          )}
        </div>
      )}
      {actionError && (
        <p role="alert" className="text-sm text-danger">
          {actionError}
        </p>
      )}
      {data && !data.blocked_reason && data.groups.length === 0 && data.sheets.length === 0 && !error && (
        <p data-testid="time-overtime-none" className="text-sm text-text-secondary">
          {t('tt.ot.none')}
        </p>
      )}
      {data?.groups.map((group) => (
        <div key={group.stop_id ?? 'project'} data-testid="time-overtime-group" className="flex flex-wrap items-center gap-3 rounded-md border border-border p-3">
          <div className="min-w-0 flex-1">
            <h3 className="text-sm font-medium text-text-primary">{group.stop_name ?? t('tt.ot.projectLevel')}</h3>
            <p className="text-xs text-text-secondary">
              {t('tt.ot.waiting', { people: String(group.people), days: String(group.days), hours: hm(group.minutes) })}
              {group.surcharge_days ? ` ${t('tt.ot.waitingSurcharges', { days: String(group.surcharge_days) })}` : ''}
            </p>
          </div>
          <button
            type="button"
            data-testid="time-overtime-create"
            disabled={!canEdit || busy !== null}
            title={!canEdit ? t('tt.ot.cantEdit') : undefined}
            onClick={() => void create(group.stop_id ?? null)}
            className="inline-flex items-center gap-2 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
          >
            {busy === (group.stop_id ?? 'project') && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {t('tt.ot.create')}
          </button>
          {!canEdit && (
            <span data-testid="time-overtime-blocked" className="text-xs text-text-secondary">
              {t('tt.ot.cantEdit')}
            </span>
          )}
        </div>
      ))}
      {data?.sheets.map((sheet) => (
        <div key={sheet.id} data-testid="time-overtime-sheet" className="rounded-md border border-border p-3">
          <div className="flex flex-wrap items-center gap-3">
            <div className="min-w-0 flex-1">
              <h3 className="text-sm font-medium text-text-primary">{sheet.title}</h3>
              <p className="text-xs text-text-secondary">
                {t(sheet.invoice_id ? 'tt.sh.status.invoiced' : sheet.status === 'approved' ? 'tt.sh.status.approved' : 'tt.sh.status.draft')}
                {' · '}
                {maskAmount(sheet.total)} {sheet.currency}
              </p>
            </div>
            <button
              type="button"
              data-testid="time-overtime-open"
              onClick={() => setOpenId(openId === sheet.id ? null : sheet.id)}
              className="rounded-md border border-border px-2.5 py-1 text-xs text-text-secondary hover:text-text-primary"
            >
              {openId === sheet.id ? t('tt.sh.close') : t('tt.sh.open')}
            </button>
          </div>
          {openId === sheet.id && (
            <SheetCard
              project={project}
              sheetId={sheet.id}
              canEdit={canEdit}
              canInvoice={canInvoice}
              onChanged={() => {
                setReload((n) => n + 1)
                onChanged()
              }}
              onGone={() => {
                setOpenId(null)
                setReload((n) => n + 1)
                onChanged()
              }}
            />
          )}
        </div>
      ))}
    </section>
  )
}

const DAY_KIND = {
  weekday: 'tt.sh.kind.weekday',
  saturday: 'tt.sh.kind.saturday',
  rest_day: 'tt.sh.kind.rest_day',
  holiday: 'tt.sh.kind.holiday',
} as const

/** What a line charges, when it is not overtime (then the hours column says it). */
const WHAT = { night: 'tt.sh.what.night', saturday: 'tt.sh.what.saturday', day: 'tt.sh.what.day' } as const

/** The price field a line is calculated from. */
const perOf = (kind: string) => (kind === 'day' ? 'day' : 'hour')

function SheetCard({
  project,
  sheetId,
  canEdit,
  canInvoice,
  onChanged,
  onGone,
}: {
  project: Project
  sheetId: string
  canEdit: boolean
  canInvoice: boolean
  onChanged: () => void
  onGone: () => void
}) {
  const t = useT()
  const base = `/projects/${project.id}/time/overtime/sheets/${sheetId}`
  const [sheet, setSheet] = React.useState<SheetDetail | null>(null)
  const [rates, setRates] = React.useState<Record<string, string>>({})
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [targets, setTargets] = React.useState<InvoiceTarget[] | null>(null)
  const [target, setTarget] = React.useState('')
  const [done, setDone] = React.useState<SheetInvoiced | null>(null)

  const load = React.useCallback(async () => {
    try {
      setSheet(await api.get<SheetDetail>(base))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('tt.sh.loadFailed'))
    }
  }, [base, t])

  React.useEffect(() => {
    void load()
  }, [load])

  const approved = sheet?.status === 'approved'
  const invoiced = !!sheet?.invoice_id
  React.useEffect(() => {
    if (!approved || invoiced || !canInvoice) return
    void (async () => {
      try {
        const list = await api.get<InvoiceTarget[]>(`${base}/invoices`)
        setTargets(list)
        setTarget((current) => current || list[0]?.id || '')
      } catch {
        setTargets([])
      }
    })()
  }, [approved, invoiced, canInvoice, base])

  const run = async (call: () => Promise<unknown>, fallback: string, after?: () => void) => {
    setBusy(true)
    setError(null)
    try {
      await call()
      after?.()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : fallback)
    } finally {
      setBusy(false)
    }
  }

  if (!sheet) {
    return error ? (
      <p role="alert" className="mt-3 text-sm text-danger">
        {error}
      </p>
    ) : (
      <p className="mt-3 flex items-center gap-2 text-sm text-text-secondary">
        <Loader2 className="h-4 w-4 animate-spin" /> {t('tt.loading')}
      </p>
    )
  }

  const draft = sheet.status === 'draft'
  const editable = draft && canEdit
  const rateOf = (key: string, current: string | null | undefined) => rates[key] ?? current ?? ''
  // One price field per person and unit: per hour, and per day for the Sunday and holiday surcharge.
  const prices = Array.from(new Map(sheet.lines.map((l) => [`${l.assignment_id}:${perOf(l.kind)}`, l])).entries())
  const people = Array.from(new Map(sheet.lines.map((l) => [l.assignment_id, l])).values())
  const missingPer = (per: 'hour' | 'day') =>
    Array.from(
      new Set(
        sheet.lines
          .filter((l) => l.included && perOf(l.kind) === per && !priceNumber(rateOf(`${l.assignment_id}:${per}`, l.hourly_rate)))
          .map((l) => l.person_name),
      ),
    )
  const missing = missingPer('hour')
  const missingDay = missingPer('day')
  const hasExtras = !!(sheet.rules.night_surcharge_percent || sheet.rules.saturday_surcharge_percent || sheet.rules.rest_day_rate_surcharge_percent)
  const nothingIncluded = sheet.lines.every((l) => !l.included)
  // Why Approve is dead, in a sentence (rule 17c).
  const approveBlocked = !canEdit
    ? t('tt.ot.cantEdit')
    : nothingIncluded
      ? t('tt.sh.nothingIncluded')
      : missing.length > 0
        ? t('tt.sh.priceMissing', { names: missing.join(', ') })
        : missingDay.length > 0
          ? t('tt.sh.dayPriceMissing', { names: missingDay.join(', ') })
          : null

  const saveRate = (assignmentId: string, per: 'hour' | 'day') => {
    const key = `${assignmentId}:${per}`
    const typed = rates[key]
    if (typed === undefined) return
    const price = typed.trim() === '' ? null : priceNumber(typed)
    if (typed.trim() !== '' && price === null) {
      setError(t('tt.sh.priceInvalid'))
      return
    }
    void run(
      async () => {
        setSheet(await api.put<SheetDetail>(`${base}/rate`, { assignment_id: assignmentId, hourly_rate: price, per }))
        setRates((prev) => {
          const next = { ...prev }
          delete next[key]
          return next
        })
      },
      t('tt.sh.failed'),
      onChanged,
    )
  }

  return (
    <div data-testid="time-sheet" className="mt-3 space-y-4">
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
      <p className="text-xs text-text-secondary">
        {t('tt.sh.basis', { name: sheet.rules.name, hours: String(Number(sheet.base_hours)), factor: String(Number(sheet.agreed_factor)) })}
      </p>
      {!sheet.rules.confirmed && <p className="text-xs text-status-warning">{t('tt.ot.unconfirmed')}</p>}

      <table className="w-full text-sm">
        <thead className="text-left text-xs text-text-secondary">
          <tr>
            <th className="w-8 py-1" />
            <th className="py-1 font-medium">{t('tt.sh.day')}</th>
            <th className="py-1 font-medium">{t('tt.ot.person')}</th>
            <th className="py-1 text-right font-medium">{t('tt.sh.worked')}</th>
            <th className="py-1 text-right font-medium">{t('tt.ot.hours')}</th>
            <th className="py-1 pl-3 font-medium">{t('tt.sh.surcharge')}</th>
          </tr>
        </thead>
        <tbody>
          {sheet.lines.map((l, index) => {
            // A day with two surcharges has two lines; the worked hours are the day's and show once.
            const previous = sheet.lines[index - 1]
            const sameDay = previous?.assignment_id === l.assignment_id && previous.work_date === l.work_date
            return (
              <tr key={l.id} data-testid="time-sheet-line" className={`align-top ${l.included ? '' : 'opacity-50'}`}>
                <td className="py-1.5">
                  <input
                    type="checkbox"
                    aria-label={t('tt.sh.include', { name: l.person_name, day: l.work_date })}
                    checked={l.included}
                    disabled={!editable || busy}
                    onChange={(event) =>
                      void run(
                        async () => setSheet(await api.put<SheetDetail>(`${base}/lines/${l.id}`, { included: event.target.checked })),
                        t('tt.sh.failed'),
                        onChanged,
                      )
                    }
                  />
                </td>
                <td className="py-1.5 tabular-nums">{l.work_date.slice(8)}.{l.work_date.slice(5, 7)}.</td>
                <td className="py-1.5">
                  <div className="text-text-primary">{l.person_name}</div>
                  {l.role_name && <div className="text-xs text-text-secondary">{l.role_name}</div>}
                </td>
                <td className="py-1.5 text-right tabular-nums">
                  {!sameDay && hm(l.worked_minutes)}
                  {!sameDay && l.over_limit && (
                    <div data-testid="time-sheet-limit" className="text-xs text-status-warning">
                      {t('tt.sh.overLimit', { max: String(sheet.rules.max_daily_minutes / 60) })}
                    </div>
                  )}
                </td>
                <td className="py-1.5 text-right tabular-nums">{l.kind === 'day' ? t('tt.sh.wholeDay') : hm(l.overtime_minutes)}</td>
                <td className="py-1.5 pl-3 text-xs">
                  +{pct(l.surcharge_percent)} %
                  {l.kind !== 'overtime' && <div className="text-text-primary">{t(WHAT[l.kind as keyof typeof WHAT] ?? WHAT.night)}</div>}
                  <div className="text-text-secondary">{t(DAY_KIND[l.day_kind as keyof typeof DAY_KIND] ?? DAY_KIND.weekday)}</div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>

      <div>
        <h4 className="text-xs font-semibold text-text-primary">{t('tt.sh.prices')}</h4>
        <ul className="mt-1 space-y-2">
          {prices.map(([key, p]) => {
            const per = perOf(p.kind)
            const label = t(per === 'day' ? 'tt.sh.dayPrice' : 'tt.ot.rate')
            return (
              <li key={key} className="flex flex-wrap items-center gap-2 text-sm">
                <span className="w-44 truncate text-text-primary">{p.person_name}</span>
                <input
                  aria-label={`${label} ${p.person_name}`}
                  data-testid={per === 'day' ? 'time-sheet-day-rate' : 'time-sheet-rate'}
                  inputMode="decimal"
                  disabled={!editable || busy}
                  value={rateOf(key, p.hourly_rate)}
                  onChange={(event) => setRates((prev) => ({ ...prev, [key]: event.target.value }))}
                  onBlur={() => saveRate(p.assignment_id, per)}
                  className={`${BOX} w-24 text-right`}
                />
                <span className="text-xs text-text-tertiary">
                  {per === 'day'
                    ? p.rate_source === 'day'
                      ? t('tt.sh.dayFromDay')
                      : p.rate_source === 'hour'
                        ? t('tt.sh.dayFromHour', { hours: String(Number(sheet.base_hours)) })
                        : t('tt.sh.dayTyped')
                    : p.rate_source === 'hour'
                      ? t('tt.ot.rateHour')
                      : p.rate_source === 'day'
                        ? t('tt.sh.rateDay', { hours: String(Number(sheet.base_hours)) })
                        : t('tt.ot.rateNone')}
                </span>
              </li>
            )
          })}
        </ul>
        {hasExtras && (
          <fieldset disabled={!editable || busy} className="mt-3 space-y-1">
            <legend className="text-xs font-semibold text-text-primary">{t('tt.sh.short')}</legend>
            <p className="text-xs text-text-secondary">{t('tt.sh.shortHelp')}</p>
            {people.map((p) => (
              <label key={p.assignment_id} className="flex items-center gap-2 text-sm text-text-primary">
                <input
                  type="checkbox"
                  data-testid="time-sheet-short"
                  checked={p.exception}
                  onChange={(event) =>
                    void run(
                      async () =>
                        setSheet(
                          await api.put<SheetDetail>(`${base}/exception`, {
                            assignment_id: p.assignment_id,
                            short_engagement: event.target.checked,
                          }),
                        ),
                      t('tt.sh.failed'),
                      onChanged,
                    )
                  }
                />
                {p.person_name}
              </label>
            ))}
          </fieldset>
        )}
      </div>

      <div>
        <h4 className="text-xs font-semibold text-text-primary">{t('tt.sh.charges')}</h4>
        <table className="mt-1 w-full text-sm">
          <tbody>
            {sheet.charges.map((c) => (
              <tr key={`${c.assignment_id}-${c.kind}-${c.surcharge_percent}`} data-testid="time-sheet-charge">
                <td className="py-1">
                  {c.person_name}
                  {c.kind !== 'overtime' && <span className="text-text-secondary"> · {t(WHAT[c.kind as keyof typeof WHAT] ?? WHAT.night)}</span>}
                </td>
                <td className="py-1 text-right tabular-nums">
                  {c.kind === 'day' ? t('tt.sh.days', { count: Number(c.quantity) }) : hm(c.minutes)}
                </td>
                <td className="py-1 text-right tabular-nums">
                  × {maskAmount(c.unit_price)} (+{pct(c.surcharge_percent)} %)
                </td>
                <td className="py-1 text-right tabular-nums">{maskAmount(c.amount)}</td>
              </tr>
            ))}
            <tr className="border-t border-border font-medium">
              <td className="py-1" colSpan={3}>
                {t('tt.sh.totalLabel')}
              </td>
              <td data-testid="time-sheet-total" className="py-1 text-right tabular-nums">
                {maskAmount(sheet.total)} {sheet.currency}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        {draft && (
          <>
            <button
              type="button"
              data-testid="time-sheet-approve"
              disabled={busy || !!approveBlocked}
              title={approveBlocked ?? undefined}
              onClick={() => void run(async () => setSheet(await api.post<SheetDetail>(`${base}/approve`, {})), t('tt.sh.failed'), onChanged)}
              className="inline-flex items-center gap-2 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
            >
              {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {t('tt.sh.approve')}
            </button>
            <button
              type="button"
              data-testid="time-sheet-discard"
              disabled={busy || !canEdit}
              title={!canEdit ? t('tt.ot.cantEdit') : undefined}
              onClick={() => void run(async () => api.post(`${base}/discard`, {}), t('tt.sh.failed'), onGone)}
              className="rounded-md border border-border px-3 py-1.5 text-sm text-text-secondary hover:text-text-primary disabled:opacity-50"
            >
              {t('tt.sh.discard')}
            </button>
            {approveBlocked && (
              <span data-testid="time-sheet-blocked" className="text-xs text-text-secondary">
                {approveBlocked}
              </span>
            )}
          </>
        )}
        {approved && (
          <button
            type="button"
            data-testid="time-sheet-pdf"
            disabled={busy}
            onClick={() => void run(async () => saveBlob(await api.download(`${base}/pdf`), 'overtime-sheet.pdf'), t('tt.sh.pdfFailed'))}
            className="rounded-md border border-border px-3 py-1.5 text-sm text-text-secondary hover:text-text-primary disabled:opacity-50"
          >
            {t('tt.sh.pdf')}
          </button>
        )}
        {approved && !invoiced && (
          <button
            type="button"
            data-testid="time-sheet-reopen"
            disabled={busy || !canEdit}
            title={!canEdit ? t('tt.ot.cantEdit') : undefined}
            onClick={() => void run(async () => setSheet(await api.post<SheetDetail>(`${base}/reopen`, {})), t('tt.sh.failed'), onChanged)}
            className="rounded-md border border-border px-3 py-1.5 text-sm text-text-secondary hover:text-text-primary disabled:opacity-50"
          >
            {t('tt.sh.reopen')}
          </button>
        )}
      </div>

      {approved && !invoiced && (
        <div data-testid="time-sheet-invoice" className="space-y-2 rounded-md border border-border p-3">
          <h4 className="text-sm font-medium text-text-primary">{t('tt.sh.invoiceTitle')}</h4>
          {!canInvoice ? (
            <p className="text-xs text-text-secondary">{t('tt.sh.cantInvoice')}</p>
          ) : targets === null ? (
            <p className="text-xs text-text-secondary">{t('tt.loading')}</p>
          ) : targets.length === 0 ? (
            <p data-testid="time-sheet-no-invoice" className="text-xs text-text-secondary">
              {t('tt.sh.noInvoice')}
            </p>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <select
                data-testid="time-sheet-target"
                aria-label={t('tt.sh.invoiceTitle')}
                value={target}
                onChange={(event) => setTarget(event.target.value)}
                className={BOX}
              >
                {targets.map((x) => (
                  <option key={x.id} value={x.id}>
                    {(x.title ?? x.id.slice(0, 8)) + (x.plan_final ? ` ${t('tt.sh.planFinal')}` : '')}
                  </option>
                ))}
              </select>
              <button
                type="button"
                data-testid="time-sheet-add"
                disabled={busy || !target}
                title={!target ? t('tt.sh.pickInvoice') : undefined}
                onClick={() =>
                  void run(
                    async () => {
                      const result = await api.post<SheetInvoiced>(`${base}/invoice`, { invoice_id: target })
                      setDone(result)
                      setSheet(result.sheet)
                    },
                    t('tt.sh.failed'),
                    onChanged,
                  )
                }
                className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
              >
                {t('tt.sh.add')}
              </button>
            </div>
          )}
        </div>
      )}
      {invoiced && (
        <p data-testid="time-sheet-invoiced" role="status" className="text-sm text-status-success">
          {t('tt.sh.added')}{' '}
          <Link href={`/invoices/${sheet.invoice_id}`} className="text-accent hover:underline">
            {done ? t('tt.sh.openInvoice') : (sheet.invoice_title ?? t('tt.sh.openInvoice'))}
          </Link>
        </p>
      )}
    </div>
  )
}
