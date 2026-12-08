'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Search, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Field, fieldClass } from '@/components/design/fields'
import { formatMoney } from '@/lib/money'
import { ITEM_KIND_LABELS } from '@/lib/item-kinds'
import { cn } from '@/lib/utils'
import type { ItemKind } from '@/types'

/**
 * "Add from catalog" (Q2 Part 3): search, tick several, add them in one go.
 *
 * The budget had no picker of its own to reuse (its Add line is a typed row
 * inside budget-sheet.tsx), so this one is built to be shared: it knows
 * nothing about quotes. The caller passes `search` — which asks the server
 * for the options, with names already in the document's language — and
 * `onAdd`, which sends the choice. A budget can use it by passing its own
 * two functions.
 *
 * Nothing is priced here (rule 2): the price shown is the catalog's own
 * string, and the line's sum comes back from the server after adding.
 */

export interface PickerOption {
  source: 'item' | 'location'
  id: string
  name: string
  kind: string
  period_unit: string
  unit_price?: string | null
  has_factor: boolean
  sku?: string | null
  note?: string | null
}

export interface PickedEntry {
  source: PickerOption['source']
  id: string
}

const UNIT_WORDS: Record<string, string> = {
  day: 'per day',
  half_day: 'per half day',
  hour: 'per hour',
  night: 'per night',
  week: 'per week',
  month: 'per month',
  flat: 'flat',
  piece: 'per piece',
  km: 'per km',
}

/** "3" or "2,5" (German) → "2.5"; text handling, no arithmetic. */
function toApiDecimal(typed: string): string {
  const text = typed.trim().replace(/\s/g, '')
  if (text.includes(',')) return text.replace(/\./g, '').replace(',', '.')
  return text
}

export function CatalogPicker({
  open,
  onOpenChange,
  title,
  description,
  currency,
  search,
  onAdd,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description: string
  currency: string
  search: (q: string) => Promise<PickerOption[]>
  /** Days as typed for the server ("" = the catalog's own unit). Throw to show an error. */
  onAdd: (picks: PickedEntry[], days: string | null) => Promise<void>
}) {
  const [q, setQ] = React.useState('')
  const [options, setOptions] = React.useState<PickerOption[] | null>(null)
  const [chosen, setChosen] = React.useState<Map<string, PickerOption>>(new Map())
  const [days, setDays] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (!open) {
      setQ('')
      setChosen(new Map())
      setDays('')
      setError(null)
      setOptions(null)
      return
    }
    let live = true
    const timer = setTimeout(() => {
      search(q.trim())
        .then((found) => live && setOptions(found))
        .catch(() => live && setError('The catalog could not be searched. Close this and try again.'))
    }, q ? 200 : 0)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [open, q, search])

  const key = (o: Pick<PickerOption, 'source' | 'id'>) => `${o.source}:${o.id}`
  const toggle = (option: PickerOption) =>
    setChosen((current) => {
      const next = new Map(current)
      if (next.has(key(option))) next.delete(key(option))
      else next.set(key(option), option)
      return next
    })

  const count = chosen.size
  const why = count === 0 ? 'Tick at least one entry to add.' : null

  const add = async () => {
    if (count === 0) return
    setBusy(true)
    setError(null)
    try {
      await onAdd(
        Array.from(chosen.values()).map((o) => ({ source: o.source, id: o.id })),
        days.trim() ? toApiDecimal(days) : null,
      )
      onOpenChange(false)
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : 'The entries were not added. Try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content
          className="fixed left-1/2 top-1/2 z-50 flex max-h-[90vh] w-[min(40rem,94vw)] -translate-x-1/2 -translate-y-1/2 flex-col gap-3 rounded-lg border border-border bg-bg-primary p-4 shadow-xl"
          data-testid="catalog-picker"
        >
          <div className="flex items-center gap-2">
            <Dialog.Title className="text-sm font-semibold text-text-primary">{title}</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label="Close">
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="text-xs text-text-secondary">{description}</Dialog.Description>
          <label className="relative block">
            <Search className="pointer-events-none absolute left-2 top-2 h-4 w-4 text-text-tertiary" />
            <input
              aria-label="Search the catalog"
              placeholder="Name or article number"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              className={cn(fieldClass, 'pl-8')}
              autoFocus
            />
          </label>
          <div className="min-h-0 flex-1 overflow-y-auto rounded border border-border" data-testid="picker-options">
            {options === null && !error && <p className="p-3 text-xs text-text-tertiary">Searching…</p>}
            {options && options.length === 0 && (
              <p className="p-3 text-xs text-text-secondary">
                Nothing in the catalog or the locations matches “{q.trim()}”. Close this and use Add line to type the line yourself.
              </p>
            )}
            {options && options.length > 0 && (
              <ul className="divide-y divide-border">
                {options.map((option) => (
                  <li key={key(option)}>
                    <label className="flex cursor-pointer items-start gap-2 px-3 py-2 hover:bg-bg-hover">
                      <input
                        type="checkbox"
                        className="mt-0.5"
                        checked={chosen.has(key(option))}
                        onChange={() => toggle(option)}
                        aria-label={option.name}
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm text-text-primary">{option.name}</span>
                        <span className="block text-xs text-text-tertiary">
                          {option.source === 'location' ? 'Location' : ITEM_KIND_LABELS[option.kind as ItemKind] ?? option.kind}
                          {option.sku ? ` · ${option.sku}` : ''} · {UNIT_WORDS[option.period_unit] ?? option.period_unit}
                          {option.has_factor ? ' · rental factor' : ''}
                        </span>
                        {option.note && <span className="block text-xs text-text-tertiary">{option.note}</span>}
                      </span>
                      <span className="shrink-0 text-sm tabular-nums text-text-secondary">
                        {option.unit_price ? formatMoney(option.unit_price, currency) : 'No price'}
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <Field label="Days" hint="For entries priced per day or night; a rental factor follows from it. Empty: one.">
            <input aria-label="Days" inputMode="decimal" className={cn(fieldClass, 'w-28')} value={days} onChange={(e) => setDays(e.target.value)} />
          </Field>
          {error && (
            <p role="alert" className="text-xs text-status-error">
              {error}
            </p>
          )}
          <div className="flex items-center justify-end gap-2">
            {why && (
              <span className="text-xs text-text-tertiary" data-testid="picker-why">
                {why}
              </span>
            )}
            <Button size="sm" onClick={() => void add()} disabled={busy || !!why} title={why ?? undefined}>
              {busy ? 'Adding…' : count === 0 ? 'Add lines' : count === 1 ? 'Add 1 line' : `Add ${count} lines`}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
