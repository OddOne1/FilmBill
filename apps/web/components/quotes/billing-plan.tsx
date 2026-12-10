'use client'

import * as React from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import useSWR from 'swr'
import { Button } from '@/components/ui/button'
import { api } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import type { components } from '@/types/api.gen'
import { INVOICE_EDIT_REASON } from '../invoices/invoice-api'
import { toApiDecimal } from './quote-inputs'
import { errorText } from '@/components/design/design-api'

type S = components['schemas']
type Plan = S['BillingPlanOut']
type ItemIn = S['BillingItemIn']

const KIND_LABELS: Record<ItemIn['kind'], string> = { advance: 'Advance', partial: 'Partial', final: 'Final' }
const TRIGGER_LABELS: Record<string, string> = {
  manual: 'When I decide',
  on_acceptance: 'When the quote is accepted',
  date: 'On a date',
  on_delivery: 'On delivery',
}

/**
 * Bill a quote in parts (P3): an advance, partial invoices and a final invoice
 * that bills what is left. The percentages are typed here; every amount shown
 * comes from the server, so the web app never adds up money (rule 2).
 */
export function BillingPlanPanel({
  quoteId,
  currency,
  canEdit,
  onChanged,
}: {
  quoteId: string
  currency: string
  canEdit: boolean
  onChanged?: () => void
}) {
  const router = useRouter()
  const { data: plan, mutate } = useSWR<Plan>(`/quotes/${quoteId}/billing-plan`, (p: string) => api.get<Plan>(p))
  const [rows, setRows] = React.useState<ItemIn[] | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  if (!plan) return null
  const why = !canEdit ? INVOICE_EDIT_REASON : (plan.refusal ?? null)
  const money = (v: string | null | undefined) => formatMoney(v, currency)

  async function run(work: () => Promise<unknown>, fallback: string): Promise<boolean> {
    setBusy(true)
    setError(null)
    try {
      await work()
      await mutate()
      onChanged?.()
      return true
    } catch (e) {
      setError(errorText(e, fallback))
      return false
    } finally {
      setBusy(false)
    }
  }

  const editing = rows !== null
  const startEditing = () => setRows((plan.exists ? plan.items : plan.suggestion).map((i) => ({ kind: i.kind, label: i.label, percent: i.percent ?? null, amount: i.amount ?? null, trigger: i.trigger as ItemIn['trigger'], due_on: i.due_on ?? null })))

  const setRow = (index: number, patch: Partial<ItemIn>) => setRows((current) => (current ?? []).map((r, i) => (i === index ? { ...r, ...patch } : r)))

  return (
    <section className="space-y-2 rounded-md border border-border-subtle p-3" aria-label="Billing in parts" data-testid="billing-plan">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-medium text-text-primary">Bill in parts</h2>
        {!plan.exists && !editing && (
          <Button size="sm" variant="secondary" disabled={busy || !!why} title={why ?? undefined} onClick={startEditing} data-testid="plan-start">
            Set up…
          </Button>
        )}
        {plan.exists && !editing && plan.replaceable && (
          <Button size="sm" variant="secondary" disabled={busy || !canEdit} title={!canEdit ? INVOICE_EDIT_REASON : undefined} onClick={startEditing} data-testid="plan-edit">
            Change plan
          </Button>
        )}
        {plan.exists && !editing && plan.replaceable && (
          <Button
            size="sm"
            variant="secondary"
            disabled={busy || !canEdit}
            title={!canEdit ? INVOICE_EDIT_REASON : undefined}
            onClick={() => void run(() => api.post(`/quotes/${quoteId}/billing-plan/remove`, {}), 'The plan could not be removed. Try again.')}
            data-testid="plan-remove"
          >
            Remove plan
          </Button>
        )}
        {!plan.exists && !editing && why && (
          <span className="text-xs text-text-tertiary" data-testid="plan-reason">
            {why}
          </span>
        )}
      </div>

      {error && (
        <p role="alert" className="text-sm text-status-error" data-testid="plan-error">
          {error}
        </p>
      )}

      {editing && rows && (
        <div className="space-y-2" data-testid="plan-editor">
          <p className="text-xs text-text-secondary">
            Each invoice before the last bills a share of the whole service, or a fixed amount without VAT. The final invoice bills what is left, so the invoices always add up to the quote.
          </p>
          {rows.map((row, index) => {
            const final = row.kind === 'final'
            return (
              <div key={index} className="flex flex-wrap items-center gap-2" data-testid="plan-row">
                <span className="w-16 text-xs text-text-secondary">{KIND_LABELS[row.kind]}</span>
                <input
                  aria-label={`Name of invoice ${index + 1}`}
                  className="h-8 w-52 rounded border border-border-subtle bg-bg-primary px-2 text-sm"
                  value={row.label}
                  onChange={(e) => setRow(index, { label: e.target.value })}
                />
                {final ? (
                  <span className="w-24 text-xs text-text-secondary">the rest</span>
                ) : (
                  <>
                    <select
                      aria-label={`How invoice ${index + 1} is worked out`}
                      className="h-8 rounded border border-border-subtle bg-bg-primary px-2 text-sm"
                      value={row.amount !== null && row.amount !== undefined ? 'amount' : 'percent'}
                      onChange={(e) => setRow(index, e.target.value === 'amount' ? { percent: null, amount: '' } : { amount: null, percent: '' })}
                    >
                      <option value="percent">Share in %</option>
                      <option value="amount">Fixed amount, net</option>
                    </select>
                    {row.amount !== null && row.amount !== undefined ? (
                      <label className="flex items-center gap-1 text-sm">
                        <input
                          aria-label={`Net amount of invoice ${index + 1}`}
                          className="h-8 w-28 rounded border border-border-subtle bg-bg-primary px-2 text-right text-sm tabular-nums"
                          inputMode="decimal"
                          value={row.amount ?? ''}
                          onChange={(e) => setRow(index, { amount: toApiDecimal(e.target.value) })}
                        />
                        {currency}
                      </label>
                    ) : (
                      <label className="flex items-center gap-1 text-sm">
                        <input
                          aria-label={`Share of invoice ${index + 1} in percent`}
                          className="h-8 w-20 rounded border border-border-subtle bg-bg-primary px-2 text-right text-sm tabular-nums"
                          inputMode="decimal"
                          value={row.percent ?? ''}
                          onChange={(e) => setRow(index, { percent: e.target.value })}
                        />
                        %
                      </label>
                    )}
                  </>
                )}
                <select
                  aria-label={`When invoice ${index + 1} is due to be made`}
                  className="h-8 rounded border border-border-subtle bg-bg-primary px-2 text-sm"
                  value={row.trigger ?? 'manual'}
                  onChange={(e) => setRow(index, { trigger: e.target.value as ItemIn['trigger'] })}
                >
                  {Object.entries(TRIGGER_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
                {row.trigger === 'date' && (
                  <input
                    type="date"
                    aria-label={`Date of invoice ${index + 1}`}
                    className="h-8 rounded border border-border-subtle bg-bg-primary px-2 text-sm"
                    value={row.due_on ?? ''}
                    onChange={(e) => setRow(index, { due_on: e.target.value || null })}
                  />
                )}
                {!final && rows.length > 2 && (
                  <Button size="sm" variant="ghost" onClick={() => setRows(rows.filter((_, i) => i !== index))}>
                    Remove
                  </Button>
                )}
              </div>
            )
          })}
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={rows.length >= 20}
              title={rows.length >= 20 ? 'A plan has at most 20 invoices.' : undefined}
              onClick={() => setRows([...rows.slice(0, -1), { kind: 'partial', label: `Teilrechnung ${rows.length}`, percent: '10', amount: null, trigger: 'manual', due_on: null }, rows[rows.length - 1]])}
              data-testid="plan-add"
            >
              Add an invoice
            </Button>
            <Button
              size="sm"
              disabled={busy}
              onClick={() =>
                void run(() => api.put(`/quotes/${quoteId}/billing-plan`, { items: rows }), 'The plan was not saved. Try again.').then((ok) => ok && setRows(null))
              }
              data-testid="plan-save"
            >
              Save plan
            </Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setRows(null)}>
              Cancel
            </Button>
          </div>
        </div>
      )}

      {plan.exists && !editing && (
        <ol className="space-y-1" data-testid="plan-items">
          {plan.items.map((item) => {
            const reason = !canEdit ? INVOICE_EDIT_REASON : (item.blocked_reason ?? null)
            return (
              <li key={item.id} className="flex flex-wrap items-center gap-2 text-sm" data-testid="plan-item">
                <span className="w-6 text-text-tertiary">{item.position}.</span>
                <span className="text-text-primary">{item.label}</span>
                <span className="text-xs text-text-secondary">
                  {item.kind === 'final' ? 'the rest' : item.amount ? `${money(item.amount)} net` : `${item.percent} %`} · {TRIGGER_LABELS[item.trigger] ?? item.trigger}
                  {item.trigger === 'date' && item.due_on ? ` ${item.due_on}` : ''}
                </span>
                {item.gross && <span className="tabular-nums text-text-secondary">{money(item.gross)}</span>}
                {item.invoice ? (
                  <Link href={`/invoices/${item.invoice.id}`} className="text-accent hover:underline" data-testid="plan-item-invoice">
                    {item.invoice.number ?? 'Draft invoice'}
                  </Link>
                ) : (
                  <>
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={busy || !!reason}
                      title={reason ?? undefined}
                      data-testid="plan-item-create"
                      onClick={() =>
                        void (async () => {
                          setBusy(true)
                          setError(null)
                          try {
                            const made = await api.post<{ id: string }>(`/quotes/${quoteId}/billing-plan/items/${item.id}/invoice`, {})
                            router.push(`/invoices/${made.id}`)
                          } catch (e) {
                            setError(errorText(e, 'The invoice could not be made. Try again.'))
                            setBusy(false)
                          }
                        })()
                      }
                    >
                      Create invoice
                    </Button>
                    {reason && (
                      <span className="text-xs text-text-tertiary" data-testid="plan-item-reason">
                        {reason}
                      </span>
                    )}
                  </>
                )}
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
