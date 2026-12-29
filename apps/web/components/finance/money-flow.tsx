'use client'

import * as React from 'react'
import { formatMoney } from '@/lib/money'
import { useHideAmounts, useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { FinanceFlow, FinanceFlowPart } from '@/types'

/**
 * Where the money came from and where it went, for whatever the finance page
 * is filtered to. Both sides, their total and each part's share are the API's;
 * the only sums done here are pixels.
 *
 * A chart on a wide screen, two lists with bars below 1024 px: its labels
 * cannot be read at a phone's width. The lists are also what a screen reader
 * gets on every width.
 *
 * Not drawn while amounts are hidden: the widths alone tell the margin.
 */

const WIDTH = 900
/** The height that stands for the whole total. */
const FLOW = 300
/** Room for a part's two lines of text, however thin its ribbon. */
const SLOT = 36
const GAP = 8
const BAR = 10
const LEFT = 220
const MIDDLE = 445
const RIGHT = 670

const COLOUR: Record<FinanceFlowPart['kind'], string> = {
  revenue: 'fill-accent',
  cost: 'fill-text-tertiary',
  deduction: 'fill-status-warning',
  profit: 'fill-status-success',
  loss: 'fill-status-error',
  other: 'fill-text-tertiary',
}
const BAR_COLOUR: Record<FinanceFlowPart['kind'], string> = {
  revenue: 'bg-accent',
  cost: 'bg-text-tertiary',
  deduction: 'bg-status-warning',
  profit: 'bg-status-success',
  loss: 'bg-status-error',
  other: 'bg-text-tertiary',
}

function partName(part: FinanceFlowPart, t: TranslateFn): string {
  if (part.kind === 'profit') return t('finance.flow.profit')
  if (part.kind === 'loss') return t('finance.flow.loss')
  if (part.kind === 'other') return t('finance.flow.other')
  return part.label
}

const shorten = (text: string) => (text.length > 26 ? `${text.slice(0, 25)}…` : text)

/** A share (`"42.50"`) as pixels of the flow. Never thinner than can be seen. */
const thickness = (part: FinanceFlowPart) => Math.max((Number(part.share) / 100) * FLOW, 2)

interface Placed {
  part: FinanceFlowPart
  /** Top of the part's own block, in its column. */
  y: number
  /** Top of its ribbon where it meets the middle bar. */
  middle: number
  size: number
}

function place(parts: FinanceFlowPart[], columnHeight: number, middleHeight: number, height: number): Placed[] {
  let y = (height - columnHeight) / 2
  let middle = (height - middleHeight) / 2
  return parts.map((part) => {
    const size = thickness(part)
    const slot = Math.max(size, SLOT)
    const placed = { part, size, y: y + (slot - size) / 2, middle }
    y += slot + GAP
    middle += size
    return placed
  })
}

const columnHeight = (parts: FinanceFlowPart[]) =>
  parts.reduce((sum, part) => sum + Math.max(thickness(part), SLOT), 0) + GAP * Math.max(parts.length - 1, 0)

const stackHeight = (parts: FinanceFlowPart[]) => parts.reduce((sum, part) => sum + thickness(part), 0)

function ribbon(x0: number, y0: number, x1: number, y1: number, size: number): string {
  const bend = (x0 + x1) / 2
  return (
    `M${x0},${y0} C${bend},${y0} ${bend},${y1} ${x1},${y1} ` +
    `L${x1},${y1 + size} C${bend},${y1 + size} ${bend},${y0 + size} ${x0},${y0 + size} Z`
  )
}

export function MoneyFlow({ flow, currency, locale }: { flow: FinanceFlow; currency: string; locale: string }) {
  const t = useT()
  const [hidden] = useHideAmounts()
  const money = (value: string) => formatMoney(value, currency, locale)

  const middleHeight = Math.max(stackHeight(flow.sources), stackHeight(flow.uses))
  const left = columnHeight(flow.sources)
  const right = columnHeight(flow.uses)
  const height = Math.max(left, right, middleHeight) + 16
  const sources = place(flow.sources, left, middleHeight, height)
  const uses = place(flow.uses, right, middleHeight, height)

  return (
    <section data-testid="money-flow" className="rounded-md border border-border bg-bg-secondary p-4">
      <h2 className="text-sm font-semibold text-text-primary">{t('finance.flow.title')}</h2>
      {hidden ? (
        <p className="mt-1 text-sm text-text-secondary">{t('finance.flow.hidden')}</p>
      ) : (
        <>
          <svg viewBox={`0 0 ${WIDTH} ${height}`} className="mx-auto mt-3 hidden w-full max-w-4xl lg:block" aria-hidden="true" data-testid="money-flow-chart">
            {sources.map(({ part, y, middle, size }) => (
              <g key={`${part.kind}-${part.key}`}>
                <title>{`${partName(part, t)}: ${money(part.amount)}`}</title>
                <path d={ribbon(LEFT + BAR, y, MIDDLE, middle, size)} className={COLOUR[part.kind]} fillOpacity={0.3} />
                <rect x={LEFT} y={y} width={BAR} height={size} className={COLOUR[part.kind]} />
                <text x={LEFT - 8} y={y + size / 2 - 3} textAnchor="end" fontSize={13} className="fill-text-primary">
                  {shorten(partName(part, t))}
                </text>
                <text x={LEFT - 8} y={y + size / 2 + 13} textAnchor="end" fontSize={12} className="fill-text-secondary">
                  {money(part.amount)}
                </text>
              </g>
            ))}
            {uses.map(({ part, y, middle, size }) => (
              <g key={`${part.kind}-${part.key}`}>
                <title>{`${partName(part, t)}: ${money(part.amount)}`}</title>
                <path d={ribbon(MIDDLE + BAR, middle, RIGHT, y, size)} className={COLOUR[part.kind]} fillOpacity={0.3} />
                <rect x={RIGHT} y={y} width={BAR} height={size} className={COLOUR[part.kind]} />
                <text x={RIGHT + BAR + 8} y={y + size / 2 - 3} fontSize={13} className="fill-text-primary">
                  {shorten(partName(part, t))}
                </text>
                <text x={RIGHT + BAR + 8} y={y + size / 2 + 13} fontSize={12} className="fill-text-secondary">
                  {money(part.amount)}
                </text>
              </g>
            ))}
            <rect x={MIDDLE} y={(height - middleHeight) / 2} width={BAR} height={middleHeight} className="fill-accent" />
          </svg>

          <div className="mt-3 grid gap-4 sm:grid-cols-2 lg:sr-only">
            {(['sources', 'uses'] as const).map((side) => (
              <div key={side} data-testid={`money-flow-${side}`}>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-text-tertiary">
                  {t(side === 'sources' ? 'finance.flow.from' : 'finance.flow.to')}
                </h3>
                <ul className="mt-1 space-y-2">
                  {flow[side].map((part) => (
                    <li key={`${part.kind}-${part.key}`} className="text-sm">
                      <div className="flex justify-between gap-3">
                        <span className="min-w-0 truncate text-text-primary">{partName(part, t)}</span>
                        <span className="shrink-0 tabular-nums text-text-primary">{money(part.amount)}</span>
                      </div>
                      <div className="mt-0.5 h-1.5 rounded bg-bg-tertiary" aria-hidden="true">
                        <div className={`h-full rounded ${BAR_COLOUR[part.kind]}`} style={{ width: `${part.share}%` }} />
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </>
      )}
    </section>
  )
}
