'use client'

import * as React from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { AlertTriangle, ArrowLeft, Download, Loader2, Mail, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { DeleteDialog } from '@/components/ui/delete-dialog'
import { FormGrid, FullRow } from '@/components/ui/form-grid'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { api } from '@/lib/api'
import { formatMoney, formatQuantity } from '@/lib/money'
import { saveBlob } from '@/lib/save-file'
import { cn } from '@/lib/utils'
import { usePermissions } from '@/hooks/use-permissions'
import { useCompanyStore } from '@/stores/company-store'
import type { ProjectPage } from '@/types'
import { InvoiceStatusBadge } from '../invoices/invoices-list'
import { INVOICE_EDIT_REASON, invoiceApi } from '../invoices/invoice-api'
import { StatusBadge } from './quotes-list'
import { ActionDialog, AnotherInvoiceDialog, DecisionDialog, FinalizeDialog, RefreshDialog, ReviseDialog, WithdrawDialog } from './quote-dialogs'
import { BillingPlanPanel } from './billing-plan'
import { EmailComposer, EmailsPanel } from './quote-email'
import { BlurInput } from './quote-inputs'
import { LinesEditor } from './quote-lines'
import {
  EDIT_REASON,
  EMAIL_CLOSED_REASON,
  FINALIZED_REASON,
  PAYMENT_TERMS_LABELS,
  quoteApi,
  quoteNumber,
  type PaymentTermsChoice,
  type QuoteDetail,
  type QuoteUpdate,
} from './quote-api'

const FINALIZE_REASON = 'Finalizing needs the permission to finalize documents (owner, admin or producer).'

function shortDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const [y, m, d] = iso.slice(0, 10).split('-')
  return `${d}.${m}.${y}`
}

function when(iso: string): string {
  return new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/**
 * One quote (Q1): header, lines, totals, preview, history.
 *
 * Every write returns the whole quote, re-priced by the server's engine, and
 * that response replaces what is on screen — the browser never adds anything
 * up (rule 2). The preview is the server's HTML for the PDF, shown in a
 * sandboxed iframe, fetched again after every change.
 */
export function QuoteDetailScreen({ quoteId }: { quoteId: string }) {
  const router = useRouter()
  const activeCompanyId = useCompanyStore((s) => s.activeCompanyId)
  const { can, loaded } = usePermissions()
  const canView = loaded && can('quotes.view')
  const canEdit = loaded && can('quotes.edit')
  const canFinalize = canEdit && can('documents.finalize')
  const [quote, setQuote] = React.useState<QuoteDetail | null>(null)
  const [preview, setPreview] = React.useState<string | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [dialog, setDialog] = React.useState<null | 'finalize' | 'accept' | 'decline' | 'withdraw' | 'refresh' | 'sent' | 'budget' | 'email' | 'revise' | 'another' | 'delete'>(null)
  const [sentNote, setSentNote] = React.useState('')

  const loadPreview = React.useCallback(async (id: string) => {
    try {
      setPreview((await quoteApi.preview(id)).html)
    } catch {
      setPreview(null)
    }
  }, [])

  const makeInvoice = async () => {
    if (!quote) return
    setBusy(true)
    setError(null)
    try {
      const made = await invoiceApi.fromQuote(quote.id)
      router.push(`/invoices/${made.id}`)
    } catch (e) {
      setError(errorText(e, 'The invoice could not be made. Try again.'))
      setDialog(null)
    } finally {
      setBusy(false)
    }
  }

  const show = React.useCallback(
    (next: QuoteDetail) => {
      setQuote(next)
      void loadPreview(next.id)
    },
    [loadPreview],
  )

  React.useEffect(() => {
    if (!canView) return
    let live = true
    quoteApi
      .get(quoteId)
      .then((q) => {
        if (!live) return
        show(q)
        setError(null)
      })
      .catch((e) => live && setError(errorText(e, 'The quote could not be loaded. Reload the page.')))
    return () => {
      live = false
    }
  }, [quoteId, canView, activeCompanyId, show])

  // While a mail is waiting for the worker, ask again every few seconds
  // until it is sent or failed. The preview does not change, so only the
  // quote is fetched. Stops by itself after five minutes: the panel then
  // says the worker may not be running.
  const pending = quote?.email_pending ?? false
  React.useEffect(() => {
    if (!pending) return
    const started = Date.now()
    const timer = setInterval(() => {
      if (Date.now() - started > 5 * 60 * 1000) return clearInterval(timer)
      quoteApi
        .get(quoteId)
        .then((q) => setQuote(q))
        .catch(() => undefined)
    }, 3000)
    return () => clearInterval(timer)
  }, [pending, quoteId])

  const act = async (call: () => Promise<QuoteDetail>, fallback: string) => {
    setBusy(true)
    setError(null)
    try {
      show(await call())
    } catch (e) {
      setError(errorText(e, fallback))
    } finally {
      setBusy(false)
    }
  }

  const download = async (draft: boolean, id: string, name: string) => {
    setError(null)
    try {
      saveBlob(await (draft ? quoteApi.draftPdf(id) : quoteApi.pdf(id)), name)
      if (!draft) show(await quoteApi.get(quote?.id ?? id))
    } catch (e) {
      setError(errorText(e, 'The PDF could not be made. Try again in a minute.'))
    }
  }

  if (loaded && !canView) {
    return (
      <div className="p-8">
        <h1 className="text-lg font-semibold text-text-primary">Quote</h1>
        <p className="mt-2 text-sm text-text-secondary">Quotes are for the people who see budget prices: owners, admins, accountants and producers.</p>
      </div>
    )
  }

  if (!quote) {
    return (
      <div className="p-8">
        <BackLink />
        {error ? (
          <p role="alert" className="mt-4 text-sm text-status-error">
            {error}
          </p>
        ) : (
          <div className="mt-8 flex items-center gap-2 text-sm text-text-secondary">
            <Loader2 className="h-4 w-4 animate-spin" /> Loading the quote…
          </div>
        )}
      </div>
    )
  }

  const draft = quote.status === 'draft'
  const editable = draft && canEdit && !quote.withdrawn
  const open = !draft && !quote.withdrawn && quote.display_status !== 'superseded'
  const decided = quote.status === 'accepted' || quote.status === 'declined'
  const newest = Math.max(...quote.versions.map((v) => v.version))
  const editWhy = !canEdit ? EDIT_REASON : null
  // Why "Send via email" is off, if it is (17c).
  const emailWhy = !canEdit ? EDIT_REASON : !open ? EMAIL_CLOSED_REASON : null
  // Why the lines cannot be changed, said beside every control (17c).
  const lockedReason = editable
    ? null
    : !canEdit
      ? EDIT_REASON
      : quote.withdrawn
        ? 'This quote was withdrawn; nothing more can be changed on it.'
        : FINALIZED_REASON
  const fileName = (q: { number?: string | null; version: number }) =>
    q.number ? `${q.number}${q.version > 1 ? `-v${q.version}` : ''}.pdf` : 'quote-draft.pdf'

  return (
    <div className="max-w-[110rem] p-4 sm:p-8">
      <BackLink />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold text-text-primary" data-testid="quote-title">
          Quote {quoteNumber(quote)}
          {quote.version > 1 && <span className="ml-2 text-sm font-normal text-text-secondary">version {quote.version}</span>}
        </h1>
        <StatusBadge status={quote.display_status} withdrawn={quote.withdrawn} />
        <span className="text-sm text-text-secondary">
          {quote.customer_name}
          {quote.project_id && (
            <>
              {' '}
              ·{' '}
              <Link href={`/projects/${quote.project_id}?tab=quotes`} className="text-accent hover:underline">
                {quote.project_name}
              </Link>
            </>
          )}
          {' '}·{' '}
          {quote.budget_id ? (
            <Link href={`/projects/${quote.project_id}/budgets/${quote.budget_id}`} className="text-accent hover:underline">
              {quote.budget_name}
            </Link>
          ) : (
            <span data-testid="no-budget">No budget</span>
          )}
        </span>
      </div>

      {/* Actions. Every one that is off says why (17c). */}
      <div className="mt-3 flex flex-wrap items-center gap-2" data-testid="quote-actions">
        {draft ? (
          <>
            <Button size="sm" variant="secondary" onClick={() => void download(true, quote.id, 'quote-draft.pdf')}>
              <Download className="h-3.5 w-3.5" /> Draft PDF
            </Button>
            {quote.budget_id && (
              <Button size="sm" variant="secondary" disabled={!editable} title={editWhy ?? undefined} onClick={() => setDialog('refresh')}>
                <RefreshCw className="h-3.5 w-3.5" /> Refresh from budget
              </Button>
            )}
            <Button
              size="sm"
              disabled={!canFinalize || quote.withdrawn}
              title={!canFinalize ? FINALIZE_REASON : undefined}
              onClick={() => setDialog('finalize')}
              data-testid="finalize"
            >
              Finalize…
            </Button>
            {!canFinalize && <span className="text-xs text-text-tertiary">{FINALIZE_REASON}</span>}
            <Button
              size="sm"
              variant="secondary"
              className="ml-auto text-status-error"
              disabled={!canEdit}
              title={!canEdit ? EDIT_REASON : quote.version > 1 ? 'Delete this revision. The finalized quote stays as it is.' : 'Delete this draft. It has no number yet, so nothing is left out of the series.'}
              onClick={() => setDialog('delete')}
              data-testid="delete-draft"
            >
              Delete draft…
            </Button>
          </>
        ) : (
          <>
            <Button size="sm" variant="secondary" onClick={() => void download(false, quote.id, fileName(quote))} data-testid="download-pdf">
              <Download className="h-3.5 w-3.5" /> Download PDF
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={!!emailWhy}
              title={emailWhy ?? undefined}
              onClick={() => setDialog('email')}
              data-testid="send-email"
            >
              <Mail className="h-3.5 w-3.5" /> Review and send…
            </Button>
            {emailWhy && (
              <span className="text-xs text-text-tertiary" data-testid="send-email-reason">
                {emailWhy}
              </span>
            )}
          </>
        )}
        <LanguageSelect
          value={quote.language}
          editable={editable}
          reason={draft ? editWhy : FINALIZED_REASON}
          onChange={(language) => act(() => quoteApi.update(quote.id, { language }), 'The change was not saved. Try again.')}
        />
      </div>
      {!draft && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" disabled={!canEdit || !open || decided} onClick={() => setDialog('sent')} data-testid="mark-sent">
            Mark as sent
          </Button>
          <Button size="sm" variant="secondary" disabled={!canEdit || !open || decided} onClick={() => setDialog('accept')} data-testid="accept">
            Mark accepted
          </Button>
          <Button size="sm" variant="secondary" disabled={!canEdit || !open || decided} onClick={() => setDialog('decline')}>
            Mark declined
          </Button>
          <Button size="sm" variant="secondary" disabled={!canEdit || quote.withdrawn} onClick={() => setDialog('withdraw')}>
            Withdraw
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={!canEdit || !!quote.revise_refusal}
            title={!canEdit ? EDIT_REASON : (quote.revise_refusal ?? 'Change this quote and keep its number. The earlier version stays in the history.')}
            onClick={() => setDialog('revise')}
            data-testid="revise"
          >
            Revise…
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={!canEdit}
            title={!canEdit ? EDIT_REASON : 'Makes a complete copy as a new draft quote with its own number, with V2, V3 … after the subject.'}
            onClick={() =>
              void (async () => {
                setBusy(true)
                setError(null)
                try {
                  const next = await quoteApi.newVersion(quote.id)
                  router.push(`/quotes/${next.id}`)
                } catch (e) {
                  setError(errorText(e, 'The new version could not be made. Try again.'))
                } finally {
                  setBusy(false)
                }
              })()
            }
            data-testid="new-version"
          >
            New version
          </Button>
          {canEdit && quote.revise_refusal && (
            <span className="basis-full text-xs text-text-tertiary" data-testid="revise-reason">
              Revise is off: {quote.revise_refusal}
            </span>
          )}
          <span className="text-xs text-text-tertiary" data-testid="after-send-reason">
            {!canEdit
              ? EDIT_REASON
              : quote.withdrawn
                ? 'This quote was withdrawn; nothing more can be recorded on it. New version makes a copy you can send instead.'
                : quote.display_status === 'superseded'
                  ? `A later version exists. Open version ${newest} to record what happens next.`
                  : decided
                    ? `The customer’s answer is recorded (${quote.status}). To change the quote, make a new version.`
                    : quote.version !== newest
                      ? `A later version exists: version ${newest}.`
                      : null}
          </span>
        </div>
      )}

      {draft && quote.version > 1 && (
        <p className="mt-3 rounded-md border border-border-subtle bg-bg-secondary px-3 py-2 text-sm text-text-primary" data-testid="revision-banner">
          This is a revision: version {quote.version} of {quote.number}. Until you finalize it, version {quote.version - 1} is still the quote the customer has.
          Finalizing keeps the number; version {quote.version - 1} stays in the history with its PDF.
        </p>
      )}

      {error && (
        <p role="alert" className="mt-3 text-sm text-status-error">
          {error}
        </p>
      )}
      {quote.withdrawn && (
        <p className="mt-3 rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-sm text-text-primary">
          Withdrawn: {quote.withdrawn_reason}
        </p>
      )}
      {(quote.problems.length > 0 || quote.warnings.length > 0) && (
        <ul className="mt-3 space-y-1" data-testid="quote-warnings">
          {quote.problems.map((p) => (
            <li key={p} className="rounded border border-status-error/40 bg-status-error/10 px-2 py-1 text-xs text-text-primary">
              <AlertTriangle className="mr-1 inline h-3 w-3" /> {p}
            </li>
          ))}
          {quote.warnings.map((w) => (
            <li key={w} className="rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1 text-xs text-text-primary">
              <AlertTriangle className="mr-1 inline h-3 w-3" /> {w}
            </li>
          ))}
        </ul>
      )}

      <EmailsPanel quote={quote} />

      <div className="mt-3">
        <BudgetFromQuote quote={quote} onCreate={() => setDialog('budget')} />
      </div>
      <div className="mt-3">
        <InvoicesFromQuote
          quote={quote}
          canInvoice={can('invoices.edit')}
          busy={busy}
          onCreate={() => (quote.invoices.length > 0 ? setDialog('another') : void makeInvoice())}
        />
      </div>
      {quote.status !== 'draft' && (
        <div className="mt-3">
          <BillingPlanPanel quoteId={quote.id} currency={quote.currency} canEdit={can('invoices.edit')} />
        </div>
      )}

      {/* Side by side only where both have room; else the preview follows
          the totals. Either way it scales to its own width (Part 6). */}
      <div className="mt-5 grid gap-6 min-[1700px]:grid-cols-[minmax(0,1fr)_minmax(0,36rem)]">
        <div className="min-w-0 space-y-6">
          <HeaderForm quote={quote} editable={editable} reason={draft ? editWhy : FINALIZED_REASON} onSave={(body) => act(() => quoteApi.update(quote.id, body), 'The change was not saved. Try again.')} />
          <LinesEditor quote={quote} editable={editable} lockedReason={lockedReason} busy={busy} act={act} />
          <Totals quote={quote} />
          <History quote={quote} onDownload={(id, name) => void download(false, id, name)} />
        </div>
        <section aria-label="Preview" className="min-w-0 space-y-2 min-[1700px]:order-none">
          <h2 className="text-sm font-semibold text-text-primary">Preview</h2>
          <p className="text-xs text-text-tertiary">
            {draft ? 'The page the PDF is made from. A draft carries the ENTWURF / DRAFT mark and no number.' : 'The page as stored at finalize. Download PDF gives the stored file itself.'}{' '}
            The editor writes numbers the way your interface does; the preview and the PDF write them in the quote&rsquo;s language.
          </p>
          <ScaledPreview html={preview} />
        </section>
      </div>

      {dialog === 'finalize' && (
        <FinalizeDialog
          quote={quote}
          open
          onOpenChange={(o) => !o && setDialog(null)}
          // Right after the number is taken the review window opens: PDF, Download, Print, Send. Closing it sends nothing.
          onDone={(done) => {
            show(done)
            setDialog('email')
          }}
        />
      )}
      {dialog === 'email' && (
        <EmailComposer quote={quote} open onOpenChange={(o) => !o && setDialog(null)} onQueued={(queued) => setQuote(queued)} />
      )}
      {dialog === 'refresh' && <RefreshDialog quote={quote} open onOpenChange={(o) => !o && setDialog(null)} onDone={show} />}
      {dialog === 'another' && (
        <AnotherInvoiceDialog quote={quote} open onOpenChange={(o) => !o && setDialog(null)} onCreate={() => void makeInvoice()} busy={busy} error={error} />
      )}
      {dialog === 'revise' && (
        <ReviseDialog quote={quote} open onOpenChange={(o) => !o && setDialog(null)} onDone={(revision) => router.push(`/quotes/${revision.id}`)} />
      )}
      {dialog === 'delete' && (
        <DeleteDialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title={quote.version > 1 ? `Delete revision ${quote.version}?` : 'Delete this draft quote?'}
          description={
            quote.version > 1
              ? `Revision ${quote.version} of quote ${quote.number} and its changes are deleted for good. The finalized quote stays as it is, and you can revise it again.`
              : 'The draft and its lines are deleted. It has no number yet, so nothing is left out of the quote numbers. The deletion is recorded in the audit log.'
          }
          onConfirm={async () => {
            await quoteApi.discard(quote.id)
            router.push(quote.project_id ? `/projects/${quote.project_id}?tab=quotes` : '/quotes')
          }}
        />
      )}
      {dialog === 'withdraw' && <WithdrawDialog quote={quote} open onOpenChange={(o) => !o && setDialog(null)} onDone={show} />}
      {(dialog === 'accept' || dialog === 'decline') && (
        <DecisionDialog
          quote={quote}
          accepted={dialog === 'accept'}
          open
          onOpenChange={(o) => !o && setDialog(null)}
          onDone={(outcome) => show(outcome.quote)}
          budgetName={quote.budget_name ?? null}
          canLockBudget={can('budgets.edit')}
        />
      )}
      {dialog === 'budget' && (
        <ActionDialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title="Create budget from this quote"
          description="The budget gets this quote's groups as sections and its lines with their prices. Costs stay empty, each marked “Cost not planned yet.” The quote itself does not change, now or later."
          action="Create budget"
          busyLabel="Creating…"
          busy={busy}
          onConfirm={() =>
            void act(async () => {
              const done = await quoteApi.createBudget(quote.id)
              setDialog(null)
              return done
            }, 'The budget was not created. Try again.')
          }
        />
      )}
      {dialog === 'sent' && (
        <ActionDialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title="Mark as sent"
          description="Record that you sent the stored PDF yourself — by email, post or hand."
          action="Mark sent"
          busyLabel="Saving…"
          busy={busy}
          onConfirm={() =>
            void act(async () => {
              const done = await quoteApi.markSent(quote.id, sentNote.trim() || null)
              setDialog(null)
              setSentNote('')
              return done
            }, 'That did not work. Try again.')
          }
        >
          <Field label="Note" hint="To whom and how, for whoever reads the history next.">
            <textarea aria-label="Note" className={cn(fieldClass, 'h-auto min-h-[5rem] resize-y py-1')} value={sentNote} onChange={(e) => setSentNote(e.target.value)} />
          </Field>
        </ActionDialog>
      )}
    </div>
  )
}

function BackLink() {
  return (
    <Link href="/quotes" className="inline-flex items-center gap-1 text-xs text-text-secondary hover:text-text-primary">
      <ArrowLeft className="h-3 w-3" /> Quotes
    </Link>
  )
}

/** The A4 page the preview HTML is laid out for, in CSS pixels (96 per inch). */
export const A4_WIDTH_PX = (210 / 25.4) * 96
export const A4_HEIGHT_PX = (297 / 25.4) * 96

/**
 * How much the A4 page is scaled to fit a container `width` pixels wide
 * (Q2 Part 6): never larger than the real page, and never wider than the
 * container — so the right-hand columns and the whole logo stay in view and
 * the page gets no horizontal scrollbar. Unknown width (0): full size.
 */
export function previewScale(width: number): number {
  if (!(width > 0)) return 1
  return Math.min(1, width / A4_WIDTH_PX)
}

/** The preview iframe, scaled to its container's width as that width changes. */
export function ScaledPreview({ html }: { html: string | null }) {
  const host = React.useRef<HTMLDivElement | null>(null)
  const [width, setWidth] = React.useState(0)
  React.useLayoutEffect(() => {
    const el = host.current
    if (!el) return
    setWidth(el.clientWidth)
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver((entries) => setWidth(entries[0]?.contentRect.width ?? el.clientWidth))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  const scale = previewScale(width)
  return (
    <div ref={host} className="w-full min-w-0" data-testid="preview-host">
      <div
        className="relative overflow-hidden rounded border border-border bg-[#E5E7EB]"
        style={{ width: A4_WIDTH_PX * scale, height: A4_HEIGHT_PX * scale, maxWidth: '100%' }}
      >
        {html !== null ? (
          <iframe
            title="Quote preview"
            sandbox=""
            srcDoc={html}
            className="absolute left-0 top-0 border-0 bg-white"
            data-scale={scale.toFixed(4)}
            style={{ width: A4_WIDTH_PX, height: A4_HEIGHT_PX, transform: `scale(${scale})`, transformOrigin: 'top left' }}
          />
        ) : (
          <div className="flex h-full items-center justify-center text-xs text-text-tertiary">Rendering the preview…</div>
        )}
      </div>
    </div>
  )
}

/**
 * The document language, on the row of the action buttons and pinned to its
 * right end, on the quote and on the invoice alike. On a wide window that is
 * the column of the preview, which is the thing the language changes. A
 * select that is off says why, in its tooltip (17c).
 */
export function LanguageSelect({
  value,
  editable,
  reason,
  onChange,
}: {
  value: string
  editable: boolean
  reason: string | null
  onChange: (language: 'de' | 'en') => void
}) {
  return (
    <label className="ml-auto flex items-center gap-2 text-xs font-medium text-text-secondary" title={!editable && reason ? reason : undefined}>
      Language
      <select
        aria-label="Language"
        className={cn(fieldClass, 'w-auto min-w-[8rem]')}
        value={value}
        disabled={!editable}
        onChange={(e) => onChange(e.target.value as 'de' | 'en')}
      >
        <option value="de">German</option>
        <option value="en">English</option>
      </select>
    </label>
  )
}

function HeaderForm({
  quote,
  editable,
  reason,
  onSave,
}: {
  quote: QuoteDetail
  editable: boolean
  reason: string | null
  onSave: (body: QuoteUpdate) => void
}) {
  const text = (key: keyof QuoteUpdate) => (next: string) => onSave({ [key]: next.trim() === '' ? null : next } as QuoteUpdate)
  return (
    <section aria-label="Quote details" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold text-text-primary">Details</h2>
        {!editable && reason && <span className="text-xs text-text-tertiary">{reason}</span>}
      </div>
      <FormGrid data-testid="details-grid">
        <Field label="Customer">
          <div className="break-words text-sm text-text-primary" data-testid="quote-recipient">
            {quote.recipient.lines.map((line) => (
              <div key={line}>{line}</div>
            ))}
            {quote.recipient.vat_id && (
              <div className="text-xs text-text-secondary">
                VAT ID {quote.recipient.vat_id} {quote.recipient.vat_verified ? '(verified)' : '(not verified)'}
              </div>
            )}
          </div>
        </Field>
        <ProjectField quote={quote} editable={editable} onSave={onSave} />
        <Field label="Show">
          <select aria-label="Show" className={fieldClass} value={quote.view_mode} disabled={!editable} onChange={(e) => onSave({ view_mode: e.target.value as 'lines' | 'groups' })}>
            <option value="lines">Lines</option>
            <option value="groups">Groups only</option>
          </select>
        </Field>
        <Field label="Subject">
          <BlurInput label="Subject" value={quote.title ?? ''} disabled={!editable} onSave={text('title')} />
        </Field>
        <Field label="Valid until" hint="After this date the quote shows as expired.">
          <BlurInput label="Valid until" type="date" value={quote.valid_until ?? ''} disabled={!editable} onSave={text('valid_until')} />
        </Field>
        <Field label="Your reference">
          <BlurInput label="Your reference" value={quote.reference ?? ''} disabled={!editable} onSave={text('reference')} />
        </Field>
        <Field label="Service from" hint="The date or period of the service. Optional on a quote.">
          <BlurInput label="Service from" type="date" value={quote.service_period_start ?? ''} disabled={!editable} onSave={text('service_period_start')} />
        </Field>
        <Field label="Service until">
          <BlurInput label="Service until" type="date" value={quote.service_period_end ?? ''} disabled={!editable} onSave={text('service_period_end')} />
        </Field>
        <Field label="Contact" hint={quote.contact_text ? undefined : `Empty: ${quote.contact_name ?? 'nobody'}`}>
          <BlurInput label="Contact" value={quote.contact_text ?? ''} disabled={!editable} onSave={text('contact_text')} />
        </Field>
        <FullRow>
          <PaymentTerms quote={quote} editable={editable} onSave={onSave} />
        </FullRow>
        <FullRow>
          <Field label="Intro text">
            <BlurInput label="Intro text" multiline value={quote.intro_text ?? ''} disabled={!editable} onSave={text('intro_text')} />
          </Field>
        </FullRow>
        <FullRow>
          <Field label="Closing text">
            <BlurInput label="Closing text" multiline value={quote.closing_text ?? ''} disabled={!editable} onSave={text('closing_text')} />
          </Field>
        </FullRow>
      </FormGrid>
    </section>
  )
}

/**
 * Payment terms (Q2 Part 7): a choice of wording and a free text that is
 * always there. The PDF prints the wording, then the text on the next line;
 * what it will print is shown underneath, as the server composed it.
 */
export function PaymentTerms({ quote, editable, onSave }: { quote: QuoteDetail; editable: boolean; onSave: (body: QuoteUpdate) => void }) {
  return (
    <div className="space-y-1.5" role="group" aria-label="Payment terms">
      <Field label="Payment terms">
        <select
          aria-label="Payment terms"
          className={cn(fieldClass, 'max-w-[16rem]')}
          value={quote.payment_terms_choice}
          disabled={!editable}
          onChange={(e) => onSave({ payment_terms_choice: e.target.value as PaymentTermsChoice })}
        >
          {(Object.keys(PAYMENT_TERMS_LABELS) as PaymentTermsChoice[]).map((choice) => (
            <option key={choice} value={choice}>
              {PAYMENT_TERMS_LABELS[choice]}
            </option>
          ))}
        </select>
      </Field>
      <Field
        label="Payment terms text"
        hint={quote.payment_terms_choice === 'blank' ? 'The whole wording, or leave it empty for no payment terms line.' : 'Extra detail, for example “2 % discount within 7 days”.'}
      >
        <BlurInput
          label="Payment terms text"
          value={quote.payment_terms_text ?? ''}
          disabled={!editable}
          onSave={(next) => onSave({ payment_terms_text: next.trim() === '' ? null : next })}
        />
      </Field>
      <p className="whitespace-pre-line text-xs text-text-tertiary" data-testid="payment-terms-printed">
        {quote.payment_terms_printed ? `The PDF prints: ${quote.payment_terms_printed}` : 'The PDF prints no payment terms.'}
      </p>
    </div>
  )
}

/**
 * The project. A quote made from a budget stays in the budget's project; a
 * quote without a budget may be moved to a project, or out of one.
 */
function ProjectField({ quote, editable, onSave }: { quote: QuoteDetail; editable: boolean; onSave: (body: QuoteUpdate) => void }) {
  const [projects, setProjects] = React.useState<{ id: string; name: string }[] | null>(null)
  const free = !quote.budget_id
  React.useEffect(() => {
    if (!free || !editable) return
    let live = true
    api
      .get<ProjectPage>('/projects?limit=200')
      .then((page) => live && setProjects(page.projects.map((p) => ({ id: p.id, name: p.name }))))
      .catch(() => live && setProjects([]))
    return () => {
      live = false
    }
  }, [free, editable])
  if (!free || !editable) {
    return (
      <Field label="Project" hint={quote.budget_id ? 'The budget’s project. A quote made from a budget stays in it.' : undefined}>
        <div className="break-words text-sm text-text-primary" data-testid="quote-project">
          {quote.project_id ? (
            <Link href={`/projects/${quote.project_id}?tab=quotes`} className="text-accent hover:underline">
              {quote.project_name}
            </Link>
          ) : (
            'No project'
          )}
        </div>
      </Field>
    )
  }
  const options = projects ?? []
  const known = !quote.project_id || options.some((p) => p.id === quote.project_id)
  return (
    <Field label="Project" hint="Optional. A budget can only be made from this quote once it is in a project.">
      <select
        aria-label="Project"
        className={fieldClass}
        value={quote.project_id ?? ''}
        disabled={projects === null}
        onChange={(e) => onSave({ project_id: e.target.value || null })}
      >
        <option value="">No project</option>
        {!known && quote.project_id && <option value={quote.project_id}>{quote.project_name}</option>}
        {options.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </select>
    </Field>
  )
}

/**
 * Part 5: a quote without a budget can become a budget's first draft, once.
 * Before: the button, or the reason it is off (17c). After: the budget, its
 * total, and a note when the budget has moved on from the quote.
 */
function BudgetFromQuote({ quote, onCreate }: { quote: QuoteDetail; onCreate: () => void }) {
  if (quote.budget_id) return null
  const linked = quote.linked_budget
  if (linked) {
    return (
      <div className="rounded-md border border-border px-3 py-2 text-sm" data-testid="linked-budget">
        <span className="text-text-secondary">Budget made from this quote: </span>
        <Link href={`/projects/${linked.project_id}/budgets/${linked.id}`} className="text-accent hover:underline">
          {linked.name}
        </Link>
        <span className="text-text-secondary"> · totals </span>
        <span className="tabular-nums text-text-primary">{formatMoney(linked.net, quote.currency)}</span>
        {linked.note && (
          <p className="mt-1 text-xs text-text-secondary" data-testid="linked-budget-note">
            {linked.note}
          </p>
        )}
      </div>
    )
  }
  const why = quote.budget_from_quote_reason ?? null
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button size="sm" variant="secondary" disabled={!!why} title={why ?? undefined} onClick={onCreate} data-testid="create-budget">
        Create budget from this quote
      </Button>
      {why && (
        <span className="text-xs text-text-tertiary" data-testid="create-budget-reason">
          {why}
        </span>
      )}
    </div>
  )
}

/**
 * I1: invoice this quote. Before: the button, or the reason it is off (17c).
 * After: the invoices made from it, each with its status. A second invoice is
 * allowed (the server warns on the invoice); nothing here changes the quote.
 */
function InvoicesFromQuote({
  quote,
  canInvoice,
  busy,
  onCreate,
}: {
  quote: QuoteDetail
  canInvoice: boolean
  busy: boolean
  onCreate: () => void
}) {
  const why = !canInvoice ? INVOICE_EDIT_REASON : (quote.invoice_refusal ?? null)
  return (
    <div className="space-y-1.5" data-testid="quote-invoices">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="secondary" disabled={busy || !!why} title={why ?? undefined} onClick={onCreate} data-testid="create-invoice">
          Create invoice
        </Button>
        {why && (
          <span className="text-xs text-text-tertiary" data-testid="create-invoice-reason">
            {why}
          </span>
        )}
      </div>
      {quote.invoices.length > 0 && (
        <p className="text-sm" data-testid="invoices-of-quote">
          <span className="text-text-secondary">Invoices from this quote: </span>
          {quote.invoices.map((inv, i) => (
            <React.Fragment key={inv.id}>
              {i > 0 && ', '}
              <Link href={`/invoices/${inv.id}`} className="text-accent hover:underline">
                {inv.number ?? 'Draft'}
              </Link>{' '}
              <InvoiceStatusBadge status={inv.display_status} />
            </React.Fragment>
          ))}
        </p>
      )}
    </div>
  )
}

export function Totals({ quote }: { quote: QuoteDetail }) {
  const t = quote.totals
  const money = (v: string | null | undefined) => formatMoney(v, quote.currency)
  if (!t) return <p className="text-sm text-text-secondary">The totals appear once every line can be priced.</p>
  const billing = t.billing
  // An invoice of a billing plan bills part of the quote's service (P3): show the
  // whole service, what the earlier invoices took, and then what is billed now.
  const partOfService = !!billing && billing.kind !== 'credit' && !!t.service_total
  return (
    <section aria-label="Totals" className="ml-auto max-w-sm space-y-1 text-sm" data-testid="quote-totals">
      {partOfService && t.service_total && (
        <div className="mb-2 space-y-1 border-b border-border-subtle pb-2" data-testid="billing-service">
          <Row label="Whole service, net" value={money(t.service_total.net)} />
          <Row label="Whole service, gross" value={money(t.service_total.gross)} testId="service-gross" />
          {billing.deductions.map((d) => (
            <Row
              key={d.number ?? d.label ?? ''}
              label={`Less ${d.number ?? 'invoice'}${d.label ? ` (${d.label})` : ''}`}
              value={money(d.gross)}
              testId="billing-deduction"
            />
          ))}
          <p className="pt-1 text-xs text-text-secondary" data-testid="billing-caption">
            {billing.kind === 'final'
              ? 'This invoice bills what is left of the service.'
              : billing.amount
                ? `This invoice bills ${money(billing.amount)} net of the service.`
                : `This invoice bills ${billing.share ? formatQuantity(billing.share) : '?'} % of the service.`}
          </p>
        </div>
      )}
      {billing?.kind === 'credit' && (
        <p className="pb-1 text-xs text-text-secondary" data-testid="billing-caption">
          This credit note cancels invoice {billing.label} in full.
        </p>
      )}
      {!billing && <Row label="Sum of positions" value={money(t.sum_positions)} />}
      {!billing && t.adjustments?.map((a) => <Row key={a.label} label={a.label} value={money(a.amount)} />)}
      <Row label="Total net" value={money(t.net)} strong testId="total-net" />
      {t.vat?.map((v) => <Row key={v.code} label={`VAT ${v.rate ? formatQuantity(v.rate) : '?'} % on ${money(v.net)}`} value={money(v.vat)} />)}
      <Row label="Total gross" value={money(t.gross)} strong testId="total-gross" />
    </section>
  )
}

function Row({ label, value, strong, testId }: { label: string; value: string; strong?: boolean; testId?: string }) {
  return (
    <div className={cn('flex justify-between gap-4 border-b border-border py-0.5', strong && 'font-semibold')}>
      <span className="text-text-secondary">{label}</span>
      <span className="tabular-nums text-text-primary" data-testid={testId}>
        {value}
      </span>
    </div>
  )
}

function History({ quote, onDownload }: { quote: QuoteDetail; onDownload: (id: string, name: string) => void }) {
  const finalized = quote.versions.filter((v) => v.number)
  return (
    <section aria-label="History" className="space-y-2">
      <h2 className="text-sm font-semibold text-text-primary">History</h2>
      {finalized.length === 0 ? (
        <p className="text-xs text-text-secondary">Nothing finalized yet. Finalize the quote to number it and store its PDF.</p>
      ) : (
        <table className="w-full text-xs" data-testid="quote-versions">
          <thead>
            <tr className="border-b border-border text-left text-text-tertiary">
              <th className="py-1">Version</th>
              <th>Status</th>
              <th>Finalized</th>
              <th>File</th>
            </tr>
          </thead>
          <tbody>
            {quote.versions.map((v) => (
              <tr key={v.id} className="border-b border-border">
                <td className="py-1">
                  {v.id === quote.id ? `Version ${v.version}` : <Link href={`/quotes/${v.id}`} className="text-accent hover:underline">Version {v.version}</Link>}
                </td>
                <td>
                  <StatusBadge status={v.display_status} />
                </td>
                <td>{v.finalized_at ? `${when(v.finalized_at)}${v.finalized_by_name ? ` · ${v.finalized_by_name}` : ''}` : 'Draft'}</td>
                <td>
                  {v.pdf_sha256 ? (
                    <button
                      type="button"
                      className="text-accent hover:underline"
                      onClick={() => onDownload(v.id, `${v.number}${v.version > 1 ? `-v${v.version}` : ''}.pdf`)}
                      title={`SHA-256 ${v.pdf_sha256}`}
                    >
                      PDF · {v.pdf_sha256.slice(0, 8)}
                    </button>
                  ) : (
                    '—'
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {quote.dispatches.length > 0 && (
        <ul className="space-y-0.5 text-xs text-text-secondary" data-testid="quote-dispatches">
          {quote.dispatches.map((d, index) => (
            <li key={`${d.at}-${index}`}>
              {when(d.at)} · version {d.version} · {d.method === 'marked_sent' ? 'marked as sent' : d.method === 'downloaded' ? 'downloaded' : d.method === 'emailed' ? `emailed to ${[...d.to, ...d.cc].join(', ')}` : d.method}
              {d.user_name ? ` by ${d.user_name}` : ''}
              {d.note ? ` — ${d.note}` : ''}
            </li>
          ))}
        </ul>
      )}
      {quote.decided_on && (
        <p className="text-xs text-text-secondary">
          {quote.status === 'accepted' ? 'Accepted' : 'Declined'} on {shortDate(quote.decided_on)}
          {quote.decision_note ? ` — ${quote.decision_note}` : ''}
        </p>
      )}
    </section>
  )
}
