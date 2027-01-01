'use client'

import * as React from 'react'
import { cn } from '@/lib/utils'
import { Field, fieldClass } from '@/components/design/fields'
import { AutoGrowTextarea } from '@/components/ui/auto-grow-textarea'
import { TimeInput } from '@/components/ui/time-input'
import { errorText } from '@/components/design/design-api'
import { ActionDialog } from '@/components/quotes/quote-dialogs'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { callSheetApi, type ApprovalPreview } from './callsheet-api'

type Mode = 'now' | 'at' | 'none'

/** A local "YYYY-MM-DDTHH:MM" as a moment with its time zone, which the API insists on. */
export function localToIso(value: string): string | null {
  if (!value) return null
  const at = new Date(value)
  return Number.isNaN(at.getTime()) ? null : at.toISOString()
}

/**
 * The Approve window (CL1): who will get this revision by email by itself, who
 * will not and why, what changed, the wording, and when. Nothing is sent
 * before **Approve**, and "Approve only" mails nobody.
 */
export function ApproveDialog({
  open,
  onOpenChange,
  sheetId,
  number,
  onApproved,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  sheetId: string
  number: number
  onApproved: () => void | Promise<void>
}) {
  const t = useT()
  const [preview, setPreview] = React.useState<ApprovalPreview | null>(null)
  const [mode, setMode] = React.useState<Mode>('now')
  const [atDay, setAtDay] = React.useState('')
  const [atTime, setAtTime] = React.useState('')
  const [subject, setSubject] = React.useState('')
  const [body, setBody] = React.useState('')
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  React.useEffect(() => {
    if (!open) return
    let live = true
    setPreview(null)
    setError(null)
    setMode('now')
    setAtDay('')
    setAtTime('')
    callSheetApi
      .approvePreview(sheetId, number)
      .then((p) => {
        if (!live) return
        setPreview(p)
        setSubject(p.subject)
        setBody(p.body)
      })
      .catch((e) => live && setError(errorText(e, t('cs.ap.loadFailed'))))
    return () => {
      live = false
    }
  }, [open, sheetId, number, t])

  const sendAt = atDay && atTime ? localToIso(`${atDay}T${atTime}`) : null
  const why = !preview
    ? error
      ? t('cs.ap.loadFailed')
      : t('cl.dialog.whyLoading')
    : mode === 'at' && !sendAt
      ? t('cs.ap.whyTime')
      : mode !== 'none' && !subject.trim()
        ? t('cl.dialog.whySubject')
        : mode !== 'none' && !body.trim()
          ? t('cl.dialog.whyBody')
          : null

  const approve = async () => {
    setBusy(true)
    setError(null)
    try {
      await callSheetApi.approve(sheetId, number, {
        send: mode,
        send_at: mode === 'at' ? sendAt : null,
        subject: mode === 'none' ? '' : subject.trim(),
        body: mode === 'none' ? '' : body.trim(),
      })
      onOpenChange(false)
      await onApproved()
    } catch (e) {
      setError(errorText(e, t('cs.ap.failed')))
    } finally {
      setBusy(false)
    }
  }

  const people = (list: ApprovalPreview['to'], withReason = false) => (
    <ul className="space-y-0.5 text-xs text-text-primary">
      {list.map((p) => (
        <li key={p.assignment_id}>
          {p.name}
          {p.role_name && <span className="text-text-secondary"> · {p.role_name}</span>}
          {p.address && <span className="text-text-tertiary"> · {p.address}</span>}
          {withReason && p.reason && (
            <span className="text-text-tertiary"> · {t(`cs.ap.reason.${p.reason}` as MessageKey)}</span>
          )}
        </li>
      ))}
    </ul>
  )

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      wide
      title={t('cs.ap.title', { number })}
      description={t('cs.ap.description')}
      action={t('cs.ap.confirm')}
      busyLabel={t('cs.ap.confirming')}
      why={why}
      onConfirm={() => void approve()}
      error={error}
      busy={busy}
    >
      {preview && (
        <div className="space-y-3">
          <section data-testid="approve-to" className="space-y-1">
            <h4 className="text-xs font-semibold text-text-primary">{t('cs.ap.to', { count: preview.to.length })}</h4>
            {preview.to.length === 0 ? <p className="text-xs text-text-secondary">{t('cs.ap.toNobody')}</p> : people(preview.to)}
          </section>
          {preview.no_email.length > 0 && (
            <section data-testid="approve-no-email" className="space-y-1 rounded border border-status-warning/40 bg-status-warning/10 p-2">
              <h4 className="text-xs font-semibold text-text-primary">{t('cs.ap.noEmail', { count: preview.no_email.length })}</h4>
              {people(preview.no_email)}
              <p className="text-xs text-text-secondary">{t('cs.ap.noEmailHint')}</p>
            </section>
          )}
          {preview.no_updates.length > 0 && (
            <section data-testid="approve-no-updates" className="space-y-1">
              <h4 className="text-xs font-semibold text-text-primary">{t('cs.ap.noUpdates', { count: preview.no_updates.length })}</h4>
              {people(preview.no_updates, true)}
            </section>
          )}
          {preview.changes.length > 0 && (
            <section className="space-y-1">
              <h4 className="text-xs font-semibold text-text-primary">{t('cs.ap.changes')}</h4>
              <ul className="list-disc pl-4 text-xs text-text-secondary">
                {preview.changes.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            </section>
          )}
          <fieldset className="space-y-1.5">
            <legend className="text-xs font-semibold text-text-primary">{t('cs.ap.when')}</legend>
            <label className="flex min-h-9 items-center gap-2 text-xs text-text-primary">
              <input type="radio" name="approve-mode" checked={mode === 'now'} onChange={() => setMode('now')} />
              {t('cs.ap.now', { minutes: preview.grace_minutes })}
            </label>
            <label className="flex min-h-9 flex-wrap items-center gap-2 text-xs text-text-primary">
              <input type="radio" name="approve-mode" checked={mode === 'at'} onChange={() => setMode('at')} />
              {t('cs.ap.at')}
              <input
                type="date"
                aria-label={t('cs.ap.atDay')}
                className={cn(fieldClass, 'w-auto')}
                value={atDay}
                onFocus={() => setMode('at')}
                onChange={(e) => {
                  setAtDay(e.target.value)
                  setMode('at')
                }}
              />
              <TimeInput
                aria-label={t('cs.ap.atTime')}
                className={cn(fieldClass, 'w-20')}
                value={atTime}
                onFocus={() => setMode('at')}
                onChange={(time) => {
                  setAtTime(time)
                  setMode('at')
                }}
              />
            </label>
            <label className="flex min-h-9 items-center gap-2 text-xs text-text-primary">
              <input type="radio" name="approve-mode" checked={mode === 'none'} onChange={() => setMode('none')} />
              {t('cs.ap.none')}
            </label>
          </fieldset>
          {mode !== 'none' && (
            <>
              <Field label={t('cl.dialog.subject')}>
                <input aria-label={t('cl.dialog.subject')} className={fieldClass} value={subject} onChange={(e) => setSubject(e.target.value)} />
              </Field>
              <Field label={t('cl.dialog.message')} hint={t('cs.ap.firstHint', { first: '{first}' })}>
                <AutoGrowTextarea
                  aria-label={t('cl.dialog.message')}
                  className={cn(fieldClass, 'h-auto min-h-[10rem] resize-y py-2 leading-relaxed')}
                  value={body}
                  onChange={(e) => setBody(e.target.value)}
                />
              </Field>
              <p className="text-xs text-text-tertiary" data-testid="approve-attachment">
                {preview.attachment_name}
              </p>
            </>
          )}
        </div>
      )}
    </ActionDialog>
  )
}
