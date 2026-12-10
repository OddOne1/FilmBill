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
  wide?: boolean
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className={cn('fixed left-1/2 top-1/2 z-50 max-h-[90vh] -translate-x-1/2 -translate-y-1/2 space-y-3 overflow-y-auto rounded-lg border border-border bg-bg-primary p-4 shadow-xl', wide ? 'w-[min(44rem,94vw)]' : 'w-[min(34rem,94vw)]')}>
          <div className="flex items-center gap-2">
            <Dialog.Title className="text-sm font-semibold text-text-primary">{title}</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label="Close">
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
/** What happens right after the number is taken (SCOPE §5.5's "Finalize & …"). */
export type AfterFinalize = 'nothing' | 'download' | 'email'

export function FinalizeDialog({
  quote,
  open,
  onOpenChange,
  onDone,
}: {
  quote: QuoteDetail
  open: boolean
  onOpenChange: (open: boolean) => void
  onDone: (quote: QuoteDetail, after: AfterFinalize) => void
}) {
  const [after, setAfter] = React.useState<AfterFinalize>('nothing')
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
      .catch((e) => live && setError(errorText(e, 'The checklist could not be loaded. Close this and try again.')))
    return () => {
      live = false
    }
  }, [open, quote.id, documentDate])

  const blocking = check?.checks.filter((c) => c.blocking) ?? []
  const why = !check
    ? 'Loading the checklist…'
    : blocking.length > 0
      ? 'Fix the items marked as blocking first.'
      : check.out_of_order && !backdated
        ? 'Confirm the earlier date first.'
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
      onDone(done, after)
    } catch (e) {
      setError(errorText(e, 'The quote could not be finalized. Nothing was numbered; try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Finalize quote"
      description="Finalizing numbers the quote and stores its PDF. After that it cannot be changed; a change needs a new version."
      action={
        after === 'download'
          ? 'Finalize & download'
          : after === 'email'
            ? 'Finalize & send…'
            : check?.number
              ? `Finalize as ${check.number}`
              : 'Finalize'
      }
      busyLabel="Finalizing…"
      why={why}
      onConfirm={() => void finalize()}
      error={error}
      busy={busy}
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label="Quote date">
          <input type="date" aria-label="Quote date" className={fieldClass} value={documentDate} onChange={(e) => setDocumentDate(e.target.value)} />
        </Field>
        <Field label="Valid until">
          <input type="date" aria-label="Valid until" className={fieldClass} value={validUntil} onChange={(e) => setValidUntil(e.target.value)} />
        </Field>
      </div>
      {check && (
        <p className="text-xs text-text-secondary" data-testid="finalize-number">
          Number: <span className="font-mono text-text-primary">{check.number ?? '—'}</span>
          {quote.version > 1 && ` · Version ${quote.version}`}
          {check.totals?.gross && ` · Total gross ${formatMoney(check.totals.gross, quote.currency)}`}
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
      <fieldset className="space-y-1" data-testid="after-finalize">
        <legend className="text-xs font-medium text-text-primary">After finalizing</legend>
        {(
          [
            ['nothing', 'Only finalize'],
            ['download', 'Download the PDF'],
            ['email', 'Write the email — nothing is sent until you press Send'],
          ] as const
        ).map(([value, label]) => (
          <label key={value} className="flex items-center gap-1.5 text-xs text-text-primary">
            <input type="radio" name="after-finalize" aria-label={label} checked={after === value} onChange={() => setAfter(value)} />
            {label}
          </label>
        ))}
      </fieldset>
      {check?.out_of_order && (
        <label className="flex items-start gap-1.5 rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary">
          <input type="checkbox" aria-label="Confirm the earlier date" checked={backdated} onChange={(e) => setBackdated(e.target.checked)} />
          <span>
            {check.out_of_order.message} I confirm this quote is meant to carry the earlier date. This is kept in the audit log.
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
      setError(errorText(e, 'That did not work. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={accepted ? 'Mark as accepted' : 'Mark as declined'}
      description={accepted ? 'Record that the customer said yes, and when.' : 'Record that the customer said no, and when.'}
      action={accepted ? 'Mark accepted' : 'Mark declined'}
      busyLabel="Saving…"
      onConfirm={() => void decide()}
      error={error}
      busy={busy}
    >
      {accepted && expired && (
        <p className="rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1 text-xs text-text-primary" data-testid="expired-warning">
          This quote&rsquo;s validity ended on {quote.valid_until}. You can still mark it accepted; say in the note what was agreed.
        </p>
      )}
      <Field label={accepted ? 'Accepted on' : 'Declined on'}>
        <input type="date" aria-label="Decided on" className={fieldClass} value={decidedOn} onChange={(e) => setDecidedOn(e.target.value)} />
      </Field>
      <Field label="Note">
        <textarea aria-label="Note" className={cn(fieldClass, 'h-auto min-h-[5rem] resize-y py-1')} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      {offerLock && (
        <label className="flex items-start gap-1.5 text-xs text-text-primary">
          <input
            type="checkbox"
            aria-label={`Lock budget ${budgetName} now`}
            checked={lock}
            disabled={!canLockBudget}
            onChange={(e) => setLock(e.target.checked)}
          />
          <span>
            Lock budget {budgetName} now, so the plan and the accepted quote agree.
            {!canLockBudget && ' Locking a budget needs the budget editing permission.'}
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
  const [check, setCheck] = React.useState<RefreshCheck | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  React.useEffect(() => {
    if (!open) return
    let live = true
    quoteApi
      .refreshCheck(quote.id)
      .then((c) => live && setCheck(c))
      .catch((e) => live && setError(errorText(e, 'The budget could not be read. Close this and try again.')))
    return () => {
      live = false
    }
  }, [open, quote.id])
  const lost = check
    ? [
        ...check.added_lines.map((n) => `the line “${n}” you added`),
        ...check.removed_lines.map((n) => `“${n}”, which you removed, comes back`),
        ...check.tax_overrides.map((n) => `the tax code you chose on “${n}”`),
        ...(check.edits > 0 ? [`${check.edits} ${check.edits === 1 ? 'change' : 'changes'} to lines, groups or discounts`] : []),
      ]
    : []
  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Refresh from the budget"
      description={check ? `Replace every line with a fresh copy of ${check.budget_name} (net ${formatMoney(check.budget_net, quote.currency)}).` : 'Reading the budget…'}
      action="Replace the lines"
      busyLabel="Refreshing…"
      why={check ? null : 'Reading the budget…'}
      onConfirm={() =>
        void (async () => {
          setBusy(true)
          setError(null)
          try {
            const done = await quoteApi.refresh(quote.id)
            onOpenChange(false)
            onDone(done)
          } catch (e) {
            setError(errorText(e, 'The refresh did not work. Nothing was changed.'))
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
          <p className="font-medium">This throws away:</p>
          <ul className="ml-4 list-disc">
            {lost.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </div>
      )}
      {check && lost.length === 0 && <p className="text-xs text-text-secondary">No changes of yours are lost.</p>}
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
  const many = quote.invoices.length > 1
  return (
    <ActionDialog
      wide
      open={open}
      onOpenChange={onOpenChange}
      title="This quote already has an invoice"
      description={`${many ? 'These invoices were' : 'This invoice was'} already made from quote ${quote.number ?? ''}. Open ${many ? 'one of them' : 'it'} if that is the one you need. Make another only if you really bill this quote twice, for example a part of it that was not invoiced yet.`}
      action="Create another invoice"
      busyLabel="Creating…"
      onConfirm={onCreate}
      error={error}
      busy={busy}
    >
      <ul className="space-y-1 text-sm" data-testid="existing-invoices">
        {quote.invoices.map((inv) => (
          <li key={inv.id} className="flex items-center gap-2">
            <Link href={`/invoices/${inv.id}`} className="text-accent hover:underline">
              Open {inv.number ?? 'the draft invoice'}
            </Link>
            <InvoiceStatusBadge status={inv.display_status} />
          </li>
        ))}
      </ul>
      <div className="flex justify-start">
        <Button size="sm" variant="secondary" onClick={() => onOpenChange(false)}>
          Cancel, do not create one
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
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Revise quote ${quote.number ?? ''}`.trim()}
      description={`This makes a draft revision with the same number. You can change everything in it. Until you finalize it, version ${quote.version} stays the quote the customer has; when you finalize it, version ${quote.version + 1} replaces it and version ${quote.version} stays in the history with its PDF.`}
      action="Start revision"
      busyLabel="Starting…"
      why={reason.trim() ? null : 'Say why the quote is revised.'}
      onConfirm={() =>
        void (async () => {
          setBusy(true)
          setError(null)
          try {
            const revision = await quoteApi.revise(quote.id, reason.trim())
            onOpenChange(false)
            onDone(revision)
          } catch (e) {
            setError(errorText(e, 'The revision could not be started. Try again.'))
          } finally {
            setBusy(false)
          }
        })()
      }
      error={error}
      busy={busy}
    >
      <Field label="Reason" hint="Shown in the quote's history, for example: wrong day rate on the camera.">
        <textarea aria-label="Reason" className={cn(fieldClass, 'h-auto min-h-[5rem] resize-y py-1')} value={reason} onChange={(e) => setReason(e.target.value)} />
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
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Withdraw quote"
      description="The quote stays in the list and its PDF stays stored; it is marked withdrawn, with your reason in the audit log."
      action="Withdraw"
      busyLabel="Withdrawing…"
      why={reason.trim() ? null : 'Say why the quote is withdrawn.'}
      onConfirm={() =>
        void (async () => {
          setBusy(true)
          setError(null)
          try {
            const done = await quoteApi.withdraw(quote.id, reason.trim())
            onOpenChange(false)
            onDone(done)
          } catch (e) {
            setError(errorText(e, 'That did not work. Try again.'))
          } finally {
            setBusy(false)
          }
        })()
      }
      error={error}
      busy={busy}
    >
      <Field label="Reason">
        <textarea aria-label="Reason" className={cn(fieldClass, 'h-auto min-h-[5rem] resize-y py-1')} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}
