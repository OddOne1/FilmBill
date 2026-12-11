'use client'

import * as React from 'react'
import { AlertTriangle } from 'lucide-react'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { formatMoney } from '@/lib/money'
import { ActionDialog } from '../quotes/quote-dialogs'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import {
  invoiceApi,
  invoiceApiFor,
  PAYMENT_METHOD_LABELS,
  today,
  useInvoiceWords,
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
  const t = useT()
  const credit = kind === 'credit_note'
  const nounLabel = t(credit ? 'qe.noun.credit_note' : 'qe.noun.invoice')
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
      .catch((e) => live && setError(errorText(e, t('ivd.checklistFailed'))))
    return () => {
      live = false
    }
  }, [open, kind, credit, doc.id, doc.due_date, documentDate, dueTouched, t])

  const blocking = check?.checks.filter((c) => c.blocking) ?? []
  const why = !check
    ? t('ivd.whyLoading')
    : blocking.length > 0
      ? t('ivd.whyBlocking')
      : check.out_of_order && !backdated
        ? t('ivd.whyEarlier')
        : check.service_date_assumed && !dateConfirmed
          ? t('ivd.whyService')
          : !credit && dueDate && dueDate < documentDate
          ? t('ivd.whyDue')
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
      setError(errorText(e, t('ivd.finalizeFailed', { noun: nounLabel })))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t('ivd.finalizeTitle', { noun: nounLabel })}
      description={
        credit
          ? t('ivd.finalizeCredit')
          : t('ivd.finalizeInvoice')
      }
      action={check?.number ? t('ivd.finalizeAs', { number: check.number }) : t('ivd.finalize')}
      busyLabel={t('ivd.finalizing')}
      why={why}
      onConfirm={() => void finalize()}
      error={error}
      busy={busy}
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label={t(credit ? 'ivd.creditDate' : 'ivd.invoiceDate')}>
          <input
            type="date"
            aria-label={t(credit ? 'ivd.creditDate' : 'ivd.invoiceDate')}
            className={fieldClass}
            value={documentDate}
            onChange={(e) => setDocumentDate(e.target.value)}
          />
        </Field>
        {!credit && (
          <Field label={t('inv.dueDate')} hint={t('ivd.dueHint')}>
            <input
              type="date"
              aria-label={t('inv.dueDate')}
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
          {t('ivd.number')}<span className="font-mono text-text-primary">{check.number ?? '—'}</span>
          {check.totals?.gross && t('ivd.totalGross', { amount: formatMoney(check.totals.gross, doc.currency) })}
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
              {c.blocking && <strong>{t('ivd.blocking')}</strong>}
              {c.message}
            </li>
          ))}
        </ul>
      )}
      {check && check.checks.length === 0 && <p className="text-xs text-text-secondary">{t('ivd.nothingToSee')}</p>}
      {check?.service_date_assumed && (
        <label
          className="flex items-start gap-1.5 rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary"
          data-testid="service-date-assumed"
        >
          <input type="checkbox" aria-label={t('ivd.confirmService')} checked={dateConfirmed} onChange={(e) => setDateConfirmed(e.target.checked)} />
          <span>
            {t('ivd.confirmServiceText', { message: check.service_date_assumed.message })}
          </span>
        </label>
      )}
      {check?.out_of_order && (
        <label className="flex items-start gap-1.5 rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary">
          <input type="checkbox" aria-label={t('ivd.confirmEarlier')} checked={backdated} onChange={(e) => setBackdated(e.target.checked)} />
          <span>
            {t('ivd.confirmEarlierText', { message: check.out_of_order.message, noun: nounLabel })}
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
  const t = useT()
  const words = useInvoiceWords()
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
    ? t('ivd.payDay')
    : !validAmount
      ? t('ivd.payAmount')
      : paysMore && !overReason.trim()
        ? t('ivd.payMore')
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
      setError(errorText(e, t('ivd.payFailed')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t('ivd.payTitle')}
      description={t('ivd.payText', { open: formatMoney(invoice.open, invoice.currency) })}
      action={t('inv.recordPayment')}
      busyLabel={t('quote.saving')}
      why={why}
      onConfirm={() => void record()}
      error={error}
      busy={busy}
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label={t('ivd.paidOn')}>
          <input type="date" aria-label={t('ivd.paidOn')} className={fieldClass} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />
        </Field>
        <Field label={t('ivd.amount')}>
          <input aria-label={t('ivd.amount')} inputMode="decimal" className={fieldClass} value={amount} onChange={(e) => setAmount(e.target.value)} />
        </Field>
        <Field label={t('ivd.method')}>
          <select aria-label={t('ivd.method')} className={fieldClass} value={method} onChange={(e) => setMethod(e.target.value as PaymentMethod)}>
            {(Object.keys(PAYMENT_METHOD_LABELS) as PaymentMethod[]).map((m) => (
              <option key={m} value={m}>
                {words.method(m)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('ivd.note')} hint={t('ivd.noteHint')}>
          <input aria-label={t('ivd.note')} className={fieldClass} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
      </div>
      {paysMore && (
        <div className="mt-3">
          <Field label={t('ivd.overReason')} hint={t('ivd.overReasonHint')}>
            <input
              aria-label={t('ivd.overReason')}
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
  const t = useT()
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const why = reason.trim() ? null : t('ivd.voidWhy')
  const go = async () => {
    if (why) return
    setBusy(true)
    setError(null)
    try {
      const done = await invoiceApi.voidPayment(invoice.id, payment.id, reason.trim())
      onOpenChange(false)
      onDone(done)
    } catch (e) {
      setError(errorText(e, t('ivd.voidFailed')))
    } finally {
      setBusy(false)
    }
  }
  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t('ivd.voidTitle')}
      description={t('ivd.voidText', { amount: formatMoney(payment.amount, invoice.currency) })}
      action={t('inv.cancelPayment')}
      busyLabel={t('quote.saving')}
      why={why}
      onConfirm={() => void go()}
      error={error}
      busy={busy}
    >
      <Field label={t('inv.reason')}>
        <input aria-label={t('inv.reason')} className={fieldClass} value={reason} onChange={(e) => setReason(e.target.value)} />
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
  const t = useT()
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const why = reason.trim() ? null : t('ivd.creditWhy')
  const go = async () => {
    if (why) return
    setBusy(true)
    setError(null)
    try {
      const done = await invoiceApi.creditNote(invoice.id, reason.trim())
      onOpenChange(false)
      onDone(done)
    } catch (e) {
      setError(errorText(e, t('ivd.creditFailed')))
    } finally {
      setBusy(false)
    }
  }
  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t('ivd.creditTitle')}
      description={t('ivd.creditText', { amount: formatMoney(invoice.creditable, invoice.currency) })}
      action={t('ivd.creditTitle')}
      busyLabel={t('ivd.making')}
      why={why}
      onConfirm={() => void go()}
      error={error}
      busy={busy}
    >
      <Field label={t('inv.reason')} hint={t('ivd.creditReasonHint')}>
        <textarea aria-label={t('inv.reason')} className={cn(fieldClass, 'h-auto min-h-[5rem] resize-y py-1')} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}
