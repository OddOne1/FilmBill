'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Copy, Trash2, X } from 'lucide-react'
import { formatAmount, NO_VALUE, maskAmount } from '@/lib/money'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

/**
 * One budget line as a sheet from the bottom edge, for a phone (PH7 step 2).
 * The sheet itself is a table with eleven columns; on a phone its Name column
 * is pinned and the figures are reached by swiping. This is the other way in:
 * tap **Details** on a line and every figure of it is one labelled field, with
 * what the engine made of them (Sum, Cost, Margin %) read-only underneath.
 *
 * It edits nothing by itself. A field that is left sends the same text the
 * table's own cell would send (`onCommit(column, text)`), and the page turns it
 * into the one PATCH the table sends, so a line can only be changed one way.
 * Nothing is calculated here; the three results are the API's.
 */

export type LineColumn = 'description' | 'quantity' | 'period' | 'unit_price' | 'discount' | 'unit_cost'

export interface LineSheetField {
  column: LineColumn
  /** The field's label, in the table's words. */
  label: string
  /** What the table's cell shows now (`=key` when it follows a global). */
  shown: string
  inputMode?: 'decimal'
  /** An amount: blurred, or masked when read-only, while amounts are hidden. */
  money?: boolean
}

export function LineSheet({
  name,
  editable,
  fields,
  unit,
  unitOptions,
  onUnit,
  net,
  cost,
  margin,
  onCommit,
  onDuplicate,
  onRemove,
}: {
  name: string
  editable: boolean
  fields: LineSheetField[]
  unit: { value: string; label: string }
  unitOptions: { value: string; label: string }[]
  onUnit: (value: string) => void
  net: string | null | undefined
  cost: string | null | undefined
  margin: string
  onCommit: (column: LineColumn, text: string) => void
  onDuplicate: () => void
  onRemove: () => void
}) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const byColumn = (column: LineColumn) => fields.find((field) => field.column === column)!
  const field = (column: LineColumn) => {
    const f = byColumn(column)
    return (
      <label key={column} className="block text-xs text-text-secondary">
        {f.label}
        {editable ? (
          <input
            key={`${column}-${f.shown}`}
            defaultValue={f.shown}
            inputMode={f.inputMode}
            data-money={f.money || undefined}
            data-plain={!f.money || undefined}
            onBlur={(event) => {
              if (event.target.value !== f.shown) onCommit(column, event.target.value)
            }}
            className="mt-1 block w-full rounded-md border border-border bg-bg-secondary px-3 py-2 text-sm text-text-primary"
          />
        ) : (
          <span className="mt-1 block px-1 py-2 text-sm text-text-primary">{(f.money ? maskAmount(f.shown) : f.shown) || NO_VALUE}</span>
        )}
      </label>
    )
  }
  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <button
        type="button"
        data-testid="line-details"
        aria-label={t('bs.lineOpen', { name })}
        onClick={() => setOpen(true)}
        className="shrink-0 rounded border border-border px-2 text-xs text-text-secondary md:hidden max-md:min-h-11"
      >
        {t('bs.lineOpenShort')}
      </button>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content
          data-testid="line-sheet"
          aria-describedby={undefined}
          className="fixed left-1/2 top-1/2 z-50 w-[min(30rem,94vw)] -translate-x-1/2 -translate-y-1/2 space-y-3 rounded-lg border border-border bg-bg-primary p-4 shadow-xl"
        >
          <div className="flex items-center gap-2">
            <Dialog.Title className="truncate text-sm font-semibold text-text-primary">{name}</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('common.close')}>
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          {field('description')}
          <div className="grid grid-cols-2 gap-3">
            {field('quantity')}
            {field('period')}
            <label className="block text-xs text-text-secondary">
              {t('bs.h.unit')}
              {editable ? (
                <select
                  value={unit.value}
                  onChange={(event) => onUnit(event.target.value)}
                  className="mt-1 block w-full rounded-md border border-border bg-bg-secondary px-3 py-2 text-sm text-text-primary"
                >
                  {unitOptions.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              ) : (
                <span className="mt-1 block px-1 py-2 text-sm text-text-primary">{unit.label}</span>
              )}
            </label>
            {field('unit_price')}
            {field('discount')}
            {field('unit_cost')}
          </div>
          <dl data-testid="line-sheet-results" className="grid grid-cols-3 gap-3 rounded-md bg-bg-secondary p-3 text-xs text-text-secondary">
            {([
              ['bs.h.sum', formatAmount(net)],
              ['bs.h.cost', formatAmount(cost)],
              ['bs.h.margin', margin],
            ] as [MessageKey, string][]).map(([key, value]) => (
              <div key={key}>
                <dt>{t(key)}</dt>
                <dd className="mt-0.5 text-sm tabular-nums text-text-primary">{value}</dd>
              </div>
            ))}
          </dl>
          {editable && (
            <div className="flex flex-wrap justify-between gap-2">
              <button
                type="button"
                onClick={onDuplicate}
                className="inline-flex min-h-11 items-center gap-1 rounded-md border border-border px-3 text-sm text-text-secondary"
              >
                <Copy className="h-4 w-4" /> {t('bs.lineDuplicate')}
              </button>
              <button
                type="button"
                onClick={() => {
                  setOpen(false)
                  onRemove()
                }}
                className="inline-flex min-h-11 items-center gap-1 rounded-md border border-border px-3 text-sm text-status-error"
              >
                <Trash2 className="h-4 w-4" /> {t('bs.lineRemove')}
              </button>
            </div>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
