'use client'

import * as React from 'react'
import { Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { ActionDialog } from '../quotes/quote-dialogs'
import { shortDate, today } from '../invoices/invoice-api'
import { deliverablesApi, type Deliverable, type DeliverableRound, type DeliverableStatus } from './deliverable-api'

/** The English words of these screens (the screens themselves use the catalogue). */
export const WORDS = {
  explain:
    'What you owe the customer for this project, and where each piece stands. Send a version for review, write down the answer, and mark it delivered when it has left your hands.',
  empty: 'No deliverables yet. Add the films, stills or files this project owes the customer.',
  readOnly: 'Only people who edit projects can change deliverables.',
  roundWaiting: 'A round is waiting for the customer’s answer. Close it first.',
  delivered: 'This deliverable was delivered. A delivered deliverable is final.',
  archived: 'This deliverable is archived. Edit it to bring it back.',
}

export const STATUS_LABEL: Record<DeliverableStatus, string> = {
  planned: 'Planned',
  in_progress: 'Changes in progress',
  in_review: 'Waiting for feedback',
  approved: 'Approved',
  delivered: 'Delivered',
}

const STATUS_CLASS: Record<DeliverableStatus, string> = {
  planned: 'bg-bg-secondary text-text-secondary',
  in_progress: 'bg-status-warning/15 text-status-warning',
  in_review: 'bg-accent/15 text-accent',
  approved: 'bg-status-success/15 text-status-success',
  delivered: 'bg-status-success/15 text-status-success',
}

type Dialog =
  | { kind: 'edit'; row?: Deliverable }
  | { kind: 'send'; row: Deliverable }
  | { kind: 'close'; row: Deliverable; round: DeliverableRound }
  | { kind: 'deliver'; row: Deliverable }

/** The reason a control is dead, or null when it works. Always shown on screen. */
function whyNot(row: Deliverable, canEdit: boolean, t: TranslateFn): string | null {
  if (!canEdit) return t('dl.readOnly')
  if (!row.is_active) return t('dl.archivedWhy')
  if (row.status === 'delivered') return t('dl.deliveredFinal')
  if (row.rounds.some((r) => r.outcome === 'open')) return t('dl.roundWaiting')
  return null
}

/** Project → Deliverables. The server owns every rule; this draws what it answers. */
export function DeliverablesTab({ projectId, canEdit }: { projectId: string; canEdit: boolean }) {
  const t = useT()
  const [rows, setRows] = React.useState<Deliverable[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [archived, setArchived] = React.useState(false)
  const [dialog, setDialog] = React.useState<Dialog | null>(null)

  const load = React.useCallback(() => {
    deliverablesApi
      .list(projectId, archived)
      .then((r) => {
        setRows(r.deliverables)
        setError(null)
      })
      .catch((e) => setError(errorText(e, t('dl.loadFailed'))))
  }, [projectId, archived, t])
  React.useEffect(load, [load])

  return (
    <section className="mt-5 space-y-4" aria-label={t('dl.title')} data-testid="deliverables-tab">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-text-primary">{t('dl.title')}</h2>
          <p className="text-xs text-text-secondary">{t('dl.explain')}</p>
        </div>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-1.5 text-xs text-text-secondary">
            <input type="checkbox" aria-label={t('dl.showArchived')} checked={archived} onChange={(e) => setArchived(e.target.checked)} />
            {t('dl.showArchived')}
          </label>
          <Button size="sm" disabled={!canEdit} title={canEdit ? undefined : t('dl.readOnly')} onClick={() => setDialog({ kind: 'edit' })} data-testid="add-deliverable">
            <Plus className="h-3.5 w-3.5" /> {t('dl.add')}
          </Button>
        </div>
      </div>
      {!canEdit && (
        <p className="text-xs text-text-tertiary" data-testid="deliverables-reason">
          {t('dl.readOnly')}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      {rows && rows.length === 0 && (
        <p className="text-sm text-text-secondary" data-testid="deliverables-empty">
          {t('dl.empty')}
        </p>
      )}
      <ul className="space-y-3">
        {rows?.map((row) => (
          <DeliverableCard key={row.id} row={row} canEdit={canEdit} onDialog={setDialog} />
        ))}
      </ul>
      {dialog?.kind === 'edit' && (
        <EditDialog projectId={projectId} row={dialog.row} onOpenChange={(o) => !o && setDialog(null)} onDone={load} />
      )}
      {dialog?.kind === 'send' && <SendDialog row={dialog.row} onOpenChange={(o) => !o && setDialog(null)} onDone={load} />}
      {dialog?.kind === 'close' && <CloseDialog row={dialog.row} round={dialog.round} onOpenChange={(o) => !o && setDialog(null)} onDone={load} />}
      {dialog?.kind === 'deliver' && <DeliverDialog row={dialog.row} onOpenChange={(o) => !o && setDialog(null)} onDone={load} />}
    </section>
  )
}

function DeliverableCard({ row, canEdit, onDialog }: { row: Deliverable; canEdit: boolean; onDialog: (d: Dialog) => void }) {
  const t = useT()
  const open = row.rounds.find((r) => r.outcome === 'open')
  const blocked = whyNot(row, canEdit, t)
  return (
    <li className={`rounded-md border border-border p-3 ${row.is_active ? '' : 'opacity-60'}`} data-testid="deliverable">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium text-text-primary" data-testid="deliverable-name">
              {row.name}
            </span>
            <span className={`rounded px-1.5 py-0.5 text-xs ${STATUS_CLASS[row.status]}`} data-testid="deliverable-status">
              {t(`dl.status.${row.status}` as MessageKey)}
            </span>
            {row.late && (
              <span className="rounded bg-status-error/15 px-1.5 py-0.5 text-xs text-status-error" data-testid="deliverable-late">
                {t('dl.late')}
              </span>
            )}
            {!row.is_active && <span className="text-xs text-text-tertiary">{t('dl.archived')}</span>}
          </div>
          <p className="mt-0.5 text-xs text-text-secondary">
            {[row.format, row.due_date ? t('dl.due', { date: shortDate(row.due_date) }) : null, row.delivered_on ? t('dl.deliveredOn', { date: shortDate(row.delivered_on) }) : null]
              .filter(Boolean)
              .join(' · ') || t('dl.noFormat')}
          </p>
          {row.notes && <p className="mt-1 whitespace-pre-wrap text-xs text-text-secondary">{row.notes}</p>}
        </div>
        <div className="flex flex-wrap gap-1">
          <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : t('dl.readOnly')} onClick={() => onDialog({ kind: 'edit', row })} data-testid="deliverable-edit">
            {t('dl.edit')}
          </Button>
          <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={blocked !== null} title={blocked ?? undefined} onClick={() => onDialog({ kind: 'send', row })} data-testid="deliverable-send">
            {t('dl.send')}
          </Button>
          {open && (
            <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : t('dl.readOnly')} onClick={() => onDialog({ kind: 'close', row, round: open })} data-testid="deliverable-close">
              {t('dl.answer')}
            </Button>
          )}
          <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={blocked !== null} title={blocked ?? undefined} onClick={() => onDialog({ kind: 'deliver', row })} data-testid="deliverable-deliver">
            {t('dl.markDelivered')}
          </Button>
        </div>
      </div>
      {canEdit && row.is_active && row.status !== 'delivered' && blocked && (
        <p className="mt-1 text-xs text-text-tertiary" data-testid="deliverable-reason">
          {blocked}
        </p>
      )}
      {row.rounds.length > 0 && (
        <ol className="mt-2 space-y-1 border-t border-border pt-2" data-testid="rounds">
          {row.rounds.map((r) => (
            <li key={r.number} className="text-xs text-text-secondary" data-testid="round">
              <span className="font-medium text-text-primary">{t('dl.round', { number: r.number })}</span>
              {t('dl.roundSent', { date: shortDate(r.sent_on) })}
              {r.feedback_due ? t('dl.roundFeedbackBy', { date: shortDate(r.feedback_due) }) : ''} · {t(`dl.outcome.${r.outcome}` as MessageKey)}
              {r.closed_on ? t('dl.roundOn', { date: shortDate(r.closed_on) }) : ''}
              {r.waiting_late && (
                <span className="ml-1 text-status-error" data-testid="round-late">
                  {t('dl.feedbackLate')}
                </span>
              )}
              {r.note && <span className="block">{t('dl.sentNote', { note: r.note })}</span>}
              {r.feedback && <span className="block">{t('dl.answerNote', { note: r.feedback })}</span>}
            </li>
          ))}
        </ol>
      )}
    </li>
  )
}

function useSubmit(onDone: () => void, onOpenChange: (o: boolean) => void, fallback: string) {
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const submit = async (call: () => Promise<unknown>) => {
    setBusy(true)
    setError(null)
    try {
      await call()
      onDone()
      onOpenChange(false)
    } catch (e) {
      setError(errorText(e, fallback))
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, submit }
}

type DialogProps = { onOpenChange: (open: boolean) => void; onDone: () => void }

function EditDialog({ projectId, row, onOpenChange, onDone }: DialogProps & { projectId: string; row?: Deliverable }) {
  const t = useT()
  const [name, setName] = React.useState(row?.name ?? '')
  const [format, setFormat] = React.useState(row?.format ?? '')
  const [due, setDue] = React.useState(row?.due_date ?? '')
  const [notes, setNotes] = React.useState(row?.notes ?? '')
  const [active, setActive] = React.useState(row?.is_active ?? true)
  const { busy, error, submit } = useSubmit(onDone, onOpenChange, t('dl.e.saveFailed'))
  const why = name.trim() ? null : t('dl.e.needName')
  return (
    <ActionDialog
      open
      onOpenChange={onOpenChange}
      title={row ? t('dl.e.titleChange') : t('dl.e.titleAdd')}
      description={t('dl.e.desc')}
      action={t('dl.save')}
      busyLabel={t('dl.saving')}
      why={why}
      busy={busy}
      error={error}
      onConfirm={() =>
        void submit(() => {
          const body = { name: name.trim(), format: format.trim() || null, due_date: due || null, notes: notes.trim() || null }
          return row ? deliverablesApi.update(row.id, { ...body, is_active: active }) : deliverablesApi.create(projectId, body)
        })
      }
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label={t('dl.name')}>
          <input aria-label={t('dl.name')} className={fieldClass} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label={t('dl.format')} hint={t('dl.optional')}>
          <input aria-label={t('dl.format')} className={fieldClass} value={format} onChange={(e) => setFormat(e.target.value)} />
        </Field>
        <Field label={t('dl.dueOn')} hint={t('dl.optional')}>
          <input aria-label={t('dl.dueOn')} type="date" className={fieldClass} value={due} onChange={(e) => setDue(e.target.value)} />
        </Field>
      </div>
      <Field label={t('dl.notes')} hint={t('dl.optional')}>
        <textarea aria-label={t('dl.notes')} className={`${fieldClass} h-20`} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </Field>
      {row && (
        <label className="flex items-center gap-1.5 text-xs text-text-primary">
          <input type="checkbox" aria-label={t('dl.active')} checked={active} onChange={(e) => setActive(e.target.checked)} />
          {t('dl.activeHelp')}
        </label>
      )}
    </ActionDialog>
  )
}

function SendDialog({ row, onOpenChange, onDone }: DialogProps & { row: Deliverable }) {
  const t = useT()
  const [sent, setSent] = React.useState(today())
  const [due, setDue] = React.useState('')
  const [note, setNote] = React.useState('')
  const { busy, error, submit } = useSubmit(onDone, onOpenChange, t('dl.s.roundFailed'))
  const why = sent ? null : t('dl.s.needDay')
  return (
    <ActionDialog
      open
      onOpenChange={onOpenChange}
      title={t('dl.s.title', { number: row.rounds.length + 1 })}
      description={t('dl.s.desc', { name: row.name })}
      action={t('dl.s.action')}
      busyLabel={t('dl.saving')}
      why={why}
      busy={busy}
      error={error}
      onConfirm={() => void submit(() => deliverablesApi.sendRound(row.id, { sent_on: sent, feedback_due: due || null, note: note.trim() || null }))}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label={t('dl.s.sentOn')}>
          <input aria-label={t('dl.s.sentOn')} type="date" className={fieldClass} value={sent} onChange={(e) => setSent(e.target.value)} />
        </Field>
        <Field label={t('dl.s.feedbackBy')} hint={t('dl.optional')}>
          <input aria-label={t('dl.s.feedbackBy')} type="date" className={fieldClass} value={due} onChange={(e) => setDue(e.target.value)} />
        </Field>
      </div>
      <Field label={t('dl.s.what')} hint={t('dl.s.whatHint')}>
        <input aria-label={t('dl.s.what')} className={fieldClass} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}

function CloseDialog({ row, round, onOpenChange, onDone }: DialogProps & { row: Deliverable; round: DeliverableRound }) {
  const t = useT()
  const [outcome, setOutcome] = React.useState<'changes' | 'approved'>('changes')
  const [closed, setClosed] = React.useState(today())
  const [feedback, setFeedback] = React.useState('')
  const { busy, error, submit } = useSubmit(onDone, onOpenChange, t('dl.c.failed'))
  const why = closed ? null : t('dl.c.needDay')
  return (
    <ActionDialog
      open
      onOpenChange={onOpenChange}
      title={t('dl.c.title', { number: round.number })}
      description={t('dl.c.desc', { name: row.name })}
      action={t('dl.c.action')}
      busyLabel={t('dl.saving')}
      why={why}
      busy={busy}
      error={error}
      onConfirm={() => void submit(() => deliverablesApi.closeRound(row.id, round.number, { outcome, closed_on: closed, feedback: feedback.trim() || null }))}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label={t('dl.c.answer')}>
          <select aria-label={t('dl.c.answer')} className={fieldClass} value={outcome} onChange={(e) => setOutcome(e.target.value as 'changes' | 'approved')}>
            <option value="changes">{t('dl.outcome.changes')}</option>
            <option value="approved">{t('dl.outcome.approved')}</option>
          </select>
        </Field>
        <Field label={t('dl.c.answeredOn')}>
          <input aria-label={t('dl.c.answeredOn')} type="date" className={fieldClass} value={closed} onChange={(e) => setClosed(e.target.value)} />
        </Field>
      </div>
      <Field label={t('dl.c.feedback')} hint={t('dl.optional')}>
        <textarea aria-label={t('dl.c.feedback')} className={`${fieldClass} h-20`} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}

function DeliverDialog({ row, onOpenChange, onDone }: DialogProps & { row: Deliverable }) {
  const t = useT()
  const [on, setOn] = React.useState(today())
  const { busy, error, submit } = useSubmit(onDone, onOpenChange, t('dl.d.failed'))
  return (
    <ActionDialog
      open
      onOpenChange={onOpenChange}
      title={t('dl.d.title')}
      description={t('dl.d.desc', { name: row.name })}
      action={t('dl.d.title')}
      busyLabel={t('dl.saving')}
      why={on ? null : t('dl.d.needDay')}
      busy={busy}
      error={error}
      onConfirm={() => void submit(() => deliverablesApi.delivered(row.id, { delivered_on: on }))}
    >
      <Field label={t('dl.d.on')}>
        <input aria-label={t('dl.d.on')} type="date" className={fieldClass} value={on} onChange={(e) => setOn(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}
