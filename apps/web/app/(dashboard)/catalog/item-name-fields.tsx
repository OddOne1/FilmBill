'use client'

import * as React from 'react'
import { Input } from '@/components/ui/input'

/**
 * UI-2: an item's two names — English required, German optional unless the
 * company names items in German too. One component for the New item form
 * and the Details tab, so both say the same thing.
 */

/** Why the save button is disabled, or null (17c). The server checks the
 *  same rule and answers with its own sentence. */
export function nameProblem({
  nameEn,
  nameDe,
  germanRequired,
  subject = 'the item',
}: {
  nameEn: string
  nameDe: string
  germanRequired: boolean
  subject?: string
}): string | null {
  if (!nameEn.trim()) return `Give ${subject} an English name — it is what the lists and pickers show.`
  if (germanRequired && !nameDe.trim()) {
    return `Your company names items in German too. Give ${subject} a German name, or switch German off under Settings → Company.`
  }
  return null
}

function Mark({ required, testId }: { required: boolean; testId: string }) {
  return (
    <span data-testid={testId} className={required ? 'ml-1 text-text-secondary' : 'ml-1 text-text-tertiary'}>
      ({required ? 'required' : 'optional'})
    </span>
  )
}

export function ItemNameFields({
  nameEn,
  nameDe,
  onNameEn,
  onNameDe,
  germanRequired,
  disabled = false,
  testIdPrefix = 'item-name',
}: {
  nameEn: string
  nameDe: string
  onNameEn: (value: string) => void
  onNameDe: (value: string) => void
  germanRequired: boolean
  disabled?: boolean
  testIdPrefix?: string
}) {
  return (
    <>
      <label className="text-xs text-text-secondary">
        Name (English)
        <Mark required testId={`${testIdPrefix}-en-mark`} />
        <Input
          data-testid={`${testIdPrefix}-en`}
          value={nameEn}
          disabled={disabled}
          required
          onChange={(event) => onNameEn(event.target.value)}
          className="mt-1"
        />
      </label>
      <label className="text-xs text-text-secondary">
        Name (German)
        <Mark required={germanRequired} testId={`${testIdPrefix}-de-mark`} />
        <Input
          data-testid={`${testIdPrefix}-de`}
          value={nameDe}
          disabled={disabled}
          onChange={(event) => onNameDe(event.target.value)}
          className="mt-1"
        />
      </label>
    </>
  )
}
