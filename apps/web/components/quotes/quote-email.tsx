'use client'

import * as React from 'react'
import { Field, fieldClass } from '@/components/design/fields'
import { AutoGrowTextarea } from '@/components/ui/auto-grow-textarea'
import { cn } from '@/lib/utils'
import { errorText } from '@/components/design/design-api'
import { Download, Printer } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { saveBlob } from '@/lib/save-file'
import { ActionDialog } from './quote-dialogs'
import { quoteApi, useQuoteWords, type EmailDraft, type EmailOut, type QuoteDetail } from './quote-api'
import { useT, useIntlLocale } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

/** What the window needs of a document: which one it is and what to call it. A quote, an invoice or a call sheet's revision. */
export type Sendable = { id: string; number?: string | null }

/** "a@x.example, b@y.example; c@z.example" → three addresses. */
export function parseAddresses(text: string): string[] {
  return text
    .split(/[,;\n]/)
    .map((a) => a.trim())
    .filter(Boolean)
}

/** How long a finished-looking address may sit in the box before it becomes a bubble by itself (Mathias, 2026-12-10). */
export const ADDRESS_IDLE_MS = 5000
const LOOKS_LIKE_AN_ADDRESS = /^[^\s@,;]+@[^\s@,;]+\.[^\s@,;]{2,}$/

/**
 * Addresses as removable bubbles (Mathias, 2026-12-09): each address that is
 * written, or preselected from the point of contact, is a bubble with a cross.
 * Typing, then Enter, a comma, a semicolon or leaving the box makes the typed
 * text a bubble, and so does five seconds of leaving a finished address alone. Whatever is still typed when "Send" is pressed counts too
 * (`text`), so nothing typed is ever dropped silently.
 */
export function AddressChips({
  label,
  value,
  onChange,
  text,
  onText,
}: {
  label: string
  value: string[]
  onChange: (next: string[]) => void
  text: string
  onText: (next: string) => void
}) {
  const t = useT()
  const commit = (raw: string) => {
    const parts = parseAddresses(raw)
    if (parts.length === 0) return onText('')
    const known = new Set(value.map((a) => a.toLowerCase()))
    const added = parts.filter((a, i) => !known.has(a.toLowerCase()) && parts.findIndex((b) => b.toLowerCase() === a.toLowerCase()) === i)
    if (added.length > 0) onChange([...value, ...added])
    onText('')
  }
  // A finished-looking address left alone becomes a bubble by itself. A half-typed one
  // ("anna@") is left alone, so nobody has the text under their fingers cleared.
  React.useEffect(() => {
    const parts = parseAddresses(text)
    if (parts.length === 0 || !parts.every((p) => LOOKS_LIKE_AN_ADDRESS.test(p))) return
    const timer = setTimeout(() => commit(text), ADDRESS_IDLE_MS)
    return () => clearTimeout(timer)
    // `commit` is rebuilt every render from `value`; the timer restarts whenever either changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, value])
  return (
    <div
      role="group"
      aria-label={t('qe.addressesLabel', { label })}
      className="flex min-h-9 flex-wrap items-center gap-1 rounded border border-border bg-bg-primary px-1.5 py-1"
    >
      {value.map((address) => (
        <span
          key={address}
          data-testid="address-bubble"
          className="inline-flex items-center gap-1 rounded-full border border-border bg-bg-secondary py-0.5 pl-2 pr-1 text-xs text-text-primary"
        >
          {address}
          <button
            type="button"
            aria-label={t('qe.removeAddress', { address })}
            className="rounded-full px-1 text-text-tertiary hover:bg-bg-hover hover:text-text-primary"
            onClick={() => onChange(value.filter((a) => a !== address))}
          >
            ×
          </button>
        </span>
      ))}
      <input
        aria-label={label}
        className="min-w-[10rem] flex-1 bg-transparent px-1 text-sm text-text-primary outline-none"
        value={text}
        placeholder={value.length === 0 ? 'name@example.com' : ''}
        onChange={(e) => {
          const next = e.target.value
          if (/[,;\n]$/.test(next)) commit(next)
          else onText(next)
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault()
            commit(text)
          }
        }}
        onBlur={() => commit(text)}
      />
    </div>
  )
}

function size(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`
}

function when(iso: string, locale: string): string {
  return new Date(iso).toLocaleString(locale, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/** The two calls a document type answers to be emailed: the quote's, an invoice's and a credit note's. */
export type EmailApi<T extends Sendable> = {
  emailDraft: (id: string) => Promise<EmailDraft>
  sendEmail: (id: string, body: SendEmailBody) => Promise<T>
  /** The stored PDF to download (logged) and the same file to look at (not logged). */
  pdf: (id: string) => Promise<Blob>
  viewPdf: (id: string) => Promise<Blob>
}
type SendEmailBody = Parameters<typeof quoteApi.sendEmail>[1]

/**
 * The review-and-send window (Q3, I2, W8): the stored PDF on one side, the
 * email on the other, and Download, Print and Send at the bottom. It opens
 * right after finalizing and from "Review and send…" on a finalized document.
 * Closing it sends nothing.
 *
 * Send a finalized quote, invoice or credit note by email.
 *
 * The server fills the subject and the text from the company's wording; what
 * is sent is exactly what this box shows when "Send" is pressed. The PDF that
 * goes with it is the one stored at finalize — this screen only names it.
 * Sending is queued: the dialog closes on "queued", and the quote's Emails
 * list says what became of it.
 */
export function EmailComposer<T extends Sendable = QuoteDetail>({
  quote,
  open,
  onOpenChange,
  onQueued,
  noun = 'quote',
  emailApi = quoteApi as unknown as EmailApi<T>,
  withCc = true,
  addAll = false,
  toHint,
  description,
  extra,
  extraWhy,
}: {
  quote: T
  open: boolean
  onOpenChange: (open: boolean) => void
  onQueued: (quote: T) => void
  /** What the document is called in the dialog: "quote", "invoice" or "credit note". */
  noun?: string
  emailApi?: EmailApi<T>
  /** A call sheet goes to each address on its own, so it has no Cc. */
  withCc?: boolean
  /** Offer one button that adds every suggested address (a crew). */
  addAll?: boolean
  toHint?: string
  /** What the window says under its title; the default describes a finalized document. */
  description?: string
  /** Fields of the caller's own, above the message's attachment line. */
  extra?: React.ReactNode
  /** Why the caller's own fields stop the send, if they do (17c). */
  extraWhy?: string | null
}) {
  const t = useT()
  const intl = useIntlLocale()
  const nounLabel = ['quote', 'invoice', 'credit note', 'call sheet', 'reminder', 'purchase order', 'order confirmation', 'delivery note', 'equipment list', 'letter', 'document'].includes(noun)
    ? t(`qe.noun.${noun.replace(' ', '_')}` as MessageKey)
    : noun
  const hint = toHint ?? t('qe.toHint')
  const [draft, setDraft] = React.useState<EmailDraft | null>(null)
  const [to, setTo] = React.useState<string[]>([])
  const [toText, setToText] = React.useState('')
  const [cc, setCc] = React.useState<string[]>([])
  const [ccText, setCcText] = React.useState('')
  const [subject, setSubject] = React.useState('')
  const [body, setBody] = React.useState('')
  const [copy, setCopy] = React.useState(false)
  const [again, setAgain] = React.useState(false)
  const [largeOk, setLargeOk] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [pdfUrl, setPdfUrl] = React.useState<string | null>(null)
  const [pdfMissing, setPdfMissing] = React.useState(false)
  const frame = React.useRef<HTMLIFrameElement>(null)

  // The stored file, fetched to look at. Looking is not a download and is not logged as one.
  React.useEffect(() => {
    if (!open) return
    let live = true
    let url: string | null = null
    setPdfMissing(false)
    Promise.resolve(emailApi.viewPdf(quote.id))
      .then((blob) => {
        if (!live) return
        if (!(blob instanceof Blob) || typeof URL.createObjectURL !== 'function') return setPdfMissing(true)
        url = URL.createObjectURL(blob)
        setPdfUrl(url)
      })
      .catch(() => live && setPdfMissing(true))
    return () => {
      live = false
      if (url && typeof URL.revokeObjectURL === 'function') URL.revokeObjectURL(url)
      setPdfUrl(null)
    }
  }, [open, quote.id, emailApi])

  const download = async () => {
    setError(null)
    try {
      saveBlob(await emailApi.pdf(quote.id), draft?.attachment_name ?? `${quote.number ?? noun}.pdf`)
    } catch (e) {
      setError(errorText(e, t('qe.pdfDownloadFailed')))
    }
  }

  // Print the file that is on screen; where the browser will not print a framed PDF, open it in a tab to print from there.
  const print = () => {
    try {
      const win = frame.current?.contentWindow
      if (!win) throw new Error('no frame')
      win.focus()
      win.print()
    } catch {
      if (pdfUrl) window.open(pdfUrl, '_blank')
      else setError(t('qe.pdfNotLoaded'))
    }
  }

  React.useEffect(() => {
    if (!open) return
    let live = true
    setError(null)
    emailApi
      .emailDraft(quote.id)
      .then((d) => {
        if (!live) return
        setDraft(d)
        setTo(d.to)
        setSubject(d.subject)
        setBody(d.body)
      })
      .catch((e) => live && setError(errorText(e, t('qe.prepareFailed'))))
    return () => {
      live = false
    }
  }, [open, quote.id, emailApi, t])

  // What is still typed counts as well as the bubbles.
  const recipients = [...to, ...parseAddresses(toText)]
  const copies = [...cc, ...parseAddresses(ccText)]
  const earlier = draft?.earlier ?? []
  const why = !draft
    ? error
      ? t('qe.whyPrepare')
      : t('qe.whyLoading')
    : recipients.length === 0
      ? t('qe.whyTo')
      : !subject.trim()
        ? t('qe.whySubject')
        : !body.trim()
          ? t('qe.whyBody')
          : earlier.length > 0 && !again
            ? t('qe.whyAgain', { noun: nounLabel })
            : draft.needs_approval && !largeOk
              ? t('qe.whyLarge', { size: size(draft.attachment_bytes) })
              : (extraWhy ?? null)

  const addable = (draft?.suggestions ?? []).filter((s) => !recipients.some((r) => r.toLowerCase() === s.address.toLowerCase()))

  const send = async () => {
    setBusy(true)
    setError(null)
    try {
      const queued = await emailApi.sendEmail(quote.id, {
        to: recipients,
        cc: copies,
        subject: subject.trim(),
        body: body.trim(),
        copy_to_me: copy,
        send_again: again,
        // Only a stored document of 15 to 20 MB asks for it; the server ignores the flag for everything else.
        confirm_large: !!draft?.needs_approval && largeOk,
      })
      onOpenChange(false)
      onQueued(queued)
    } catch (e) {
      setError(errorText(e, t('qe.sendFailed')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      wide="xl"
      title={t('qe.title', { noun: nounLabel, number: quote.number ?? '' }).trim()}
      description={
        description ??
        t('qe.description', { noun: nounLabel })
      }
      extraActions={
        <>
          <Button size="sm" variant="secondary" onClick={() => void download()} data-testid="review-download">
            <Download className="h-3.5 w-3.5" /> {t('qe.download')}
          </Button>
          <Button size="sm" variant="secondary" onClick={print} data-testid="review-print">
            <Printer className="h-3.5 w-3.5" /> {t('qe.print')}
          </Button>
        </>
      }
      action={t('qe.send')}
      busyLabel={t('qe.queueing')}
      why={why}
      onConfirm={() => void send()}
      error={error}
      busy={busy}
    >
      <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <div className="min-w-0" data-testid="review-pdf">
          {pdfUrl ? (
            <iframe data-document ref={frame} title={t('qe.pdfFrame', { noun: nounLabel })} src={pdfUrl} className="h-[60vh] w-full rounded border border-border bg-bg-secondary" />
          ) : (
            <p className="flex h-40 items-center justify-center rounded border border-dashed border-border px-3 text-center text-xs text-text-tertiary">
              {pdfMissing ? t('qe.pdfMissing') : t('qe.pdfLoading')}
            </p>
          )}
        </div>
        <div className="min-w-0 space-y-3">
        {draft?.warnings.map((w) => (
          <p key={w} className="rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1 text-xs text-text-primary" data-testid="email-warning">
            {w}
          </p>
        ))}
        <Field label={t('qe.to')} hint={hint}>
          <AddressChips label={t('qe.to')} value={to} onChange={setTo} text={toText} onText={setToText} />
        </Field>
        {addable.length > 0 && (
          <div className="flex flex-wrap gap-1.5" data-testid="email-suggestions">
            {addAll && addable.length > 1 && (
              <button
                type="button"
                className="rounded border border-accent px-1.5 py-0.5 text-xs text-accent hover:bg-bg-hover"
                onClick={() => setTo((cur) => [...cur, ...addable.map((s) => s.address)])}
              >
                {t('qe.addAll', { count: addable.length })}
              </button>
            )}
            {addable.map((s) => (
              <button
                key={s.address}
                type="button"
                className="rounded border border-border px-1.5 py-0.5 text-xs text-accent hover:bg-bg-hover"
                onClick={() => setTo((cur) => [...cur, s.address])}
              >
                {t('qe.addOne', { address: s.address })} <span className="text-text-tertiary">({s.label})</span>
              </button>
            ))}
          </div>
        )}
        {withCc && (
          <Field label={t('qe.cc')}>
            <AddressChips label={t('qe.cc')} value={cc} onChange={setCc} text={ccText} onText={setCcText} />
          </Field>
        )}
        <Field label={t('qe.subject')}>
          <input aria-label={t('qe.subject')} className={fieldClass} value={subject} onChange={(e) => setSubject(e.target.value)} />
        </Field>
        <Field label={t('qe.message')}>
          {/* Tall from the start (about ten lines) and growing with the text; `cn` so the field's own h-8 does not win. */}
          <AutoGrowTextarea aria-label={t('qe.messageLabel')} className={cn(fieldClass, 'h-auto min-h-[15rem] resize-y py-2 leading-relaxed')} value={body} onChange={(e) => setBody(e.target.value)} />
        </Field>
        {extra}
        {draft && (
          <p className="text-xs text-text-secondary" data-testid="email-attachment">
            {t('qe.attached')}<span className="font-mono text-text-primary">{draft.attachment_name}</span> · {size(draft.attachment_bytes)}
            <br />
            {t('qe.sentAs', { name: draft.from_name, replyTo: draft.reply_to })}
          </p>
        )}
        {draft?.needs_approval && (
          <div className="rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary" data-testid="email-large">
            <p>{t('qe.largeText', { size: size(draft.attachment_bytes) })}</p>
            <label className="mt-1 flex items-center gap-1.5">
              <input type="checkbox" aria-label={t('qe.largeConfirm')} checked={largeOk} onChange={(e) => setLargeOk(e.target.checked)} />
              {t('qe.largeConfirm')}
            </label>
          </div>
        )}
        <label className="flex items-center gap-1.5 text-xs text-text-primary">
          <input type="checkbox" aria-label={t('qe.copyMe')} checked={copy} onChange={(e) => setCopy(e.target.checked)} />
          {draft ? t('qe.copyMeAddr', { address: draft.reply_to }) : t('qe.copyMe')}
        </label>
        {earlier.length > 0 && (
          <div className="rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary" data-testid="email-earlier">
            {earlier.map((e) => (
              <p key={e.at}>
                {t('qe.already', { to: e.to.join(', '), when: when(e.at, intl) })}
                {e.user_name ? t('qe.alreadyBy', { user: e.user_name }) : ''}.
              </p>
            ))}
            <label className="mt-1 flex items-center gap-1.5">
              <input type="checkbox" aria-label={t('qe.sendAgain')} checked={again} onChange={(e) => setAgain(e.target.checked)} />
              {t('qe.sendAgain')}
            </label>
          </div>
        )}
        </div>
      </div>
    </ActionDialog>
  )
}

const STATUS_KEY: Record<EmailOut['status'], MessageKey> = {
  queued: 'qe.stQueued',
  sent: 'qe.stSent',
  failed: 'qe.stFailed',
}

/** The document's emails, newest first, and what became of each. */
export function EmailsPanel({ quote }: { quote: Pick<QuoteDetail, 'emails'> }) {
  const t = useT()
  const words = useQuoteWords()
  const intl = useIntlLocale()
  if (quote.emails.length === 0) return null
  const stuck = quote.emails.some((e) => e.status === 'queued' && Date.now() - new Date(e.at).getTime() > 2 * 60 * 1000)
  return (
    <section className="mt-4 rounded border border-border p-3" aria-label={t('qe.panel')} data-testid="quote-emails">
      <h2 className="text-sm font-medium text-text-primary">{t('qe.panel')}</h2>
      <table className="mt-2 w-full text-xs">
        <thead className="text-left text-text-tertiary">
          <tr>
            <th className="pr-3 font-normal">{t('qe.colWhen')}</th>
            <th className="pr-3 font-normal">{t('qe.colBy')}</th>
            <th className="pr-3 font-normal">{t('qe.colTo')}</th>
            <th className="font-normal">{t('docs.colStatus')}</th>
          </tr>
        </thead>
        <tbody>
          {quote.emails.map((e) => (
            <tr key={e.id} className="align-top" data-testid="email-row">
              <td className="pr-3 py-0.5 text-text-secondary">{when(e.at, intl)}</td>
              <td className="pr-3 py-0.5 text-text-secondary">{e.user_name ?? '—'}</td>
              <td className="pr-3 py-0.5 text-text-primary">{e.to ?? '—'}</td>
              <td className={e.status === 'failed' ? 'py-0.5 text-status-error' : 'py-0.5 text-text-primary'}>
                {t(STATUS_KEY[e.status])}
                {e.status === 'failed' && e.detail ? `: ${e.detail}` : ''}
                {e.status === 'queued' && e.attempts > 1 ? t('qe.attempt', { n: e.attempts }) : ''}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {stuck && (
        <p className="mt-2 text-xs text-status-warning" data-testid="email-stuck">
          {t('qe.stuck')}
        </p>
      )}
      <p className="mt-2 text-xs text-text-tertiary">{words.emailAcceptedNote}</p>
    </section>
  )
}
