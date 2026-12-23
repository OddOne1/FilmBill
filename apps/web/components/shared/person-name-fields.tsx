'use client'

import * as React from 'react'
import { useT } from '@/components/shared/i18n-provider'

/** A person's name in parts (P1b-4). The display name is built from these by
 *  the API ("First Middle Last"); the web never assembles it for saving. */
export interface PersonName {
  first_name: string
  middle_name: string
  last_name: string
}

export const EMPTY_PERSON_NAME: PersonName = {
  first_name: '',
  middle_name: '',
  last_name: '',
}

/** Whether the parts are enough to save: a first or a last name. */
export function hasPersonName(value: PersonName): boolean {
  return Boolean(value.first_name.trim() || value.last_name.trim())
}

/** The parts as the API takes them: blank → null. */
export function personNamePayload(value: PersonName): {
  first_name: string | null
  middle_name: string | null
  last_name: string | null
} {
  return {
    first_name: value.first_name.trim() || null,
    middle_name: value.middle_name.trim() || null,
    last_name: value.last_name.trim() || null,
  }
}

/** First name, middle name (optional), last name — one row on a wide
 *  screen, stacked on a narrow one. `testIdPrefix` keeps every form's test
 *  ids distinct. */
export function PersonNameFields({
  value,
  onChange,
  testIdPrefix,
  disabled = false,
  autoFocus = false,
  inputClassName = 'mt-1 h-8 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary',
}: {
  value: PersonName
  onChange: (next: PersonName) => void
  testIdPrefix: string
  disabled?: boolean
  autoFocus?: boolean
  inputClassName?: string
}) {
  const t = useT()
  const fields: [keyof PersonName, string][] = [
    ['first_name', t('ct.pn.first')],
    ['middle_name', t('ct.pn.middle')],
    ['last_name', t('ct.pn.last')],
  ]
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      {fields.map(([key, label], index) => (
        <label key={key} className="block text-xs font-medium text-text-secondary">
          {label}
          <input
            aria-label={label}
            data-testid={`${testIdPrefix}-${key.replace('_name', '')}`}
            value={value[key]}
            disabled={disabled}
            autoFocus={autoFocus && index === 0}
            onChange={(event) => onChange({ ...value, [key]: event.target.value })}
            className={inputClassName}
          />
        </label>
      ))}
    </div>
  )
}

export type Salutation = '' | 'mr' | 'ms' | 'neutral'

/** How a letter greets this person. Empty keeps the general greeting. */
export function SalutationField({ value, onChange }: { value: Salutation; onChange: (next: Salutation) => void }) {
  const t = useT()
  return (
    <label className="block text-xs font-medium text-text-secondary">
      {t('ct.pn.salutation')}
      <select
        aria-label={t('ct.pn.salutation')}
        value={value}
        onChange={(event) => onChange(event.target.value as Salutation)}
        className="mt-1 w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm text-text-primary"
      >
        <option value="">{t('ct.pn.salutationNone')}</option>
        <option value="ms">{t('ct.pn.salutationMs')}</option>
        <option value="mr">{t('ct.pn.salutationMr')}</option>
        <option value="neutral">{t('ct.pn.salutationNeutral')}</option>
      </select>
      <span className="mt-1 block text-[11px] font-normal text-text-tertiary">{t('ct.pn.salutationHint')}</span>
    </label>
  )
}
