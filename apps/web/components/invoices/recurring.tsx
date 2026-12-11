'use client'

import * as React from 'react'
import Link from 'next/link'
import { Repeat } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { ActionDialog } from '../quotes/quote-dialogs'
import { formatMoney, NO_VALUE } from '@/lib/money'
import { ROW, ROW_LINK } from '@/components/shared/row-link'
import { INVOICE_EDIT_REASON, recurringApi, shortDate, type RecurringSchedule } from './invoice-api'

/** The words of these screens, in one place so they can be translated together. */
const WORDS = {
  explain:
    'The system makes a DRAFT copy of this invoice on each date, with the service period moved on. It never finalizes or sends one: you review the draft, finalize it and send it yourself.',
  empty: 'No invoice repeats yet. Open a finalized invoice and choose Repeat…',
}

export const EVERY_CHOICES: { months: number; label: string }[] = [
  { months: 1, label: 'Every month' },
  { months: 2, label: 'Every 2 months' },
  { months: 3, label: 'Every 3 months (quarterly)' },
  { months: 6, label: 'Every 6 months' },
  { months: 12, label: 'Every 12 months (yearly)' },
]

export function everyLabel(months: number): string {
  return EVERY_CHOICES.find((c) => c.months === months)?.label ?? `Every ${months} months`
}

const today = () => new Date().toISOString().slice(0, 10)

/**
 * Make a schedule from an invoice (no `schedule`), or change one. The server
 * checks every rule and says what is wrong; the only thing refused here is
 * what would send an empty date.
 */
export function RecurringDialog({
  open,
  onOpenChange,
  invoiceId,
  schedule,
  onDone,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  invoiceId?: string
  schedule?: RecurringSchedule
  onDone: (schedule: RecurringSchedule) => void
}) {
  const [every, setEvery] = React.useState(schedule?.every_months ?? 1)
  const [first, setFirst] = React.useState(schedule?.next_run ?? '')
  const [until, setUntil] = React.useState(schedule?.end_date ?? '')
  const [active, setActive] = React.useState(schedule?.is_active ?? true)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const why = !first ? (schedule ? 'Choose the date of the next draft.' : 'Choose the date of the first draft.') : null

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      const done = schedule
        ? await recurringApi.update(schedule.id, { every_months: every, next_run: first, end_date: until || null, is_active: active })
        : await recurringApi.create(invoiceId!, { every_months: every, first_run: first, end_date: until || null })
      onDone(done)
      onOpenChange(false)
    } catch (e) {
      setError(errorText(e, 'The schedule could not be saved. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={schedule ? 'Change the repeating invoice' : 'Repeat this invoice'}
      description={WORDS.explain}
      action="Save"
      busyLabel="Saving…"
      why={why}
      busy={busy}
      error={error}
      onConfirm={() => void save()}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Field label="How often">
          <select aria-label="How often" className={fieldClass} value={every} onChange={(e) => setEvery(Number(e.target.value))}>
            {EVERY_CHOICES.map((c) => (
              <option key={c.months} value={c.months}>
                {c.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label={schedule ? 'Next draft on' : 'First draft on'}>
          <input aria-label={schedule ? 'Next draft on' : 'First draft on'} type="date" min={today()} className={fieldClass} value={first} onChange={(e) => setFirst(e.target.value)} />
        </Field>
        <Field label="Until" hint="Optional.">
          <input aria-label="Until" type="date" className={fieldClass} value={until} onChange={(e) => setUntil(e.target.value)} />
        </Field>
      </div>
      {schedule && (
        <label className="flex items-center gap-1.5 text-xs text-text-primary">
          <input type="checkbox" aria-label="Active" checked={active} onChange={(e) => setActive(e.target.checked)} />
          Active (untick to pause)
        </label>
      )}
    </ActionDialog>
  )
}

/** On a finalized invoice: the Repeat button, or what is already set. */
export function RepeatPanel({ invoiceId, canEdit }: { invoiceId: string; canEdit: boolean }) {
  const [schedule, setSchedule] = React.useState<RecurringSchedule | null | undefined>(undefined)
  const [open, setOpen] = React.useState(false)
  React.useEffect(() => {
    let live = true
    recurringApi
      .list(invoiceId)
      .then((r) => live && setSchedule(r.schedules[0] ?? null))
      .catch(() => live && setSchedule(null))
    return () => {
      live = false
    }
  }, [invoiceId])
  if (schedule === undefined) return null
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-text-secondary" data-testid="repeat-panel">
      {schedule ? (
        <>
          <Repeat className="h-3.5 w-3.5" />
          <span data-testid="repeat-summary">
            {everyLabel(schedule.every_months)}
            {schedule.is_active ? `, next draft on ${shortDate(schedule.next_run)}` : ', paused'}
            {schedule.end_date ? `, until ${shortDate(schedule.end_date)}` : ''}.
          </span>
          <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : INVOICE_EDIT_REASON} onClick={() => setOpen(true)} data-testid="repeat-change">
            Change…
          </Button>
        </>
      ) : (
        <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : INVOICE_EDIT_REASON} onClick={() => setOpen(true)} data-testid="repeat">
          <Repeat className="h-3.5 w-3.5" /> Repeat…
        </Button>
      )}
      {!canEdit && !schedule && <span data-testid="repeat-reason">{INVOICE_EDIT_REASON}</span>}
      {open && (
        <RecurringDialog open onOpenChange={setOpen} invoiceId={invoiceId} schedule={schedule ?? undefined} onDone={(s) => setSchedule(s)} />
      )}
    </div>
  )
}

/** Invoices → Repeating: every schedule of the company. */
export function RecurringTab({ canEdit }: { canEdit: boolean }) {
  const [rows, setRows] = React.useState<RecurringSchedule[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [editing, setEditing] = React.useState<RecurringSchedule | null>(null)
  const load = React.useCallback(() => {
    recurringApi
      .list()
      .then((r) => {
        setRows(r.schedules)
        setError(null)
      })
      .catch((e) => setError(errorText(e, 'The repeating invoices could not be loaded. Reload the page.')))
  }, [])
  React.useEffect(load, [load])

  const toggle = async (row: RecurringSchedule) => {
    try {
      await recurringApi.update(row.id, { every_months: row.every_months, next_run: row.next_run, end_date: row.end_date ?? null, is_active: !row.is_active })
      load()
    } catch (e) {
      setError(errorText(e, 'The schedule could not be changed. Open it with Change… to see why.'))
    }
  }

  return (
    <div className="space-y-3" data-testid="recurring-tab">
      <p className="text-xs text-text-secondary">{WORDS.explain}</p>
      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      {rows && rows.length === 0 && (
        <p className="text-sm text-text-secondary" data-testid="recurring-empty">
          {WORDS.empty}
        </p>
      )}
      {rows && rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="recurring-list">
            <thead>
              <tr className="border-b border-border text-left text-xs text-text-tertiary">
                <th className="py-1.5">Invoice</th>
                <th>Customer</th>
                <th className="text-right">Gross</th>
                <th className="pl-4">Repeats</th>
                <th>Next draft</th>
                <th>Until</th>
                <th className="text-right">Drafts made</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className={`border-b border-border ${ROW}`} data-testid="recurring-row">
                  <td className="py-1.5">
                    <Link href={`/invoices/${r.source_id}`} className={`text-accent hover:underline ${ROW_LINK}`}>
                      {r.source_number ?? 'Invoice'}
                    </Link>
                  </td>
                  <td>{r.customer_name ?? NO_VALUE}</td>
                  <td className="text-right tabular-nums">{formatMoney(r.gross, r.currency)}</td>
                  <td className="pl-4">{everyLabel(r.every_months)}</td>
                  <td>{r.is_active ? shortDate(r.next_run) : <span data-testid="paused">Paused</span>}</td>
                  <td>{r.end_date ? shortDate(r.end_date) : NO_VALUE}</td>
                  <td className="text-right tabular-nums">
                    {r.last_document_id ? (
                      <Link href={`/invoices/${r.last_document_id}`} className="text-accent hover:underline" title="The latest draft">
                        {r.runs}
                      </Link>
                    ) : (
                      r.runs
                    )}
                  </td>
                  <td className="space-x-1 text-right">
                    <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : INVOICE_EDIT_REASON} onClick={() => setEditing(r)} data-testid="recurring-change">
                      Change…
                    </Button>
                    <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : INVOICE_EDIT_REASON} onClick={() => void toggle(r)} data-testid="recurring-toggle">
                      {r.is_active ? 'Pause' : 'Resume'}
                    </Button>
                    {r.last_error && (
                      <span className="block text-left text-xs text-status-error" data-testid="recurring-error">
                        {r.last_error}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!canEdit && <p className="mt-2 text-xs text-text-tertiary">{INVOICE_EDIT_REASON}</p>}
        </div>
      )}
      {editing && <RecurringDialog key={editing.id} open onOpenChange={(o) => !o && setEditing(null)} schedule={editing} onDone={() => load()} />}
    </div>
  )
}
