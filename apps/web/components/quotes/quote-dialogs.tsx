'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { AlertTriangle, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { formatMoney } from '@/lib/money'
import { quoteApi, type DecisionResponse, type FinalizeCheck, type QuoteDetail, type RefreshCheck } from './quote-api'
import { cn } from '@/lib/utils'
import Link from 'next/link'
import { InvoiceStatusBadge } from '../invoices/invoices-list'
import { useT } from '@/components/shared/i18n-provider'

function today(): string {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

/** A small dialog with one action. `why` disables the action and says why. */
export function ActionDialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  action,
  busyLabel,
  why,
  onConfirm,
  error,
  busy,
  wide,
  extraActions,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description: string
  children?: React.ReactNode
  action: string
  busyLabel: string
  why?: string | null
  onConfirm: () => void
  error?: string | null
  busy?: boolean
  /** A roomier window for dialogs that carry a list or a long explanation. */
  wide?: boolean | 'xl'
  /** Buttons that sit left of the main one, for example Download and Print. */
  extraActions?: React.ReactNode
}) {
  const t = useT()
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className={cn('fixed left-1/2 top-1/2 z-50 max-h-[90vh] -translate-x-1/2 -translate-y-1/2 space-y-3 overflow-y-auto rounded-lg border border-border bg-bg-primary p-4 shadow-xl', wide === 'xl' ? 'w-[min(66rem,96vw)]' : wide ? 'w-[min(44rem,94vw)]' : 'w-[min(34rem,94vw)]')}>
          <div className="flex items-center gap-2">
            <Dialog.Title className="text-sm font-semibold text-text-primary">{title}</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('common.close')}>
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="text-xs text-text-secondary">{description}</Dialog.Description>
          {children}
          {error && (
            <p role="alert" className="text-xs text-status-error">
              {error}
            </p>
          )}
          <div className="flex items-center justify-end gap-2">
            {extraActions}
            {why && <span className="text-xs text-text-tertiary" data-testid="dialog-why">{why}</span>}
            <Button size="sm" onClick={onConfirm} disabled={busy || !!why} title={why ?? undefined}>
              {busy ? busyLabel : action}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

/** Finalize: the number it will get, the date, and the checklist (Q8). */
export function FinalizeDialog({
  quote,
  open,
  onOpenChange,
  onDone,
}: {
  quote: QuoteDetail
  open: boolean
  onOpenChange: (open: boolean) => void
  onDone: (quote: QuoteDetail) => void
}) {
  const t = useT()
  const [documentDate, setDocumentDate] = React.useState(today())
  const [validUntil, setValidUntil] = React.useState(quote.valid_until ?? '')
  const [check, setCheck] = React.useState<FinalizeCheck | null>(null)
  const [backdated, setBackdated] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (!open) return
    let live = true
    setError(null)
    quoteApi
      .finalizeCheck(quote.id, documentDate)
      .then((c) => live && setCheck(c))
      .catch((e) => live && setError(errorText(e, t('qd.checklistFailed'))))
    return () => {
      live = false
    }
  }, [open, quote.id, documentDate, t])

  const blocking = check?.checks.filter((c) => c.blocking) ?? []
  const why = !check
    ? t('qd.loadingChecklist')
    : blocking.length > 0
      ? t('qd.fixBlocking')
      : check.out_of_order && !backdated
        ? t('qd.confirmEarlier')
        : null

  const finalize = async () => {
    setBusy(true)
    setError(null)
    try {
      const done = await quoteApi.finalize(quote.id, {
        document_date: documentDate,
        valid_until: validUntil || null,
        confirm_out_of_order: backdated,
      })
      onOpenChange(false)
      onDone(done)
    } catch (e) {
      setError(errorText(e, t('qd.finalizeFailed')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t('qd.finalizeTitle')}
      description={t('qd.finalizeText')}
      action={check?.number ? t('qd.finalizeAs', { number: check.number }) : t('qd.finalize')}
      busyLabel={t('qd.finalizing')}
      why={why}
      onConfirm={() => void finalize()}
      error={error}
      busy={busy}
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label={t('qd.quoteDate')}>
          <input type="date" aria-label={t('qd.quoteDate')} className={fieldClass} value={documentDate} onChange={(e) => setDocumentDate(e.target.value)} />
        </Field>
        <Field label={t('docs.colValidUntil')}>
          <input type="date" aria-label={t('docs.colValidUntil')} className={fieldClass} value={validUntil} onChange={(e) => setValidUntil(e.target.value)} />
        </Field>
      </div>
      {check && (
        <p className="text-xs text-text-secondary" data-testid="finalize-number">
          {t('qd.numberLine')}<span className="font-mono text-text-primary">{check.number ?? '—'}</span>
          {quote.version > 1 && t('qd.versionPart', { version: quote.version })}
          {check.totals?.gross && t('qd.grossPart', { amount: formatMoney(check.totals.gross, quote.currency) })}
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
              {c.blocking && <strong>{t('qd.blocking')}</strong>}
              {c.message}
            </li>
          ))}
        </ul>
      )}
      {check && check.checks.length === 0 && <p className="text-xs text-text-secondary">{t('qd.noWarnings')}</p>}
      {check?.out_of_order && (
        <label className="flex items-start gap-1.5 rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary">
          <input type="checkbox" aria-label={t('qd.confirmEarlierLabel')} checked={backdated} onChange={(e) => setBackdated(e.target.checked)} />
          <span>
            {check.out_of_order.message} {t('qd.confirmEarlierText')}
          </span>
        </label>
      )}
    </ActionDialog>
  )
}

/** Accept: date, note, and the offer to lock the budget (never forced). */
export function DecisionDialog({
  quote,
  accepted,
  open,
  onOpenChange,
  onDone,
  budgetName,
  canLockBudget,
}: {
  quote: QuoteDetail
  accepted: boolean
  open: boolean
  onOpenChange: (open: boolean) => void
  onDone: (outcome: DecisionResponse) => void
  budgetName: string | null
  canLockBudget: boolean
}) {
  const t = useT()
  const [decidedOn, setDecidedOn] = React.useState(today())
  const [note, setNote] = React.useState('')
  const [lock, setLock] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const expired = quote.display_status === 'expired'
  const offerLock = accepted && quote.budget_locked === false && !!budgetName

  const decide = async () => {
    setBusy(true)
    setError(null)
    try {
      const body = { decided_on: decidedOn, note: note.trim() || null, lock_budget: offerLock && lock }
      const outcome = accepted ? await quoteApi.accept(quote.id, body) : await quoteApi.decline(quote.id, body)
      onOpenChange(false)
      onDone(outcome)
    } catch (e) {
      setError(errorText(e, t('common.retry')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={accepted ? t('qd.markAccepted') : t('qd.markDeclined')}
      description={accepted ? t('qd.acceptedText') : t('qd.declinedText')}
      action={accepted ? t('quote.markAccepted') : t('quote.markDeclined')}
      busyLabel={t('quote.saving')}
      onConfirm={() => void decide()}
      error={error}
      busy={busy}
    >
      {accepted && expired && (
        <p className="rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1 text-xs text-text-primary" data-testid="expired-warning">
          {t('qd.expiredWarning', { date: quote.valid_until ?? '' })}
        </p>
      )}
      <Field label={accepted ? t('qd.acceptedOn') : t('qd.declinedOn')}>
        <input type="date" aria-label={t('qd.decidedOn')} className={fieldClass} value={decidedOn} onChange={(e) => setDecidedOn(e.target.value)} />
      </Field>
      <Field label={t('quote.note')}>
        <textarea aria-label={t('quote.note')} className={cn(fieldClass, 'h-auto min-h-[5rem] resize-y py-1')} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      {offerLock && (
        <label className="flex items-start gap-1.5 text-xs text-text-primary">
          <input
            type="checkbox"
            aria-label={t('qd.lockLabel', { name: budgetName ?? '' })}
            checked={lock}
            disabled={!canLockBudget}
            onChange={(e) => setLock(e.target.checked)}
          />
          <span>
            {t('qd.lockText', { name: budgetName ?? '' })}
            {!canLockBudget && t('qd.lockNeedsPermission')}
          </span>
        </label>
      )}
    </ActionDialog>
  )
}

/** Refresh from the budget: names what the refresh will throw away. */
export function RefreshDialog({
  quote,
  open,
  onOpenChange,
  onDone,
}: {
  quote: QuoteDetail
  open: boolean
  onOpenChange: (open: boolean) => void
  onDone: (quote: QuoteDetail) => void
}) {
  const t = useT()
  const [check, setCheck] = React.useState<RefreshCheck | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  React.useEffect(() => {
    if (!open) return
    let live = true
    quoteApi
      .refreshCheck(quote.id)
      .then((c) => live && setCheck(c))
      .catch((e) => live && setError(errorText(e, t('qd.budgetReadFailed'))))
    return () => {
      live = false
    }
  }, [open, quote.id, t])
  const lost = check
    ? [
        ...check.added_lines.map((n) => t('qd.lostAdded', { name: n })),
        ...check.removed_lines.map((n) => t('qd.lostRemoved', { name: n })),
        ...check.tax_overrides.map((n) => t('qd.lostTax', { name: n })),
        ...(check.edits > 0 ? [t('qd.lostEdits', { count: check.edits })] : []),
      ]
    : []
  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t('qd.refreshTitle')}
      description={check ? t('qd.refreshText', { name: check.budget_name, net: formatMoney(check.budget_net, quote.currency) }) : t('qd.readingBudget')}
      action={t('qd.replaceLines')}
      busyLabel={t('qd.refreshing')}
      why={check ? null : t('qd.readingBudget')}
      onConfirm={() =>
        void (async () => {
          setBusy(true)
          setError(null)
          try {
            const done = await quoteApi.refresh(quote.id)
            onOpenChange(false)
            onDone(done)
          } catch (e) {
            setError(errorText(e, t('qd.refreshFailed')))
          } finally {
            setBusy(false)
          }
        })()
      }
      error={error}
      busy={busy}
    >
      {check && lost.length > 0 && (
        <div className="text-xs text-text-primary" data-testid="refresh-losses">
          <p className="font-medium">{t('qd.throwsAway')}</p>
          <ul className="ml-4 list-disc">
            {lost.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </div>
      )}
      {check && lost.length === 0 && <p className="text-xs text-text-secondary">{t('qd.noLoss')}</p>}
    </ActionDialog>
  )
}

/**
 * A second invoice from the same quote: say what already exists, offer the
 * way to the existing one, and only then make another (W1, Mathias 2026-12-10).
 */
export function AnotherInvoiceDialog({
  quote,
  open,
  onOpenChange,
  onCreate,
  busy,
  error,
}: {
  quote: QuoteDetail
  open: boolean
  onOpenChange: (open: boolean) => void
  onCreate: () => void
  busy: boolean
  error: string | null
}) {
  const t = useT()
  const many = quote.invoices.length > 1
  return (
    <ActionDialog
      wide
      open={open}
      onOpenChange={onOpenChange}
      title={t('qd.anotherTitle')}
      description={many ? t('qd.anotherTextMany', { number: quote.number ?? '' }) : t('qd.anotherTextOne', { number: quote.number ?? '' })}
      action={t('qd.anotherAction')}
      busyLabel={t('quote.creating')}
      onConfirm={onCreate}
      error={error}
      busy={busy}
    >
      <ul className="space-y-1 text-sm" data-testid="existing-invoices">
        {quote.invoices.map((inv) => (
          <li key={inv.id} className="flex items-center gap-2">
            <Link href={`/invoices/${inv.id}`} className="text-accent hover:underline">
              {t('qd.openInvoice', { name: inv.number ?? t('qd.theDraftInvoice') })}
            </Link>
            <InvoiceStatusBadge status={inv.display_status} />
          </li>
        ))}
      </ul>
      <div className="flex justify-start">
        <Button size="sm" variant="secondary" onClick={() => onOpenChange(false)}>
          {t('qd.cancelNoCreate')}
        </Button>
      </div>
    </ActionDialog>
  )
}

/** Withdraw: a flag with a reason, never a delete. */
/** Revise a finalized quote: a draft revision under the same number (D266). */
export function ReviseDialog({
  quote,
  open,
  onOpenChange,
  onDone,
}: {
  quote: QuoteDetail
  open: boolean
  onOpenChange: (open: boolean) => void
  onDone: (revision: QuoteDetail) => void
}) {
  const t = useT()
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t('qd.reviseTitle', { number: quote.number ?? '' }).trim()}
      description={t('qd.reviseText', { version: quote.version, next: quote.version + 1 })}
      action={t('qd.startRevision')}
      busyLabel={t('qd.starting')}
      why={reason.trim() ? null : t('qd.needReviseReason')}
      onConfirm={() =>
        void (async () => {
          setBusy(true)
          setError(null)
          try {
            const revision = await quoteApi.revise(quote.id, reason.trim())
            onOpenChange(false)
            onDone(revision)
          } catch (e) {
            setError(errorText(e, t('qd.reviseFailed')))
          } finally {
            setBusy(false)
          }
        })()
      }
      error={error}
      busy={busy}
    >
      <Field label={t('qd.reason')} hint={t('qd.reviseReasonHint')}>
        <textarea aria-label={t('qd.reason')} className={cn(fieldClass, 'h-auto min-h-[5rem] resize-y py-1')} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}

export function WithdrawDialog({
  quote,
  open,
  onOpenChange,
  onDone,
}: {
  quote: QuoteDetail
  open: boolean
  onOpenChange: (open: boolean) => void
  onDone: (quote: QuoteDetail) => void
}) {
  const t = useT()
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t('qd.withdrawTitle')}
      description={t('qd.withdrawText')}
      action={t('quote.withdraw')}
      busyLabel={t('qd.withdrawing')}
      why={reason.trim() ? null : t('qd.needWithdrawReason')}
      onConfirm={() =>
        void (async () => {
          setBusy(true)
          setError(null)
          try {
            const done = await quoteApi.withdraw(quote.id, reason.trim())
            onOpenChange(false)
            onDone(done)
          } catch (e) {
            setError(errorText(e, t('common.retry')))
          } finally {
            setBusy(false)
          }
        })()
      }
      error={error}
      busy={busy}
    >
      <Field label={t('qd.reason')}>
        <textarea aria-label={t('qd.reason')} className={cn(fieldClass, 'h-auto min-h-[5rem] resize-y py-1')} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}
