'use client'

import * as React from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import useSWR from 'swr'
import { Button } from '@/components/ui/button'
import { api } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import type { components } from '@/types/api.gen'
import { useInvoiceWords } from '../invoices/invoice-api'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { toApiDecimal } from './quote-inputs'
import { stopWords } from '@/lib/stops'
import { errorText } from '@/components/design/design-api'

type S = components['schemas']
type Plan = S['BillingPlanOut']
type ItemIn = S['BillingItemIn']
type StopList = S['StopList']
type Split = S['BillingSplitOut']

const KINDS: ItemIn['kind'][] = ['advance', 'partial', 'final']
const TRIGGERS = ['manual', 'on_acceptance', 'date', 'on_delivery']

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
  projectId,
}: {
  quoteId: string
  currency: string
  canEdit: boolean
  onChanged?: () => void
  /** The quote's project: when it has stops, each invoice of the plan can be listed under one. */
  projectId?: string | null
}) {
  const t = useT()
  const invoiceWords = useInvoiceWords()
  const router = useRouter()
  const { data: plan, mutate } = useSWR<Plan>(`/quotes/${quoteId}/billing-plan`, (p: string) => api.get<Plan>(p))
  // A failed or refused load simply means no stop choice is offered.
  const { data: stopList } = useSWR<StopList>(projectId ? `/projects/${projectId}/stops` : null, (p: string) => api.get<StopList>(p), {
    shouldRetryOnError: false,
  })
  const stops = (stopList?.stops ?? []).filter((stop) => stop.is_active)
  const words = stopWords({ stop_label: stopList?.stop_label, stop_label_plural: stopList?.stop_label_plural }, t)
  const [rows, setRows] = React.useState<ItemIn[] | null>(null)
  const [split, setSplit] = React.useState<Split | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  if (!plan) return null
  const why = !canEdit ? invoiceWords.editReason : (plan.refusal ?? null)
  const trigger = (value: string) => (TRIGGERS.includes(value) ? t(`bp.${value}` as MessageKey) : value)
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
  const startEditing = () => {
    setSplit(null)
    setRows((plan.exists ? plan.items : plan.suggestion).map((i) => ({ kind: i.kind, label: i.label, percent: i.percent ?? null, amount: i.amount ?? null, trigger: i.trigger as ItemIn['trigger'], due_on: i.due_on ?? null, stop_id: i.stop_id ?? null })))
  }

  const setRow = (index: number, patch: Partial<ItemIn>) => setRows((current) => (current ?? []).map((r, i) => (i === index ? { ...r, ...patch } : r)))

  return (
    <section className="space-y-2 rounded-md border border-border-subtle p-3" aria-label={t('bp.section')} data-testid="billing-plan">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-medium text-text-primary">{t('bp.title')}</h2>
        {!plan.exists && !editing && (
          <Button size="sm" variant="secondary" disabled={busy || !!why} title={why ?? undefined} onClick={startEditing} data-testid="plan-start">
            {t('bp.setUp')}
          </Button>
        )}
        {plan.exists && !editing && plan.replaceable && (
          <Button size="sm" variant="secondary" disabled={busy || !canEdit} title={!canEdit ? invoiceWords.editReason : undefined} onClick={startEditing} data-testid="plan-edit">
            {t('bp.change')}
          </Button>
        )}
        {plan.exists && !editing && plan.replaceable && (
          <Button
            size="sm"
            variant="secondary"
            disabled={busy || !canEdit}
            title={!canEdit ? invoiceWords.editReason : undefined}
            onClick={() => void run(() => api.post(`/quotes/${quoteId}/billing-plan/remove`, {}), t('bp.removeFailed'))}
            data-testid="plan-remove"
          >
            {t('bp.remove')}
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
            {t('bp.help')}
          </p>
          {rows.map((row, index) => {
            const final = row.kind === 'final'
            return (
              <div key={index} className="flex flex-wrap items-center gap-2" data-testid="plan-row">
                <span className="w-16 text-xs text-text-secondary">{KINDS.includes(row.kind) ? t(`bp.${row.kind}` as MessageKey) : row.kind}</span>
                <input
                  aria-label={t('bp.nameOf', { n: index + 1 })}
                  className="h-8 w-52 rounded border border-border-subtle bg-bg-primary px-2 text-sm"
                  value={row.label}
                  onChange={(e) => setRow(index, { label: e.target.value })}
                />
                {final ? (
                  <span className="w-24 text-xs text-text-secondary">{t('bp.theRest')}</span>
                ) : (
                  <>
                    <select
                      aria-label={t('bp.howWorked', { n: index + 1 })}
                      className="h-8 rounded border border-border-subtle bg-bg-primary px-2 text-sm"
                      value={row.amount !== null && row.amount !== undefined ? 'amount' : 'percent'}
                      onChange={(e) => setRow(index, e.target.value === 'amount' ? { percent: null, amount: '' } : { amount: null, percent: '' })}
                    >
                      <option value="percent">{t('bp.shareOpt')}</option>
                      <option value="amount">{t('bp.amountOpt')}</option>
                    </select>
                    {row.amount !== null && row.amount !== undefined ? (
                      <label className="flex items-center gap-1 text-sm">
                        <input
                          aria-label={t('bp.netAmountOf', { n: index + 1 })}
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
                          aria-label={t('bp.shareOf', { n: index + 1 })} data-plain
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
                  aria-label={t('bp.whenDue', { n: index + 1 })}
                  className="h-8 rounded border border-border-subtle bg-bg-primary px-2 text-sm"
                  value={row.trigger ?? 'manual'}
                  onChange={(e) => setRow(index, { trigger: e.target.value as ItemIn['trigger'] })}
                >
                  {TRIGGERS.map((value) => (
                    <option key={value} value={value}>
                      {trigger(value)}
                    </option>
                  ))}
                </select>
                {stops.length > 0 && (
                  <select
                    aria-label={t('bp.stopOf', { word: words.word, n: index + 1 })}
                    data-testid="plan-stop"
                    className="h-8 rounded border border-border-subtle bg-bg-primary px-2 text-sm"
                    value={row.stop_id ?? ''}
                    onChange={(e) => setRow(index, { stop_id: e.target.value || null })}
                  >
                    <option value="">{t('bp.stopSame')}</option>
                    {stops.map((stop) => (
                      <option key={stop.id} value={stop.id}>
                        {stop.name}
                      </option>
                    ))}
                  </select>
                )}
                {row.trigger === 'date' && (
                  <input
                    type="date"
                    aria-label={t('bp.dateOf', { n: index + 1 })}
                    className="h-8 rounded border border-border-subtle bg-bg-primary px-2 text-sm"
                    value={row.due_on ?? ''}
                    onChange={(e) => setRow(index, { due_on: e.target.value || null })}
                  />
                )}
                {!final && rows.length > 2 && (
                  <Button size="sm" variant="ghost" onClick={() => setRows(rows.filter((_, i) => i !== index))}>
                    {t('bp.removeRow')}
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
              title={rows.length >= 20 ? t('bp.maxTip') : undefined}
              onClick={() => setRows([...rows.slice(0, -1), { kind: 'partial', label: `Teilrechnung ${rows.length}`, percent: '10', amount: null, trigger: 'manual', due_on: null }, rows[rows.length - 1]])}
              data-testid="plan-add"
            >
              {t('bp.add')}
            </Button>
            {stops.length >= 2 && (
              <Button
                size="sm"
                variant="secondary"
                disabled={busy}
                title={t('bp.splitHelp', { word: words.word })}
                onClick={() => {
                  setBusy(true)
                  setError(null)
                  api
                    .post<Split>(`/quotes/${quoteId}/billing-plan/split-by-stop`, { items: rows })
                    .then(setSplit)
                    .catch((e) => {
                      setSplit(null)
                      setError(errorText(e, t('bp.splitFailed')))
                    })
                    .finally(() => setBusy(false))
                }}
                data-testid="plan-split"
              >
                {t('bp.split', { word: words.word })}
              </Button>
            )}
            <Button
              size="sm"
              disabled={busy}
              onClick={() =>
                void run(() => api.put(`/quotes/${quoteId}/billing-plan`, { items: rows }), t('bp.saveFailed')).then((ok) => ok && setRows(null))
              }
              data-testid="plan-save"
            >
              {t('bp.save')}
            </Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setRows(null)}>
              {t('common.cancel')}
            </Button>
          </div>
          {split && (
            <div className="space-y-1 rounded-md border border-border-subtle p-2" data-testid="plan-split-preview">
              <p className="text-xs text-text-secondary">{t('bp.splitHelp', { word: words.word })}</p>
              <ul className="space-y-0.5 text-sm">
                {split.shares.map((share) => (
                  <li key={share.stop_id} data-testid="plan-split-share">
                    <span className="font-medium text-text-primary">{share.stop_name}</span>
                    {' · '}
                    {share.source === 'group'
                      ? t('bp.splitFromGroup', { name: share.source_name, net: money(share.net) })
                      : t('bp.splitFromQuotes', { count: share.source_name, net: money(share.net) })}
                    {' · '}
                    {t('bp.splitShare', { share: share.share_percent })}
                  </li>
                ))}
              </ul>
              {split.notes.map((note, i) => (
                <p key={i} className="text-xs text-text-secondary" data-testid="plan-split-note">
                  {note}
                </p>
              ))}
              <div className="flex gap-2">
                <Button
                  size="sm"
                  onClick={() => {
                    setRows(split.items.map((i) => ({ ...i, percent: i.percent ?? null, amount: i.amount ?? null, stop_id: i.stop_id ?? null })))
                    setSplit(null)
                  }}
                  data-testid="plan-split-use"
                >
                  {t('bp.splitUse')}
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setSplit(null)}>
                  {t('common.cancel')}
                </Button>
              </div>
            </div>
          )}
        </div>
      )}

      {plan.exists && !editing && (
        <ol className="space-y-1" data-testid="plan-items">
          {plan.items.map((item) => {
            const reason = !canEdit ? invoiceWords.editReason : (item.blocked_reason ?? null)
            return (
              <li key={item.id} className="flex flex-wrap items-center gap-2 text-sm" data-testid="plan-item">
                <span className="w-6 text-text-tertiary">{item.position}.</span>
                <span className="text-text-primary">{item.label}</span>
                <span className="text-xs text-text-secondary">
                  {item.kind === 'final' ? t('bp.theRest') : item.amount ? t('bp.netSuffix', { amount: money(item.amount) }) : `${item.percent} %`} · {trigger(item.trigger)}
                  {item.trigger === 'date' && item.due_on ? ` ${item.due_on}` : ''}
                </span>
                {item.stop_name && (
                  <span className="text-xs text-text-secondary" data-testid="plan-item-stop">
                    {t('bp.stopIn', { name: item.stop_name })}
                  </span>
                )}
                {item.gross && <span className="tabular-nums text-text-secondary">{money(item.gross)}</span>}
                {item.invoice ? (
                  <Link href={`/invoices/${item.invoice.id}`} className="text-accent hover:underline" data-testid="plan-item-invoice">
                    {item.invoice.number ?? t('bp.draftInvoice')}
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
                            setError(errorText(e, t('invoices.makeFailed')))
                            setBusy(false)
                          }
                        })()
                      }
                    >
                      {t('quote.createInvoice')}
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
