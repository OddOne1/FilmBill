'use client'

import * as React from 'react'
import useSWR from 'swr'
import { ChevronLeft, ChevronRight, Plus } from 'lucide-react'
import { api } from '@/lib/api'
import { formatAmount, formatMoney, isNegativeAmount } from '@/lib/money'
import { useUrlParam } from '@/lib/use-url-state'
import { cn } from '@/lib/utils'
import { usePermissions } from '@/hooks/use-permissions'
import { useCompanyStore } from '@/stores/company-store'
import { Button } from '@/components/ui/button'
import { fieldClass } from '@/components/design/fields'
import { FinanceTabs } from '@/components/finance/finance-tabs'
import { CellDialog, EntryDialog, SettingsDialog } from '@/components/finance/year-plan-dialogs'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { YearPlan, YearPlanCell, YearPlanEntry, YearPlanRow } from '@/types'

/** What the automatic rows are called; a typed row has its own name. */
const ROW_LABEL: Record<Exclude<YearPlanRow['kind'], 'entry'>, MessageKey> = {
  invoices: 'yearPlan.row.invoices',
  accepted_quotes: 'yearPlan.row.accepted',
  billing: 'yearPlan.row.billing',
  sent_quotes: 'yearPlan.row.sent',
  project_costs: 'yearPlan.row.projects',
}

const FREQUENCY_LABEL: Record<YearPlanEntry['frequency'], MessageKey> = {
  once: 'yearPlan.freq.once',
  monthly: 'yearPlan.freq.monthly',
  quarterly: 'yearPlan.freq.quarterly',
  yearly: 'yearPlan.freq.yearly',
  salary14: 'yearPlan.freq.salary14',
}

type Basis = 'net' | 'gross'

export function monthName(month: number, locale: string, width: 'short' | 'long' = 'short'): string {
  return new Intl.DateTimeFormat(locale, { month: width, timeZone: 'UTC' }).format(new Date(Date.UTC(2000, month - 1, 1)))
}

export function YearPlanView() {
  const t = useT()
  const { can, loaded } = usePermissions()
  if (loaded && !can('yearplan.manage')) {
    return (
      <div className="p-4 md:p-8">
        <FinanceTabs current="year-plan" />
        <h1 className="text-lg font-semibold text-text-primary">{t('yearPlan.title')}</h1>
        <p className="mt-2 text-sm text-text-secondary">{t('yearPlan.noAccess')}</p>
      </div>
    )
  }
  return <YearPlanBody />
}

function YearPlanBody() {
  const t = useT()
  const locale = useIntlLocale()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const thisYear = new Date().getFullYear()
  const [yearText, setYear] = useUrlParam<string>('year', String(thisYear))
  const year = /^\d{4}$/.test(yearText) ? Number(yearText) : thisYear
  const [currency, setCurrency] = useUrlParam<string>('currency', '')
  const [taxes, setTaxes] = useUrlParam<'0' | '1'>('tax', '0', { allowed: ['0', '1'] })
  const basis: Basis = taxes === '1' ? 'gross' : 'net'

  const [editing, setEditing] = React.useState<{ row: string; month: number } | null>(null)
  const [entry, setEntry] = React.useState<YearPlanEntry | 'in' | 'out' | null>(null)
  const [settings, setSettings] = React.useState(false)
  const [failed, setFailed] = React.useState(false)

  const query = new URLSearchParams({ year: String(year), ...(currency ? { currency } : {}) })
  const { data, error, mutate } = useSWR<YearPlan>(
    companyId ? ['/year-plan', companyId, query.toString()] : null,
    () => api.get<YearPlan>(`/year-plan?${query.toString()}`),
  )

  const rowName = (row: YearPlanRow) => (row.kind === 'entry' ? row.label : t(ROW_LABEL[row.kind]))

  async function countSent(include: boolean) {
    if (!data) return
    setFailed(false)
    try {
      await api.put('/year-plan/settings', {
        year: data.year,
        currency: data.currency,
        starting_balance: data.starting_balance,
        include_sent_quotes: include,
        project_tax_rate: data.project_tax_rate ?? null,
      })
      await mutate()
    } catch {
      setFailed(true)
    }
  }

  const openRow = data?.rows.find((r) => r.key === editing?.row)
  const openCell = openRow?.cells.find((c) => c.month === editing?.month)

  return (
    <div className="space-y-4 p-4 md:p-8">
      <FinanceTabs current="year-plan" />
      <div>
        <h1 className="text-lg font-semibold text-text-primary">{t('yearPlan.title')}</h1>
        <p className="text-sm text-text-secondary">{t('yearPlan.intro')}</p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-1">
          <Button variant="secondary" size="sm" aria-label={t('yearPlan.previousYear')} onClick={() => setYear(String(year - 1))}>
            <ChevronLeft className="h-4 w-4" />
          </Button>
          <span className="w-14 text-center text-sm font-semibold tabular-nums text-text-primary" data-testid="year-plan-year">
            {year}
          </span>
          <Button variant="secondary" size="sm" aria-label={t('yearPlan.nextYear')} onClick={() => setYear(String(year + 1))}>
            <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
        {data && data.currencies.length > 1 && (
          <label className="flex items-center gap-2 text-sm text-text-primary">
            {t('finance.currency')}
            <select className={cn(fieldClass, 'w-auto')} value={data.currency} onChange={(e) => setCurrency(e.target.value)}>
              {data.currencies.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="flex items-center gap-2 text-sm text-text-primary">
          <input type="checkbox" checked={basis === 'gross'} onChange={(e) => setTaxes(e.target.checked ? '1' : '0')} />
          {t('yearPlan.withTaxes')}
        </label>
        {data && (
          <label className="flex items-center gap-2 text-sm text-text-primary">
            <input type="checkbox" checked={data.include_sent_quotes} onChange={(e) => void countSent(e.target.checked)} />
            {t('yearPlan.countSent', {
              amount: formatMoney(basis === 'gross' ? data.sent_gross : data.sent_net, data.currency, locale),
            })}
          </label>
        )}
        <div className="flex flex-wrap gap-2 md:ml-auto">
          <Button size="sm" variant="secondary" onClick={() => setEntry('out')} disabled={!data} title={data ? undefined : t('yearPlan.loading')}>
            <Plus className="h-3.5 w-3.5" />
            {t('yearPlan.addCost')}
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setEntry('in')} disabled={!data} title={data ? undefined : t('yearPlan.loading')}>
            <Plus className="h-3.5 w-3.5" />
            {t('yearPlan.addIncome')}
          </Button>
        </div>
      </div>

      {data && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-text-secondary">
          <span data-testid="year-plan-start">
            {t('yearPlan.startingBalance', { amount: formatMoney(data.starting_balance, data.currency, locale) })}
          </span>
          {data.project_tax_rate != null && basis === 'gross' && (
            <span>{t('yearPlan.projectRate', { rate: data.project_tax_rate })}</span>
          )}
          <button type="button" className="text-accent hover:underline" onClick={() => setSettings(true)}>
            {t('yearPlan.changeSettings')}
          </button>
        </div>
      )}

      {basis === 'gross' && (
        <p role="status" className="rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-sm text-text-primary">
          {data?.project_tax_rate != null ? t('yearPlan.taxNote') : t('yearPlan.taxNoteNoRate')}
        </p>
      )}

      {(error || failed) && (
        <div role="alert" className="space-y-2">
          <p className="text-sm text-text-secondary">{t(failed ? 'yearPlan.saveFailed' : 'yearPlan.failed')}</p>
          {error && (
            <button type="button" onClick={() => mutate()} className="text-xs text-accent hover:underline">
              {t('dashboard.retry')}
            </button>
          )}
        </div>
      )}
      {!data && !error && <p className="text-sm text-text-tertiary">{t('yearPlan.loading')}</p>}

      {data && (
        <>
          <Grid data={data} basis={basis} locale={locale} rowName={rowName} onCell={(row, month) => setEditing({ row, month })} onEntry={setEntry} />
          <p className="text-xs text-text-tertiary">{t('yearPlan.rules', { currency: data.currency })}</p>
          {data.entries.length > 0 && <TypedRows data={data} locale={locale} onEntry={setEntry} />}
        </>
      )}

      {data && openRow && openCell && (
        <CellDialog
          key={`${openRow.key}-${openCell.month}-${data.year}`}
          plan={data}
          row={openRow}
          cell={openCell}
          name={rowName(openRow)}
          basis={basis}
          onEditRow={() => {
            const found = data.entries.find((e) => e.id === openRow.entry_id)
            setEditing(null)
            if (found) setEntry(found)
          }}
          onClose={() => setEditing(null)}
          onSaved={() => mutate()}
        />
      )}
      {data && entry && (
        <EntryDialog
          key={typeof entry === 'string' ? entry : entry.id}
          plan={data}
          entry={typeof entry === 'string' ? null : entry}
          direction={typeof entry === 'string' ? entry : entry.direction}
          onClose={() => setEntry(null)}
          onSaved={() => mutate()}
        />
      )}
      {data && settings && <SettingsDialog plan={data} onClose={() => setSettings(false)} onSaved={() => mutate()} />}
    </div>
  )
}

const HEAD = 'px-1.5 2xl:px-2 py-1.5 text-right font-medium whitespace-nowrap'
const NAME = 'sticky left-0 z-10 min-w-[10rem] max-w-[16rem] border-r border-border px-2 py-1.5 text-left'
const NUM = 'px-1.5 2xl:px-2 py-1.5 text-right tabular-nums whitespace-nowrap'

function Grid({
  data,
  basis,
  locale,
  rowName,
  onCell,
  onEntry,
}: {
  data: YearPlan
  basis: Basis
  locale: string
  rowName: (row: YearPlanRow) => string
  onCell: (row: string, month: number) => void
  onEntry: (entry: YearPlanEntry) => void
}) {
  const t = useT()
  const months = Array.from({ length: 12 }, (_, i) => i + 1)
  const current = (month: number) => month === data.current_month && 'bg-accent/10'
  const show = (value: string) => formatAmount(value, locale)

  const figures = (values: string[], total: string | null, strong = false) => (
    <>
      {values.map((value, i) => (
        <td key={i} className={cn(NUM, current(i + 1), strong && 'font-semibold', isNegativeAmount(value) && 'text-status-error')}>
          {show(value)}
        </td>
      ))}
      <td className={cn(NUM, 'border-l border-border font-semibold', total != null && isNegativeAmount(total) && 'text-status-error')}>
        {total == null ? '' : show(total)}
      </td>
    </>
  )

  const section = (direction: 'in' | 'out') => {
    const totals = direction === 'in' ? data.total_in : data.total_out
    return (
      <tbody>
        <tr className="border-b border-border bg-bg-secondary">
          <th scope="colgroup" colSpan={14} className="px-2 py-1 text-left text-xs font-semibold uppercase text-text-secondary">
            <span className="sticky left-2">{t(direction === 'in' ? 'yearPlan.moneyIn' : 'yearPlan.moneyOut')}</span>
          </th>
        </tr>
        {data.rows
          .filter((row) => row.direction === direction)
          .map((row) => {
            const typed = data.entries.find((e) => e.id === row.entry_id)
            return (
              <tr key={row.key} className="border-b border-border" data-testid={`year-row-${row.key}`}>
                <th scope="row" className={cn(NAME, 'bg-bg-primary font-normal text-text-primary')}>
                  {typed ? (
                    <button type="button" className="text-left hover:text-accent" onClick={() => onEntry(typed)}>
                      {typed.label}
                      <span className="ml-2 text-xs text-text-tertiary">{t(FREQUENCY_LABEL[typed.frequency])}</span>
                    </button>
                  ) : (
                    <>
                      {rowName(row)}
                      <span className="ml-2 text-xs text-text-tertiary">{t('yearPlan.auto')}</span>
                    </>
                  )}
                </th>
                {row.cells.map((cell) => (
                  <Figure
                    key={cell.month}
                    cell={cell}
                    value={basis === 'gross' ? cell.gross : cell.net}
                    label={`${rowName(row)}, ${monthName(cell.month, locale, 'long')}`}
                    locale={locale}
                    highlight={cell.month === data.current_month}
                    onClick={() => onCell(row.key, cell.month)}
                  />
                ))}
                <td className={cn(NUM, 'border-l border-border font-semibold')}>
                  {show(basis === 'gross' ? row.total_gross : row.total_net)}
                </td>
              </tr>
            )
          })}
        <tr className="border-b-2 border-border font-semibold">
          <th scope="row" className={cn(NAME, 'bg-bg-primary')}>
            {t(direction === 'in' ? 'yearPlan.totalIn' : 'yearPlan.totalOut')}
          </th>
          {figures(basis === 'gross' ? totals.gross : totals.net, basis === 'gross' ? totals.total_gross : totals.total_net, true)}
        </tr>
      </tbody>
    )
  }

  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <table className="w-full text-xs max-md:!table max-md:!max-w-none max-md:!overflow-visible 2xl:text-sm" data-testid="year-plan-table">
        <thead>
          <tr className="border-b border-border text-xs text-text-secondary">
            <th scope="col" className={cn(NAME, 'bg-bg-primary')}>
              <span className="sr-only">{t('yearPlan.row')}</span>
            </th>
            {months.map((month) => (
              <th key={month} scope="col" className={cn(HEAD, current(month))} aria-current={month === data.current_month ? 'date' : undefined}>
                {monthName(month, locale)}
              </th>
            ))}
            <th scope="col" className={cn(HEAD, 'border-l border-border')}>
              {t('yearPlan.year')}
            </th>
          </tr>
        </thead>
        {section('in')}
        {section('out')}
        <tbody>
          <tr className="border-b border-border">
            <th scope="row" className={cn(NAME, 'bg-bg-primary')}>
              {t('yearPlan.result')}
            </th>
            {figures(basis === 'gross' ? data.result.gross : data.result.net, basis === 'gross' ? data.result.total_gross : data.result.total_net)}
          </tr>
          <tr className="bg-bg-secondary" data-testid="year-plan-balance">
            <th scope="row" className={cn(NAME, 'bg-bg-secondary font-semibold')}>
              {t('yearPlan.balance')}
            </th>
            {figures(basis === 'gross' ? data.balance.gross : data.balance.net, null, true)}
          </tr>
        </tbody>
      </table>
    </div>
  )
}

/** One month of one row: empty when nothing, a button either way, so a figure
 *  can be typed into an empty month too. */
function Figure({
  cell,
  value,
  label,
  locale,
  highlight,
  onClick,
}: {
  cell: YearPlanCell
  value: string
  label: string
  locale: string
  highlight: boolean
  onClick: () => void
}) {
  const t = useT()
  const empty = !cell.edited && cell.items.length === 0
  return (
    <td className={cn('p-0 text-right tabular-nums whitespace-nowrap', highlight && 'bg-accent/10')}>
      <button
        type="button"
        aria-label={cell.edited ? t('yearPlan.editedCell', { name: label }) : label}
        onClick={onClick}
        className={cn('block h-full min-h-[2rem] w-full px-1.5 py-1.5 2xl:px-2 text-right hover:bg-bg-hover', isNegativeAmount(value) && 'text-status-error')}
      >
        {cell.edited && <span aria-hidden="true" className="mr-1 text-accent">•</span>}
        {empty ? '' : formatAmount(value, locale)}
      </button>
    </td>
  )
}

/** Every typed row, also those with nothing in the shown year, so one that
 *  ended or has not started can still be changed or removed. */
function TypedRows({ data, locale, onEntry }: { data: YearPlan; locale: string; onEntry: (entry: YearPlanEntry) => void }) {
  const t = useT()
  return (
    <section aria-labelledby="year-plan-typed" className="max-w-3xl">
      <h2 id="year-plan-typed" className="text-sm font-semibold text-text-primary">
        {t('yearPlan.typedRows')}
      </h2>
      <ul className="mt-1 divide-y divide-border text-sm">
        {data.entries.map((entry) => (
          <li key={entry.id} className="flex flex-wrap items-baseline gap-x-3 py-1.5">
            <button type="button" className="min-w-0 flex-1 truncate text-left hover:text-accent" onClick={() => onEntry(entry)}>
              {entry.label}
            </button>
            <span className="text-xs text-text-tertiary">
              {t(entry.direction === 'in' ? 'yearPlan.moneyIn' : 'yearPlan.moneyOut')} · {t(FREQUENCY_LABEL[entry.frequency])}
            </span>
            <span className="tabular-nums">{formatMoney(entry.amount, entry.currency, locale)}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
