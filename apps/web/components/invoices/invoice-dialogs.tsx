'use client'

import * as React from 'react'
import { AlertTriangle } from 'lucide-react'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { formatMoney } from '@/lib/money'
import { ActionDialog } from '../quotes/quote-dialogs'
import { cn } from '@/lib/utils'
import {
  invoiceApi,
  invoiceApiFor,
  PAYMENT_METHOD_LABELS,
  today,
  type DocKind,
  type InvoiceDetail,
  type InvoiceFinalizeCheck,
  type Payment,
  type PaymentMethod,
} from './invoice-api'

/**
 * Finalize an invoice or a credit note: the number it will get, the date, the
 * due date (invoices), and the server's checklist. A missing service date
 * blocks an invoice and says so here, before the click.
 */
export function FinalizeInvoiceDialog({
  doc,
  kind,
  open,
  onOpenChange,
  onDone,
}: {
  doc: InvoiceDetail
  kind: DocKind
  open: boolean
  onOpenChange: (open: boolean) => void
  onDone: (doc: InvoiceDetail) => void
}) {
  const credit = kind === 'credit_note'
  const noun = credit ? 'credit note' : 'invoice'
  const [documentDate, setDocumentDate] = React.useState(today())
  const [dueDate, setDueDate] = React.useState(doc.due_date ?? '')
  const [dueTouched, setDueTouched] = React.useState(false)
  const [check, setCheck] = React.useState<InvoiceFinalizeCheck | null>(null)
  const [backdated, setBackdated] = React.useState(false)
  const [dateConfirmed, setDateConfirmed] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (!open) return
    let live = true
    setError(null)
    invoiceApiFor(kind)
      .finalizeCheck(doc.id, documentDate)
      .then((c) => {
        if (!live) return
        setCheck(c)
        // The date the payment terms give, until somebody types another.
        if (!credit && !dueTouched) setDueDate(c.due_date ?? doc.due_date ?? '')
      })
      .catch((e) => live && setError(errorText(e, 'The checklist could not be loaded. Close this and try again.')))
    return () => {
      live = false
    }
  }, [open, kind, credit, doc.id, doc.due_date, documentDate, dueTouched])

  const blocking = check?.checks.filter((c) => c.blocking) ?? []
  const why = !check
    ? 'Loading the checklist…'
    : blocking.length > 0
      ? 'Fix the items marked as blocking first.'
      : check.out_of_order && !backdated
        ? 'Confirm the earlier date first.'
        : check.service_date_assumed && !dateConfirmed
          ? 'Confirm the service date first.'
          : !credit && dueDate && dueDate < documentDate
          ? 'The due date cannot be before the invoice date.'
          : null

  const finalize = async () => {
    setBusy(true)
    setError(null)
    try {
      const done = await invoiceApiFor(kind).finalize(doc.id, {
        document_date: documentDate,
        due_date: credit ? null : dueDate || null,
        confirm_out_of_order: backdated,
        confirm_service_date: dateConfirmed,
      })
      onOpenChange(false)
      onDone(done)
    } catch (e) {
      setError(errorText(e, `The ${noun} could not be finalized. Nothing was numbered; try again.`))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Finalize ${noun}`}
      description={
        credit
          ? 'Finalizing numbers the credit note and stores its PDF. After that it cannot be changed.'
          : 'Finalizing numbers the invoice and stores its PDF. After that it cannot be changed; a mistake is corrected with a credit note.'
      }
      action={check?.number ? `Finalize as ${check.number}` : 'Finalize'}
      busyLabel="Finalizing…"
      why={why}
      onConfirm={() => void finalize()}
      error={error}
      busy={busy}
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label={credit ? 'Credit note date' : 'Invoice date'}>
          <input
            type="date"
            aria-label={credit ? 'Credit note date' : 'Invoice date'}
            className={fieldClass}
            value={documentDate}
            onChange={(e) => setDocumentDate(e.target.value)}
          />
        </Field>
        {!credit && (
          <Field label="Due date" hint="Empty: from the payment terms.">
            <input
              type="date"
              aria-label="Due date"
              className={fieldClass}
              value={dueDate}
              onChange={(e) => {
                setDueTouched(true)
                setDueDate(e.target.value)
              }}
            />
          </Field>
        )}
      </div>
      {check && (
        <p className="text-xs text-text-secondary" data-testid="finalize-number">
          Number: <span className="font-mono text-text-primary">{check.number ?? '—'}</span>
          {check.totals?.gross && ` · Total gross ${formatMoney(check.totals.gross, doc.currency)}`}
        </p>
      )}
      {check && check.checks.length > 0 && (
        <ul className="space-y-1.5" data-testid="finalize-checklist">
          {check.checks.map((c) => (
            <li
              key={`${c.code}-${c.message}`}
              className={
                c.blocking
                  ? 'rounded border border-status-error/40 bg-status-error/10 px-2 py-1 text-xs text-text-primary'
                  : 'rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1 text-xs text-text-primary'
              }
            >
              <AlertTriangle className="mr-1 inline h-3 w-3" />
              {c.blocking && <strong>Blocking: </strong>}
              {c.message}
            </li>
          ))}
        </ul>
      )}
      {check && check.checks.length === 0 && <p className="text-xs text-text-secondary">Nothing to look at: no warnings.</p>}
      {check?.service_date_assumed && (
        <label
          className="flex items-start gap-1.5 rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary"
          data-testid="service-date-assumed"
        >
          <input type="checkbox" aria-label="Confirm the service date" checked={dateConfirmed} onChange={(e) => setDateConfirmed(e.target.checked)} />
          <span>
            {check.service_date_assumed.message} I confirm that this is the day of the service. To use another day, close this and change Service from.
          </span>
        </label>
      )}
      {check?.out_of_order && (
        <label className="flex items-start gap-1.5 rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary">
          <input type="checkbox" aria-label="Confirm the earlier date" checked={backdated} onChange={(e) => setBackdated(e.target.checked)} />
          <span>
            {check.out_of_order.message} I confirm this {noun} is meant to carry the earlier date. This is kept in the audit log.
          </span>
        </label>
      )}
    </ActionDialog>
  )
}

/** Record a payment by hand: the date, the amount, how, and a note. More than is open needs a reason. */
export function PaymentDialog({
  invoice,
  open,
  onOpenChange,
  onDone,
}: {
  invoice: InvoiceDetail
  open: boolean
  onOpenChange: (open: boolean) => void
  onDone: (doc: InvoiceDetail) => void
}) {
  const [paidOn, setPaidOn] = React.useState(today())
  const [amount, setAmount] = React.useState(invoice.open ?? '')
  const [method, setMethod] = React.useState<PaymentMethod>('bank_transfer')
  const [note, setNote] = React.useState('')
  const [overReason, setOverReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const typed = amount.trim().replace(',', '.')
  const validAmount = /^\d{1,16}(\.\d{1,2})?$/.test(typed) && Number(typed) > 0
  // Only decides whether to ask for the reason; the server works out what is really open.
  const paysMore = validAmount && invoice.open != null && Number(typed) > Number(invoice.open)
  const why = !paidOn
    ? 'Choose the day the money arrived.'
    : !validAmount
      ? 'Type the amount received, for example 1200.50.'
      : paysMore && !overReason.trim()
        ? 'This is more than is open. Say why under “Reason for paying more”, for example “Rounding between currencies”.'
        : null

  const record = async () => {
    if (why) return
    setBusy(true)
    setError(null)
    try {
      const done = await invoiceApi.pay(invoice.id, {
        paid_on: paidOn,
        amount: typed,
        method,
        note: note.trim() || null,
        overpayment_reason: paysMore ? overReason.trim() : null,
      })
      onOpenChange(false)
      onDone(done)
    } catch (e) {
      setError(errorText(e, 'The payment was not recorded. Check the amount and try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Record a payment"
      description={`Record money you received for this invoice. Open now: ${formatMoney(invoice.open, invoice.currency)}. If the customer paid more, say why and it is recorded as an overpayment.`}
      action="Record payment"
      busyLabel="Saving…"
      why={why}
      onConfirm={() => void record()}
      error={error}
      busy={busy}
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label="Paid on">
          <input type="date" aria-label="Paid on" className={fieldClass} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />
        </Field>
        <Field label="Amount">
          <input aria-label="Amount" inputMode="decimal" className={fieldClass} value={amount} onChange={(e) => setAmount(e.target.value)} />
        </Field>
        <Field label="Method">
          <select aria-label="Method" className={fieldClass} value={method} onChange={(e) => setMethod(e.target.value as PaymentMethod)}>
            {(Object.keys(PAYMENT_METHOD_LABELS) as PaymentMethod[]).map((m) => (
              <option key={m} value={m}>
                {PAYMENT_METHOD_LABELS[m]}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Note" hint="Optional, for example the bank reference.">
          <input aria-label="Note" className={fieldClass} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
      </div>
      {paysMore && (
        <div className="mt-3">
          <Field label="Reason for paying more" hint="Kept with the payment and in the audit log.">
            <input
              aria-label="Reason for paying more"
              className={fieldClass}
              value={overReason}
              onChange={(e) => setOverReason(e.target.value)}
            />
          </Field>
        </div>
      )}
    </ActionDialog>
  )
}

/** Void a payment (it stays on record, struck through). */
export function VoidPaymentDialog({
  invoice,
  payment,
  open,
  onOpenChange,
  onDone,
}: {
  invoice: InvoiceDetail
  payment: Payment
  open: boolean
  onOpenChange: (open: boolean) => void
  onDone: (doc: InvoiceDetail) => void
}) {
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const why = reason.trim() ? null : 'Say why the payment is cancelled, for example “Booked on the wrong invoice”.'
  const go = async () => {
    if (why) return
    setBusy(true)
    setError(null)
    try {
      const done = await invoiceApi.voidPayment(invoice.id, payment.id, reason.trim())
      onOpenChange(false)
      onDone(done)
    } catch (e) {
      setError(errorText(e, 'The payment was not cancelled. Try again.'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Cancel this payment"
      description={`The payment of ${formatMoney(payment.amount, invoice.currency)} stays on record, struck through, and no longer counts. It is kept in the audit log.`}
      action="Cancel payment"
      busyLabel="Saving…"
      why={why}
      onConfirm={() => void go()}
      error={error}
      busy={busy}
    >
      <Field label="Reason">
        <input aria-label="Reason" className={fieldClass} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}

/** Start a credit note on a finalized invoice: a reason, then a draft that mirrors the invoice. */
export function CreditNoteDialog({
  invoice,
  open,
  onOpenChange,
  onDone,
}: {
  invoice: InvoiceDetail
  open: boolean
  onOpenChange: (open: boolean) => void
  onDone: (doc: InvoiceDetail) => void
}) {
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const why = reason.trim() ? null : 'Say why the invoice is credited. The reason is printed on the credit note.'
  const go = async () => {
    if (why) return
    setBusy(true)
    setError(null)
    try {
      const done = await invoiceApi.creditNote(invoice.id, reason.trim())
      onOpenChange(false)
      onDone(done)
    } catch (e) {
      setError(errorText(e, 'The credit note could not be made. Try again.'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Create credit note"
      description={`The credit note starts as a draft that repeats every line of this invoice with a minus sign, so it credits the whole invoice (${formatMoney(invoice.creditable, invoice.currency)} can still be credited). To credit less, remove lines or lower quantities on the draft before you finalize it.`}
      action="Create credit note"
      busyLabel="Making it…"
      why={why}
      onConfirm={() => void go()}
      error={error}
      busy={busy}
    >
      <Field label="Reason" hint="Printed on the credit note.">
        <textarea aria-label="Reason" className={cn(fieldClass, 'h-auto min-h-[5rem] resize-y py-1')} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}
