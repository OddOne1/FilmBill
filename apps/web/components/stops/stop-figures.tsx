'use client'

import * as React from 'react'
import { api } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import { formatMoney, NO_VALUE } from '@/lib/money'
import type { ProjectFigures, StopFigures } from '@/types'
import type { StopWords } from '@/lib/stops'

/**
 * Project → Overview: what each stop holds in money, so the producer can
 * report to the customer (Mathias, 2026-12-10). Every number comes from the
 * API as computed; this component only lays them out. A stop with no budget
 * says "No budget" in the budget columns — never 0 (design section 7).
 */
export function StopFiguresTable({
  projectId,
  words,
  reloadKey,
}: {
  projectId: string
  words: StopWords
  /** Changes whenever something that moves figures changed (a move, a new stop). */
  reloadKey: string
}) {
  const t = useT()
  const [data, setData] = React.useState<ProjectFigures | null>(null)
  const [failed, setFailed] = React.useState(false)

  React.useEffect(() => {
    let cancelled = false
    api
      .get<ProjectFigures>(`/projects/${projectId}/stops/figures`)
      .then((answer) => {
        if (cancelled) return
        setData(answer)
        setFailed(false)
      })
      .catch(() => {
        if (!cancelled) setFailed(true)
      })
    return () => {
      cancelled = true
    }
  }, [projectId, reloadKey])

  if (failed) {
    return (
      <p role="alert" data-testid="figures-failed" className="mt-3 text-sm text-danger">
        {t('stops.figures.loadFailed')}
      </p>
    )
  }
  if (!data || data.stops.length === 0) return null

  const money = (value: string | null | undefined) => formatMoney(value, data.currency)
  const anyBudget = data.stops.some((s) => s.budget) || data.project_level.budget
  const sawQuotes = data.total.quotes !== null && data.total.quotes !== undefined
  const sawBudgets = data.total.budget !== null && data.total.budget !== undefined && anyBudget
  const sawInvoices = data.total.invoices !== null && data.total.invoices !== undefined

  const row = (figures: StopFigures, label: string, testId: string, strong = false) => {
    const budget = figures.budget
    const noBudget = <span className="text-text-tertiary">{t('stops.figures.noBudget')}</span>
    return (
      <tr key={testId} data-testid={testId} className={strong ? 'font-medium' : undefined}>
        <th scope="row" className="px-2 py-1.5 text-left font-normal">
          {label}
          {budget && budget.budget_count > 1 && (
            <span className="block text-[11px] text-text-tertiary">
              {t('stops.figures.severalBudgets', { count: budget.budget_count })}
            </span>
          )}
        </th>
        {sawBudgets && (
          <>
            <td className="px-2 py-1.5 text-right tabular-nums" data-testid="fig-budget">
              {budget ? money(budget.net_with_extras) : noBudget}
            </td>
            <td className="px-2 py-1.5 text-right tabular-nums">{budget ? money(budget.extras_accepted) : NO_VALUE}</td>
            <td className="px-2 py-1.5 text-right tabular-nums">{budget ? money(budget.actual) : NO_VALUE}</td>
            <td className="px-2 py-1.5 text-right tabular-nums">{budget ? money(budget.remaining) : NO_VALUE}</td>
          </>
        )}
        {sawQuotes && (
          <td className="px-2 py-1.5 text-right tabular-nums" data-testid="fig-quoted">
            {figures.quotes ? money(figures.quotes.quoted_net) : NO_VALUE}
          </td>
        )}
        {sawInvoices && (
          <>
            <td className="px-2 py-1.5 text-right tabular-nums" data-testid="fig-invoiced">
              {figures.invoices ? money(figures.invoices.invoiced_net) : NO_VALUE}
            </td>
            <td className="px-2 py-1.5 text-right tabular-nums">{figures.invoices ? money(figures.invoices.paid) : NO_VALUE}</td>
            <td className="px-2 py-1.5 text-right tabular-nums" data-testid="fig-open">
              {figures.invoices ? money(figures.invoices.open) : NO_VALUE}
            </td>
          </>
        )}
      </tr>
    )
  }

  const head = (key: string) => (
    <th scope="col" className="px-2 py-1.5 text-right text-xs font-medium text-text-secondary">
      {t(key as never)}
    </th>
  )

  return (
    <div className="mt-6" data-testid="stop-figures">
      <h3 className="text-sm font-semibold text-text-primary">{t('stops.figures.title', { word: words.word })}</h3>
      <div className="mt-2 overflow-x-auto rounded-md border border-border">
        <table className="w-full text-sm">
          <thead className="bg-bg-secondary">
            <tr>
              <th scope="col" className="px-2 py-1.5 text-left text-xs font-medium text-text-secondary">
                {words.word}
              </th>
              {sawBudgets && (
                <>
                  {head('stops.figures.colBudget')}
                  {head('stops.figures.colExtras')}
                  {head('stops.figures.colSpent')}
                  {head('stops.figures.colToSpend')}
                </>
              )}
              {sawQuotes && head('stops.figures.colQuoted')}
              {sawInvoices && (
                <>
                  {head('stops.figures.colInvoiced')}
                  {head('stops.figures.colPaid')}
                  {head('stops.figures.colOpen')}
                </>
              )}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {data.stops.map((s) => row(s, s.name ?? '', `figure-row-${s.stop_id}`))}
            {row(data.project_level, t('stops.figures.projectLevel'), 'figure-row-level')}
            {row(data.total, t('stops.figures.total'), 'figure-row-total', true)}
          </tbody>
        </table>
      </div>
      {sawQuotes && data.overall_quoted_net != null && data.stops_quoted_net != null && data.difference_net != null && (
        <p data-testid="figure-overall" className="mt-2 text-xs text-text-secondary">
          {t('stops.figures.overall', {
            overall: money(data.overall_quoted_net),
            words: words.words,
            stops: money(data.stops_quoted_net),
            difference: money(data.difference_net),
          })}
        </p>
      )}
      <p className="mt-1 text-[11px] text-text-tertiary">{t('stops.figures.net')}</p>
    </div>
  )
}
