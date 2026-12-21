'use client'

import * as React from 'react'
import { useT, useIntlLocale } from '@/components/shared/i18n-provider'
import { formatMoney, formatPercent, NO_VALUE } from '@/lib/money'
import type { StopFigures } from '@/types'

/**
 * Pieces shared by the Overview's money card and the figures per stop: the
 * status chip and its sentence, and one label/value line. The server decides
 * the status (`status.level`) and sends the numbers in it; nothing here
 * compares money.
 *
 * A state is never carried by colour alone (17c): the chip has words, and the
 * sentence beside it says why.
 */

const CHIP: Record<string, string> = {
  ok: 'border-border text-text-secondary',
  watch: 'border-status-warning text-status-warning',
  over: 'border-status-error text-status-error',
}

export function StatusChip({ figures }: { figures: StopFigures }) {
  const t = useT()
  const level = figures.status?.level ?? 'none'
  if (level === 'none') return null
  const label = level === 'over' ? t('fig.status.over') : level === 'watch' ? t('fig.status.watch') : t('fig.status.ok')
  return (
    <span data-testid="fig-status" data-level={level} className={`rounded border px-1.5 py-0.5 text-[11px] font-medium ${CHIP[level]}`}>
      {label}
    </span>
  )
}

/** One sentence saying why a stop is on watch or over; nothing for "ok". */
export function useStatusSentence(figures: StopFigures, currency: string): string | null {
  const t = useT()
  const locale = useIntlLocale()
  const status = figures.status
  if (!status || status.level === 'ok' || status.level === 'none') return null
  if (status.level === 'over') return t('fig.status.overSentence', { amount: formatMoney(status.over_by, currency) })
  return t('fig.status.watchSentence', { percent: formatPercent(status.spent_percent, locale) })
}

/** A label with its amount, the amount never truncated and never wrapped away from its label. */
export function Line({
  label,
  value,
  testId,
  strong = false,
  tone,
}: {
  label: string
  value: string
  testId?: string
  strong?: boolean
  tone?: 'bad'
}) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-text-secondary">{label}</dt>
      <dd
        data-testid={testId}
        className={`text-right tabular-nums ${strong ? 'font-semibold text-text-primary' : 'text-text-primary'} ${tone === 'bad' ? 'text-status-error' : ''}`}
      >
        {value}
      </dd>
    </div>
  )
}

export function amountOrDash(value: string | null | undefined, currency: string): string {
  return value === null || value === undefined ? NO_VALUE : formatMoney(value, currency)
}
