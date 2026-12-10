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
import { EMAIL_ACCEPTED_NOTE, quoteApi, type EmailDraft, type EmailOut, type QuoteDetail } from './quote-api'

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
      aria-label={`${label} addresses`}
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
            aria-label={`Remove ${address}`}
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

function when(iso: string): string {
  return new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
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
  toHint = "The contact's address is already here. Type another and press Enter to add it; click × to remove one.",
  description,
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
}) {
  const [draft, setDraft] = React.useState<EmailDraft | null>(null)
  const [to, setTo] = React.useState<string[]>([])
  const [toText, setToText] = React.useState('')
  const [cc, setCc] = React.useState<string[]>([])
  const [ccText, setCcText] = React.useState('')
  const [subject, setSubject] = React.useState('')
  const [body, setBody] = React.useState('')
  const [copy, setCopy] = React.useState(false)
  const [again, setAgain] = React.useState(false)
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
      setError(errorText(e, 'The PDF could not be downloaded. Try again in a minute.'))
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
      else setError('The PDF is not loaded yet. Wait a moment, or use Download.')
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
      .catch((e) => live && setError(errorText(e, 'The email could not be prepared. Close this and try again.')))
    return () => {
      live = false
    }
  }, [open, quote.id, emailApi])

  // What is still typed counts as well as the bubbles.
  const recipients = [...to, ...parseAddresses(toText)]
  const copies = [...cc, ...parseAddresses(ccText)]
  const earlier = draft?.earlier ?? []
  const why = !draft
    ? error
      ? 'The email could not be prepared.'
      : 'Loading the email…'
    : recipients.length === 0
      ? 'Add at least one address in To.'
      : !subject.trim()
        ? 'Add a subject.'
        : !body.trim()
          ? 'Write a short message.'
          : earlier.length > 0 && !again
            ? `This ${noun} was already emailed. Tick “Send again” to send it once more.`
            : null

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
      })
      onOpenChange(false)
      onQueued(queued)
    } catch (e) {
      setError(errorText(e, 'The email was not queued. Nothing was sent; try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      wide="xl"
      title={`Review and send ${noun} ${quote.number ?? ''}`.trim()}
      description={
        description ??
        `This is the stored PDF of the ${noun}, exactly as it was finalized, and it goes with the message. Download or print it, or check the message and send it. Closing this window sends nothing.`
      }
      extraActions={
        <>
          <Button size="sm" variant="secondary" onClick={() => void download()} data-testid="review-download">
            <Download className="h-3.5 w-3.5" /> Download
          </Button>
          <Button size="sm" variant="secondary" onClick={print} data-testid="review-print">
            <Printer className="h-3.5 w-3.5" /> Print
          </Button>
        </>
      }
      action="Send"
      busyLabel="Queueing…"
      why={why}
      onConfirm={() => void send()}
      error={error}
      busy={busy}
    >
      <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <div className="min-w-0" data-testid="review-pdf">
          {pdfUrl ? (
            <iframe ref={frame} title={`${noun} PDF`} src={pdfUrl} className="h-[60vh] w-full rounded border border-border bg-bg-secondary" />
          ) : (
            <p className="flex h-40 items-center justify-center rounded border border-dashed border-border px-3 text-center text-xs text-text-tertiary">
              {pdfMissing ? 'The PDF could not be shown here. Download still works.' : 'Loading the PDF…'}
            </p>
          )}
        </div>
        <div className="min-w-0 space-y-3">
        {draft?.warnings.map((w) => (
          <p key={w} className="rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1 text-xs text-text-primary" data-testid="email-warning">
            {w}
          </p>
        ))}
        <Field label="To" hint={toHint}>
          <AddressChips label="To" value={to} onChange={setTo} text={toText} onText={setToText} />
        </Field>
        {addable.length > 0 && (
          <div className="flex flex-wrap gap-1.5" data-testid="email-suggestions">
            {addAll && addable.length > 1 && (
              <button
                type="button"
                className="rounded border border-accent px-1.5 py-0.5 text-xs text-accent hover:bg-bg-hover"
                onClick={() => setTo((t) => [...t, ...addable.map((s) => s.address)])}
              >
                Add all {addable.length}
              </button>
            )}
            {addable.map((s) => (
              <button
                key={s.address}
                type="button"
                className="rounded border border-border px-1.5 py-0.5 text-xs text-accent hover:bg-bg-hover"
                onClick={() => setTo((t) => [...t, s.address])}
              >
                Add {s.address} <span className="text-text-tertiary">({s.label})</span>
              </button>
            ))}
          </div>
        )}
        {withCc && (
          <Field label="Cc">
            <AddressChips label="Cc" value={cc} onChange={setCc} text={ccText} onText={setCcText} />
          </Field>
        )}
        <Field label="Email subject">
          <input aria-label="Email subject" className={fieldClass} value={subject} onChange={(e) => setSubject(e.target.value)} />
        </Field>
        <Field label="Message">
          {/* Tall from the start (about ten lines) and growing with the text; `cn` so the field's own h-8 does not win. */}
          <AutoGrowTextarea aria-label="Email message" className={cn(fieldClass, 'h-auto min-h-[15rem] resize-y py-2 leading-relaxed')} value={body} onChange={(e) => setBody(e.target.value)} />
        </Field>
        {draft && (
          <p className="text-xs text-text-secondary" data-testid="email-attachment">
            Attached: <span className="font-mono text-text-primary">{draft.attachment_name}</span> · {size(draft.attachment_bytes)}
            <br />
            Sent as {draft.from_name}; replies go to {draft.reply_to}.
          </p>
        )}
        <label className="flex items-center gap-1.5 text-xs text-text-primary">
          <input type="checkbox" aria-label="Send me a copy" checked={copy} onChange={(e) => setCopy(e.target.checked)} />
          Send me a copy{draft ? ` (${draft.reply_to})` : ''}
        </label>
        {earlier.length > 0 && (
          <div className="rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary" data-testid="email-earlier">
            {earlier.map((e) => (
              <p key={e.at}>
                Already emailed to {e.to.join(', ')} on {when(e.at)}
                {e.user_name ? ` by ${e.user_name}` : ''}.
              </p>
            ))}
            <label className="mt-1 flex items-center gap-1.5">
              <input type="checkbox" aria-label="Send again" checked={again} onChange={(e) => setAgain(e.target.checked)} />
              Send again
            </label>
          </div>
        )}
        </div>
      </div>
    </ActionDialog>
  )
}

const STATUS_TEXT: Record<EmailOut['status'], string> = {
  queued: 'Waiting to send…',
  sent: 'Accepted by the mail server',
  failed: 'Not sent',
}

/** The document's emails, newest first, and what became of each. */
export function EmailsPanel({ quote }: { quote: Pick<QuoteDetail, 'emails'> }) {
  if (quote.emails.length === 0) return null
  const stuck = quote.emails.some((e) => e.status === 'queued' && Date.now() - new Date(e.at).getTime() > 2 * 60 * 1000)
  return (
    <section className="mt-4 rounded border border-border p-3" aria-label="Emails" data-testid="quote-emails">
      <h2 className="text-sm font-medium text-text-primary">Emails</h2>
      <table className="mt-2 w-full text-xs">
        <thead className="text-left text-text-tertiary">
          <tr>
            <th className="pr-3 font-normal">When</th>
            <th className="pr-3 font-normal">By</th>
            <th className="pr-3 font-normal">To</th>
            <th className="font-normal">Status</th>
          </tr>
        </thead>
        <tbody>
          {quote.emails.map((e) => (
            <tr key={e.id} className="align-top" data-testid="email-row">
              <td className="pr-3 py-0.5 text-text-secondary">{when(e.at)}</td>
              <td className="pr-3 py-0.5 text-text-secondary">{e.user_name ?? '—'}</td>
              <td className="pr-3 py-0.5 text-text-primary">{e.to ?? '—'}</td>
              <td className={e.status === 'failed' ? 'py-0.5 text-status-error' : 'py-0.5 text-text-primary'}>
                {STATUS_TEXT[e.status]}
                {e.status === 'failed' && e.detail ? `: ${e.detail}` : ''}
                {e.status === 'queued' && e.attempts > 1 ? ` (attempt ${e.attempts})` : ''}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {stuck && (
        <p className="mt-2 text-xs text-status-warning" data-testid="email-stuck">
          This email has been waiting for a while. If it stays, ask your administrator whether the mail worker is running.
        </p>
      )}
      <p className="mt-2 text-xs text-text-tertiary">{EMAIL_ACCEPTED_NOTE}</p>
    </section>
  )
}
