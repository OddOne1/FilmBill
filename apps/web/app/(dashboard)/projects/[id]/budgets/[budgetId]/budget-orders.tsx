'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { saveBlob } from '@/lib/save-file'
import { formatAmount, maskAmount } from '@/lib/money'
import { useT } from '@/components/shared/i18n-provider'
import { AutoGrowTextarea } from '@/components/ui/auto-grow-textarea'
import { EmailComposer, EmailsPanel, type EmailApi } from '@/components/quotes/quote-email'
import type { EmailDraft, TextOption } from '@/components/quotes/quote-api'
import type { MessageKey } from '@/lib/i18n/keys'
import type { BudgetSheet, PurchaseOrder, PurchaseOrderList } from '@/types'
import { placesOf, today, useSuppliers } from './budget-costs'
import { toApiAmount } from './budget-tracking'

/**
 * The Orders tab (PO1): purchase orders on this budget.
 *
 * **A draft moves no figure; issuing sets the money aside.** Everything that
 * says what is owed comes from the budget's own tracking view, which the
 * parent fetches again after each change (`onChange`). This screen shows the
 * order's amounts exactly as the API worked them out — it never multiplies a
 * quantity by a price (rule 2).
 *
 * The word for money that is ordered but not yet invoiced is
 * `gl.ordered_open.label` — one place to rename it (D90).
 */

/** What the send window asks of an order: the same four calls as a quote's. */
const orderEmailApi: EmailApi<PurchaseOrder> = {
  emailDraft: (id) => api.get<EmailDraft>(`/purchase-orders/${id}/email-draft`),
  sendEmail: (id, body) => api.post<PurchaseOrder>(`/purchase-orders/${id}/send-email`, body),
  pdf: (id) => api.download(`/purchase-orders/${id}/pdf`),
  viewPdf: (id) => api.download(`/purchase-orders/${id}/pdf`),
}

/** While an email waits to go out, the list is read again this often. */
export const EMAIL_POLL_MS = 4000

interface LineDraft {
  key: number
  description: string
  quantity: string
  unit: string
  unit_price: string
  place: string
  tax_code_id: string
}

interface Draft {
  id: string | null
  party_id: string
  order_date: string
  payment_terms: string
  delivery_note: string
  notes_to_supplier: string
  /** This order's own texts; null follows the company's preset. */
  intro_text: string | null
  closing_text: string | null
  lines: LineDraft[]
}

let lineKey = 0
const blankLine = (place: string, tax_code_id = ''): LineDraft => ({
  key: ++lineKey,
  description: '',
  quantity: '1',
  unit: '',
  unit_price: '',
  place,
  tax_code_id,
})

function draftOf(order: PurchaseOrder, placeOf: (sectionId: string, lineId: string | null | undefined) => string): Draft {
  return {
    id: order.id,
    party_id: order.party_id,
    order_date: order.order_date,
    payment_terms: order.payment_terms ?? '',
    delivery_note: order.delivery_note ?? '',
    notes_to_supplier: order.notes_to_supplier ?? '',
    intro_text: order.intro_text ?? null,
    closing_text: order.closing_text ?? null,
    lines: order.lines.map((line) => ({
      key: ++lineKey,
      description: line.description,
      quantity: line.quantity,
      unit: line.unit ?? '',
      unit_price: line.unit_price,
      place: placeOf(line.section_id, line.line_id),
      tax_code_id: line.tax_code_id ?? '',
    })),
  }
}

export function OrdersTab({
  sheet,
  canEdit,
  closed,
  canPickParty,
  onChange,
}: {
  sheet: BudgetSheet
  canEdit: boolean
  closed: boolean
  canPickParty: boolean
  onChange: () => void | Promise<void>
}) {
  const t = useT()
  const budget = sheet.budget
  const projectId = budget.project_id
  const [orders, setOrders] = React.useState<PurchaseOrder[] | null>(null)
  const [taxCodes, setTaxCodes] = React.useState<NonNullable<PurchaseOrderList['tax_codes']>>([])
  const [error, setError] = React.useState<string | null>(null)
  const [editing, setEditing] = React.useState<Draft | null>(null)
  const [cancelling, setCancelling] = React.useState<PurchaseOrder | null>(null)
  const [sending, setSending] = React.useState<PurchaseOrder | null>(null)
  const places = React.useMemo(() => placesOf(sheet, t), [sheet, t])
  const suppliers = useSuppliers(canPickParty)

  const placeOf = React.useCallback(
    (sectionId: string, lineId: string | null | undefined) => `${sectionId}|${lineId ?? ''}`,
    [],
  )

  const load = React.useCallback(async () => {
    try {
      const list = await api.get<PurchaseOrderList>(`/projects/${projectId}/purchase-orders`)
      setOrders((list.orders ?? []).filter((order) => order.budget_id === budget.id))
      setTaxCodes(list.tax_codes ?? [])
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('po.loadFailed'))
    }
  }, [projectId, budget.id, t])

  React.useEffect(() => {
    void load()
  }, [load])

  // The mail worker sends after the window has closed; keep looking until it has said what happened.
  React.useEffect(() => {
    if (!orders?.some((order) => order.email_pending)) return
    const timer = setTimeout(() => void load(), EMAIL_POLL_MS)
    return () => clearTimeout(timer)
  }, [orders, load])

  const refreshed = async () => {
    await load()
    await onChange()
  }

  const startNew = () =>
    setEditing({
      id: null,
      party_id: '',
      order_date: today(),
      payment_terms: '',
      delivery_note: '',
      notes_to_supplier: '',
      intro_text: null,
      closing_text: null,
      lines: [blankLine(places[0]?.value ?? '')],
    })

  return (
    <div data-testid="orders-tab" className="mt-4 max-w-4xl space-y-4">
      <p className="text-sm text-text-secondary">{t('po.intro')}</p>
      {closed && <p className="text-sm text-text-secondary">{t('po.closedBudget')}</p>}
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
      {canEdit && !closed && !editing && (
        <div>
          <button
            type="button"
            data-testid="po-new"
            onClick={startNew}
            disabled={!canPickParty || suppliers.length === 0}
            className="rounded-md border border-border px-3 py-1.5 text-sm disabled:opacity-50"
          >
            {t('po.new')}
          </button>
          {!canPickParty ? (
            <p className="mt-1 text-xs text-text-secondary">{t('po.noPickParty')}</p>
          ) : (
            suppliers.length === 0 && <p className="mt-1 text-xs text-text-secondary">{t('po.noSuppliers')}</p>
          )}
        </div>
      )}
      {editing && (
        <OrderForm
          draft={editing}
          places={places}
          suppliers={suppliers}
          taxCodes={taxCodes}
          budgetId={budget.id}
          projectId={projectId}
          onCancel={() => setEditing(null)}
          onSaved={async () => {
            setEditing(null)
            await refreshed()
          }}
        />
      )}
      {orders === null && !error && <p className="text-sm text-text-secondary">{t('po.loading')}</p>}
      {orders !== null && orders.length === 0 && !editing && (
        <p data-testid="po-empty" className="text-sm text-text-secondary">
          {t('po.none')}
        </p>
      )}
      <ul className="space-y-2">
        {(orders ?? []).map((order) => (
          <li key={order.id} data-testid="po-row" data-status={order.status} className="rounded-md border border-border p-3 text-sm">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <span className="font-medium">{order.number ?? t('po.draftNumber')}</span>{' '}
                <span className="text-text-secondary">· {order.supplier_name ?? ''}</span>
              </div>
              <div className="flex items-center gap-3">
                <span data-testid="po-status" className="rounded-full border border-border px-2 py-0.5 text-xs">
                  {t(`po.status.${order.status}` as MessageKey)}
                </span>
                <span data-testid="po-total" className="tabular-nums">
                  {formatAmount(order.total)}
                </span>
              </div>
            </div>
            <ul className="mt-2 space-y-1 text-xs text-text-secondary">
              {order.lines.map((line) => (
                <li key={line.id} className="flex justify-between gap-3">
                  <span>
                    {line.description} · {line.quantity}
                    {line.unit ? ` ${line.unit}` : ''} × {maskAmount(line.unit_price)}
                    {line.section_name ? ` · ${line.section_name}` : ''}
                  </span>
                  <span className="tabular-nums">{formatAmount(line.amount)}</span>
                </li>
              ))}
            </ul>
            <p data-testid="po-gross" className="mt-2 text-xs text-text-secondary">
              {order.gross != null && order.vat != null
                ? t('po.gross', { net: formatAmount(order.total), vat: formatAmount(order.vat), gross: formatAmount(order.gross) })
                : t('po.grossUnknown')}
            </p>
            {order.status === 'cancelled' && order.cancel_reason && (
              <p className="mt-2 text-xs text-text-secondary">{t('po.cancelledBecause', { reason: order.cancel_reason })}</p>
            )}
            <div className="mt-2 flex flex-wrap gap-2">
              <PdfButton order={order} />
              {canEdit && (order.status === 'issued' || order.status === 'closed') && (
                <button type="button" data-testid="po-send" onClick={() => setSending(order)} className="rounded border border-border px-2 py-1 text-xs">
                  {t('po.send')}
                </button>
              )}
              {canEdit && !closed && (order.status === 'draft' || order.status === 'issued') && (
              <>
                {order.status === 'draft' && (
                  <>
                    <button
                      type="button"
                      data-testid="po-edit"
                      onClick={() => setEditing(draftOf(order, placeOf))}
                      className="rounded border border-border px-2 py-1 text-xs"
                    >
                      {t('po.edit')}
                    </button>
                    <IssueButton order={order} onDone={refreshed} />
                  </>
                )}
                <button
                  type="button"
                  data-testid="po-cancel"
                  onClick={() => setCancelling(order)}
                  className="rounded border border-border px-2 py-1 text-xs"
                >
                  {t('po.cancel')}
                </button>
              </>
              )}
            </div>
            <EmailsPanel quote={{ emails: order.emails ?? [] }} />
            {cancelling?.id === order.id && (
              <CancelForm order={order} onClose={() => setCancelling(null)} onDone={async () => {
                setCancelling(null)
                await refreshed()
              }} />
            )}
          </li>
        ))}
      </ul>
      {sending && (
        <EmailComposer<PurchaseOrder>
          quote={sending}
          open
          noun="purchase order"
          emailApi={orderEmailApi}
          description={t('po.sendDescription')}
          onOpenChange={(open) => !open && setSending(null)}
          onQueued={(queued) => setOrders((all) => (all ?? []).map((o) => (o.id === queued.id ? queued : o)))}
        />
      )}
    </div>
  )
}

/** The order as a PDF: a watermarked preview for a draft, the stored file once issued. */
function PdfButton({ order }: { order: PurchaseOrder }) {
  const t = useT()
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  return (
    <span className="inline-flex flex-col">
      <button
        type="button"
        data-testid="po-pdf"
        disabled={busy}
        onClick={async () => {
          setBusy(true)
          setError(null)
          try {
            saveBlob(await api.download(`/purchase-orders/${order.id}/pdf`), `${order.number ?? t('po.pdfDraftName')}.pdf`)
          } catch (err) {
            setError(err instanceof ApiError ? err.detail : t('po.pdfFailed'))
          } finally {
            setBusy(false)
          }
        }}
        className="rounded border border-border px-2 py-1 text-xs disabled:opacity-50"
      >
        {busy ? t('po.pdfMaking') : t('po.pdf')}
      </button>
      {error && (
        <span role="alert" className="mt-1 text-xs text-danger">
          {error}
        </span>
      )}
    </span>
  )
}

function IssueButton({ order, onDone }: { order: PurchaseOrder; onDone: () => Promise<void> }) {
  const t = useT()
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const noLines = order.lines.length === 0
  return (
    <span className="inline-flex flex-col">
      <button
        type="button"
        data-testid="po-issue"
        disabled={busy || noLines}
        title={noLines ? t('po.m.noLines') : undefined}
        onClick={async () => {
          setBusy(true)
          setError(null)
          try {
            await api.post(`/purchase-orders/${order.id}/issue`, {})
            await onDone()
          } catch (err) {
            setError(err instanceof ApiError ? err.detail : t('po.saveFailed'))
          } finally {
            setBusy(false)
          }
        }}
        className="rounded bg-accent px-2 py-1 text-xs text-white disabled:opacity-50"
      >
        {t('po.issue')}
      </button>
      {noLines && <span className="mt-1 text-xs text-text-secondary">{t('po.m.noLines')}</span>}
      {error && (
        <span role="alert" className="mt-1 text-xs text-danger">
          {error}
        </span>
      )}
    </span>
  )
}

function CancelForm({ order, onClose, onDone }: { order: PurchaseOrder; onClose: () => void; onDone: () => Promise<void> }) {
  const t = useT()
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const missing = reason.trim() ? null : t('po.m.reason')
  return (
    <form
      data-testid="po-cancel-form"
      className="mt-2 space-y-2 rounded-md border border-border bg-bg-secondary p-2"
      onSubmit={async (event) => {
        event.preventDefault()
        if (missing) return
        setBusy(true)
        setError(null)
        try {
          await api.post(`/purchase-orders/${order.id}/cancel`, { reason: reason.trim() })
          await onDone()
        } catch (err) {
          setError(err instanceof ApiError ? err.detail : t('po.saveFailed'))
        } finally {
          setBusy(false)
        }
      }}
    >
      <label className="block text-xs">
        {t('po.cancelWhy')}
        <input
          aria-label={t('po.cancelWhy')}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          className="mt-1 w-full rounded border border-border bg-transparent px-2 py-1 text-xs"
        />
      </label>
      <div className="flex items-center gap-2">
        <button type="submit" disabled={busy || !!missing} className="rounded border border-border px-2 py-1 text-xs disabled:opacity-50">
          {t('po.cancelConfirm')}
        </button>
        <button type="button" onClick={onClose} className="rounded px-2 py-1 text-xs text-text-secondary">
          {t('po.back')}
        </button>
        {missing && <span className="text-xs text-text-secondary">{t('po.m.needs', { what: missing })}</span>}
      </div>
      {error && (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      )}
    </form>
  )
}

function OrderForm({
  draft: initial,
  places,
  suppliers,
  taxCodes,
  budgetId,
  projectId,
  onCancel,
  onSaved,
}: {
  draft: Draft
  places: ReturnType<typeof placesOf>
  suppliers: { id: string; name: string }[]
  taxCodes: NonNullable<PurchaseOrderList['tax_codes']>
  budgetId: string
  projectId: string
  onCancel: () => void
  onSaved: () => Promise<void>
}) {
  const t = useT()
  const [draft, setDraft] = React.useState<Draft>(initial)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const setLine = (key: number, patch: Partial<LineDraft>) =>
    setDraft((current) => ({ ...current, lines: current.lines.map((line) => (line.key === key ? { ...line, ...patch } : line)) }))

  // Why Save is not available, in words (rule 17c).
  const missing: string[] = []
  if (!draft.party_id) missing.push(t('po.m.supplier'))
  if (!draft.order_date) missing.push(t('po.m.date'))
  if (draft.lines.some((line) => !line.description.trim() || !line.quantity.trim() || !line.unit_price.trim() || !line.place)) {
    missing.push(t('po.m.line'))
  }

  const body = () => ({
    party_id: draft.party_id,
    order_date: draft.order_date,
    payment_terms: draft.payment_terms.trim() || null,
    delivery_note: draft.delivery_note.trim() || null,
    notes_to_supplier: draft.notes_to_supplier.trim() || null,
    intro_text: draft.intro_text,
    closing_text: draft.closing_text,
    lines: draft.lines.map((line) => {
      const place = places.find((row) => row.value === line.place)!
      return {
        description: line.description.trim(),
        quantity: toApiAmount(line.quantity),
        unit: line.unit.trim() || null,
        unit_price: toApiAmount(line.unit_price),
        section_id: place.section_id,
        line_id: place.line_id,
        tax_code_id: line.tax_code_id || null,
      }
    }),
  })

  const save = async () => {
    if (missing.length) return
    setBusy(true)
    setError(null)
    try {
      if (draft.id) await api.put(`/purchase-orders/${draft.id}`, body())
      else await api.post(`/projects/${projectId}/purchase-orders`, { budget_id: budgetId, ...body() })
      await onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('po.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  const field = 'rounded border border-border bg-transparent px-2 py-1 text-xs'
  return (
    <form
      data-testid="po-form"
      onSubmit={(event) => {
        event.preventDefault()
        void save()
      }}
      className="space-y-3 rounded-md border border-border bg-bg-secondary p-3 text-sm"
    >
      <p className="text-xs font-medium">{t(draft.id ? 'po.f.editTitle' : 'po.f.newTitle')}</p>
      <div className="grid gap-2 sm:grid-cols-2">
        <select
          aria-label={t('po.f.supplier')}
          value={draft.party_id}
          onChange={(event) => setDraft({ ...draft, party_id: event.target.value })}
          className={field}
        >
          <option value="">{t('po.f.supplierPick')}</option>
          {suppliers.map((party) => (
            <option key={party.id} value={party.id}>
              {party.name}
            </option>
          ))}
        </select>
        <input
          type="date"
          aria-label={t('po.f.date')}
          value={draft.order_date}
          onChange={(event) => setDraft({ ...draft, order_date: event.target.value })}
          className={field}
        />
        <input
          aria-label={t('po.f.terms')}
          placeholder={t('po.f.terms')}
          value={draft.payment_terms}
          onChange={(event) => setDraft({ ...draft, payment_terms: event.target.value })}
          className={field}
        />
        <input
          aria-label={t('po.f.delivery')}
          placeholder={t('po.f.delivery')}
          value={draft.delivery_note}
          onChange={(event) => setDraft({ ...draft, delivery_note: event.target.value })}
          className={field}
        />
      </div>
      <ul className="space-y-2">
        {draft.lines.map((line, index) => (
          <li key={line.key} data-testid="po-form-line" className="grid gap-2 rounded border border-border p-2 sm:grid-cols-6">
            <input
              aria-label={t('po.f.description')}
              placeholder={t('po.f.description')}
              value={line.description}
              onChange={(event) => setLine(line.key, { description: event.target.value })}
              className={`${field} sm:col-span-3`}
            />
            <input
              aria-label={t('po.f.qty')} data-plain
              placeholder={t('po.f.qty')}
              inputMode="decimal"
              value={line.quantity}
              onChange={(event) => setLine(line.key, { quantity: event.target.value })}
              className={field}
            />
            <input
              aria-label={t('po.f.unit')}
              placeholder={t('po.f.unit')}
              value={line.unit}
              onChange={(event) => setLine(line.key, { unit: event.target.value })}
              className={field}
            />
            <input
              aria-label={t('po.f.price')}
              placeholder={t('po.f.price')}
              inputMode="decimal"
              value={line.unit_price}
              onChange={(event) => setLine(line.key, { unit_price: event.target.value })}
              className={field}
            />
            <select
              aria-label={t('po.f.where')}
              value={line.place}
              onChange={(event) => setLine(line.key, { place: event.target.value })}
              className={`${field} sm:col-span-4`}
            >
              {places.map((row) => (
                <option key={row.value} value={row.value}>
                  {row.label}
                </option>
              ))}
            </select>
            <select
              aria-label={t('po.f.tax')}
              value={line.tax_code_id}
              onChange={(event) => setLine(line.key, { tax_code_id: event.target.value })}
              className={`${field} sm:col-span-2`}
            >
              <option value="">{t('po.f.taxNone')}</option>
              {taxCodes.map((code) => (
                <option key={code.id} value={code.id}>
                  {code.code} · {code.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={draft.lines.length === 1}
              title={draft.lines.length === 1 ? t('po.m.lastLine') : undefined}
              onClick={() => setDraft({ ...draft, lines: draft.lines.filter((row) => row.key !== line.key) })}
              className="rounded border border-border px-2 py-1 text-xs disabled:opacity-50 sm:col-span-2"
            >
              {t('po.removeLine', { n: String(index + 1) })}
            </button>
          </li>
        ))}
      </ul>
      <button
        type="button"
        onClick={() => setDraft({ ...draft, lines: [
              ...draft.lines,
              blankLine(draft.lines[draft.lines.length - 1]?.place ?? places[0]?.value ?? '', draft.lines[draft.lines.length - 1]?.tax_code_id ?? ''),
            ] })}
        className="rounded border border-border px-2 py-1 text-xs"
      >
        {t('po.addLine')}
      </button>
      <textarea
        aria-label={t('po.f.notes')}
        placeholder={t('po.f.notes')}
        value={draft.notes_to_supplier}
        onChange={(event) => setDraft({ ...draft, notes_to_supplier: event.target.value })}
        className={`${field} w-full`}
        rows={2}
      />
      <OrderTexts
        projectId={projectId}
        partyId={draft.party_id}
        own={{ intro: draft.intro_text, closing: draft.closing_text }}
        onChange={(kind, value) => setDraft((current) => ({ ...current, [`${kind}_text`]: value }))}
      />
      <p className="text-xs text-text-secondary">{t('po.net')}</p>
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" data-testid="po-save" disabled={busy || missing.length > 0} className="rounded bg-accent px-3 py-1.5 text-xs text-white disabled:opacity-50">
          {t('po.save')}
        </button>
        <button type="button" onClick={onCancel} className="rounded px-3 py-1.5 text-xs text-text-secondary">
          {t('po.back')}
        </button>
        {missing.length > 0 && <span data-testid="po-missing" className="text-xs text-text-secondary">{t('po.m.needs', { what: missing.join(', ') })}</span>}
      </div>
      {error && (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      )}
    </form>
  )
}

const TEXT_KINDS = ['intro', 'closing'] as const
type OrderTextKind = (typeof TEXT_KINDS)[number]

/**
 * The order's intro and closing text (DD5c): prefilled with the company's preset
 * in the language the order will print in, and changeable for this order only.
 * An untouched box is sent as null, so it follows the preset until issue.
 */
function OrderTexts({
  projectId,
  partyId,
  own,
  onChange,
}: {
  projectId: string
  partyId: string
  own: Record<OrderTextKind, string | null>
  onChange: (kind: OrderTextKind, value: string | null) => void
}) {
  const t = useT()
  const [options, setOptions] = React.useState<TextOption[] | null>(null)
  const [failed, setFailed] = React.useState(false)

  React.useEffect(() => {
    setOptions(null)
    setFailed(false)
    if (!partyId) return
    let live = true
    api
      .get<{ options?: TextOption[] }>(`/projects/${projectId}/purchase-order-texts?party_id=${partyId}`)
      .then((r) => live && setOptions(r.options ?? []))
      .catch(() => live && setFailed(true))
    return () => {
      live = false
    }
  }, [projectId, partyId])

  if (!partyId) return <p className="text-xs text-text-secondary">{t('po.texts.pickSupplier')}</p>
  if (failed) return <p className="text-xs text-text-secondary">{t('po.texts.failed')}</p>
  if (options === null) return <p className="text-xs text-text-secondary">{t('po.texts.loading')}</p>
  return (
    <div className="space-y-2" data-testid="po-texts">
      {TEXT_KINDS.map((kind) => {
        const choices = options.filter((o) => o.kind === kind)
        const main = choices.find((o) => o.is_main)?.body ?? ''
        const value = own[kind] ?? main
        const label = t(`po.texts.${kind}` as MessageKey)
        return (
          <div key={kind} className="space-y-1">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-medium">{label}</span>
              {choices.length > 1 && (
                <select
                  aria-label={t('po.texts.saved', { what: label })}
                  className="rounded border border-border bg-transparent px-2 py-0.5 text-xs"
                  value={choices.findIndex((o) => o.body === value)}
                  onChange={(event) => {
                    const picked = choices[Number(event.target.value)]
                    if (picked) onChange(kind, picked.is_main ? null : picked.body)
                  }}
                >
                  {choices.every((o) => o.body !== value) && <option value={-1}>{t('po.texts.ownText')}</option>}
                  {choices.map((o, index) => (
                    <option key={o.id ?? 'built-in'} value={index}>
                      {o.name ?? t('po.texts.standard')}
                    </option>
                  ))}
                </select>
              )}
              {own[kind] !== null && (
                <button type="button" className="text-accent hover:underline" onClick={() => onChange(kind, null)}>
                  {t('po.texts.reset')}
                </button>
              )}
            </div>
            {/* Grows with the text, so a greeting and a name under it are never cut off. */}
            <AutoGrowTextarea
              aria-label={label}
              value={value}
              onChange={(event) => onChange(kind, event.target.value === main ? null : event.target.value)}
              className="min-h-[4rem] w-full resize-y rounded border border-border bg-transparent px-2 py-1 text-xs"
            />
          </div>
        )
      })}
      <p className="text-xs text-text-secondary">{t('po.texts.braces')}</p>
    </div>
  )
}
