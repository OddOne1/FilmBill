'use client'

import * as React from 'react'
import { Library, Plus, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { CatalogPicker, type PickedEntry } from '@/components/shared/catalog-picker'
import { errorText } from '@/components/design/design-api'
import { formatMoney } from '@/lib/money'
import { BlurInput, toApiDecimal, trimZeros } from '../quotes/quote-inputs'
import type { DocumentApi, LineUpdate, QuoteDetail } from '../quotes/quote-api'
import { invoiceApi, type InvoiceDetail } from './invoice-api'

type Act = (call: () => Promise<QuoteDetail>, fallback: string) => Promise<void>

/**
 * "Changes and additions" (SCOPE §8.1, Section B) on the final invoice of a
 * billing plan: overtime, extra days, extra items, and negative corrections.
 * Everything above it — the fixed block — is the baseline's and cannot be
 * changed here. A line typed with a minus is a correction. Every sum shown is
 * the server's string (rule 2); the group only exists once the first line is
 * added, and an empty one is not printed.
 */
export function AdditionsPanel({
  doc,
  docApi,
  canEdit,
  busy,
  act,
}: {
  doc: InvoiceDetail
  docApi: DocumentApi
  canEdit: boolean
  busy: boolean
  act: Act
}) {
  const [picking, setPicking] = React.useState(false)
  const groupId = doc.additions_group_id ?? null
  const lines = React.useMemo(() => doc.lines.filter((l) => groupId !== null && l.group_id === groupId), [doc.lines, groupId])
  const off = !canEdit || busy
  const why = !canEdit ? 'You do not have permission to change invoices.' : undefined
  const money = (v: string | null | undefined) => formatMoney(v, doc.currency)
  const update = (id: string, body: LineUpdate) => act(() => docApi.updateLine(doc.id, id, body), 'The change was not saved. Try again.')
  const decimal = (key: 'quantity' | 'period_value' | 'unit_price') => (id: string) => (next: string) => update(id, { [key]: toApiDecimal(next) })

  // The group is made on first use; the line goes into whatever group the server answers with.
  const ensureGroup = async (): Promise<{ id: string; detail: InvoiceDetail }> => {
    const detail = doc.additions_group_id ? doc : await invoiceApi.startAdditions(doc.id)
    return { id: detail.additions_group_id as string, detail }
  }

  const addLine = () => {
    return act(async () => {
      const { id } = await ensureGroup()
      return docApi.addLine(doc.id, { name: 'New line', kind: 'other', period_unit: 'flat', group_id: id })
    }, 'The line was not added. Try again.')
  }

  return (
    <section className="space-y-2 rounded-md border border-border-subtle p-3" aria-label="Changes and additions" data-testid="additions-panel">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-medium text-text-primary">Changes and additions</h2>
        <span className="text-xs text-text-secondary">
          Extra work or corrections since the quote. They are billed in full on this invoice; the lines above stay as they were. A minus before the amount makes it a correction.
        </span>
      </div>
      {lines.length > 0 && (
        <div className="space-y-1" data-testid="addition-lines">
          {lines.map((line) => (
            <div key={line.id} className="flex flex-wrap items-end gap-2 border-b border-border py-1 text-sm" data-testid="addition-line">
              <label className="flex min-w-[14rem] flex-1 flex-col gap-0.5 text-[11px] text-text-tertiary">
                Name
                <BlurInput label={`Name of ${line.name}`} value={line.name} wrap disabled={off} title={why} onSave={(name) => update(line.id, { name })} />
              </label>
              <label className="flex w-20 flex-col gap-0.5 text-[11px] text-text-tertiary">
                Amount
                <BlurInput label={`Amount of ${line.name}`} inputMode="decimal" value={trimZeros(line.quantity)} disabled={off} title={why} onSave={decimal('quantity')(line.id)} />
              </label>
              <label className="flex w-20 flex-col gap-0.5 text-[11px] text-text-tertiary">
                Days
                <BlurInput label={`Days of ${line.name}`} inputMode="decimal" value={trimZeros(line.period_value)} disabled={off} title={why} onSave={decimal('period_value')(line.id)} />
              </label>
              <label className="flex w-28 flex-col gap-0.5 text-[11px] text-text-tertiary">
                Price
                <BlurInput label={`Price of ${line.name}`} inputMode="decimal" value={trimZeros(line.unit_price)} disabled={off} title={why} onSave={decimal('unit_price')(line.id)} />
              </label>
              <label className="flex w-20 flex-col gap-0.5 text-[11px] text-text-tertiary">
                Discount %
                <BlurInput
                  label={`Discount of ${line.name}`}
                  inputMode="decimal"
                  value={line.discount_mode === 'percent' ? trimZeros(line.discount_value) : ''}
                  disabled={off}
                  title={why}
                  onSave={(next) => update(line.id, { discount_mode: 'percent', discount_value: next.trim() ? toApiDecimal(next) : null })}
                />
              </label>
              <span className="w-28 pb-1.5 text-right tabular-nums" data-testid="addition-net">
                {money(line.net)}
              </span>
              <Button
                size="sm"
                variant="ghost"
                aria-label={`Delete ${line.name}`}
                disabled={off}
                title={why ?? 'Delete'}
                onClick={() => void act(() => docApi.removeLine(doc.id, line.id), 'The line was not deleted. Try again.')}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="secondary" disabled={off} title={why} onClick={() => void addLine()} data-testid="add-addition">
          <Plus className="mr-1 h-3.5 w-3.5" /> Add a line
        </Button>
        <Button size="sm" variant="secondary" disabled={off} title={why} onClick={() => setPicking(true)} data-testid="add-addition-catalog">
          <Library className="mr-1 h-3.5 w-3.5" /> Add from catalog
        </Button>
      </div>
      <CatalogPicker
        open={picking}
        onOpenChange={setPicking}
        title="Add from catalog to “Changes and additions”"
        description="Gear, services and crew roles from the catalog. Each one is copied onto this invoice as it is now — name, unit, price and VAT — and stays editable."
        currency={doc.currency}
        search={async (q: string) => (await docApi.pickOptions(doc.id, q)).options}
        onAdd={async (picks: PickedEntry[], days: string | null) => {
          let next: QuoteDetail
          try {
            const { id } = await ensureGroup()
            next = await docApi.pick(doc.id, { group_id: id, days, picks })
          } catch (e) {
            throw new Error(errorText(e, 'The entries were not added. Try again.'))
          }
          await act(async () => next, 'The entries were not added. Try again.')
        }}
      />
    </section>
  )
}
