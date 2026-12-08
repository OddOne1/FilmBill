'use client'

import * as React from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { AlertTriangle, ArrowLeft, Download, Loader2, Mail, Plus, RefreshCw, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { formatMoney, formatQuantity } from '@/lib/money'
import { saveBlob } from '@/lib/save-file'
import { cn } from '@/lib/utils'
import { usePermissions } from '@/hooks/use-permissions'
import { useCompanyStore } from '@/stores/company-store'
import { StatusBadge } from './quotes-list'
import { ActionDialog, DecisionDialog, FinalizeDialog, RefreshDialog, WithdrawDialog } from './quote-dialogs'
import {
  EDIT_REASON,
  EMAIL_REASON,
  quoteApi,
  quoteNumber,
  type LineUpdate,
  type QuoteDetail,
  type QuoteLine,
  type QuoteUpdate,
} from './quote-api'

const FINALIZE_REASON = 'Finalizing needs the permission to finalize documents (owner, admin or producer).'
const PERIOD_UNITS = ['day', 'half_day', 'hour', 'night', 'week', 'month', 'flat', 'piece', 'km'] as const

/** "1.234,56" or "1234,56" (German) → "1234.56"; text handling, no arithmetic. */
function toApiDecimal(typed: string): string {
  const text = typed.trim().replace(/\s/g, '')
  if (text.includes(',')) return text.replace(/\./g, '').replace(',', '.')
  return text
}

/** "3.0000" → "3" for an input; no number is made. */
function trimZeros(value: string | null | undefined): string {
  if (!value) return ''
  if (!value.includes('.')) return value
  return value.replace(/0+$/, '').replace(/\.$/, '')
}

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
  const [dialog, setDialog] = React.useState<null | 'finalize' | 'accept' | 'decline' | 'withdraw' | 'refresh' | 'sent'>(null)
  const [sentNote, setSentNote] = React.useState('')

  const loadPreview = React.useCallback(async (id: string) => {
    try {
      setPreview((await quoteApi.preview(id)).html)
    } catch {
      setPreview(null)
    }
  }, [])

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
  const fileName = (q: { number?: string | null; version: number }) =>
    q.number ? `${q.number}${q.version > 1 ? `-v${q.version}` : ''}.pdf` : 'quote-draft.pdf'

  return (
    <div className="max-w-7xl p-8">
      <BackLink />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold text-text-primary" data-testid="quote-title">
          Quote {quoteNumber(quote)}
        </h1>
        <StatusBadge status={quote.display_status} withdrawn={quote.withdrawn} />
        <span className="text-sm text-text-secondary">
          {quote.customer_name} ·{' '}
          <Link href={`/projects/${quote.project_id}?tab=quotes`} className="text-accent hover:underline">
            {quote.project_name}
          </Link>
          {quote.budget_id && (
            <>
              {' '}
              ·{' '}
              <Link href={`/projects/${quote.project_id}/budgets/${quote.budget_id}`} className="text-accent hover:underline">
                {quote.budget_name}
              </Link>
            </>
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
          </>
        ) : (
          <>
            <Button size="sm" variant="secondary" onClick={() => void download(false, quote.id, fileName(quote))} data-testid="download-pdf">
              <Download className="h-3.5 w-3.5" /> Download PDF
            </Button>
            <Button size="sm" variant="secondary" disabled title={EMAIL_REASON} data-testid="send-email">
              <Mail className="h-3.5 w-3.5" /> Send via email
            </Button>
            <span className="text-xs text-text-tertiary" data-testid="send-email-reason">
              {EMAIL_REASON}
            </span>
          </>
        )}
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
            disabled={!canEdit || quote.withdrawn || quote.version !== newest}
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
          <span className="text-xs text-text-tertiary" data-testid="after-send-reason">
            {!canEdit
              ? EDIT_REASON
              : quote.withdrawn
                ? 'This quote was withdrawn; nothing more can be recorded on it.'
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

      <div className="mt-5 grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,38rem)]">
        <div className="space-y-6">
          <HeaderForm quote={quote} editable={editable} reason={draft ? editWhy : 'A finalized quote is not changed. Make a new version to change it.'} onSave={(body) => act(() => quoteApi.update(quote.id, body), 'The change was not saved. Try again.')} />
          <LinesTable quote={quote} editable={editable} busy={busy} act={act} />
          <Totals quote={quote} />
          <History quote={quote} onDownload={(id, name) => void download(false, id, name)} />
        </div>
        <section aria-label="Preview" className="space-y-2">
          <h2 className="text-sm font-semibold text-text-primary">Preview</h2>
          <p className="text-xs text-text-tertiary">
            {draft ? 'The page the PDF is made from. A draft carries the ENTWURF / DRAFT mark and no number.' : 'The page as stored at finalize. Download PDF gives the stored file itself.'}
          </p>
          <div className="relative h-[60rem] overflow-hidden rounded border border-border bg-[#E5E7EB]">
            {preview !== null ? (
              <iframe
                title="Quote preview"
                sandbox=""
                srcDoc={preview}
                className="absolute left-0 top-0 border-0 bg-white"
                style={{ width: '210mm', height: '297mm', transform: 'scale(0.75)', transformOrigin: 'top left' }}
              />
            ) : (
              <div className="flex h-full items-center justify-center text-xs text-text-tertiary">Rendering the preview…</div>
            )}
          </div>
        </section>
      </div>

      {dialog === 'finalize' && <FinalizeDialog quote={quote} open onOpenChange={(o) => !o && setDialog(null)} onDone={show} />}
      {dialog === 'refresh' && <RefreshDialog quote={quote} open onOpenChange={(o) => !o && setDialog(null)} onDone={show} />}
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
            <textarea aria-label="Note" className={`${fieldClass} h-16 py-1`} value={sentNote} onChange={(e) => setSentNote(e.target.value)} />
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

/** A text box that saves on blur when its value changed. */
function BlurInput({
  value,
  onSave,
  label,
  disabled,
  className,
  type = 'text',
  multiline = false,
}: {
  value: string
  onSave: (next: string) => void
  label: string
  disabled?: boolean
  className?: string
  type?: string
  multiline?: boolean
}) {
  const props = {
    'aria-label': label,
    defaultValue: value,
    disabled,
    onBlur: (e: React.FocusEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      if (e.target.value !== value) onSave(e.target.value)
    },
  }
  return multiline ? (
    <textarea key={value} {...props} className={cn(fieldClass, 'h-20 py-1', className)} />
  ) : (
    <input key={value} type={type} {...props} className={cn(fieldClass, className)} />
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
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-semibold text-text-primary">Details</h2>
        {!editable && reason && <span className="text-xs text-text-tertiary">{reason}</span>}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Customer">
          <div className="text-sm text-text-primary" data-testid="quote-recipient">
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
        <Field label="Language">
          <select aria-label="Language" className={fieldClass} value={quote.language} disabled={!editable} onChange={(e) => onSave({ language: e.target.value as 'de' | 'en' })}>
            <option value="de">German</option>
            <option value="en">English</option>
          </select>
        </Field>
        <Field label="Show">
          <select aria-label="Show" className={fieldClass} value={quote.view_mode} disabled={!editable} onChange={(e) => onSave({ view_mode: e.target.value as 'lines' | 'groups' })}>
            <option value="lines">Lines</option>
            <option value="groups">Groups only</option>
          </select>
        </Field>
        <Field label="Subject">
          <BlurInput label="Subject" value={quote.title ?? ''} disabled={!editable} onSave={text('title')} />
        </Field>
        <Field label="Valid until">
          <BlurInput label="Valid until" type="date" value={quote.valid_until ?? ''} disabled={!editable} onSave={text('valid_until')} />
        </Field>
        <Field label="Your reference">
          <BlurInput label="Your reference" value={quote.reference ?? ''} disabled={!editable} onSave={text('reference')} />
        </Field>
        <Field label="Service from">
          <BlurInput label="Service from" type="date" value={quote.service_period_start ?? ''} disabled={!editable} onSave={text('service_period_start')} />
        </Field>
        <Field label="Service until">
          <BlurInput label="Service until" type="date" value={quote.service_period_end ?? ''} disabled={!editable} onSave={text('service_period_end')} />
        </Field>
        <Field label="Contact" hint={quote.contact_text ? undefined : `Empty: ${quote.contact_name ?? 'nobody'}`}>
          <BlurInput label="Contact" value={quote.contact_text ?? ''} disabled={!editable} onSave={text('contact_text')} />
        </Field>
      </div>
      <Field label="Intro text">
        <BlurInput label="Intro text" multiline value={quote.intro_text ?? ''} disabled={!editable} onSave={text('intro_text')} />
      </Field>
      <Field label="Payment terms">
        <BlurInput label="Payment terms" value={quote.payment_terms ?? ''} disabled={!editable} onSave={text('payment_terms')} />
      </Field>
      <Field label="Closing text">
        <BlurInput label="Closing text" multiline value={quote.closing_text ?? ''} disabled={!editable} onSave={text('closing_text')} />
      </Field>
    </section>
  )
}

function LinesTable({
  quote,
  editable,
  busy,
  act,
}: {
  quote: QuoteDetail
  editable: boolean
  busy: boolean
  act: (call: () => Promise<QuoteDetail>, fallback: string) => Promise<void>
}) {
  const update = (line: QuoteLine, body: LineUpdate) =>
    act(() => quoteApi.updateLine(quote.id, line.id, body), `“${line.name}” was not changed. Check the value and try again.`)
  const money = (v: string | null | undefined) => formatMoney(v, quote.currency)
  const ungrouped = quote.lines.filter((l) => !l.group_id || !quote.groups.some((g) => g.id === l.group_id))

  const lineRow = (line: QuoteLine) => (
    <LineRow key={line.id} quote={quote} line={line} editable={editable} busy={busy} onUpdate={(body) => void update(line, body)} money={money} onRemove={() => void act(() => quoteApi.removeLine(quote.id, line.id), 'The line was not removed. Try again.')} />
  )

  return (
    <section aria-label="Lines" className="space-y-2">
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-semibold text-text-primary">Lines</h2>
        <span className="ml-auto" />
        <Button
          size="sm"
          variant="secondary"
          disabled={!editable || busy}
          title={editable ? undefined : 'Lines are added to a draft.'}
          onClick={() => void act(() => quoteApi.addLine(quote.id, { name: 'New line', kind: 'other', period_unit: 'flat' }), 'The line was not added. Try again.')}
        >
          <Plus className="h-3.5 w-3.5" /> Add line
        </Button>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm" data-testid="quote-lines">
          <thead>
            <tr className="border-b border-border text-left text-xs text-text-tertiary">
              <th className="py-1.5">Name</th>
              <th className="w-16">Amount</th>
              <th className="w-16">Days</th>
              <th className="w-16" title="The rental factor. A line is amount × days × factor × price.">Factor</th>
              <th className="w-24">Unit</th>
              <th className="w-24">Price</th>
              <th className="w-20">Discount %</th>
              <th className="w-32">VAT</th>
              <th className="w-28 text-right">Sum</th>
              <th className="w-8" />
            </tr>
          </thead>
          <tbody>
            {ungrouped.map(lineRow)}
            {quote.groups.map((group) => (
              <React.Fragment key={group.id}>
                <tr className="border-b border-border bg-bg-secondary/50">
                  <td colSpan={8} className="py-1.5">
                    {editable ? (
                      <BlurInput
                        label={`Group ${group.title}`}
                        value={group.title}
                        className={cn('font-medium', group.parent_id && 'ml-4')}
                        onSave={(title) => void act(() => quoteApi.updateGroup(quote.id, group.id, { title }), 'The group was not renamed. Try again.')}
                      />
                    ) : (
                      <span className={cn('font-medium', group.parent_id && 'ml-4')}>{group.title}</span>
                    )}
                  </td>
                  <td className="text-right font-medium tabular-nums" data-testid="group-subtotal">
                    {money(group.subtotal)}
                  </td>
                  <td />
                </tr>
                {quote.lines.filter((l) => l.group_id === group.id).map(lineRow)}
              </React.Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {quote.adjustments.length > 0 && (
        <ul className="space-y-1 text-sm" data-testid="quote-adjustments">
          {quote.adjustments.map((a) => (
            <li key={a.id} className="flex items-center gap-2 text-text-secondary">
              <span>
                {a.label} · {a.type === 'discount' ? '−' : '+'}
                {a.mode === 'percent' ? `${formatQuantity(a.value)} %` : money(a.value)}
                {a.group_id ? ` on ${quote.groups.find((g) => g.id === a.group_id)?.title ?? 'a group'}` : ' on the whole quote'}
              </span>
              {editable && (
                <button
                  type="button"
                  aria-label={`Remove ${a.label}`}
                  className="rounded p-1 text-text-tertiary hover:bg-bg-hover"
                  onClick={() => void act(() => quoteApi.removeAdjustment(quote.id, a.id), 'The discount was not removed. Try again.')}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function LineRow({
  quote,
  line,
  editable,
  busy,
  onUpdate,
  onRemove,
  money,
}: {
  quote: QuoteDetail
  line: QuoteLine
  editable: boolean
  busy: boolean
  onUpdate: (body: LineUpdate) => void
  onRemove: () => void
  money: (v: string | null | undefined) => string
}) {
  const [pendingCode, setPendingCode] = React.useState<string | null>(null)
  const [reason, setReason] = React.useState('')
  const overridden = !!line.tax_override_code && line.tax_override_code !== line.tax_proposed_code
  const decimal = (key: 'quantity' | 'period_value' | 'factor' | 'unit_price' | 'discount_value') => (next: string) =>
    onUpdate(key === 'discount_value' ? { discount_mode: 'percent', discount_value: next.trim() ? toApiDecimal(next) : null } : { [key]: toApiDecimal(next) })
  const group = quote.groups.find((g) => g.id === line.group_id)
  return (
    <>
      <tr className="border-b border-border align-top" data-testid="quote-line">
        <td className={cn('py-1', group?.parent_id ? 'pl-8' : group ? 'pl-4' : '')}>
          {editable ? <BlurInput label={`Name of ${line.name}`} value={line.name} onSave={(name) => onUpdate({ name })} /> : line.name}
          {line.description && <div className="text-xs text-text-tertiary">{line.description}</div>}
          {!line.from_budget && <div className="text-[11px] text-text-tertiary">Added on the quote</div>}
        </td>
        <td>{editable ? <BlurInput label={`Amount of ${line.name}`} value={trimZeros(line.quantity)} onSave={decimal('quantity')} /> : formatQuantity(line.quantity)}</td>
        <td>{editable ? <BlurInput label={`Days of ${line.name}`} value={trimZeros(line.period_value)} onSave={decimal('period_value')} /> : formatQuantity(line.period_value)}</td>
        <td>{editable ? <BlurInput label={`Factor of ${line.name}`} value={trimZeros(line.factor)} onSave={decimal('factor')} /> : formatQuantity(line.factor)}</td>
        <td>
          <select aria-label={`Unit of ${line.name}`} className={fieldClass} value={line.period_unit} disabled={!editable} onChange={(e) => onUpdate({ period_unit: e.target.value as LineUpdate['period_unit'] })}>
            {PERIOD_UNITS.map((u) => (
              <option key={u} value={u}>
                {u.replace('_', ' ')}
              </option>
            ))}
          </select>
        </td>
        <td>{editable ? <BlurInput label={`Price of ${line.name}`} value={trimZeros(line.unit_price)} onSave={decimal('unit_price')} /> : money(line.unit_price)}</td>
        <td>
          {editable ? (
            <BlurInput
              label={`Discount of ${line.name}`}
              value={line.discount_mode === 'percent' ? trimZeros(line.discount_value) : ''}
              disabled={line.discount_mode === 'amount'}
              onSave={decimal('discount_value')}
            />
          ) : line.discount_value ? (
            line.discount_mode === 'percent' ? `${formatQuantity(line.discount_value)} %` : money(line.discount_value)
          ) : (
            ''
          )}
        </td>
        <td>
          <select
            aria-label={`VAT of ${line.name}`}
            className={cn(fieldClass, overridden && 'border-status-warning bg-status-warning/10')}
            value={pendingCode ?? line.tax_code ?? ''}
            disabled={!editable || busy}
            onChange={(e) => {
              const code = e.target.value
              if (code === line.tax_proposed_code) {
                setPendingCode(null)
                onUpdate({ tax_override_code: null })
              } else {
                setPendingCode(code)
              }
            }}
          >
            {!line.tax_code && <option value="">No code</option>}
            {quote.tax_codes.map((c) => (
              <option key={c.code} value={c.code}>
                {c.code} · {formatQuantity(c.rate)} %
              </option>
            ))}
          </select>
        </td>
        <td className="text-right tabular-nums" data-testid="line-net">
          {money(line.net)}
        </td>
        <td>
          {editable && (
            <button type="button" aria-label={`Remove ${line.name}`} className="rounded p-1 text-text-tertiary hover:bg-bg-hover" onClick={onRemove}>
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          )}
        </td>
      </tr>
      {(overridden || pendingCode) && (
        <tr className="border-b border-border">
          <td colSpan={10} className="pb-2">
            <div className="rounded border border-status-warning/50 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary" data-testid="tax-override-warning">
              <AlertTriangle className="mr-1 inline h-3 w-3" />
              The tax engine proposed {line.tax_proposed_code ?? 'no code'}
              {line.tax_proposed_rule ? ` (${line.tax_proposed_rule})` : ''}.{' '}
              {pendingCode ? (
                <span className="inline-flex flex-wrap items-center gap-2">
                  Say why this line uses {pendingCode}:
                  <input aria-label={`Reason for ${line.name}`} className={cn(fieldClass, 'h-7 w-72')} value={reason} onChange={(e) => setReason(e.target.value)} />
                  <Button
                    size="sm"
                    disabled={!reason.trim()}
                    title={reason.trim() ? undefined : 'Say why first. The reason is kept in the audit log.'}
                    onClick={() => {
                      onUpdate({ tax_override_code: pendingCode, tax_override_reason: reason.trim() })
                      setPendingCode(null)
                      setReason('')
                    }}
                  >
                    Use {pendingCode}
                  </Button>
                  {!reason.trim() && <span className="text-text-tertiary">Say why first. The reason is kept in the audit log.</span>}
                </span>
              ) : (
                <span>
                  This line uses {line.tax_override_code}: {line.tax_override_reason}
                </span>
              )}
            </div>
          </td>
        </tr>
      )}
    </>
  )
}

function Totals({ quote }: { quote: QuoteDetail }) {
  const t = quote.totals
  const money = (v: string | null | undefined) => formatMoney(v, quote.currency)
  if (!t) return <p className="text-sm text-text-secondary">The totals appear once every line can be priced.</p>
  return (
    <section aria-label="Totals" className="ml-auto max-w-sm space-y-1 text-sm" data-testid="quote-totals">
      <Row label="Sum of positions" value={money(t.sum_positions)} />
      {t.adjustments?.map((a) => <Row key={a.label} label={a.label} value={money(a.amount)} />)}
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
              {when(d.at)} · version {d.version} · {d.method === 'marked_sent' ? 'marked as sent' : d.method === 'downloaded' ? 'downloaded' : d.method}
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
