'use client'

import * as React from 'react'
import Link from 'next/link'
import useSWR from 'swr'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { api } from '@/lib/api'
import { formatMoney, formatPercent, isNegativeAmount, NO_VALUE } from '@/lib/money'
import { PERIODS, rangeOf, type Period } from '@/lib/finance-period'
import { useUrlParam } from '@/lib/use-url-state'
import { cn } from '@/lib/utils'
import { usePermissions } from '@/hooks/use-permissions'
import { useCompanyStore } from '@/stores/company-store'
import { fieldClass } from '@/components/design/fields'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { FinanceDetail, FinanceDetailRow, FinanceOverview, FinanceRow, FinanceTab, ProjectPage } from '@/types'

const TABS: readonly FinanceTab[] = ['categories', 'items', 'people', 'customers', 'projects']
const TAB_LABEL: Record<FinanceTab, MessageKey> = {
  categories: 'finance.tab.categories',
  items: 'finance.tab.items',
  people: 'finance.tab.people',
  customers: 'finance.tab.customers',
  projects: 'finance.tab.projects',
}
const PERIOD_LABEL: Record<Period, MessageKey> = {
  year: 'finance.period.year',
  'last-year': 'finance.period.lastYear',
  quarter: 'finance.period.quarter',
  month: 'finance.period.month',
  all: 'finance.period.all',
  custom: 'finance.period.custom',
}
const SOURCE_LABEL: Record<FinanceDetailRow['source'], MessageKey> = {
  invoice: 'finance.source.invoice',
  credit_note: 'finance.source.creditNote',
  quote: 'finance.source.quote',
  cost: 'finance.source.cost',
  planned: 'finance.source.planned',
}

/** Where the document behind a detail line opens. A cost entry opens its project. */
function sourceHref(row: FinanceDetailRow): string | null {
  if (row.source === 'invoice') return `/invoices/${row.source_id}`
  if (row.source === 'credit_note') return `/credit-notes/${row.source_id}`
  if (row.source === 'quote') return `/quotes/${row.source_id}`
  return row.project_id ? `/projects/${row.project_id}` : null // cost and planned crew open the project
}

function query(params: Record<string, string | null | undefined>): string {
  const out = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) if (value) out.set(key, value)
  const text = out.toString()
  return text ? `?${text}` : ''
}

export function FinanceView() {
  const t = useT()
  const { can, loaded } = usePermissions()
  if (loaded && !can('reports.view') && !can('finance.view')) {
    return (
      <div className="p-4 md:p-8">
        <h1 className="text-lg font-semibold text-text-primary">{t('finance.title')}</h1>
        <p className="mt-2 text-sm text-text-secondary">{t('finance.noAccess')}</p>
      </div>
    )
  }
  return <FinanceBody />
}

function FinanceBody() {
  const t = useT()
  const locale = useIntlLocale()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const [tab, setTab] = useUrlParam<FinanceTab>('tab', 'categories', { allowed: TABS })
  const [period, setPeriod] = useUrlParam<Period>('period', 'year', { allowed: PERIODS })
  const [customFrom, setCustomFrom] = useUrlParam<string>('from', '', { mode: 'replace' })
  const [customTo, setCustomTo] = useUrlParam<string>('to', '', { mode: 'replace' })
  const [project, setProject] = useUrlParam<string>('project', '')
  const [currency, setCurrency] = useUrlParam<string>('currency', '')
  const [quotes, setQuotes] = useUrlParam<'0' | '1'>('quotes', '0', { allowed: ['0', '1'] })
  const [open, setOpen] = React.useState<string | null>(null)

  const range = React.useMemo(
    () => rangeOf(period, new Date(), { from: customFrom, to: customTo }),
    [period, customFrom, customTo],
  )
  const filters = {
    from: range.from,
    to: range.to,
    currency: currency || null,
    project_id: project || null,
    quotes: quotes === '1' ? 'true' : null,
  }
  const { data, error, mutate } = useSWR<FinanceOverview>(
    companyId ? ['/finance', companyId, tab, JSON.stringify(filters)] : null,
    () => api.get<FinanceOverview>(`/finance${query({ tab, ...filters })}`),
  )
  const projects = useSWR<ProjectPage>(companyId ? ['/projects?limit=200', companyId] : null, ([path]: [string]) =>
    api.get<ProjectPage>(path),
  )

  const showQuotes = quotes === '1'
  const showDays = tab === 'people'
  const showPlanned = data?.planned != null
  const periodBackwards = Boolean(range.from && range.to && range.from > range.to)

  return (
    <div className="max-w-6xl space-y-4 p-4 md:p-8">
      <div>
        <h1 className="text-lg font-semibold text-text-primary">{t('finance.title')}</h1>
        <p className="text-sm text-text-secondary">{t('finance.intro')}</p>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-xs text-text-secondary">
          {t('finance.period')}
          <select className={cn(fieldClass, 'w-auto min-w-[9rem]')} value={period} onChange={(e) => setPeriod(e.target.value as Period)}>
            {PERIODS.map((p) => (
              <option key={p} value={p}>
                {t(PERIOD_LABEL[p])}
              </option>
            ))}
          </select>
        </label>
        {period === 'custom' && (
          <>
            <label className="flex flex-col gap-1 text-xs text-text-secondary">
              {t('finance.from')}
              <input type="date" className={fieldClass} value={customFrom} onChange={(e) => setCustomFrom(e.target.value)} />
            </label>
            <label className="flex flex-col gap-1 text-xs text-text-secondary">
              {t('finance.to')}
              <input type="date" className={fieldClass} value={customTo} onChange={(e) => setCustomTo(e.target.value)} />
            </label>
          </>
        )}
        {!data?.limited && (
        <label className="flex flex-col gap-1 text-xs text-text-secondary">
          {t('finance.project')}
          <select className={cn(fieldClass, 'w-auto min-w-[10rem] max-w-[16rem]')} value={project} onChange={(e) => setProject(e.target.value)}>
            <option value="">{t('finance.allProjects')}</option>
            {(projects.data?.projects ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        )}
        {data && data.currencies.length > 1 && (
          <label className="flex flex-col gap-1 text-xs text-text-secondary">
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
        <label className="flex items-center gap-2 pb-1.5 text-sm text-text-primary">
          <input type="checkbox" checked={showQuotes} onChange={(e) => setQuotes(e.target.checked ? '1' : '0')} />
          {t('finance.includeQuotes')}
        </label>
      </div>
      {periodBackwards && (
        <p role="alert" className="text-sm text-status-error">
          {t('finance.periodBackwards')}
        </p>
      )}

      {error && !periodBackwards && (
        <div role="alert" className="space-y-2">
          <p className="text-sm text-text-secondary">{t('finance.failed')}</p>
          <button type="button" onClick={() => mutate()} className="text-xs text-accent hover:underline">
            {t('dashboard.retry')}
          </button>
        </div>
      )}

      {data && !periodBackwards && (
        <>
          {data.limited && <p className="text-sm text-text-secondary">{t('finance.limited')}</p>}
          <dl className={cn('grid gap-3', showQuotes || showPlanned ? 'sm:grid-cols-4' : 'sm:grid-cols-3')} data-testid="finance-totals">
            <Total label={t('finance.revenue')} value={formatMoney(data.revenue, data.currency, locale)} />
            <Total label={t('finance.cost')} value={formatMoney(data.cost, data.currency, locale)} />
            <Total
              label={t('finance.margin')}
              value={formatMoney(data.margin, data.currency, locale)}
              negative={isNegativeAmount(data.margin)}
              note={data.margin_percent != null ? formatPercent(data.margin_percent, locale) : undefined}
            />
            {showQuotes && <Total label={t('finance.quoted')} value={formatMoney(data.quoted, data.currency, locale)} />}
            {showPlanned && <Total label={t('finance.planned')} value={formatMoney(data.planned, data.currency, locale)} />}
          </dl>
          {data.partly_paid && (
            <p role="status" data-testid="finance-partly-paid" className="rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-sm text-text-primary">
              {t('finance.partlyPaid', {
                count: data.partly_paid.count,
                received: formatMoney(data.partly_paid.received, data.currency, locale),
                open: formatMoney(data.partly_paid.open, data.currency, locale),
              })}
            </p>
          )}
          {data.truncated && <p className="text-xs text-text-tertiary">{t('finance.truncated')}</p>}
          {data.unavailable > 0 && <p className="text-xs text-text-tertiary">{t('finance.unavailable', { count: data.unavailable })}</p>}
        </>
      )}

      <div role="tablist" aria-label={t('finance.tabs')} className="flex flex-wrap gap-1 border-b border-border">
        {TABS.map((key) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            onClick={() => {
              setOpen(null)
              setTab(key)
            }}
            className={cn(
              '-mb-px border-b-2 px-3 py-1.5 text-sm',
              tab === key ? 'border-accent text-text-primary' : 'border-transparent text-text-secondary hover:text-text-primary',
            )}
          >
            {t(TAB_LABEL[key])}
          </button>
        ))}
      </div>

      {!data && !error && !periodBackwards && <p className="text-sm text-text-tertiary">{t('finance.loading')}</p>}
      {data && !periodBackwards && (
        <>
          {data.rows.length === 0 ? (
            <p className="text-sm text-text-secondary">{t('finance.empty')}</p>
          ) : (
            <table className="w-full text-sm" data-testid="finance-table">
              <thead>
                <tr className="border-b border-border text-left text-xs text-text-secondary">
                  <th className="py-1.5 pr-2 font-medium">{t(TAB_LABEL[tab])}</th>
                  <th className="px-2 text-right font-medium">{t('finance.revenue')}</th>
                  <th className="px-2 text-right font-medium">{t('finance.cost')}</th>
                  <th className="px-2 text-right font-medium">{t('finance.margin')}</th>
                  <th className="px-2 text-right font-medium">{t('finance.marginPercent')}</th>
                  {showPlanned && <th className="px-2 text-right font-medium">{t('finance.plannedColumn')}</th>}
                  {showQuotes && <th className="px-2 text-right font-medium">{t('finance.quotedOpen')}</th>}
                  {showDays && <th className="pl-2 text-right font-medium">{t('finance.days')}</th>}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row) => (
                  <Line
                    key={row.key}
                    row={row}
                    tab={tab}
                    currency={data.currency}
                    locale={locale}
                    showQuotes={showQuotes}
                    showPlanned={showPlanned}
                    showDays={showDays}
                    open={open === row.key}
                    onToggle={() => setOpen(open === row.key ? null : row.key)}
                    filters={filters}
                    columns={5 + (showQuotes ? 1 : 0) + (showPlanned ? 1 : 0) + (showDays ? 1 : 0)}
                  />
                ))}
              </tbody>
            </table>
          )}
          <p className="text-xs text-text-tertiary">{t('finance.rules')}</p>
        </>
      )}
    </div>
  )
}

function Total({ label, value, note, negative }: { label: string; value: string; note?: string; negative?: boolean }) {
  return (
    <div className="rounded-md border border-border p-3">
      <dt className="text-xs text-text-secondary">{label}</dt>
      <dd className={cn('text-lg font-semibold tabular-nums', negative ? 'text-status-error' : 'text-text-primary')}>
        {value}
        {note && <span className="ml-2 text-xs font-normal text-text-tertiary">{note}</span>}
      </dd>
    </div>
  )
}

function Line({
  row,
  tab,
  currency,
  locale,
  showQuotes,
  showPlanned,
  showDays,
  open,
  onToggle,
  filters,
  columns,
}: {
  row: FinanceRow
  tab: FinanceTab
  currency: string
  locale: string
  showQuotes: boolean
  showPlanned: boolean
  showDays: boolean
  open: boolean
  onToggle: () => void
  filters: Record<string, string | null>
  columns: number
}) {
  const t = useT()
  const Chevron = open ? ChevronDown : ChevronRight
  const num = 'px-2 py-1.5 text-right tabular-nums'
  return (
    <>
      <tr className="border-b border-border">
        <td className="py-1.5 pr-2" style={{ paddingLeft: `${row.depth * 1.25}rem` }}>
          <button
            type="button"
            aria-expanded={open}
            onClick={onToggle}
            className={cn('flex items-center gap-1 text-left hover:text-accent', row.special && 'italic text-text-secondary')}
          >
            <Chevron className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>{row.label}</span>
            {row.not_a_contact && <span className="text-xs text-text-tertiary">{t('finance.notAContact')}</span>}
          </button>
        </td>
        <td className={num}>{tab === 'people' ? NO_VALUE : formatMoney(row.revenue, currency, locale)}</td>
        <td className={num}>{formatMoney(row.cost, currency, locale)}</td>
        <td className={cn(num, isNegativeAmount(row.margin) && 'text-status-error')}>
          {tab === 'people' ? NO_VALUE : formatMoney(row.margin, currency, locale)}
        </td>
        <td className={num}>{formatPercent(row.margin_percent, locale)}</td>
        {showPlanned && <td className={num}>{formatMoney(row.planned, currency, locale)}</td>}
        {showQuotes && <td className={num}>{formatMoney(row.quoted, currency, locale)}</td>}
        {showDays && <td className={cn(num, 'pl-2')}>{row.days ?? NO_VALUE}</td>}
      </tr>
      {open && (
        <tr className="border-b border-border bg-bg-secondary/40">
          <td colSpan={columns} className="px-3 py-2">
            <Detail tab={tab} rowKey={row.key} currency={currency} locale={locale} filters={filters} />
          </td>
        </tr>
      )}
    </>
  )
}

function Detail({
  tab,
  rowKey,
  currency,
  locale,
  filters,
}: {
  tab: FinanceTab
  rowKey: string
  currency: string
  locale: string
  filters: Record<string, string | null>
}) {
  const t = useT()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const { data, error } = useSWR<FinanceDetail>(
    companyId ? ['/finance/detail', companyId, tab, rowKey, JSON.stringify(filters)] : null,
    () => api.get<FinanceDetail>(`/finance/detail${query({ tab, key: rowKey, ...filters, currency })}`),
  )
  if (error) return <p className="text-sm text-text-secondary">{t('finance.detailFailed')}</p>
  if (!data) return <p className="text-sm text-text-tertiary">{t('finance.loading')}</p>
  if (data.rows.length === 0) return <p className="text-sm text-text-secondary">{t('finance.detailEmpty')}</p>
  return (
    <ul className="divide-y divide-border text-sm" aria-label={t('finance.detailFor', { name: data.label })}>
      {data.rows.map((row, index) => {
        const href = sourceHref(row)
        const what = `${t(SOURCE_LABEL[row.source])}${row.number ? ` ${row.number}` : ''}`
        return (
          <li key={`${row.source_id}-${index}`} className="flex flex-wrap items-baseline gap-x-3 py-1">
            <span className="w-24 shrink-0 text-xs text-text-tertiary tabular-nums">{row.on}</span>
            <span className="min-w-0 flex-1 truncate">
              {href ? (
                <Link href={href} className="hover:text-accent">
                  {what}
                </Link>
              ) : (
                what
              )}
              <span className="text-text-secondary"> · {row.label}</span>
              {row.note && <span className="text-text-tertiary"> · {row.note}</span>}
            </span>
            <span className={cn('tabular-nums', isNegativeAmount(row.amount) && 'text-status-error')}>
              {formatMoney(row.amount, data.currency, locale)}
            </span>
          </li>
        )
      })}
    </ul>
  )
}
