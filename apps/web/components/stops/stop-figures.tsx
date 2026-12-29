'use client'

import * as React from 'react'
import { useT, useIntlLocale } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { formatMargin, formatPercent, NO_VALUE } from '@/lib/money'
import type { ProjectFigures, StopFigures } from '@/types'
import type { StopWords } from '@/lib/stops'
import { useProjectFigures } from './use-project-figures'
import { amountOrDash, Line, StatusChip, useStatusSentence } from './figure-parts'

/**
 * Project → Overview: what each stop holds in money, so the producer can
 * report to the customer (Mathias, 2026-12-10), and whether it still earns
 * (budget vs actual, 2026-12-18).
 *
 * **Three groups, one order:** Sold (the quote, extras on top), Billed
 * (invoiced net of credit notes, open, still to bill), Cost (estimate,
 * forecast), then the margin. Price and cost are never mixed in one column.
 *
 * **Two layouts of the same data.** From `md` a table, one row per stop. On a
 * phone a card per stop with one headline (the margin), one bar and one
 * sentence when something is wrong; everything else is one tap away in the
 * card's details. No horizontal scrolling on a phone. Stops that are done are
 * folded under one button at the bottom, which says how many it hides.
 *
 * Every number comes from the API as computed; this component only lays them
 * out. A stop with nothing sold says "No quote yet", one with no budget says
 * "No budget": never 0 (design section 7).
 */
export function StopFiguresTable({
  projectId,
  words,
  reloadKey,
  finishedStopIds = [],
}: {
  projectId: string
  words: StopWords
  /** Changes whenever something that moves figures changed (a move, a new stop). */
  reloadKey: string
  /** Stops whose status is done or cancelled: folded away on a phone. */
  finishedStopIds?: string[]
}) {
  const t = useT()
  const { data, failed } = useProjectFigures(projectId, reloadKey)

  if (failed) {
    return (
      <p role="alert" data-testid="figures-failed" className="mt-3 text-sm text-danger">
        {t('stops.figures.loadFailed')}
      </p>
    )
  }
  if (!data || data.stops.length === 0) return null

  const finished = new Set(finishedStopIds)
  const live = data.stops.filter((s) => !s.stop_id || !finished.has(s.stop_id))
  const done = data.stops.filter((s) => s.stop_id && finished.has(s.stop_id))

  return (
    <div className="mt-6" data-testid="stop-figures">
      <h3 className="text-sm font-semibold text-text-primary">{t('stops.figures.title', { word: words.word })}</h3>

      <div className="mt-2 hidden overflow-x-auto rounded-md border border-border md:block">
        <FiguresTable data={data} words={words} />
      </div>

      <div className="mt-2 space-y-2 md:hidden" data-testid="figure-cards">
        <Cards data={data} stops={live} />
        <FinishedStops data={data} stops={done} words={words} />
        <FigureCard data={data} figures={data.project_level} label={t('stops.figures.projectLevel')} id="level" hideWhenEmpty />
        <FigureCard data={data} figures={data.total} label={t('stops.figures.total')} id="total" strong />
      </div>

      {data.total.sold && data.overall_quoted_net != null && data.stops_quoted_net != null && data.difference_net != null && (
        <p data-testid="figure-overall" className="mt-2 text-xs text-text-secondary">
          {t('stops.figures.overall', {
            overall: amountOrDash(data.overall_quoted_net, data.currency),
            words: words.words,
            stops: amountOrDash(data.stops_quoted_net, data.currency),
            difference: amountOrDash(data.difference_net, data.currency),
          })}
        </p>
      )}
      <p className="mt-1 text-[11px] text-text-tertiary">{t('stops.figures.net')}</p>
    </div>
  )
}

// ─── The same figures, as the details of a stop ─────────────────────────────

/** Everything a stop's row or card does not show at first sight, as label/value lines. */
export function FigureDetails({ figures, currency, id }: { figures: StopFigures; currency: string; id: string }) {
  const t = useT()
  const sentence = useStatusSentence(figures, currency)
  const money = (value: string | null | undefined) => amountOrDash(value, currency)
  const { sold, billed, budget } = figures
  return (
    <div id={id} data-testid="figure-details" className="space-y-3 text-sm">
      {sentence && (
        <p data-testid="figure-status-sentence" className="font-medium text-text-primary">
          {sentence}
        </p>
      )}
      {sold && (
        <dl className="space-y-1">
          <dt className="text-xs font-semibold uppercase tracking-wide text-text-tertiary">{t('fig.sold')}</dt>
          <Line label={t('fig.quoted')} value={sold.source === 'none' ? t('fig.noQuote') : money(sold.quoted_net)} testId="det-quoted" />
          {sold.source === 'budget' && <Line label={t('fig.fromBudget')} value={money(sold.from_budget_net)} testId="det-from-budget" />}
          <Line label={t('fig.extrasAgreed')} value={money(sold.extras_agreed_net)} testId="det-extras" />
          {budget && <Line label={t('fig.budgetPrice')} value={money(budget.net_with_extras)} testId="det-budget-price" />}
        </dl>
      )}
      {billed && (
        <dl className="space-y-1">
          <dt className="text-xs font-semibold uppercase tracking-wide text-text-tertiary">{t('fig.billed')}</dt>
          <Line label={t('fig.invoiced')} value={money(billed.invoiced_net)} testId="det-invoiced" />
          <Line label={t('fig.credited')} value={money(billed.credited_net)} testId="det-credited" />
          <Line label={t('fig.paid')} value={money(billed.paid)} testId="det-paid" />
          <Line label={t('fig.open')} value={money(billed.open)} testId="det-open" />
          <Line label={t('fig.overdue')} value={money(billed.overdue)} testId="det-overdue" />
        </dl>
      )}
      {budget ? (
        <dl className="space-y-1">
          <dt className="text-xs font-semibold uppercase tracking-wide text-text-tertiary">{t('fig.cost')}</dt>
          <Line label={t('fig.costEstimate')} value={money(budget.estimate_cost)} testId="det-estimate" />
          <Line label={t('fig.spent')} value={money(budget.actual)} testId="det-spent" />
          <Line label={t('fig.owed')} value={money(budget.committed_open)} testId="det-owed" />
          <Line label={t('fig.stillToSpend')} value={money(budget.remaining)} testId="det-remaining" />
          <Line label={t('fig.forecast')} value={money(budget.forecast_cost)} testId="det-forecast" />
          {budget.budget_count > 1 && (
            <p className="text-[11px] text-text-tertiary">{t('stops.figures.severalBudgets', { count: budget.budget_count })}</p>
          )}
        </dl>
      ) : (
        <p className="text-text-tertiary">{t('stops.figures.noBudget')}</p>
      )}
    </div>
  )
}

// ─── Desktop and tablet ─────────────────────────────────────────────────────

function FiguresTable({ data, words }: { data: ProjectFigures; words: StopWords }) {
  const t = useT()
  const [open, setOpen] = React.useState<string | null>(null)
  const sawSold = data.total.sold != null
  const sawBilled = data.total.billed != null
  const sawBudget = data.total.budget != null
  const sawMargin = sawSold && sawBudget

  const head = (key: MessageKey) => (
    <th scope="col" className="px-2 py-1.5 text-right text-xs font-medium text-text-secondary">
      {t(key)}
    </th>
  )
  const groupHead = (key: MessageKey, span: number) => (
    <th scope="colgroup" colSpan={span} className="border-l border-border px-2 pt-1.5 text-center text-[11px] font-semibold uppercase tracking-wide text-text-tertiary">
      {t(key)}
    </th>
  )
  const columns = 1 + (sawSold ? 1 : 0) + (sawBilled ? 3 : 0) + (sawBudget ? 2 : 0) + (sawMargin ? 2 : 0)

  const row = (figures: StopFigures, label: string, testId: string, strong = false) => {
    const money = (value: string | null | undefined) => amountOrDash(value, data.currency)
    const noBudget = <span className="text-text-tertiary">{t('stops.figures.noBudget')}</span>
    const budget = figures.budget
    const detailId = `${testId}-details`
    const expanded = open === testId
    return (
      <React.Fragment key={testId}>
        <tr data-testid={testId} className={strong ? 'font-medium' : undefined}>
          <th scope="row" className="px-2 py-1.5 text-left font-normal">
            <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <button
                type="button"
                aria-expanded={expanded}
                aria-controls={detailId}
                aria-label={t('fig.detailsFor', { name: label })}
                onClick={() => setOpen(expanded ? null : testId)}
                className="rounded px-1 text-text-tertiary hover:text-text-primary"
              >
                {expanded ? '▾' : '▸'}
              </button>
              {label}
              <StatusChip figures={figures} />
            </span>
          </th>
          {sawSold && (
            <td className="border-l border-border px-2 py-1.5 text-right tabular-nums" data-testid="fig-sold">
              {figures.sold ? (figures.sold.total_net != null ? money(figures.sold.total_net) : <span className="text-text-tertiary">{t('fig.noQuote')}</span>) : NO_VALUE}
            </td>
          )}
          {sawBilled && (
            <>
              <td className="border-l border-border px-2 py-1.5 text-right tabular-nums" data-testid="fig-invoiced">
                {figures.billed ? money(figures.billed.billed_net) : NO_VALUE}
              </td>
              <td className="px-2 py-1.5 text-right tabular-nums" data-testid="fig-open">
                {figures.billed ? money(figures.billed.open) : NO_VALUE}
              </td>
              <td className="px-2 py-1.5 text-right tabular-nums" data-testid="fig-to-bill">
                {figures.billed
                  ? figures.billed.billed_above_sold
                    ? t('fig.billedAbove')
                    : money(figures.billed.to_bill_net)
                  : NO_VALUE}
              </td>
            </>
          )}
          {sawBudget && (
            <>
              <td className="border-l border-border px-2 py-1.5 text-right tabular-nums" data-testid="fig-estimate">
                {budget ? money(budget.estimate_cost) : noBudget}
              </td>
              <td className="px-2 py-1.5 text-right tabular-nums" data-testid="fig-forecast">
                {budget ? money(budget.forecast_cost) : NO_VALUE}
              </td>
            </>
          )}
          {sawMargin && (
            <>
              <td className="border-l border-border px-2 py-1.5 text-right tabular-nums" data-testid="fig-margin">
                {figures.margin?.forecast_net != null ? money(figures.margin.forecast_net) : NO_VALUE}
              </td>
              <td className="px-2 py-1.5 text-right tabular-nums" data-testid="fig-margin-percent">
                <Percent value={figures.margin?.forecast_percent} />
              </td>
            </>
          )}
        </tr>
        {expanded && (
          <tr>
            <td colSpan={columns} className="bg-bg-secondary px-4 py-3">
              <FigureDetails figures={figures} currency={data.currency} id={detailId} />
            </td>
          </tr>
        )}
      </React.Fragment>
    )
  }

  return (
    <table className="w-full text-sm">
      <thead className="bg-bg-secondary">
        <tr>
          <th scope="col" rowSpan={2} className="px-2 py-1.5 text-left align-bottom text-xs font-medium text-text-secondary">
            {words.word}
          </th>
          {sawSold && groupHead('fig.sold', 1)}
          {sawBilled && groupHead('fig.billed', 3)}
          {sawBudget && groupHead('fig.cost', 2)}
          {sawMargin && groupHead('fig.margin', 2)}
        </tr>
        <tr>
          {sawSold && head('fig.soldShort')}
          {sawBilled && (
            <>
              {head('fig.invoiced')}
              {head('fig.open')}
              {head('fig.stillToBill')}
            </>
          )}
          {sawBudget && (
            <>
              {head('fig.costEstimate')}
              {head('fig.forecast')}
            </>
          )}
          {sawMargin && (
            <>
              {head('fig.marginAmount')}
              {head('fig.marginPercent')}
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
  )
}

function Percent({ value }: { value: string | null | undefined }) {
  const locale = useIntlLocale()
  return <>{value == null ? NO_VALUE : formatMargin(value, locale)}</>
}

// ─── Phone ──────────────────────────────────────────────────────────────────

function Cards({ data, stops }: { data: ProjectFigures; stops: StopFigures[] }) {
  return (
    <>
      {stops.map((s) => (
        <FigureCard key={s.stop_id} data={data} figures={s} label={s.name ?? ''} id={String(s.stop_id)} />
      ))}
    </>
  )
}

/** Done stops, folded under one button that says how many it hides. */
function FinishedStops({ data, stops, words }: { data: ProjectFigures; stops: StopFigures[]; words: StopWords }) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  if (stops.length === 0) return null
  return (
    <div data-testid="figure-finished">
      <button
        type="button"
        aria-expanded={open}
        aria-controls="figure-finished-list"
        onClick={() => setOpen(!open)}
        className="min-h-[44px] w-full rounded-md border border-border px-3 text-left text-sm text-text-secondary"
      >
        {open
          ? t('fig.finishedHide', { count: stops.length, words: words.words })
          : t('fig.finishedShow', { count: stops.length, words: words.words })}
      </button>
      {open && (
        <div id="figure-finished-list" className="mt-2 space-y-2">
          <Cards data={data} stops={stops} />
        </div>
      )}
    </div>
  )
}

function FigureCard({
  data,
  figures,
  label,
  id,
  strong = false,
  hideWhenEmpty = false,
}: {
  data: ProjectFigures
  figures: StopFigures
  label: string
  id: string
  strong?: boolean
  hideWhenEmpty?: boolean
}) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const sentence = useStatusSentence(figures, data.currency)
  const money = (value: string | null | undefined) => amountOrDash(value, data.currency)
  const { sold, billed, budget, margin } = figures
  const locale = useIntlLocale()
  if (hideWhenEmpty && !budget && (!sold || sold.source === 'none') && !figures.invoices?.count) return null
  // The bar's width is a share the server already worked out; clamping it to
  // the box is layout, not money.
  const percent = budget && figures.status?.spent_percent != null ? Math.min(100, Number(figures.status.spent_percent)) : null
  const detailId = `figure-card-${id}-details`
  return (
    <section data-testid={`figure-card-${id}`} className={`rounded-lg border border-border bg-bg-secondary p-3 ${strong ? 'font-medium' : ''}`}>
      <div className="flex items-start justify-between gap-2">
        <h4 className="min-w-0 break-words text-sm font-semibold text-text-primary">{label}</h4>
        <StatusChip figures={figures} />
      </div>

      <p className="mt-1 text-sm text-text-primary" data-testid="card-margin">
        <span className="text-text-secondary">{t('fig.margin')} </span>
        {margin?.forecast_net != null ? (
          <>
            <span className="font-semibold tabular-nums">{money(margin.forecast_net)}</span>
            <span className="text-text-secondary"> (<Percent value={margin.forecast_percent} />)</span>
          </>
        ) : (
          <span className="text-text-tertiary">{sold && sold.total_net == null ? t('fig.marginNeedsQuote') : NO_VALUE}</span>
        )}
      </p>

      <dl className="mt-2 space-y-0.5 text-sm">
        {sold && (
          <Line
            label={t('fig.sold')}
            value={sold.total_net != null ? money(sold.total_net) : t('fig.noQuote')}
            testId="card-sold"
          />
        )}
        {billed && (
          <Line
            label={t('fig.billed')}
            value={money(billed.billed_net)}
            testId="card-billed"
          />
        )}
        {billed && (
          <Line
            label={t('fig.stillToBill')}
            value={billed.billed_above_sold ? t('fig.billedAbove') : money(billed.to_bill_net)}
            testId="card-to-bill"
          />
        )}
        {budget ? (
          <Line label={t('fig.forecast')} value={money(budget.forecast_cost)} testId="card-forecast" />
        ) : (
          <Line label={t('fig.cost')} value={t('stops.figures.noBudget')} testId="card-forecast" />
        )}
      </dl>

      {percent !== null && (
        <div className="mt-2" data-testid="card-bar">
          <div className="h-1.5 w-full overflow-hidden rounded bg-bg-tertiary" aria-hidden="true">
            <div className="h-full bg-accent" style={{ width: `${percent}%` }} />
          </div>
          <p className="mt-1 text-[11px] text-text-tertiary">
            {t('fig.spentOfEstimate', { percent: formatPercent(figures.status.spent_percent, locale) })}
          </p>
        </div>
      )}
      {sentence && (
        <p className="mt-2 text-sm font-medium text-text-primary" data-testid="card-sentence">
          {sentence}
        </p>
      )}

      <button
        type="button"
        aria-expanded={open}
        aria-controls={detailId}
        onClick={() => setOpen(!open)}
        className="mt-2 min-h-[44px] text-sm font-medium text-accent"
      >
        {open ? t('fig.hideDetails') : t('fig.showDetails')}
      </button>
      {open && <FigureDetails figures={figures} currency={data.currency} id={detailId} />}
    </section>
  )
}
