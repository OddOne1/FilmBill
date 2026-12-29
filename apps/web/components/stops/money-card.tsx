'use client'

import * as React from 'react'
import Link from 'next/link'
import { usePermissions } from '@/hooks/use-permissions'
import { useT, useIntlLocale } from '@/components/shared/i18n-provider'
import { writeUrlParams } from '@/lib/use-url-state'
import { formatMargin, NO_VALUE } from '@/lib/money'
import type { Project, StopFigures } from '@/types'
import { useProjectFigures } from './use-project-figures'
import { amountOrDash, Line, StatusChip, useStatusSentence } from './figure-parts'
import { FigureDetails } from './stop-figures'

/**
 * The Overview's money card (Mathias, 2026-12-18: the Overview should show
 * the project's information, budgets included, not only its names).
 *
 * The first card on the Overview of every project, with stops or without. It
 * shows the whole project: Sold (the quote), Billed, Cost and the margin,
 * with the status in words. A project with no stops is one row of the same
 * data, so there is one set of numbers and one code path.
 *
 * Each group opens the tab where it is worked on. A part the person may not
 * see is simply not there; a part that does not exist yet says so
 * ("No quote yet") and never shows 0. Drawn as nothing when the role sees
 * none of the three groups, so the Overview never holds an empty frame.
 */
export function MoneyCard({ project }: { project: Project }) {
  const t = useT()
  const locale = useIntlLocale()
  const { can } = usePermissions()
  const { data, failed } = useProjectFigures(project.id, project.updated_at)
  const [open, setOpen] = React.useState(false)
  const total: StopFigures | null = data?.total ?? null
  const sentence = useStatusSentence(total ?? ({ status: { level: 'none' } } as StopFigures), data?.currency ?? 'EUR')

  if (failed) {
    return (
      <p role="alert" data-testid="money-failed" className="text-sm text-danger">
        {t('stops.figures.loadFailed')}
      </p>
    )
  }
  if (!data || !total) return null
  if (!total.sold && !total.billed && !total.budget) return null

  const money = (value: string | null | undefined) => amountOrDash(value, data.currency)
  const go = (tab: string, sub?: string) => writeUrlParams({ tab, sub: sub ?? null, strip: null })
  const { sold, billed, budget, margin } = total
  const groupClass =
    'flex min-h-[44px] w-full flex-col gap-0.5 rounded-md border border-border bg-bg-primary p-3 text-left text-sm hover:border-accent'

  return (
    <section data-testid="money-card" className="rounded-lg border border-border bg-bg-secondary p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-text-primary">{t('fig.moneyTitle')}</h2>
        <StatusChip figures={total} />
      </div>

      <div className="grid gap-2 md:grid-cols-3">
        {sold && (
          <button type="button" data-testid="money-sold" onClick={() => go('documents', 'quotes')} className={groupClass}>
            <span className="text-xs font-semibold uppercase tracking-wide text-text-tertiary">{t('fig.sold')}</span>
            {sold.total_net != null ? (
              <span className="text-lg font-semibold tabular-nums text-text-primary" data-testid="money-sold-value">
                {money(sold.total_net)}
              </span>
            ) : (
              <span className="text-text-secondary" data-testid="money-sold-value">{t('fig.noQuoteYet')}</span>
            )}
            {sold.source === 'budget' && <span className="text-xs text-text-secondary">{t('fig.fromBudget')}</span>}
            {sold.extras_agreed_net != null && sold.total_net != null && sold.source !== 'none' && (
              <span className="text-xs text-text-secondary">{t('fig.extrasAgreed')}: {money(sold.extras_agreed_net)}</span>
            )}
          </button>
        )}
        {billed && (
          <button type="button" data-testid="money-billed" onClick={() => go('documents', 'invoices')} className={groupClass}>
            <span className="text-xs font-semibold uppercase tracking-wide text-text-tertiary">{t('fig.billed')}</span>
            <span className="text-lg font-semibold tabular-nums text-text-primary" data-testid="money-billed-value">
              {money(billed.billed_net)}
            </span>
            <span className="text-xs text-text-secondary">{t('fig.open')}: {money(billed.open)}</span>
            <span className="text-xs text-text-secondary" data-testid="money-to-bill">
              {billed.billed_above_sold
                ? t('fig.billedAbove')
                : billed.to_bill_net != null
                  ? `${t('fig.stillToBill')}: ${money(billed.to_bill_net)}`
                  : null}
            </span>
          </button>
        )}
        {budget ? (
          <button type="button" data-testid="money-cost" onClick={() => go('budgets')} className={groupClass}>
            <span className="text-xs font-semibold uppercase tracking-wide text-text-tertiary">{t('fig.cost')}</span>
            <span className="text-lg font-semibold tabular-nums text-text-primary" data-testid="money-cost-value">
              {money(budget.forecast_cost)}
            </span>
            <span className="text-xs text-text-secondary">{t('fig.forecast')}</span>
            <span className="text-xs text-text-secondary">
              {t('fig.costEstimate')}: {money(budget.estimate_cost)} · {t('fig.spent')}: {money(budget.actual)}
            </span>
          </button>
        ) : (
          total.budget === null &&
          sold && (
            <button type="button" data-testid="money-cost" onClick={() => go('budgets')} className={groupClass}>
              <span className="text-xs font-semibold uppercase tracking-wide text-text-tertiary">{t('fig.cost')}</span>
              <span className="text-text-secondary" data-testid="money-cost-value">{t('fig.noBudgetYet')}</span>
            </button>
          )
        )}
      </div>

      <dl className="mt-3 space-y-1 text-sm">
        <Line
          label={t('fig.margin')}
          value={
            margin?.forecast_net != null
              ? margin.forecast_percent != null
                ? `${money(margin.forecast_net)} (${formatMargin(margin.forecast_percent, locale)})`
                : money(margin.forecast_net)
              : sold && sold.total_net == null
                ? t('fig.marginNeedsQuote')
                : NO_VALUE
          }
          testId="money-margin"
          strong
        />
      </dl>
      {sentence && (
        <p className="mt-2 text-sm font-medium text-text-primary" data-testid="money-sentence">
          {sentence}
        </p>
      )}

      <button
        type="button"
        aria-expanded={open}
        aria-controls="money-details"
        onClick={() => setOpen(!open)}
        className="mt-2 min-h-[44px] text-sm font-medium text-accent"
      >
        {open ? t('fig.hideDetails') : t('fig.showDetails')}
      </button>
      {/* The chart lives on the finance page, filtered to this project. */}
      {(can('reports.view') || can('finance.view')) && (
        <Link
          href={`/finance?project=${project.id}&period=all`}
          className="ml-4 inline-flex min-h-[44px] items-center text-sm font-medium text-accent"
        >
          {t('fig.moneyFlow')}
        </Link>
      )}
      {open && <FigureDetails figures={total} currency={data.currency} id="money-details" />}
    </section>
  )
}
