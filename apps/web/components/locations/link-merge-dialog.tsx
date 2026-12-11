'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { MapLinkResolved } from '@/types'

/**
 * E-fixes part 2: a pasted map link never overwrites silently.
 *
 * Every field the link can give — name, street, postcode, city, country and
 * the position — is compared with what the form holds:
 *  - the link has nothing: the form keeps its value;
 *  - the form is empty: the link's value is taken without asking;
 *  - both have the same: nothing to do;
 *  - both have text and it differs: a row in this dialog, Keep mine /
 *    Use the link's, with Keep mine chosen (the form's field is not empty).
 *
 * Nothing changes before the choice: Use all from the link, Keep all of
 * mine (also Escape — and it changes nothing at all), Apply my choices.
 * The position row shows the API's distance ("340 m apart").
 */

export type LinkField = 'name' | 'street' | 'zip' | 'city' | 'country' | 'coordinates'

export const LINK_FIELD_LABEL: Record<LinkField, string> = {
  name: 'Name',
  street: 'Street',
  zip: 'Postcode',
  city: 'City',
  country: 'Country',
  coordinates: 'Position',
}

export type LinkValues = Record<LinkField, string>

export interface LinkComparison {
  /** Empty in the form, filled by the link: taken without asking. */
  fills: Partial<LinkValues>
  /** Filled on both sides, and different: the user decides. */
  conflicts: { field: LinkField; mine: string; theirs: string }[]
}

/** What the link's answer says, as the form's text values. */
export function linkValues(answer: MapLinkResolved): LinkValues {
  return {
    name: answer.name ?? '',
    street: answer.street ?? '',
    zip: answer.zip ?? '',
    city: answer.city ?? '',
    country: answer.country ?? '',
    coordinates: answer.latitude && answer.longitude ? `${answer.latitude}, ${answer.longitude}` : '',
  }
}

export function compareWithLink(mine: LinkValues, answer: MapLinkResolved): LinkComparison {
  const theirs = linkValues(answer)
  const fills: Partial<LinkValues> = {}
  const conflicts: LinkComparison['conflicts'] = []
  for (const field of Object.keys(LINK_FIELD_LABEL) as LinkField[]) {
    const a = mine[field].trim()
    const b = theirs[field].trim()
    if (!b) continue
    if (!a) {
      fills[field] = b
      continue
    }
    // The same position written differently ("48.2082" / "48.208200") is
    // the same: the API measured 0 m between them.
    const same = field === 'coordinates' ? answer.distance_m === 0 || a === b : a.localeCompare(b, undefined, { sensitivity: 'accent' }) === 0
    if (!same) conflicts.push({ field, mine: a, theirs: b })
  }
  return { fills, conflicts }
}

export function LinkMergeDialog({
  comparison,
  distanceText,
  countryName,
  onApply,
  onKeepAll,
}: {
  comparison: LinkComparison
  distanceText: string | null
  countryName: (code: string) => string
  /** The values to write into the form: the fills and the chosen rows. */
  onApply: (values: Partial<LinkValues>) => void
  onKeepAll: () => void
}) {
  const t = useT()
  const fieldLabel = (field: LinkField) => t(`lm.${field}` as MessageKey)
  const [choice, setChoice] = React.useState<Record<string, 'mine' | 'link'>>(() =>
    // "Use the link's" is preselected only where the form's field is
    // empty — which a conflict never is — so every row starts on Keep mine.
    Object.fromEntries(comparison.conflicts.map((c) => [c.field, c.mine ? 'mine' : 'link'])),
  )
  const show = (field: LinkField, value: string) => (field === 'country' ? countryName(value) : value)
  const apply = (which: 'all' | 'chosen') => {
    const values: Partial<LinkValues> = { ...comparison.fills }
    for (const c of comparison.conflicts) {
      if (which === 'all' || choice[c.field] === 'link') values[c.field] = c.theirs
    }
    onApply(values)
  }
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onKeepAll()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm" />
        <Dialog.Content
          data-testid="link-merge-dialog"
          className="fixed left-1/2 top-1/2 z-50 w-full max-w-xl -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary p-5 shadow-xl"
        >
          <Dialog.Title className="text-sm font-semibold text-text-primary">{t('lm.title')}</Dialog.Title>
          <Dialog.Description className="mt-1 text-xs text-text-secondary">
            {t('lm.desc')}
          </Dialog.Description>
          <table className="mt-3 w-full text-xs">
            <thead>
              <tr className="text-left text-text-tertiary">
                <th className="py-1 font-medium">{t('lm.field')}</th>
                <th className="py-1 font-medium">{t('lm.have')}</th>
                <th className="py-1 font-medium">{t('lm.fromLink')}</th>
                <th className="py-1 font-medium">{t('lm.keep')}</th>
              </tr>
            </thead>
            <tbody>
              {comparison.conflicts.map((c) => (
                <tr key={c.field} data-testid="link-merge-row" data-field={c.field} className="border-t border-border/60 align-top">
                  <td className="py-1.5 pr-2 text-text-secondary">{fieldLabel(c.field)}</td>
                  <td className="py-1.5 pr-2 text-text-primary">{show(c.field, c.mine)}</td>
                  <td className="py-1.5 pr-2 text-text-primary">
                    {show(c.field, c.theirs)}
                    {c.field === 'coordinates' && distanceText && (
                      <span data-testid="link-merge-distance" className="block text-2xs text-status-warning">
                        {distanceText}
                      </span>
                    )}
                  </td>
                  <td className="py-1.5">
                    <fieldset className="flex flex-col gap-0.5">
                      <legend className="sr-only">{fieldLabel(c.field)}</legend>
                      {(['mine', 'link'] as const).map((value) => (
                        <label key={value} className="inline-flex items-center gap-1 whitespace-nowrap">
                          <input
                            type="radio"
                            name={`link-merge-${c.field}`}
                            aria-label={t('lm.radioAria', { field: fieldLabel(c.field), choice: value === 'mine' ? t('lm.mine') : t('lm.theirs') })}
                            checked={choice[c.field] === value}
                            onChange={() => setChoice((current) => ({ ...current, [c.field]: value }))}
                          />
                          {value === 'mine' ? t('lm.mine') : t('lm.theirs')}
                        </label>
                      ))}
                    </fieldset>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {Object.keys(comparison.fills).length > 0 && (
            <p data-testid="link-merge-fills" className="mt-2 text-2xs text-text-tertiary">
              {t('lm.fills', { fields: (Object.keys(comparison.fills) as LinkField[]).map((f) => fieldLabel(f)).join(', ') })}
            </p>
          )}
          <div className={cn('mt-4 flex flex-wrap items-center justify-end gap-2')}>
            <Button variant="secondary" size="sm" data-testid="link-merge-keep-all" onClick={onKeepAll}>
              {t('lm.keepAll')}
            </Button>
            <Button variant="secondary" size="sm" data-testid="link-merge-use-all" onClick={() => apply('all')}>
              {t('lm.useAll')}
            </Button>
            <Button size="sm" data-testid="link-merge-apply" onClick={() => apply('chosen')}>
              {t('lm.apply')}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
