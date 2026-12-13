'use client'

import * as React from 'react'
import { useT } from '@/components/shared/i18n-provider'
import type { CalendarCategory } from '@/types'
import { CATEGORY_TEXT } from './categories'

/**
 * The categories a person may switch on, as checkboxes with a hint under
 * each. Only the categories in `available` are drawn: what a role may not
 * see is not offered, and the server drops it anyway.
 */
export function CategoryList({
  available,
  chosen,
  onChange,
  disabled = false,
  name,
}: {
  available: CalendarCategory[]
  chosen: CalendarCategory[]
  onChange: (next: CalendarCategory[]) => void
  disabled?: boolean
  name: string
}) {
  const t = useT()
  return (
    <ul className="space-y-2">
      {available.map((category) => {
        const checked = chosen.includes(category)
        const text = CATEGORY_TEXT[category]
        const id = `${name}-${category}`
        return (
          <li key={category} className="flex items-start gap-3">
            <input
              id={id}
              type="checkbox"
              className="mt-1 h-4 w-4 accent-accent"
              checked={checked}
              disabled={disabled}
              onChange={() =>
                onChange(
                  available.filter((c) => (c === category ? !checked : chosen.includes(c))),
                )
              }
              data-testid={`cal-cat-${name}-${category}`}
            />
            <label htmlFor={id} className="text-sm">
              <span className="font-medium text-text-primary">{t(text.label)}</span>
              <span className="block text-xs text-text-tertiary">{t(text.hint)}</span>
            </label>
          </li>
        )
      })}
    </ul>
  )
}
