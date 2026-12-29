'use client'

import Link from 'next/link'
import useSWR from 'swr'
import { api } from '@/lib/api'
import { formatMargin, formatMoney, isNegativeAmount } from '@/lib/money'
import { useCompanyStore } from '@/stores/company-store'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import type { DashboardBudgetOverview, DashboardBudgetOverviewRow } from '@/types'
import { WidgetError, WidgetLoading } from '../widget-states'

/** A bar for money spent. The server sends the share as a decimal string; it
 *  goes into the style as it is and the track clips it at the full width, so
 *  the browser never does arithmetic on money. */
function Bar({ percent, over }: { percent: string | null | undefined; over: boolean }) {
  if (percent == null) return null
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-bg-hover" aria-hidden="true">
      <div className={over ? 'h-full bg-status-error' : 'h-full bg-accent'} style={{ width: `${percent}%` }} />
    </div>
  )
}

/**
 * How the money stands against the estimate, for one project or for every
 * running project of the company. Every figure is the budget's own cost view
 * (the server calls the same calculation as the budget page); this draws
 * them. Totals are per currency and never mixed.
 */
export function BudgetOverviewWidget({ settings }: { settings: Record<string, string | number> }) {
  const t = useT()
  const locale = useIntlLocale()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const rows = typeof settings.rows === 'number' ? settings.rows : 5
  const project = typeof settings.project === 'string' && settings.project !== 'all' ? settings.project : null
  const { data, error, mutate } = useSWR<DashboardBudgetOverview>(
    companyId ? ['/dashboard/budget-overview', companyId, project] : null,
    ([path, , projectId]: [string, string, string | null]) =>
      api.get<DashboardBudgetOverview>(projectId ? `${path}?project_id=${projectId}` : path),
  )

  if (error) return <WidgetError onRetry={() => mutate()} />
  if (!data) return <WidgetLoading />
  if (data.rows.length === 0 && data.unavailable === 0) {
    return <p className="text-sm text-text-tertiary">{t(project ? 'dashboard.budgetEmptyProject' : 'dashboard.budgetEmpty')}</p>
  }

  const shown = data.rows.slice(0, rows)
  const hiddenRows = data.rows.length - shown.length
  const manyCurrencies = data.totals.length > 1

  function line(row: DashboardBudgetOverviewRow) {
    return (
      <li key={row.budget_id} className="space-y-1 py-2">
        <Link href={`/projects/${row.project_id}/budgets/${row.budget_id}`} className="block min-w-0 hover:text-accent">
          <span className="flex items-baseline justify-between gap-2">
            <span className="min-w-0 truncate text-sm text-text-primary">
              {project ? row.name : `${row.project_name} · ${row.name}`}
              {row.closed && <span className="ml-1 text-xs text-text-tertiary">{t('dashboard.budgetClosed')}</span>}
            </span>
            <span className="shrink-0 text-sm tabular-nums text-text-primary">
              {t('dashboard.budgetSpentOf', {
                actual: formatMoney(row.actual, row.currency, locale),
                estimate: formatMoney(row.estimate_cost, row.currency, locale),
              })}
            </span>
          </span>
        </Link>
        <Bar percent={row.actual_percent} over={row.over_budget} />
        {row.over_budget && (
          <p className="text-xs text-status-error">
            {t('dashboard.budgetOver', { amount: formatMoney(row.variance, row.currency, locale) })}
          </p>
        )}
      </li>
    )
  }

  return (
    <div className="space-y-3">
      {data.totals.map((total) => (
        <div key={total.currency} className="space-y-1">
          {manyCurrencies && <p className="text-xs font-medium text-text-secondary">{total.currency}</p>}
          <p className="text-sm text-text-primary tabular-nums">
            {t('dashboard.budgetSpentOf', {
              actual: formatMoney(total.actual, total.currency, locale),
              estimate: formatMoney(total.estimate_cost, total.currency, locale),
            })}
            {total.actual_percent != null && (
              <span className="ml-1 text-text-tertiary">({formatPercent(total.actual_percent, locale)})</span>
            )}
          </p>
          <Bar percent={total.actual_percent} over={isNegativeAmount(total.variance)} />
          <p className="text-xs text-text-tertiary tabular-nums">
            {t('dashboard.budgetExpected', { amount: formatMoney(total.efc, total.currency, locale) })}
            {total.forecast_margin_percent != null &&
              ` · ${t('dashboard.budgetMargin', { percent: formatPercent(total.forecast_margin_percent, locale) })}`}
          </p>
          {total.over_budget > 0 && (
            <p className="text-xs text-status-error">{t('dashboard.budgetOverCount', { count: total.over_budget })}</p>
          )}
        </div>
      ))}
      {shown.length > 0 && <ul className="divide-y divide-border">{shown.map(line)}</ul>}
      {hiddenRows > 0 && <p className="text-xs text-text-tertiary">{t('dashboard.budgetMore', { count: hiddenRows })}</p>}
      {data.truncated && <p className="text-xs text-text-tertiary">{t('dashboard.budgetTruncated')}</p>}
      {data.unavailable > 0 && (
        <p className="text-xs text-text-tertiary">{t('dashboard.budgetUnavailable', { count: data.unavailable })}</p>
      )}
    </div>
  )
}

/** A percentage the server already rounded, shown with its own digits. */
function formatPercent(value: string, locale: string): string {
  const number = new Intl.NumberFormat(locale, { minimumFractionDigits: 0, maximumFractionDigits: 1 }).format(
    // Intl parses the exact string; nothing is converted to a number.
    value as unknown as number,
  )
  return `${number}\u00a0%`
}
