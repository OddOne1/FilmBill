'use client'

import * as React from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { AlertTriangle, ArrowLeft, Download, Loader2, Mail } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { DeleteDialog } from '@/components/ui/delete-dialog'
import { FormGrid, FullRow } from '@/components/ui/form-grid'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { formatMoney } from '@/lib/money'
import { saveBlob } from '@/lib/save-file'
import { usePermissions } from '@/hooks/use-permissions'
import { useCompanyStore } from '@/stores/company-store'
import { BlurInput } from '../quotes/quote-inputs'
import { PlaceholderList, TextBoxField, useTextOptions } from '../quotes/text-box-field'
import { ActionDialog } from '../quotes/quote-dialogs'
import { DocumentApiContext, LinesEditor } from '../quotes/quote-lines'
import { AdditionsPanel } from './invoice-additions'
import { LanguageSelect, PaymentTerms, ScaledPreview, Totals } from '../quotes/quote-detail'
import type { DocumentApi, QuoteDetail } from '../quotes/quote-api'
import { EmailComposer, EmailsPanel } from '../quotes/quote-email'
import { InvoiceStatusBadge } from './invoices-list'
import { useOvertimeAttachments } from './overtime-attach'
import { RepeatPanel } from './recurring'
import { CreditNoteDialog, FinalizeInvoiceDialog, PaymentDialog, VoidPaymentDialog } from './invoice-dialogs'
import { cn } from '@/lib/utils'
import { useT, useIntlLocale } from '@/components/shared/i18n-provider'
import {
  invoiceApi,
  invoiceApiFor,
  shortDate,
  useInvoiceWords,
  type DocKind,
  type InvoiceDetail,
  type Payment,
} from './invoice-api'

function when(iso: string, locale: string): string {
  return new Date(iso).toLocaleString(locale, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/**
 * One invoice or credit note (I1): header, lines, totals, payments, preview.
 *
 * It is the quote's screen on another URL prefix: every write returns the
 * whole document, re-priced by the server's engine, and that response replaces
 * what is on screen — the browser adds nothing up (rule 2). The paid, open and
 * credited figures and the status are the server's too, derived from the
 * payments and credit notes.
 */
export function InvoiceDetailScreen({ kind, documentId }: { kind: DocKind; documentId: string }) {
  const router = useRouter()
  const t = useT()
  const words = useInvoiceWords()
  const INVOICE_EDIT_REASON = words.editReason
  const INVOICE_FINALIZED_REASON = words.finalizedReason
  const INVOICE_FINALIZE_REASON = words.finalizeReason
  const PAYMENT_REASON = words.paymentReason
  const credit = kind === 'credit_note'
  const noun = credit ? 'credit note' : 'invoice'
  const nounLabel = t(credit ? 'qe.noun.credit_note' : 'qe.noun.invoice')
  const draftWord = t(credit ? 'inv.draftWord.credit' : 'inv.draftWord.invoice')
  const base = credit ? '/credit-notes' : '/invoices'
  const docApi = React.useMemo(() => invoiceApiFor(kind), [kind])
  const activeCompanyId = useCompanyStore((s) => s.activeCompanyId)
  const { can, loaded } = usePermissions()
  const canView = loaded && can('invoices.view')
  const canEdit = loaded && can('invoices.edit')
  const canFinalize = canEdit && can('documents.finalize')
  const canPay = loaded && can('payments.record')
  const [doc, setDoc] = React.useState<InvoiceDetail | null>(null)
  const [preview, setPreview] = React.useState<string | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [dialog, setDialog] = React.useState<null | 'finalize' | 'sent' | 'pay' | 'credit' | 'email' | 'delete'>(null)
  const [voiding, setVoiding] = React.useState<Payment | null>(null)
  const [sentNote, setSentNote] = React.useState('')
  const overtime = useOvertimeAttachments(docApi, kind === 'invoice' && dialog === 'email' ? documentId : null)

  // While a mail is waiting for the worker, ask again every few seconds until
  // it is sent or failed (the quote's rule, Q3). Stops after five minutes; the
  // Emails list then says the worker may not be running.
  const pending = doc?.email_pending ?? false
  React.useEffect(() => {
    if (!pending) return
    const started = Date.now()
    const timer = setInterval(() => {
      if (Date.now() - started > 5 * 60 * 1000) return clearInterval(timer)
      docApi
        .get(documentId)
        .then((d) => setDoc(d))
        .catch(() => undefined)
    }, 3000)
    return () => clearInterval(timer)
  }, [pending, docApi, documentId])

  const loadPreview = React.useCallback(
    async (id: string) => {
      try {
        setPreview((await docApi.preview(id)).html)
      } catch {
        setPreview(null)
      }
    },
    [docApi],
  )

  const show = React.useCallback(
    (next: InvoiceDetail) => {
      setDoc(next)
      void loadPreview(next.id)
    },
    [loadPreview],
  )

  React.useEffect(() => {
    if (!canView) return
    let live = true
    docApi
      .get(documentId)
      .then((d) => {
        if (!live) return
        show(d)
        setError(null)
      })
      .catch((e) => live && setError(errorText(e, t('inv.loadFailed', { noun: nounLabel }))))
    return () => {
      live = false
    }
  }, [docApi, documentId, canView, activeCompanyId, show, t, nounLabel])

  // The editor's calls answer with the whole document; here it is always an
  // invoice or credit note, which is a quote's shape plus its own fields.
  const act = async (call: () => Promise<QuoteDetail>, fallback: string) => {
    setBusy(true)
    setError(null)
    try {
      show((await call()) as InvoiceDetail)
    } catch (e) {
      setError(errorText(e, fallback))
    } finally {
      setBusy(false)
    }
  }

  const download = async (draft: boolean) => {
    if (!doc) return
    setError(null)
    try {
      saveBlob(await (draft ? docApi.draftPdf(doc.id) : docApi.pdf(doc.id)), draft ? `${noun.replace(' ', '-')}-draft.pdf` : `${doc.number}.pdf`)
      if (!draft) show(await docApi.get(doc.id))
    } catch (e) {
      setError(errorText(e, t('quote.pdfFailed')))
    }
  }

  const downloadXml = async (which: 'embedded' | 'xrechnung') => {
    if (!doc) return
    setError(null)
    try {
      saveBlob(
        await (which === 'xrechnung' ? docApi.xrechnungXml(doc.id) : docApi.eInvoiceXml(doc.id)),
        `${doc.number}-${which === 'xrechnung' ? 'xrechnung' : 'factur-x'}.xml`,
      )
    } catch (e) {
      setError(errorText(e, t('inv.xmlFailed')))
    }
  }

  const title = t(credit ? 'inv.titleCredit' : 'inv.titleInvoice')
  if (loaded && !canView) {
    return (
      <div className="p-4 md:p-8">
        <h1 className="text-lg font-semibold text-text-primary">{title}</h1>
        <p className="mt-2 text-sm text-text-secondary">{t('inv.noAccess')}</p>
      </div>
    )
  }

  if (!doc) {
    return (
      <div className="p-4 md:p-8">
        <BackLink />
        {error ? (
          <p role="alert" className="mt-4 text-sm text-status-error">
            {error}
          </p>
        ) : (
          <div className="mt-8 flex items-center gap-2 text-sm text-text-secondary">
            <Loader2 className="h-4 w-4 animate-spin" /> {t('inv.loading', { noun: nounLabel })}
          </div>
        )}
      </div>
    )
  }

  const draft = doc.status === 'draft'
  const editable = draft && canEdit
  const editWhy = !canEdit ? INVOICE_EDIT_REASON : null
  // The lines of an invoice of a billing plan are the baseline's (P3b): only the
  // first invoice's, while it is a draft, can be changed; the server says why not.
  const linesEditable = editable && !doc.lines_locked_reason
  // While "Changes and additions" has its own panel, the main editor shows only the fixed block.
  const editorDoc = doc.additions_open && doc.additions_group_id ? withoutGroup(doc, doc.additions_group_id) : doc
  const lockedReason = linesEditable ? null : !canEdit ? INVOICE_EDIT_REASON : draft ? (doc.lines_locked_reason ?? null) : INVOICE_FINALIZED_REASON
  const cancelled = doc.display_status === 'cancelled'
  // Why "Record payment" is off, said beside the button (17c).
  const payWhy = !canPay
    ? PAYMENT_REASON
    : draft
      ? t('inv.payFirst')
      : cancelled
        ? t('inv.creditedInFull')
        : Number(doc.open ?? 0) <= 0
          ? t('inv.paidInFull')
          : null
  const creditWhy = !canEdit ? INVOICE_EDIT_REASON : (doc.credit_refusal ?? null)

  return (
    <div className="max-w-[110rem] p-4 sm:p-8">
      <BackLink />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold text-text-primary" data-testid="invoice-title">
          {title} {doc.number ?? t('docs.draft')}
        </h1>
        <InvoiceStatusBadge status={doc.display_status} />
        <span className="text-sm text-text-secondary">
          {doc.customer_name}
          {doc.project_id && (
            <>
              {' '}
              ·{' '}
              <Link href={`/projects/${doc.project_id}`} className="text-accent hover:underline">
                {doc.project_name}
              </Link>
            </>
          )}
          {doc.source && (
            <>
              {' '}
              ·{' '}
              {t(credit ? 'inv.creditFor' : 'inv.from')}
              <Link
                href={`${doc.source.type === 'quote' ? '/quotes' : '/invoices'}/${doc.source.id}`}
                className="text-accent hover:underline"
                data-testid="source-link"
              >
                {t(doc.source.type === 'quote' ? 'inv.srcQuote' : 'inv.srcInvoice')} {doc.source.number ?? t('inv.draftLower')}
              </Link>
            </>
          )}
        </span>
      </div>

      {/* Actions. Every one that is off says why (17c). */}
      <div className="mt-3 flex flex-wrap items-center gap-2" data-testid="invoice-actions">
        {draft ? (
          <>
            <Button size="sm" variant="secondary" onClick={() => void download(true)}>
              <Download className="h-3.5 w-3.5" /> {t('quote.draftPdf')}
            </Button>
            <Button
              size="sm"
              disabled={!canFinalize}
              title={!canFinalize ? INVOICE_FINALIZE_REASON : undefined}
              onClick={() => setDialog('finalize')}
              data-testid="finalize"
            >
              {t('quote.finalize')}
            </Button>
            {!canFinalize && <span className="text-xs text-text-tertiary">{INVOICE_FINALIZE_REASON}</span>}
            <Button
              size="sm"
              variant="secondary"
              className="ml-auto text-status-error"
              disabled={!canEdit}
              title={!canEdit ? INVOICE_EDIT_REASON : t('inv.deleteTip', { draft: draftWord })}
              onClick={() => setDialog('delete')}
              data-testid="discard-draft"
            >
              {t('quote.deleteDraft')}
            </Button>
          </>
        ) : (
          <>
            <Button size="sm" variant="secondary" onClick={() => void download(false)} data-testid="download-pdf">
              <Download className="h-3.5 w-3.5" /> {t('quote.downloadPdf')}
            </Button>
            {doc.e_invoice?.embedded && (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => void downloadXml('embedded')}
                title={t('inv.eInvoiceTip')}
                data-testid="download-einvoice-xml"
              >
                <Download className="h-3.5 w-3.5" /> {t('inv.eInvoiceXml')}
              </Button>
            )}
            {doc.e_invoice?.xrechnung && (
              <Button size="sm" variant="secondary" onClick={() => void downloadXml('xrechnung')} data-testid="download-xrechnung-xml">
                <Download className="h-3.5 w-3.5" /> {t('inv.xrechnungXml')}
              </Button>
            )}
            <Button size="sm" variant="secondary" disabled={!canEdit} title={editWhy ?? undefined} onClick={() => setDialog('email')} data-testid="send-email">
              <Mail className="h-3.5 w-3.5" /> {t('quote.reviewSend')}
            </Button>
            <Button size="sm" variant="secondary" disabled={!canEdit} title={editWhy ?? undefined} onClick={() => setDialog('sent')} data-testid="mark-sent">
              {t('quote.markSent')}
            </Button>
            {!credit && (
              <>
                <Button size="sm" disabled={!!payWhy} title={payWhy ?? undefined} onClick={() => setDialog('pay')} data-testid="record-payment">
                  {t('inv.recordPayment')}
                </Button>
                <Button size="sm" variant="secondary" disabled={!!creditWhy} title={creditWhy ?? undefined} onClick={() => setDialog('credit')} data-testid="create-credit-note">
                  {t('inv.createCredit')}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={!canEdit}
                  title={editWhy ?? undefined}
                  data-testid="copy"
                  onClick={() =>
                    void (async () => {
                      setBusy(true)
                      setError(null)
                      try {
                        const next = await invoiceApi.copy(doc.id)
                        router.push(`/invoices/${next.id}`)
                      } catch (e) {
                        setError(errorText(e, t('inv.copyFailed')))
                      } finally {
                        setBusy(false)
                      }
                    })()
                  }
                >
                  {t('inv.copyDraft')}
                </Button>
                {doc.discard_finalized && (
                  <>
                    <Button
                      size="sm"
                      variant="secondary"
                      className="ml-auto text-status-error"
                      disabled={!doc.can_discard}
                      title={doc.discard_refusal ?? undefined}
                      onClick={() => setDialog('delete')}
                      data-testid="delete-numbered"
                    >
                      {t('doc.deleteNumbered')}
                    </Button>
                    {doc.discard_refusal && (
                      <span className="basis-full text-right text-xs text-text-tertiary" data-testid="delete-numbered-reason">
                        {doc.discard_refusal}
                      </span>
                    )}
                  </>
                )}
              </>
            )}
          </>
        )}
        <LanguageSelect
          value={doc.language}
          editable={editable}
          reason={draft ? editWhy : INVOICE_FINALIZED_REASON}
          onChange={(language) => act(() => docApi.update(doc.id, { language }), t('quote.saveFailed'))}
        />
      </div>
      {!draft && !credit && !doc.plan_kind && <RepeatPanel invoiceId={doc.id} canEdit={canEdit} />}
      {!draft && (
        <div className="mt-2 space-y-0.5 text-xs text-text-tertiary">
          {editWhy && <p data-testid="email-reason">{editWhy}</p>}
          {!credit && payWhy && <p data-testid="pay-reason">{payWhy}</p>}
          {!credit && creditWhy && <p data-testid="credit-reason">{creditWhy}</p>}
          {doc.e_invoice && !doc.e_invoice.embedded && doc.e_invoice.note && <p data-testid="einvoice-note">{doc.e_invoice.note}</p>}
        </div>
      )}

      {error && (
        <p role="alert" className="mt-3 text-sm text-status-error">
          {error}
        </p>
      )}
      {(doc.problems.length > 0 || doc.warnings.length > 0) && (
        <ul className="mt-3 space-y-1" data-testid="invoice-warnings">
          {doc.problems.map((p) => (
            <li key={p} className="rounded border border-status-error/40 bg-status-error/10 px-2 py-1 text-xs text-text-primary">
              <AlertTriangle className="mr-1 inline h-3 w-3" /> {p}
            </li>
          ))}
          {doc.warnings.map((w) => (
            <li key={w} className="rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1 text-xs text-text-primary">
              <AlertTriangle className="mr-1 inline h-3 w-3" /> {w}
            </li>
          ))}
        </ul>
      )}

      {doc.plan_item_label && doc.plan_quote && (
        <p className="mt-3 rounded-md border border-border-subtle bg-bg-secondary px-3 py-2 text-sm text-text-primary" data-testid="plan-banner">
          {t('inv.planBanner', { label: doc.plan_item_label })}
          <Link href={`/quotes/${doc.plan_quote.id}`} className="text-accent hover:underline" data-testid="plan-quote-link">
            {doc.plan_quote.number ?? t('inv.draftLower')}
          </Link>
          .{' '}
          {draft && doc.lines_locked_reason ? doc.lines_locked_reason : null}
          {draft && !doc.lines_locked_reason && doc.plan_position === 1
            ? t('inv.planFirst')
            : null}
          {draft && doc.plan_baseline_changed && doc.plan_quote_net ? (
            <span data-testid="baseline-changed">
              {' '}
              {t('inv.planChanged', { net: formatMoney(doc.plan_quote_net, doc.currency) })}
            </span>
          ) : null}
        </p>
      )}

      {!credit && draft && doc.service_date_assumed && (
        <p className="mt-3 rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-sm text-text-primary" data-testid="service-date-note">
          <AlertTriangle className="mr-1 inline h-3 w-3" /> {t('inv.serviceDateNote', { date: shortDate(doc.service_period_start) })}
        </p>
      )}
      {!credit && !draft && <Amounts doc={doc} />}
      {doc.credit_notes.length > 0 && (
        <p className="mt-3 text-sm" data-testid="credit-notes-of">
          <span className="text-text-secondary">{t('inv.creditNotesOf')}</span>
          {doc.credit_notes.map((n, i) => (
            <React.Fragment key={n.id}>
              {i > 0 && ', '}
              <Link href={`/credit-notes/${n.id}`} className="text-accent hover:underline">
                {n.number ?? t('docs.draft')}
              </Link>{' '}
              <span className="text-text-tertiary">({n.status === 'draft' ? t('inv.draftLower') : formatMoney(n.gross, doc.currency)})</span>
            </React.Fragment>
          ))}
        </p>
      )}

      <div className="mt-5 grid gap-6 min-[1700px]:grid-cols-[minmax(0,1fr)_minmax(0,36rem)]">
        <div className="min-w-0 space-y-6">
          <HeaderForm
            api={docApi}
            doc={doc}
            credit={credit}
            editable={editable}
            reason={draft ? editWhy : INVOICE_FINALIZED_REASON}
            onSave={(body) => act(() => docApi.update(doc.id, body), t('quote.saveFailed'))}
          />
          <DocumentApiContext.Provider value={docApi as unknown as DocumentApi}>
            <LinesEditor quote={editorDoc} editable={linesEditable} lockedReason={lockedReason} busy={busy} act={act} />
            {doc.additions_open && <AdditionsPanel doc={doc} docApi={docApi as unknown as DocumentApi} canEdit={canEdit} busy={busy} act={act} />}
          </DocumentApiContext.Provider>
          <Totals quote={doc} />
          {!credit && !draft && (
            <Payments doc={doc} canPay={canPay} onVoid={(p) => setVoiding(p)} />
          )}
          <EmailsPanel quote={doc} />
          <History doc={doc} />
        </div>
        <section aria-label={t('quote.previewTitle')} className="min-w-0 space-y-2">
          <h2 className="text-sm font-semibold text-text-primary">{t('quote.previewTitle')}</h2>
          <p className="text-xs text-text-tertiary">
            {t(draft ? 'quote.previewDraft' : 'quote.previewFinal')}{' '}
            {t(credit ? 'inv.previewNote.credit' : 'inv.previewNote.invoice')}
          </p>
          <ScaledPreview html={preview} />
        </section>
      </div>

      {dialog === 'delete' && (
        <DeleteDialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title={draft ? t('inv.deleteTitle', { draft: draftWord }) : t('inv.deleteNumberedTitle', { number: doc.number ?? '' })}
          description={
            !draft
              ? t('inv.deleteNumberedText', { number: doc.number ?? '' })
              : credit
                ? t('inv.deleteCredit')
                : `${t('inv.deleteInvoice')}${doc.plan_item_label ? t('inv.deletePlan') : ''}${t('inv.deleteAudit')}`
          }
          onConfirm={async () => {
            await docApi.discard(doc.id)
            // Back to where invoices are listed, not to the quote it was made from.
            // A credit note goes back to the invoice it corrects.
            router.push(
              credit && doc.source
                ? `/invoices/${doc.source.id}`
                : doc.project_id
                  ? `/projects/${doc.project_id}?tab=documents&sub=invoices`
                  : '/invoices',
            )
          }}
        />
      )}
      {dialog === 'finalize' && (
        <FinalizeInvoiceDialog
          doc={doc}
          kind={kind}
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
        <EmailComposer
          quote={doc}
          noun={noun}
          emailApi={overtime.emailApi}
          extra={overtime.extra}
          open
          onOpenChange={(o) => !o && setDialog(null)}
          onQueued={(queued) => setDoc(queued)}
        />
      )}
      {dialog === 'pay' && <PaymentDialog invoice={doc} open onOpenChange={(o) => !o && setDialog(null)} onDone={show} />}
      {dialog === 'credit' && (
        <CreditNoteDialog
          invoice={doc}
          open
          onOpenChange={(o) => !o && setDialog(null)}
          onDone={(note) => router.push(`/credit-notes/${note.id}`)}
        />
      )}
      {voiding && <VoidPaymentDialog invoice={doc} payment={voiding} open onOpenChange={(o) => !o && setVoiding(null)} onDone={show} />}
      {dialog === 'sent' && (
        <ActionDialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title={t('quote.markSent')}
          description={t('inv.sentText', { noun: nounLabel })}
          action={t('quote.sentAction')}
          busyLabel={t('quote.saving')}
          busy={busy}
          onConfirm={() =>
            void act(async () => {
              const done = await docApi.markSent(doc.id, sentNote.trim() || null)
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
      <span className="sr-only" data-testid="base">{base}</span>
    </div>
  )
}

function BackLink() {
  const t = useT()
  return (
    <Link href="/invoices" className="inline-flex items-center gap-1 text-xs text-text-secondary hover:text-text-primary">
      <ArrowLeft className="h-3 w-3" /> {t('invoices.title')}
    </Link>
  )
}

/** Gross, paid, credited and open, as the server worked them out. */
function Amounts({ doc }: { doc: InvoiceDetail }) {
  const t = useT()
  const money = (v: string | null | undefined) => formatMoney(v, doc.currency)
  return (
    <dl className="mt-3 flex flex-wrap gap-x-8 gap-y-1 text-sm" data-testid="invoice-amounts">
      {(
        [
          ['inv.gross', doc.totals?.gross, 'amount-gross'],
          ['inv.paid', doc.paid, 'amount-paid'],
          ['inv.credited', doc.credited, 'amount-credited'],
          ['inv.open', doc.open, 'amount-open'],
        ] as const
      ).map(([label, value, id]) => {
        // The server sends a negative "open" when more was paid than was billed; say so in words.
        const overpaid = id === 'amount-open' && typeof value === 'string' && value.startsWith('-')
        return (
          <div key={label}>
            <dt className="text-xs text-text-tertiary">{overpaid ? t('inv.overpaid') : t(label)}</dt>
            <dd className="tabular-nums text-text-primary" data-testid={id}>
              {money(overpaid ? value.slice(1) : value)}
            </dd>
          </div>
        )
      })}
      {doc.due_date && (
        <div>
          <dt className="text-xs text-text-tertiary">{t('inv.due')}</dt>
          <dd className="text-text-primary" data-testid="amount-due">
            {shortDate(doc.due_date)}
          </dd>
        </div>
      )}
    </dl>
  )
}

function HeaderForm({
  doc,
  credit,
  editable,
  reason,
  onSave,
  api,
}: {
  api: Pick<DocumentApi, 'textOptions'>
  doc: InvoiceDetail
  credit: boolean
  editable: boolean
  reason: string | null
  onSave: (body: Record<string, unknown>) => void
}) {
  const t = useT()
  const choices = useTextOptions(api, doc.id, doc.language, editable)
  const text = (key: string) => (next: string) => onSave({ [key]: next.trim() === '' ? null : next })
  const noun = credit ? 'credit note' : 'invoice'
  return (
    <section aria-label={t('quote.details')} className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold text-text-primary">{t('quote.details')}</h2>
        {!editable && reason && <span className="text-xs text-text-tertiary">{reason}</span>}
      </div>
      <FormGrid data-testid="details-grid">
        <Field label={t('docs.customer')} hint={credit ? t('inv.creditCustomerHint') : undefined}>
          <div className="break-words text-sm text-text-primary" data-testid="invoice-recipient">
            {doc.recipient.lines.map((line) => (
              <div key={line}>{line}</div>
            ))}
            {doc.recipient.vat_id && <div className="text-xs text-text-secondary">{t('inv.vatId', { id: doc.recipient.vat_id })}</div>}
          </div>
        </Field>
        <Field label={t('docs.project')}>
          <div className="break-words text-sm text-text-primary" data-testid="invoice-project">
            {doc.project_id ? (
              <Link href={`/projects/${doc.project_id}`} className="text-accent hover:underline">
                {doc.project_name}
              </Link>
            ) : (
              t('docs.noProject')
            )}
          </div>
        </Field>
        <Field label={t('quotes.show')}>
          <select aria-label={t('quotes.show')} className={fieldClass} value={doc.view_mode} disabled={!editable} onChange={(e) => onSave({ view_mode: e.target.value })}>
            <option value="lines">{t('quotes.showLines')}</option>
            <option value="groups">{t('quotes.showGroups')}</option>
          </select>
        </Field>
        <Field label={t('docs.head')} hint={t('docs.headHint')}>
          <select aria-label={t('docs.head')} className={fieldClass} value={doc.head_style} disabled={!editable} onChange={(e) => onSave({ head_style: e.target.value })}>
            <option value="letter">{t('docs.headLetter')}</option>
            <option value="compact">{t('docs.headCompact')}</option>
          </select>
        </Field>
        <Field label={t('docs.subject')}>
          <BlurInput label={t('docs.subject')} value={doc.title ?? ''} disabled={!editable} onSave={text('title')} />
        </Field>
        {!credit && (
          <Field label={t('inv.dueDate')} hint={t('inv.dueHint')}>
            <BlurInput label={t('inv.dueDate')} type="date" value={doc.due_date ?? ''} disabled={!editable} onSave={text('due_date')} />
          </Field>
        )}
        <Field label={t('quote.reference')}>
          <BlurInput label={t('quote.reference')} value={doc.reference ?? ''} disabled={!editable} onSave={text('reference')} />
        </Field>
        <Field label={t('quote.serviceFrom')} hint={credit ? undefined : t('inv.serviceHint')}>
          <BlurInput label={t('quote.serviceFrom')} type="date" value={doc.service_period_start ?? ''} disabled={!editable} onSave={text('service_period_start')} />
        </Field>
        <Field label={t('quote.serviceUntil')}>
          <BlurInput label={t('quote.serviceUntil')} type="date" value={doc.service_period_end ?? ''} disabled={!editable} onSave={text('service_period_end')} />
        </Field>
        <Field label={t('quote.contact')} hint={doc.contact_text ? undefined : t('quote.contactEmpty', { name: doc.contact_name ?? t('quote.nobody') })}>
          <BlurInput label={t('quote.contact')} value={doc.contact_text ?? ''} disabled={!editable} onSave={text('contact_text')} />
        </Field>
        {credit && (
          <FullRow>
            <Field label={t('inv.reason')} hint={t('inv.reasonHint')}>
              <BlurInput label={t('inv.reason')} multiline value={doc.credit_reason ?? ''} disabled={!editable} onSave={(next) => onSave({ credit_reason: next })} />
            </Field>
          </FullRow>
        )}
        {!credit && (
          <FullRow>
            <PaymentTerms quote={doc} editable={editable} onSave={(body) => onSave(body as Record<string, unknown>)} />
          </FullRow>
        )}
        {editable && (
          <FullRow>
            <PlaceholderList variables={choices.variables} />
          </FullRow>
        )}
        <FullRow>
          <TextBoxField kind="intro" label={t('quote.introText')} value={doc.intro_text ?? ''} choices={choices} editable={editable} onSave={text('intro_text')} />
        </FullRow>
        <FullRow>
          <TextBoxField kind="closing" label={t('quote.closingText')} value={doc.closing_text ?? ''} choices={choices} editable={editable} onSave={text('closing_text')} />
        </FullRow>
        <FullRow>
          <TextBoxField kind="notes" label={t('quote.notesText')} hint={t('quote.notesHint')} value={doc.notes_text ?? ''} choices={choices} editable={editable} onSave={text('notes_text')} />
        </FullRow>
        <FullRow>
          <TextBoxField kind="extra" label={t('quote.extraText')} hint={t('quote.extraHint')} value={doc.extra_text ?? ''} choices={choices} editable={editable} onSave={text('extra_text')} />
        </FullRow>
      </FormGrid>
      <span className="sr-only">{noun}</span>
    </section>
  )
}

/** The payments recorded by hand; a voided one stays, struck through. */
function Payments({ doc, canPay, onVoid }: { doc: InvoiceDetail; canPay: boolean; onVoid: (p: Payment) => void }) {
  const t = useT()
  const words = useInvoiceWords()
  return (
    <section aria-label={t('inv.payments')} className="space-y-2">
      <h2 className="text-sm font-semibold text-text-primary">{t('inv.payments')}</h2>
      {doc.payments.length === 0 ? (
        <p className="text-xs text-text-secondary" data-testid="no-payments">
          {t('inv.noPayments')}
        </p>
      ) : (
        <table className="w-full text-xs" data-testid="payments">
          <thead>
            <tr className="border-b border-border text-left text-text-tertiary">
              <th className="py-1">{t('inv.colPaidOn')}</th>
              <th className="text-right">{t('inv.colAmount')}</th>
              <th className="pl-4">{t('inv.colMethod')}</th>
              <th>{t('inv.colNote')}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {doc.payments.map((p) => (
              <tr key={p.id} className={`border-b border-border ${p.voided ? 'text-text-tertiary line-through' : ''}`} data-testid="payment-row">
                <td className="py-1">{shortDate(p.paid_on)}</td>
                <td className="text-right tabular-nums">{formatMoney(p.amount, doc.currency)}</td>
                <td className="pl-4">{words.method(p.method)}</td>
                <td>
                  {p.note ?? ''}
                  {p.voided && p.void_reason ? ` ${t('inv.cancelled', { reason: p.void_reason })}` : ''}
                </td>
                <td className="text-right">
                  {!p.voided && (
                    <button
                      type="button"
                      className="text-accent hover:underline disabled:cursor-not-allowed disabled:text-text-tertiary disabled:no-underline"
                      disabled={!canPay}
                      title={!canPay ? words.paymentReason : undefined}
                      onClick={() => onVoid(p)}
                    >
                      {t('inv.cancelPayment')}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

function History({ doc }: { doc: InvoiceDetail }) {
  const t = useT()
  const intl = useIntlLocale()
  const own = doc.versions.find((v) => v.id === doc.id)
  return (
    <section aria-label={t('quote.history')} className="space-y-2">
      <h2 className="text-sm font-semibold text-text-primary">{t('quote.history')}</h2>
      {!doc.number ? (
        <p className="text-xs text-text-secondary">{t('inv.nothingFinalized')}</p>
      ) : (
        <p className="text-xs text-text-secondary" data-testid="finalized-line">
          {t('inv.finalizedLine', { when: own?.finalized_at ? when(own.finalized_at, intl) : '' })}
          {own?.finalized_by_name ? ` · ${own.finalized_by_name}` : ''}
          {own?.pdf_sha256 ? ` · PDF ${own.pdf_sha256.slice(0, 8)}` : ''}
        </p>
      )}
      {doc.dispatches.length > 0 && (
        <ul className="space-y-0.5 text-xs text-text-secondary" data-testid="invoice-dispatches">
          {doc.dispatches.map((d, index) => (
            <li key={`${d.at}-${index}`}>
              {when(d.at, intl)} · {d.method === 'marked_sent' ? t('quote.dMarked') : d.method === 'downloaded' ? t('quote.dDownloaded') : d.method}
              {d.user_name ? t('quote.dBy', { user: d.user_name }) : ''}
              {d.note ? ` — ${d.note}` : ''}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** The document without one group, its lines and its place in the tree (the additions have their own panel). */
function withoutGroup(doc: InvoiceDetail, groupId: string): InvoiceDetail {
  return {
    ...doc,
    groups: doc.groups.filter((g) => g.id !== groupId),
    lines: doc.lines.filter((l) => l.group_id !== groupId),
    adjustments: doc.adjustments.filter((a) => a.group_id !== groupId),
    tree: doc.tree.filter((n) => n.id !== groupId && n.group_id !== groupId),
  }
}
