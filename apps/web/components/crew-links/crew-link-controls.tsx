'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'
import { Field, fieldClass } from '@/components/design/fields'
import { AutoGrowTextarea } from '@/components/ui/auto-grow-textarea'
import { ActionDialog } from '@/components/quotes/quote-dialogs'
import { AddressChips, parseAddresses } from '@/components/quotes/quote-email'
import { useLocale, useT } from '@/components/shared/i18n-provider'
import { LOCALE_NAMES } from '@/lib/i18n'
import type { AskCompose, CrewAssignment, CrewLinkChip, CrewLinkInfo } from '@/types'
import { chipParts, type ChipTone } from './crew-link-chip'
import { copyText } from './copy-text'
import { outcomeFor, type Outcome } from './outcome'

const TONE: Record<ChipTone, string> = {
  neutral: 'bg-bg-tertiary text-text-secondary',
  good: 'bg-status-success/15 text-status-success',
  warn: 'bg-status-warning/15 text-status-warning',
  muted: 'bg-bg-tertiary text-text-tertiary',
}

const SMALL_BUTTON =
  'inline-flex min-h-9 items-center rounded-md border border-border px-2.5 text-xs text-text-primary hover:bg-bg-hover ' +
  'focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50'

function problem(error: unknown, fallback: string): string {
  return error instanceof ApiError && error.detail ? error.detail : fallback
}

/** What came of the link, as chips: the main state first. */
export function CrewLinkChips({ chip }: { chip: CrewLinkChip | null }) {
  const t = useT()
  const locale = useLocale()
  return (
    <span className="inline-flex flex-wrap items-center gap-1" data-testid="crew-link-chips">
      {chipParts(chip, t, locale).map((part) => (
        <span key={part.text} data-testid="crew-link-chip" data-tone={part.tone} className={cn('rounded px-1.5 py-0.5 text-2xs', TONE[part.tone])}>
          {part.text}
        </span>
      ))}
    </span>
  )
}

const DIALOG_WORDS = {
  ask: { title: 'cl.dialog.title', description: 'cl.dialog.description' },
  remind: { title: 'cl.dialog.remindTitle', description: 'cl.dialog.description' },
  booked: { title: 'cl.dialog.bookedTitle', description: 'cl.dialog.bookedDescription' },
  filled: { title: 'cl.dialog.filledTitle', description: 'cl.dialog.filledDescription' },
} as const

/**
 * The review window for one email to one person (CL1): asking them, reminding
 * them, or telling them the outcome. The producer sees and may edit everything
 * that will be sent and nothing leaves until Send is pressed. In the two that
 * ask for an answer the link must stay in the text.
 */
export function AskDialog({
  open,
  onOpenChange,
  projectId,
  assignment,
  kind,
  onQueued,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  projectId: string
  assignment: CrewAssignment
  kind: 'ask' | 'remind' | Outcome
  onQueued: () => void | Promise<void>
}) {
  const t = useT()
  const name = assignment.party_name
  const [draft, setDraft] = React.useState<AskCompose | null>(null)
  const [to, setTo] = React.useState<string[]>([])
  const [toText, setToText] = React.useState('')
  const [subject, setSubject] = React.useState('')
  const [body, setBody] = React.useState('')
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const base = `/projects/${projectId}/crew/${assignment.id}`

  React.useEffect(() => {
    if (!open) return
    let live = true
    setDraft(null)
    setError(null)
    api
      .post<AskCompose>(`${base}/ask/compose?kind=${kind}`, {})
      .then((d) => {
        if (!live) return
        setDraft(d)
        setTo(d.to)
        setSubject(d.subject)
        setBody(d.body)
      })
      .catch((e) => live && setError(problem(e, t('cl.dialog.prepareFailed'))))
    return () => {
      live = false
    }
  }, [open, base, kind, t])

  const asking = kind === 'ask' || kind === 'remind'
  const recipients = [...to, ...parseAddresses(toText)]
  const why = !draft
    ? error
      ? t('cl.dialog.prepareFailed')
      : t('cl.dialog.whyLoading')
    : recipients.length === 0
      ? t('cl.dialog.whyTo')
      : !subject.trim()
        ? t('cl.dialog.whySubject')
        : !body.trim()
          ? t('cl.dialog.whyBody')
          : asking && !body.includes(draft.link)
            ? t('cl.dialog.whyLink')
            : null
  const addable = (draft?.suggestions ?? []).filter((s) => !recipients.some((r) => r.toLowerCase() === s.address.toLowerCase()))

  const send = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.post(`${base}/ask`, { to: recipients, subject: subject.trim(), body: body.trim(), kind })
      onOpenChange(false)
      await onQueued()
    } catch (e) {
      setError(problem(e, t('cl.dialog.sendFailed')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      wide
      title={t(DIALOG_WORDS[kind].title, { name })}
      description={t(DIALOG_WORDS[kind].description, { name })}
      action={t('cl.dialog.send')}
      busyLabel={t('cl.dialog.sending')}
      why={why}
      onConfirm={() => void send()}
      error={error}
      busy={busy}
      extraActions={draft && asking ? <CopyButtons projectId={projectId} assignment={assignment} compact /> : undefined}
    >
      <div className="space-y-3">
        {draft?.warnings.map((w) => (
          <p key={w} className="rounded border border-status-warning/40 bg-status-warning/10 px-2 py-1 text-xs text-text-primary" data-testid="ask-warning">
            {w}
          </p>
        ))}
        {draft && draft.suggestions.length === 0 && recipients.length === 0 && (
          <p className="text-xs text-text-secondary">{t('cl.dialog.noAddress', { name })}</p>
        )}
        <Field label={t('cl.dialog.to')}>
          <AddressChips label={t('cl.dialog.to')} value={to} onChange={setTo} text={toText} onText={setToText} />
        </Field>
        {addable.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {addable.map((s) => (
              <button
                key={s.address}
                type="button"
                className="min-h-9 rounded border border-border px-2 text-xs text-accent hover:bg-bg-hover"
                onClick={() => setTo((cur) => [...cur, s.address])}
              >
                {s.address} {s.label && <span className="text-text-tertiary">({s.label})</span>}
              </button>
            ))}
          </div>
        )}
        <Field label={t('cl.dialog.subject')}>
          <input aria-label={t('cl.dialog.subject')} className={fieldClass} value={subject} onChange={(e) => setSubject(e.target.value)} />
        </Field>
        <Field label={t('cl.dialog.message')} hint={asking ? t('cl.dialog.linkKept') : undefined}>
          <AutoGrowTextarea
            aria-label={t('cl.dialog.message')}
            className={cn(fieldClass, 'h-auto min-h-[12rem] resize-y py-2 leading-relaxed')}
            value={body}
            onChange={(e) => setBody(e.target.value)}
          />
        </Field>
        {draft && <p className="text-xs text-text-tertiary">{t('cl.dialog.language', { language: LOCALE_NAMES[draft.language] })}</p>}
      </div>
    </ActionDialog>
  )
}

/**
 * Copy link and Copy message: for sending it yourself, by whatever channel.
 * FilmBill cannot see that it arrived, so the history is told it was copied.
 * When the browser will not copy, the text is shown to copy by hand.
 */
export function CopyButtons({
  projectId,
  assignment,
  compact = false,
  onDone,
}: {
  projectId: string
  assignment: CrewAssignment
  compact?: boolean
  onDone?: () => void | Promise<void>
}) {
  const t = useT()
  const [note, setNote] = React.useState<string | null>(null)
  const [manual, setManual] = React.useState<string | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const base = `/projects/${projectId}/crew/${assignment.id}`

  const copy = async (what: 'link' | 'message') => {
    setBusy(true)
    setError(null)
    setNote(null)
    setManual(null)
    try {
      const info = await api.post<CrewLinkInfo>(`${base}/link`, {})
      const text = what === 'link' ? info.url : info.message
      const ok = await copyText(text)
      if (ok) {
        setNote(t('cl.copied'))
        await api.post(`${base}/link/copied`, { what })
        await onDone?.()
      } else {
        setManual(text)
        setNote(t('cl.copyFailedHere'))
      }
    } catch (e) {
      setError(problem(e, t('cl.linkFailed', { name: assignment.party_name })))
    } finally {
      setBusy(false)
    }
  }

  return (
    <span className={cn('inline-flex flex-wrap items-center gap-1', compact ? '' : 'w-full')}>
      <button type="button" data-testid="crew-link-copy" className={SMALL_BUTTON} disabled={busy} onClick={() => void copy('link')}>
        {t('cl.copyLink')}
      </button>
      <button type="button" data-testid="crew-link-copy-message" className={SMALL_BUTTON} disabled={busy} onClick={() => void copy('message')}>
        {t('cl.copyMessage')}
      </button>
      {error && (
        <span role="alert" className="basis-full text-xs text-status-error">
          {error}
        </span>
      )}
      {note && (
        <span role="status" className="basis-full text-xs text-text-secondary">
          {note}
        </span>
      )}
      {manual && (
        <AutoGrowTextarea
          readOnly
          aria-label={t('cl.group', { name: assignment.party_name })}
          className={cn(fieldClass, 'h-auto basis-full resize-y py-2 text-xs')}
          value={manual}
          onFocus={(e) => e.currentTarget.select()}
        />
      )}
    </span>
  )
}

/** Below a person's row: how it stands with their link, and what the producer can do about it. */
export function CrewLinkBar({
  projectId,
  assignment,
  chip,
  canEdit,
  onChanged,
}: {
  projectId: string
  assignment: CrewAssignment
  chip: CrewLinkChip | null
  canEdit: boolean
  onChanged: () => void | Promise<void>
}) {
  const t = useT()
  const [dialog, setDialog] = React.useState<'ask' | 'remind' | Outcome | null>(null)
  const [confirming, setConfirming] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [note, setNote] = React.useState<string | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const asked = Boolean(chip?.asked_at)
  const answered = Boolean(chip?.answer)
  // A yes for a job that has changed since is open again.
  const remindable = asked && (!answered || Boolean(chip?.changed)) && !chip?.expired
  const outcome = outcomeFor(assignment, chip)

  const newLink = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.post(`/projects/${projectId}/crew/${assignment.id}/link/rotate`, {})
      setConfirming(false)
      setNote(t('cl.newLinkDone'))
      await onChanged()
    } catch (e) {
      setError(problem(e, t('cl.linkFailed', { name: assignment.party_name })))
    } finally {
      setBusy(false)
    }
  }

  const setUpdates = async (on: boolean) => {
    setBusy(true)
    setError(null)
    try {
      await api.post(`/projects/${projectId}/crew/${assignment.id}/link/updates`, { on })
      await onChanged()
    } catch (e) {
      setError(problem(e, t('cl.updates.failed', { name: assignment.party_name })))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div role="group" aria-label={t('cl.group', { name: assignment.party_name })} data-testid="crew-link-bar" className="mt-1.5 flex flex-wrap items-center gap-1.5">
      <CrewLinkChips chip={chip} />
      {canEdit && (
        <>
          <button type="button" data-testid="crew-link-ask" className={SMALL_BUTTON} onClick={() => setDialog('ask')}>
            {t('cl.ask')}
          </button>
          {remindable && (
            <button type="button" data-testid="crew-link-remind" className={SMALL_BUTTON} onClick={() => setDialog('remind')}>
              {t('cl.remind')}
            </button>
          )}
          {outcome && (
            <button type="button" data-testid={`crew-link-tell-${outcome}`} className={SMALL_BUTTON} onClick={() => setDialog(outcome)}>
              {t(outcome === 'booked' ? 'cl.tellBooked' : 'cl.tellFilled')}
            </button>
          )}
          <CopyButtons projectId={projectId} assignment={assignment} compact onDone={onChanged} />
          {chip?.has_link && chip.status === 'booked' && (
            <button type="button" data-testid="crew-link-updates" className={SMALL_BUTTON} disabled={busy} onClick={() => void setUpdates(!chip.updates_on)}>
              {chip.updates_on ? t('cl.updates.turnOff') : t('cl.updates.turnOn')}
            </button>
          )}
          {chip?.has_link && (
            <button type="button" data-testid="crew-link-new" className={SMALL_BUTTON} disabled={busy} onClick={() => setConfirming(true)}>
              {t('cl.newLink')}
            </button>
          )}
        </>
      )}
      {confirming && (
        <div role="alertdialog" aria-label={t('cl.newLink')} className="flex basis-full flex-wrap items-center gap-2 rounded bg-status-warning/10 px-2 py-1.5 text-xs">
          <span className="text-text-primary">{t('cl.newLinkConfirm', { name: assignment.party_name })}</span>
          <button type="button" data-testid="crew-link-new-yes" className={SMALL_BUTTON} disabled={busy} onClick={() => void newLink()}>
            {t('cl.newLinkYes')}
          </button>
          <button type="button" className={SMALL_BUTTON} onClick={() => setConfirming(false)}>
            {t('sc.keep')}
          </button>
        </div>
      )}
      {note && (
        <span role="status" className="basis-full text-xs text-text-secondary">
          {note}
        </span>
      )}
      {error && (
        <span role="alert" className="basis-full text-xs text-status-error">
          {error}
        </span>
      )}
      {dialog && (
        <AskDialog
          open
          onOpenChange={(open) => !open && setDialog(null)}
          projectId={projectId}
          assignment={assignment}
          kind={dialog}
          onQueued={onChanged}
        />
      )}
    </div>
  )
}
