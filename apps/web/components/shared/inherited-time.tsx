'use client'

import * as React from 'react'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import { TimeInput } from '@/components/ui/time-input'
import type { MessageKey } from '@/lib/i18n/keys'

/**
 * E-fixes 5a. One call or wrap field, as the calendar's day panel and the
 * crew rows (calendar and Crew tab) show it.
 *
 * A time can be set on the strip (its default), on the day, or on the
 * person. A field used to show only its own level, so a time set on the day
 * looked "gone" on the person's row while My schedule showed it. Now:
 *
 * - **own** — the field's own value, with a Reset link that removes it;
 * - **from the day / from the strip** — nothing of its own: the value it
 *   inherits, greyed, as the API sent it (never worked out here);
 * - **not set** — no time anywhere.
 *
 * Typing a time sets an own value. Typing the inherited value changes
 * nothing; the server also stores a time equal to the inherited one as no
 * override, so a later change to the day still reaches the person.
 */

export type TimeSource = 'day' | 'strip' | null | undefined

const SOURCE_LABEL: Record<'day' | 'strip', MessageKey> = { day: 'it.fromDay', strip: 'it.fromStrip' }

function hhmm(value?: string | null) {
  return value ? value.slice(0, 5) : ''
}

export function InheritedTime({
  label,
  own,
  inherited,
  source,
  canEdit,
  onChange,
  testId = 'inherited-time',
  className,
}: {
  /** The input's accessible name, e.g. "Call on Tue 7 July". */
  label: string
  own: string | null | undefined
  inherited: string | null | undefined
  source: TimeSource
  canEdit: boolean
  /** The new own value; null removes it (back to the inherited one). */
  onChange: (value: string | null) => unknown
  testId?: string
  className?: string
}) {
  const t = useT()
  const mine = hhmm(own)
  const fallback = inherited ? hhmm(inherited) : ''
  const shown = mine || fallback
  const state: 'own' | 'day' | 'strip' | 'none' = mine ? 'own' : fallback && source ? source : 'none'
  // Emptying a field that has no time of its own changes nothing: redraw it.
  const [redraw, setRedraw] = React.useState(0)

  const commit = (next: string) => {
    if (next === '') {
      if (mine) void onChange(null)
      else setRedraw((n) => n + 1)
      return
    }
    void onChange(next)
  }

  const tag =
    state === 'own' ? t('it.own') : state === 'none' ? t('it.notSet') : t(SOURCE_LABEL[state])

  return (
    <span data-testid={testId} data-state={state} className={cn('inline-flex max-w-full flex-wrap items-center gap-x-1', className)}>
      {canEdit ? (
        <TimeInput
          key={redraw}
          aria-label={label}
          value={shown}
          onCommit={commit}
          className={cn(
            'h-7 w-24 rounded border border-border bg-bg-primary px-1 text-xs',
            state === 'own' ? 'text-text-primary' : 'text-text-tertiary',
          )}
        />
      ) : (
        <span className={cn('text-xs', state === 'own' ? 'text-text-primary' : 'text-text-tertiary')}>{shown || '—'}</span>
      )}
      <span className="inline-flex items-center gap-1 whitespace-nowrap">
        <span data-testid={`${testId}-source`} className="text-2xs text-text-tertiary">
          {tag}
        </span>
        {state === 'own' && canEdit && (
          <button
            type="button"
            data-testid={`${testId}-reset`}
            aria-label={t('it.resetAria', { label })}
            onClick={() => void onChange(null)}
            className="text-2xs text-accent hover:underline"
          >
            {t('it.reset')}
          </button>
        )}
      </span>
    </span>
  )
}
