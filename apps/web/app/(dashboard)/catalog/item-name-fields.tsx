'use client'

import * as React from 'react'
import { Input } from '@/components/ui/input'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'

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
  t,
}: {
  nameEn: string
  nameDe: string
  germanRequired: boolean
  t: TranslateFn
}): string | null {
  if (!nameEn.trim()) return t('cnf.needEn')
  if (germanRequired && !nameDe.trim()) return t('cnf.needDe')
  return null
}

function Mark({ required, testId }: { required: boolean; testId: string }) {
  const t = useT()
  return (
    <span data-testid={testId} className={required ? 'ml-1 text-text-secondary' : 'ml-1 text-text-tertiary'}>
      ({required ? t('cnf.required') : t('cnf.optional')})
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
  const t = useT()
  return (
    <>
      <label className="text-xs text-text-secondary">
        {t('cnf.nameEn')}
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
        {t('cnf.nameDe')}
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
