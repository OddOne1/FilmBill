'use client'

import * as React from 'react'
import { Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { ActionDialog } from '../quotes/quote-dialogs'
import { shortDate, today } from '../invoices/invoice-api'
import { deliverablesApi, type Deliverable, type DeliverableRound, type DeliverableStatus } from './deliverable-api'

/** The words of these screens, in one place so they can be translated together. */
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

const OUTCOME_LABEL: Record<DeliverableRound['outcome'], string> = {
  open: 'Waiting for feedback',
  changes: 'Changes wanted',
  approved: 'Approved',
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
function whyNot(row: Deliverable, canEdit: boolean): string | null {
  if (!canEdit) return WORDS.readOnly
  if (!row.is_active) return WORDS.archived
  if (row.status === 'delivered') return WORDS.delivered
  if (row.rounds.some((r) => r.outcome === 'open')) return WORDS.roundWaiting
  return null
}

/** Project → Deliverables. The server owns every rule; this draws what it answers. */
export function DeliverablesTab({ projectId, canEdit }: { projectId: string; canEdit: boolean }) {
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
      .catch((e) => setError(errorText(e, 'The deliverables could not be loaded. Reload the page.')))
  }, [projectId, archived])
  React.useEffect(load, [load])

  return (
    <section className="mt-5 space-y-4" aria-label="Deliverables" data-testid="deliverables-tab">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-text-primary">Deliverables</h2>
          <p className="text-xs text-text-secondary">{WORDS.explain}</p>
        </div>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-1.5 text-xs text-text-secondary">
            <input type="checkbox" aria-label="Show archived" checked={archived} onChange={(e) => setArchived(e.target.checked)} />
            Show archived
          </label>
          <Button size="sm" disabled={!canEdit} title={canEdit ? undefined : WORDS.readOnly} onClick={() => setDialog({ kind: 'edit' })} data-testid="add-deliverable">
            <Plus className="h-3.5 w-3.5" /> Add deliverable…
          </Button>
        </div>
      </div>
      {!canEdit && (
        <p className="text-xs text-text-tertiary" data-testid="deliverables-reason">
          {WORDS.readOnly}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      {rows && rows.length === 0 && (
        <p className="text-sm text-text-secondary" data-testid="deliverables-empty">
          {WORDS.empty}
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
  const open = row.rounds.find((r) => r.outcome === 'open')
  const blocked = whyNot(row, canEdit)
  return (
    <li className={`rounded-md border border-border p-3 ${row.is_active ? '' : 'opacity-60'}`} data-testid="deliverable">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium text-text-primary" data-testid="deliverable-name">
              {row.name}
            </span>
            <span className={`rounded px-1.5 py-0.5 text-xs ${STATUS_CLASS[row.status]}`} data-testid="deliverable-status">
              {STATUS_LABEL[row.status]}
            </span>
            {row.late && (
              <span className="rounded bg-status-error/15 px-1.5 py-0.5 text-xs text-status-error" data-testid="deliverable-late">
                Late
              </span>
            )}
            {!row.is_active && <span className="text-xs text-text-tertiary">Archived</span>}
          </div>
          <p className="mt-0.5 text-xs text-text-secondary">
            {[row.format, row.due_date ? `Due ${shortDate(row.due_date)}` : null, row.delivered_on ? `Delivered ${shortDate(row.delivered_on)}` : null]
              .filter(Boolean)
              .join(' · ') || 'No format or due date yet.'}
          </p>
          {row.notes && <p className="mt-1 whitespace-pre-wrap text-xs text-text-secondary">{row.notes}</p>}
        </div>
        <div className="flex flex-wrap gap-1">
          <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : WORDS.readOnly} onClick={() => onDialog({ kind: 'edit', row })} data-testid="deliverable-edit">
            Edit…
          </Button>
          <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={blocked !== null} title={blocked ?? undefined} onClick={() => onDialog({ kind: 'send', row })} data-testid="deliverable-send">
            Send for review…
          </Button>
          {open && (
            <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : WORDS.readOnly} onClick={() => onDialog({ kind: 'close', row, round: open })} data-testid="deliverable-close">
              Write down the answer…
            </Button>
          )}
          <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={blocked !== null} title={blocked ?? undefined} onClick={() => onDialog({ kind: 'deliver', row })} data-testid="deliverable-deliver">
            Mark as delivered…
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
              <span className="font-medium text-text-primary">Round {r.number}</span> · sent {shortDate(r.sent_on)}
              {r.feedback_due ? `, feedback by ${shortDate(r.feedback_due)}` : ''} · {OUTCOME_LABEL[r.outcome]}
              {r.closed_on ? ` on ${shortDate(r.closed_on)}` : ''}
              {r.waiting_late && (
                <span className="ml-1 text-status-error" data-testid="round-late">
                  Feedback is overdue.
                </span>
              )}
              {r.note && <span className="block">Sent: {r.note}</span>}
              {r.feedback && <span className="block">Answer: {r.feedback}</span>}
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
  const [name, setName] = React.useState(row?.name ?? '')
  const [format, setFormat] = React.useState(row?.format ?? '')
  const [due, setDue] = React.useState(row?.due_date ?? '')
  const [notes, setNotes] = React.useState(row?.notes ?? '')
  const [active, setActive] = React.useState(row?.is_active ?? true)
  const { busy, error, submit } = useSubmit(onDone, onOpenChange, 'The deliverable could not be saved. Try again.')
  const why = name.trim() ? null : 'Give the deliverable a name.'
  return (
    <ActionDialog
      open
      onOpenChange={onOpenChange}
      title={row ? 'Change the deliverable' : 'Add a deliverable'}
      description="A film, a set of stills, a file: anything this project owes the customer."
      action="Save"
      busyLabel="Saving…"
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
        <Field label="Name">
          <input aria-label="Name" className={fieldClass} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Format" hint="Optional.">
          <input aria-label="Format" className={fieldClass} value={format} onChange={(e) => setFormat(e.target.value)} />
        </Field>
        <Field label="Due on" hint="Optional.">
          <input aria-label="Due on" type="date" className={fieldClass} value={due} onChange={(e) => setDue(e.target.value)} />
        </Field>
      </div>
      <Field label="Notes" hint="Optional.">
        <textarea aria-label="Notes" className={`${fieldClass} h-20`} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </Field>
      {row && (
        <label className="flex items-center gap-1.5 text-xs text-text-primary">
          <input type="checkbox" aria-label="Active" checked={active} onChange={(e) => setActive(e.target.checked)} />
          Active (untick to archive; a round waiting for feedback blocks it)
        </label>
      )}
    </ActionDialog>
  )
}

function SendDialog({ row, onOpenChange, onDone }: DialogProps & { row: Deliverable }) {
  const [sent, setSent] = React.useState(today())
  const [due, setDue] = React.useState('')
  const [note, setNote] = React.useState('')
  const { busy, error, submit } = useSubmit(onDone, onOpenChange, 'The round could not be saved. Try again.')
  const why = sent ? null : 'Choose the day you sent it.'
  return (
    <ActionDialog
      open
      onOpenChange={onOpenChange}
      title={`Round ${row.rounds.length + 1}: send for review`}
      description={`Write down that a version of “${row.name}” went to the customer. Nothing is sent from here.`}
      action="Save round"
      busyLabel="Saving…"
      why={why}
      busy={busy}
      error={error}
      onConfirm={() => void submit(() => deliverablesApi.sendRound(row.id, { sent_on: sent, feedback_due: due || null, note: note.trim() || null }))}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Sent on">
          <input aria-label="Sent on" type="date" className={fieldClass} value={sent} onChange={(e) => setSent(e.target.value)} />
        </Field>
        <Field label="Feedback wanted by" hint="Optional.">
          <input aria-label="Feedback wanted by" type="date" className={fieldClass} value={due} onChange={(e) => setDue(e.target.value)} />
        </Field>
      </div>
      <Field label="What was sent" hint="Optional, for example the link or version.">
        <input aria-label="What was sent" className={fieldClass} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}

function CloseDialog({ row, round, onOpenChange, onDone }: DialogProps & { row: Deliverable; round: DeliverableRound }) {
  const [outcome, setOutcome] = React.useState<'changes' | 'approved'>('changes')
  const [closed, setClosed] = React.useState(today())
  const [feedback, setFeedback] = React.useState('')
  const { busy, error, submit } = useSubmit(onDone, onOpenChange, 'The answer could not be saved. Try again.')
  const why = closed ? null : 'Choose the day the answer came.'
  return (
    <ActionDialog
      open
      onOpenChange={onOpenChange}
      title={`Round ${round.number}: the customer’s answer`}
      description={`How did the customer answer for “${row.name}”?`}
      action="Save answer"
      busyLabel="Saving…"
      why={why}
      busy={busy}
      error={error}
      onConfirm={() => void submit(() => deliverablesApi.closeRound(row.id, round.number, { outcome, closed_on: closed, feedback: feedback.trim() || null }))}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Answer">
          <select aria-label="Answer" className={fieldClass} value={outcome} onChange={(e) => setOutcome(e.target.value as 'changes' | 'approved')}>
            <option value="changes">Changes wanted</option>
            <option value="approved">Approved</option>
          </select>
        </Field>
        <Field label="Answered on">
          <input aria-label="Answered on" type="date" className={fieldClass} value={closed} onChange={(e) => setClosed(e.target.value)} />
        </Field>
      </div>
      <Field label="Feedback" hint="Optional.">
        <textarea aria-label="Feedback" className={`${fieldClass} h-20`} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}

function DeliverDialog({ row, onOpenChange, onDone }: DialogProps & { row: Deliverable }) {
  const [on, setOn] = React.useState(today())
  const { busy, error, submit } = useSubmit(onDone, onOpenChange, 'The delivery could not be saved. Try again.')
  return (
    <ActionDialog
      open
      onOpenChange={onOpenChange}
      title="Mark as delivered"
      description={`“${row.name}” is final once it is marked as delivered. It can no longer get new rounds.`}
      action="Mark as delivered"
      busyLabel="Saving…"
      why={on ? null : 'Choose the day it was delivered.'}
      busy={busy}
      error={error}
      onConfirm={() => void submit(() => deliverablesApi.delivered(row.id, { delivered_on: on }))}
    >
      <Field label="Delivered on">
        <input aria-label="Delivered on" type="date" className={fieldClass} value={on} onChange={(e) => setOn(e.target.value)} />
      </Field>
    </ActionDialog>
  )
}
