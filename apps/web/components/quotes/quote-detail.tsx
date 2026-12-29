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
import { useT, useIntlLocale } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { usePermissions } from '@/hooks/use-permissions'
import { useCompanyStore } from '@/stores/company-store'
import type { ProjectPage } from '@/types'
import { InvoiceStatusBadge } from '../invoices/invoices-list'
import { invoiceApi, useInvoiceWords } from '../invoices/invoice-api'
import { StatusBadge } from './quotes-list'
import { ActionDialog, AnotherInvoiceDialog, DecisionDialog, FinalizeDialog, RefreshDialog, ReviseDialog, WithdrawDialog } from './quote-dialogs'
import { BillingPlanPanel } from './billing-plan'
import { OrderConfirmationPanel } from './order-confirmation'
import { EmailComposer, EmailsPanel } from './quote-email'
import { BlurInput } from './quote-inputs'
import { PlaceholderList, TextBoxField, useTextOptions } from './text-box-field'
import { LinesEditor } from './quote-lines'
import {
  PAYMENT_TERMS_LABELS,
  quoteApi,
  quoteNumber,
  useQuoteWords,
  type PaymentTermsChoice,
  type QuoteDetail,
  type QuoteUpdate,
} from './quote-api'

function shortDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const [y, m, d] = iso.slice(0, 10).split('-')
  return `${d}.${m}.${y}`
}

function when(iso: string, locale: string): string {
  return new Date(iso).toLocaleString(locale, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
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
  const t = useT()
  const words = useQuoteWords()
  const invoiceWords = useInvoiceWords()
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
      setError(errorText(e, t('invoices.makeFailed')))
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
      .catch((e) => live && setError(errorText(e, t('quote.loadFailed'))))
    return () => {
      live = false
    }
  }, [quoteId, canView, activeCompanyId, show, t])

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
      setError(errorText(e, t('quote.pdfFailed')))
    }
  }

  if (loaded && !canView) {
    return (
      <div className="p-4 md:p-8">
        <h1 className="text-lg font-semibold text-text-primary">{t('quote.titleOne')}</h1>
        <p className="mt-2 text-sm text-text-secondary">{t('quote.noAccess')}</p>
      </div>
    )
  }

  if (!quote) {
    return (
      <div className="p-4 md:p-8">
        <BackLink />
        {error ? (
          <p role="alert" className="mt-4 text-sm text-status-error">
            {error}
          </p>
        ) : (
          <div className="mt-8 flex items-center gap-2 text-sm text-text-secondary">
            <Loader2 className="h-4 w-4 animate-spin" /> {t('quote.loading')}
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
  const editWhy = !canEdit ? words.editReason : null
  // Why "Send via email" is off, if it is (17c).
  const emailWhy = !canEdit ? words.editReason : !open ? words.emailClosedReason : null
  // Why the lines cannot be changed, said beside every control (17c).
  const lockedReason = editable
    ? null
    : !canEdit
      ? words.editReason
      : quote.withdrawn
        ? t('quote.withdrawnLocked')
        : words.finalizedReason
  const fileName = (q: { number?: string | null; version: number }) =>
    q.number ? `${q.number}${q.version > 1 ? `-v${q.version}` : ''}.pdf` : 'quote-draft.pdf'

  return (
    <div className="max-w-[110rem] p-4 sm:p-8">
      <BackLink />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold text-text-primary" data-testid="quote-title">
          {t('quote.heading', { number: quote.number ? quoteNumber(quote) : t('docs.draft') })}
          {quote.version > 1 && <span className="ml-2 text-sm font-normal text-text-secondary">{t('quote.versionN', { version: quote.version })}</span>}
        </h1>
        <StatusBadge status={quote.display_status} withdrawn={quote.withdrawn} />
        <span className="text-sm text-text-secondary">
          {quote.customer_name}
          {quote.project_id && (
            <>
              {' '}
              ·{' '}
              <Link href={`/projects/${quote.project_id}?tab=documents&sub=quotes`} className="text-accent hover:underline">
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
            <span data-testid="no-budget">{t('quotes.noBudget')}</span>
          )}
        </span>
      </div>

      {/* Actions. Every one that is off says why (17c). */}
      <div className="mt-3 flex flex-wrap items-center gap-2" data-testid="quote-actions">
        {draft ? (
          <>
            <Button size="sm" variant="secondary" onClick={() => void download(true, quote.id, 'quote-draft.pdf')}>
              <Download className="h-3.5 w-3.5" /> {t('quote.draftPdf')}
            </Button>
            {quote.budget_id && (
              <Button size="sm" variant="secondary" disabled={!editable} title={editWhy ?? undefined} onClick={() => setDialog('refresh')}>
                <RefreshCw className="h-3.5 w-3.5" /> {t('quote.refresh')}
              </Button>
            )}
            <Button
              size="sm"
              disabled={!canFinalize || quote.withdrawn}
              title={!canFinalize ? invoiceWords.finalizeReason : undefined}
              onClick={() => setDialog('finalize')}
              data-testid="finalize"
            >
              {t('quote.finalize')}
            </Button>
            {!canFinalize && <span className="text-xs text-text-tertiary">{invoiceWords.finalizeReason}</span>}
            <Button
              size="sm"
              variant="secondary"
              className="ml-auto text-status-error"
              disabled={!canEdit}
              title={!canEdit ? words.editReason : quote.version > 1 ? t('quote.deleteRevisionTip') : t('quote.deleteDraftTip')}
              onClick={() => setDialog('delete')}
              data-testid="delete-draft"
            >
              {t('quote.deleteDraft')}
            </Button>
          </>
        ) : (
          <>
            <Button size="sm" variant="secondary" onClick={() => void download(false, quote.id, fileName(quote))} data-testid="download-pdf">
              <Download className="h-3.5 w-3.5" /> {t('quote.downloadPdf')}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={!!emailWhy}
              title={emailWhy ?? undefined}
              onClick={() => setDialog('email')}
              data-testid="send-email"
            >
              <Mail className="h-3.5 w-3.5" /> {t('quote.reviewSend')}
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
          reason={draft ? editWhy : words.finalizedReason}
          onChange={(language) => act(() => quoteApi.update(quote.id, { language }), t('quote.saveFailed'))}
        />
      </div>
      {!draft && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" disabled={!canEdit || !open || decided} onClick={() => setDialog('sent')} data-testid="mark-sent">
            {t('quote.markSent')}
          </Button>
          <Button size="sm" variant="secondary" disabled={!canEdit || !open || decided} onClick={() => setDialog('accept')} data-testid="accept">
            {t('quote.markAccepted')}
          </Button>
          <Button size="sm" variant="secondary" disabled={!canEdit || !open || decided} onClick={() => setDialog('decline')}>
            {t('quote.markDeclined')}
          </Button>
          <Button size="sm" variant="secondary" disabled={!canEdit || quote.withdrawn} onClick={() => setDialog('withdraw')}>
            {t('quote.withdraw')}
          </Button>
          {quote.discard_finalized && (
            <>
              <Button
                size="sm"
                variant="secondary"
                className="text-status-error"
                disabled={!quote.can_discard}
                title={quote.discard_refusal ?? undefined}
                onClick={() => setDialog('delete')}
                data-testid="delete-numbered"
              >
                {t('doc.deleteNumbered')}
              </Button>
              {quote.discard_refusal && (
                <span className="basis-full text-xs text-text-tertiary" data-testid="delete-numbered-reason">
                  {quote.discard_refusal}
                </span>
              )}
            </>
          )}
          <Button
            size="sm"
            variant="secondary"
            disabled={!canEdit || !!quote.revise_refusal}
            title={!canEdit ? words.editReason : (quote.revise_refusal ?? t('quote.reviseTip'))}
            onClick={() => setDialog('revise')}
            data-testid="revise"
          >
            {t('quote.revise')}
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={!canEdit}
            title={!canEdit ? words.editReason : t('quote.newVersionTip')}
            onClick={() =>
              void (async () => {
                setBusy(true)
                setError(null)
                try {
                  const next = await quoteApi.newVersion(quote.id)
                  router.push(`/quotes/${next.id}`)
                } catch (e) {
                  setError(errorText(e, t('quote.newVersionFailed')))
                } finally {
                  setBusy(false)
                }
              })()
            }
            data-testid="new-version"
          >
            {t('quote.newVersion')}
          </Button>
          {canEdit && quote.revise_refusal && (
            <span className="basis-full text-xs text-text-tertiary" data-testid="revise-reason">
              {t('quote.reviseOff', { reason: quote.revise_refusal })}
            </span>
          )}
          <span className="text-xs text-text-tertiary" data-testid="after-send-reason">
            {!canEdit
              ? words.editReason
              : quote.withdrawn
                ? t('quote.afterWithdrawn')
                : quote.display_status === 'superseded'
                  ? t('quote.afterSuperseded', { version: newest })
                  : decided
                    ? t('quote.afterDecided', { status: words.status(quote.status).toLowerCase() })
                    : quote.version !== newest
                      ? t('quote.afterNotNewest', { version: newest })
                      : null}
          </span>
        </div>
      )}

      {draft && quote.version > 1 && (
        <p className="mt-3 rounded-md border border-border-subtle bg-bg-secondary px-3 py-2 text-sm text-text-primary" data-testid="revision-banner">
          {t('quote.revisionBanner', { version: quote.version, number: quote.number ?? '', previous: quote.version - 1 })}
        </p>
      )}

      {error && (
        <p role="alert" className="mt-3 text-sm text-status-error">
          {error}
        </p>
      )}
      {quote.withdrawn && (
        <p className="mt-3 rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-sm text-text-primary">
          {t('quote.withdrawnBanner', { reason: quote.withdrawn_reason ?? '' })}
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
      {quote.status === 'accepted' && (
        <div className="mt-3">
          <OrderConfirmationPanel quoteId={quote.id} canEdit={canEdit} />
        </div>
      )}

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
          <BillingPlanPanel quoteId={quote.id} currency={quote.currency} canEdit={can('invoices.edit')} projectId={quote.project_id} />
        </div>
      )}

      {/* Side by side only where both have room; else the preview follows
          the totals. Either way it scales to its own width (Part 6). */}
      <div className="mt-5 grid gap-6 min-[1700px]:grid-cols-[minmax(0,1fr)_minmax(0,36rem)]">
        <div className="min-w-0 space-y-6">
          <HeaderForm quote={quote} editable={editable} reason={draft ? editWhy : words.finalizedReason} onSave={(body) => act(() => quoteApi.update(quote.id, body), t('quote.saveFailed'))} />
          <LinesEditor quote={quote} editable={editable} lockedReason={lockedReason} busy={busy} act={act} />
          <Totals quote={quote} />
          <History quote={quote} onDownload={(id, name) => void download(false, id, name)} />
        </div>
        <section aria-label={t('quote.previewTitle')} className="min-w-0 space-y-2 min-[1700px]:order-none">
          <h2 className="text-sm font-semibold text-text-primary">{t('quote.previewTitle')}</h2>
          <p className="text-xs text-text-tertiary">
            {draft ? t('quote.previewDraft') : t('quote.previewFinal')} {t('quote.previewNote')}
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
          title={
            !draft
              ? t('quote.deleteWithdrawnTitle', { number: quote.number ?? '' })
              : quote.version > 1
                ? t('quote.deleteRevisionTitle', { version: quote.version })
                : t('quote.deleteDraftTitle')
          }
          description={
            !draft
              ? t('quote.deleteWithdrawnText', { number: quote.number ?? '' })
              : quote.version > 1
                ? t('quote.deleteRevisionText', { version: quote.version, number: quote.number ?? '' })
                : t('quote.deleteDraftText')
          }
          onConfirm={async () => {
            await quoteApi.discard(quote.id)
            router.push(quote.project_id ? `/projects/${quote.project_id}?tab=documents&sub=quotes` : '/quotes')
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
          title={t('quote.budgetTitle')}
          description={t('quote.budgetText')}
          action={t('quote.budgetAction')}
          busyLabel={t('quote.creating')}
          busy={busy}
          onConfirm={() =>
            void act(async () => {
              const done = await quoteApi.createBudget(quote.id)
              setDialog(null)
              return done
            }, t('quote.budgetFailed'))
          }
        />
      )}
      {dialog === 'sent' && (
        <ActionDialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title={t('quote.markSent')}
          description={t('quote.sentText')}
          action={t('quote.sentAction')}
          busyLabel={t('quote.saving')}
          busy={busy}
          onConfirm={() =>
            void act(async () => {
              const done = await quoteApi.markSent(quote.id, sentNote.trim() || null)
              setDialog(null)
              setSentNote('')
              return done
            }, t('common.retry'))
          }
        >
          <Field label={t('quote.note')} hint={t('quote.noteHint')}>
            <textarea aria-label={t('quote.note')} className={cn(fieldClass, 'h-auto min-h-[5rem] resize-y py-1')} value={sentNote} onChange={(e) => setSentNote(e.target.value)} />
          </Field>
        </ActionDialog>
      )}
    </div>
  )
}

function BackLink() {
  const t = useT()
  return (
    <Link href="/quotes" className="inline-flex items-center gap-1 text-xs text-text-secondary hover:text-text-primary">
      <ArrowLeft className="h-3 w-3" /> {t('quotes.title')}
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
  const t = useT()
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
          data-document
            title={t('quote.previewFrame')}
            sandbox=""
            srcDoc={html}
            className="absolute left-0 top-0 border-0 bg-white"
            data-scale={scale.toFixed(4)}
            style={{ width: A4_WIDTH_PX, height: A4_HEIGHT_PX, transform: `scale(${scale})`, transformOrigin: 'top left' }}
          />
        ) : (
          <div className="flex h-full items-center justify-center text-xs text-text-tertiary">{t('quote.rendering')}</div>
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
  const t = useT()
  return (
    <label className="ml-auto flex items-center gap-2 text-xs font-medium text-text-secondary" title={!editable && reason ? reason : undefined}>
      {t('docs.language')}
      <select
        aria-label={t('docs.language')}
        className={cn(fieldClass, 'w-auto min-w-[8rem]')}
        value={value}
        disabled={!editable}
        onChange={(e) => onChange(e.target.value as 'de' | 'en')}
      >
        <option value="de">{t('docs.german')}</option>
        <option value="en">{t('docs.english')}</option>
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
  const t = useT()
  const choices = useTextOptions(quoteApi, quote.id, quote.language, editable)
  const text = (key: keyof QuoteUpdate) => (next: string) => onSave({ [key]: next.trim() === '' ? null : next } as QuoteUpdate)
  return (
    <section aria-label={t('quote.detailsLabel')} className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold text-text-primary">{t('quote.details')}</h2>
        {!editable && reason && <span className="text-xs text-text-tertiary">{reason}</span>}
      </div>
      <FormGrid data-testid="details-grid">
        <Field label={t('docs.customer')}>
          <div className="break-words text-sm text-text-primary" data-testid="quote-recipient">
            {quote.recipient.lines.map((line) => (
              <div key={line}>{line}</div>
            ))}
            {quote.recipient.vat_id && (
              <div className="text-xs text-text-secondary">
                {t('quote.vatId', { id: quote.recipient.vat_id, state: quote.recipient.vat_verified ? t('quote.vatVerified') : t('quote.vatNotVerified') })}
              </div>
            )}
          </div>
        </Field>
        <ProjectField quote={quote} editable={editable} onSave={onSave} />
        <Field label={t('quotes.show')}>
          <select aria-label={t('quotes.show')} className={fieldClass} value={quote.view_mode} disabled={!editable} onChange={(e) => onSave({ view_mode: e.target.value as 'lines' | 'groups' })}>
            <option value="lines">{t('quotes.showLines')}</option>
            <option value="groups">{t('quotes.showGroups')}</option>
          </select>
        </Field>
        <Field label={t('docs.head')} hint={t('docs.headHint')}>
          <select aria-label={t('docs.head')} className={fieldClass} value={quote.head_style} disabled={!editable} onChange={(e) => onSave({ head_style: e.target.value as 'letter' | 'compact' })}>
            <option value="letter">{t('docs.headLetter')}</option>
            <option value="compact">{t('docs.headCompact')}</option>
          </select>
        </Field>
        <Field label={t('docs.subject')}>
          <BlurInput label={t('docs.subject')} value={quote.title ?? ''} disabled={!editable} onSave={text('title')} />
        </Field>
        <Field label={t('docs.colValidUntil')} hint={t('quote.validHint')}>
          <BlurInput label={t('docs.colValidUntil')} type="date" value={quote.valid_until ?? ''} disabled={!editable} onSave={text('valid_until')} />
        </Field>
        <Field label={t('quote.reference')}>
          <BlurInput label={t('quote.reference')} value={quote.reference ?? ''} disabled={!editable} onSave={text('reference')} />
        </Field>
        <Field label={t('quote.serviceFrom')} hint={t('quote.serviceHint')}>
          <BlurInput label={t('quote.serviceFrom')} type="date" value={quote.service_period_start ?? ''} disabled={!editable} onSave={text('service_period_start')} />
        </Field>
        <Field label={t('quote.serviceUntil')}>
          <BlurInput label={t('quote.serviceUntil')} type="date" value={quote.service_period_end ?? ''} disabled={!editable} onSave={text('service_period_end')} />
        </Field>
        <Field label={t('quote.contact')} hint={quote.contact_text ? undefined : t('quote.contactEmpty', { name: quote.contact_name ?? t('quote.nobody') })}>
          <BlurInput label={t('quote.contact')} value={quote.contact_text ?? ''} disabled={!editable} onSave={text('contact_text')} />
        </Field>
        <FullRow>
          <PaymentTerms quote={quote} editable={editable} onSave={onSave} />
        </FullRow>
        {editable && (
          <FullRow>
            <PlaceholderList variables={choices.variables} />
          </FullRow>
        )}
        <FullRow>
          <TextBoxField kind="intro" label={t('quote.introText')} value={quote.intro_text ?? ''} choices={choices} editable={editable} onSave={text('intro_text')} />
        </FullRow>
        <FullRow>
          <TextBoxField kind="closing" label={t('quote.closingText')} value={quote.closing_text ?? ''} choices={choices} editable={editable} onSave={text('closing_text')} />
        </FullRow>
        <FullRow>
          <TextBoxField kind="notes" label={t('quote.notesText')} hint={t('quote.notesHint')} value={quote.notes_text ?? ''} choices={choices} editable={editable} onSave={text('notes_text')} />
        </FullRow>
        <FullRow>
          <TextBoxField kind="extra" label={t('quote.extraText')} hint={t('quote.extraHint')} value={quote.extra_text ?? ''} choices={choices} editable={editable} onSave={text('extra_text')} />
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
  const t = useT()
  return (
    <div className="space-y-1.5" role="group" aria-label={t('quote.paymentTerms')}>
      <Field label={t('quote.paymentTerms')}>
        <select
          aria-label={t('quote.paymentTerms')}
          className={cn(fieldClass, 'max-w-[16rem]')}
          value={quote.payment_terms_choice}
          disabled={!editable}
          onChange={(e) => onSave({ payment_terms_choice: e.target.value as PaymentTermsChoice })}
        >
          {(Object.keys(PAYMENT_TERMS_LABELS) as PaymentTermsChoice[]).map((choice) => (
            <option key={choice} value={choice}>
              {t(`quote.${choice}` as MessageKey)}
            </option>
          ))}
        </select>
      </Field>
      <Field
        label={t('quote.paymentTermsText')}
        hint={quote.payment_terms_choice === 'blank' ? t('quote.ptHintBlank') : t('quote.ptHintExtra')}
      >
        <BlurInput
          label={t('quote.paymentTermsText')}
          value={quote.payment_terms_text ?? ''}
          disabled={!editable}
          onSave={(next) => onSave({ payment_terms_text: next.trim() === '' ? null : next })}
        />
      </Field>
      <p className="whitespace-pre-line text-xs text-text-tertiary" data-testid="payment-terms-printed">
        {quote.payment_terms_printed ? t('quote.pdfPrints', { text: quote.payment_terms_printed }) : t('quote.pdfPrintsNone')}
      </p>
    </div>
  )
}

/**
 * The project. A quote made from a budget stays in the budget's project; a
 * quote without a budget may be moved to a project, or out of one.
 */
function ProjectField({ quote, editable, onSave }: { quote: QuoteDetail; editable: boolean; onSave: (body: QuoteUpdate) => void }) {
  const t = useT()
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
      <Field label={t('docs.project')} hint={quote.budget_id ? t('quote.projectHintBudget') : undefined}>
        <div className="break-words text-sm text-text-primary" data-testid="quote-project">
          {quote.project_id ? (
            <Link href={`/projects/${quote.project_id}?tab=documents&sub=quotes`} className="text-accent hover:underline">
              {quote.project_name}
            </Link>
          ) : (
            t('docs.noProject')
          )}
        </div>
      </Field>
    )
  }
  const options = projects ?? []
  const known = !quote.project_id || options.some((p) => p.id === quote.project_id)
  return (
    <Field label={t('docs.project')} hint={t('quote.projectHintFree')}>
      <select
        aria-label={t('docs.project')}
        className={fieldClass}
        value={quote.project_id ?? ''}
        disabled={projects === null}
        onChange={(e) => onSave({ project_id: e.target.value || null })}
      >
        <option value="">{t('docs.noProject')}</option>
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
  const t = useT()
  if (quote.budget_id) return null
  const linked = quote.linked_budget
  if (linked) {
    return (
      <div className="rounded-md border border-border px-3 py-2 text-sm" data-testid="linked-budget">
        <span className="text-text-secondary">{t('quote.linkedBudget')}</span>
        <Link href={`/projects/${linked.project_id}/budgets/${linked.id}`} className="text-accent hover:underline">
          {linked.name}
        </Link>
        <span className="text-text-secondary">{t('quote.linkedTotals')}</span>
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
        {t('quote.budgetTitle')}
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
  const t = useT()
  const invoiceWords = useInvoiceWords()
  const why = !canInvoice ? invoiceWords.editReason : (quote.invoice_refusal ?? null)
  return (
    <div className="space-y-1.5" data-testid="quote-invoices">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="secondary" disabled={busy || !!why} title={why ?? undefined} onClick={onCreate} data-testid="create-invoice">
          {t('quote.createInvoice')}
        </Button>
        {why && (
          <span className="text-xs text-text-tertiary" data-testid="create-invoice-reason">
            {why}
          </span>
        )}
      </div>
      {quote.invoices.length > 0 && (
        <p className="text-sm" data-testid="invoices-of-quote">
          <span className="text-text-secondary">{t('quote.invoicesFrom')}</span>
          {quote.invoices.map((inv, i) => (
            <React.Fragment key={inv.id}>
              {i > 0 && ', '}
              <Link href={`/invoices/${inv.id}`} className="text-accent hover:underline">
                {inv.number ?? t('docs.draft')}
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
  const tr = useT()
  const t = quote.totals
  const money = (v: string | null | undefined) => formatMoney(v, quote.currency)
  if (!t) return <p className="text-sm text-text-secondary">{tr('quote.totalsNone')}</p>
  const billing = t.billing
  // An invoice of a billing plan bills part of the quote's service (P3): show the
  // whole service, what the earlier invoices took, and then what is billed now.
  const partOfService = !!billing && billing.kind !== 'credit' && !!t.service_total
  return (
    <section aria-label={tr('quote.totalsLabel')} className="ml-auto max-w-sm space-y-1 text-sm" data-testid="quote-totals">
      {partOfService && t.service_total && (
        <div className="mb-2 space-y-1 border-b border-border-subtle pb-2" data-testid="billing-service">
          <Row label={tr('quote.wholeNet')} value={money(t.service_total.net)} />
          <Row label={tr('quote.wholeGross')} value={money(t.service_total.gross)} testId="service-gross" />
          {billing.deductions.map((d) => (
            <Row
              key={d.number ?? d.label ?? ''}
              label={tr('quote.less', { name: `${d.number ?? tr('quote.invoiceWord')}${d.label ? ` (${d.label})` : ''}` })}
              value={money(d.gross)}
              testId="billing-deduction"
            />
          ))}
          <p className="pt-1 text-xs text-text-secondary" data-testid="billing-caption">
            {billing.kind === 'final'
              ? tr('quote.billFinal')
              : billing.amount
                ? tr('quote.billAmount', { amount: money(billing.amount) })
                : tr('quote.billShare', { share: billing.share ? formatQuantity(billing.share) : '?' })}
          </p>
        </div>
      )}
      {billing?.kind === 'credit' && (
        <p className="pb-1 text-xs text-text-secondary" data-testid="billing-caption">
          {tr('quote.creditCancels', { label: billing.label ?? '' })}
        </p>
      )}
      {!billing && <Row label={tr('quote.sumPositions')} value={money(t.sum_positions)} />}
      {!billing && t.adjustments?.map((a) => <Row key={a.label} label={a.label} value={money(a.amount)} />)}
      <Row label={tr('quote.totalNet')} value={money(t.net)} strong testId="total-net" />
      {t.vat?.map((v) => <Row key={v.code} label={tr('quote.vatOn', { rate: v.rate ? formatQuantity(v.rate) : '?', net: money(v.net) })} value={money(v.vat)} />)}
      <Row label={tr('quote.totalGross')} value={money(t.gross)} strong testId="total-gross" />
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
  const t = useT()
  const words = useQuoteWords()
  const intl = useIntlLocale()
  const finalized = quote.versions.filter((v) => v.number)
  return (
    <section aria-label={t('quote.history')} className="space-y-2">
      <h2 className="text-sm font-semibold text-text-primary">{t('quote.history')}</h2>
      {finalized.length === 0 ? (
        <p className="text-xs text-text-secondary">{t('quote.nothingFinalized')}</p>
      ) : (
        <table className="w-full text-xs" data-testid="quote-versions">
          <thead>
            <tr className="border-b border-border text-left text-text-tertiary">
              <th className="py-1">{t('docs.colVersion')}</th>
              <th>{t('docs.colStatus')}</th>
              <th>{t('quote.colFinalized')}</th>
              <th>{t('quote.colFile')}</th>
            </tr>
          </thead>
          <tbody>
            {quote.versions.map((v) => (
              <tr key={v.id} className="border-b border-border">
                <td className="py-1">
                  {v.id === quote.id ? t('quote.versionLabel', { version: v.version }) : <Link href={`/quotes/${v.id}`} className="text-accent hover:underline">{t('quote.versionLabel', { version: v.version })}</Link>}
                </td>
                <td>
                  <StatusBadge status={v.display_status} />
                </td>
                <td>{v.finalized_at ? `${when(v.finalized_at, intl)}${v.finalized_by_name ? ` · ${v.finalized_by_name}` : ''}` : t('docs.draft')}</td>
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
              {t('quote.dLine', {
                when: when(d.at, intl),
                version: d.version,
                what:
                  d.method === 'marked_sent'
                    ? t('quote.dMarked')
                    : d.method === 'downloaded'
                      ? t('quote.dDownloaded')
                      : d.method === 'emailed'
                        ? t('quote.dEmailed', { to: [...d.to, ...d.cc].join(', ') })
                        : d.method,
              })}
              {d.user_name ? t('quote.dBy', { user: d.user_name }) : ''}
              {d.note ? ` — ${d.note}` : ''}
            </li>
          ))}
        </ul>
      )}
      {quote.decided_on && (
        <p className="text-xs text-text-secondary">
          {t('quote.decidedOn', { status: words.status(quote.status), date: shortDate(quote.decided_on) })}
          {quote.decision_note ? ` — ${quote.decision_note}` : ''}
        </p>
      )}
    </section>
  )
}
