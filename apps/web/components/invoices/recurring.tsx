'use client'

import * as React from 'react'
import Link from 'next/link'
import { Repeat } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { ActionDialog } from '../quotes/quote-dialogs'
import { formatMoney, NO_VALUE } from '@/lib/money'
import { ROW, ROW_ABOVE, ROW_LINK } from '@/components/shared/row-link'
import { useT } from '@/components/shared/i18n-provider'
import type { TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { recurringApi, shortDate, useInvoiceWords, type RecurringSchedule } from './invoice-api'

export const EVERY_CHOICES = [1, 2, 3, 6, 12] as const

/** "Every month", "Every 3 months (quarterly)" … in the language of `t`. */
export function everyLabel(months: number, t: TranslateFn): string {
  return (EVERY_CHOICES as readonly number[]).includes(months) ? t(`rec.every.${months}` as MessageKey) : t('rec.everyN', { n: months })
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
  const t = useT()
  const [every, setEvery] = React.useState(schedule?.every_months ?? 1)
  const [first, setFirst] = React.useState(schedule?.next_run ?? '')
  const [until, setUntil] = React.useState(schedule?.end_date ?? '')
  const [active, setActive] = React.useState(schedule?.is_active ?? true)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const why = !first ? t(schedule ? 'rec.whyNext' : 'rec.whyFirst') : null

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
      setError(errorText(e, t('rec.saveFailed')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <ActionDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t(schedule ? 'rec.titleChange' : 'rec.titleNew')}
      description={t('rec.explain')}
      action={t('common.save')}
      busyLabel={t('quote.saving')}
      why={why}
      busy={busy}
      error={error}
      onConfirm={() => void save()}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Field label={t('rec.howOften')}>
          <select aria-label={t('rec.howOften')} className={fieldClass} value={every} onChange={(e) => setEvery(Number(e.target.value))}>
            {EVERY_CHOICES.map((months) => (
              <option key={months} value={months}>
                {everyLabel(months, t)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t(schedule ? 'rec.nextOn' : 'rec.firstOn')} hint={t('rec.firstHint')}>
          <input aria-label={t(schedule ? 'rec.nextOn' : 'rec.firstOn')} type="date" min={today()} className={fieldClass} value={first} onChange={(e) => setFirst(e.target.value)} />
        </Field>
        <Field label={t('rec.until')} hint={t('docs.optional')}>
          <input aria-label={t('rec.until')} type="date" className={fieldClass} value={until} onChange={(e) => setUntil(e.target.value)} />
        </Field>
      </div>
      {schedule && (
        <label className="flex items-center gap-1.5 text-xs text-text-primary">
          <input type="checkbox" aria-label={t('rec.activeAria')} checked={active} onChange={(e) => setActive(e.target.checked)} />
          {t('rec.active')}
        </label>
      )}
    </ActionDialog>
  )
}

/** On a finalized invoice: the Repeat button, or what is already set. */
export function RepeatPanel({ invoiceId, canEdit }: { invoiceId: string; canEdit: boolean }) {
  const t = useT()
  const INVOICE_EDIT_REASON = useInvoiceWords().editReason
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
            {everyLabel(schedule.every_months, t)}
            {schedule.is_active ? t('rec.summaryNext', { date: shortDate(schedule.next_run) }) : t('rec.summaryPaused')}
            {schedule.end_date ? t('rec.summaryUntil', { date: shortDate(schedule.end_date) }) : ''}.
          </span>
          <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : INVOICE_EDIT_REASON} onClick={() => setOpen(true)} data-testid="repeat-change">
            {t('rec.change')}
          </Button>
        </>
      ) : (
        <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : INVOICE_EDIT_REASON} onClick={() => setOpen(true)} data-testid="repeat">
          <Repeat className="h-3.5 w-3.5" /> {t('rec.repeat')}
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
  const t = useT()
  const INVOICE_EDIT_REASON = useInvoiceWords().editReason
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
      .catch((e) => setError(errorText(e, t('rec.loadFailed'))))
  }, [t])
  React.useEffect(load, [load])

  const toggle = async (row: RecurringSchedule) => {
    try {
      await recurringApi.update(row.id, { every_months: row.every_months, next_run: row.next_run, end_date: row.end_date ?? null, is_active: !row.is_active })
      load()
    } catch (e) {
      setError(errorText(e, t('rec.toggleFailed')))
    }
  }

  return (
    <div className="space-y-3" data-testid="recurring-tab">
      <p className="text-xs text-text-secondary">{t('rec.explain')}</p>
      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      {rows && rows.length === 0 && (
        <p className="text-sm text-text-secondary" data-testid="recurring-empty">
          {t('rec.empty')}
        </p>
      )}
      {rows && rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="recurring-list">
            <thead>
              <tr className="border-b border-border text-left text-xs text-text-tertiary">
                <th className="py-1.5">{t('rec.colInvoice')}</th>
                <th>{t('docs.colCustomer')}</th>
                <th className="text-right">{t('docs.colGross')}</th>
                <th className="pl-4">{t('rec.colRepeats')}</th>
                <th>{t('rec.colNext')}</th>
                <th>{t('rec.colUntil')}</th>
                <th className="text-right">{t('rec.colRuns')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className={`border-b border-border ${ROW}`} data-testid="recurring-row">
                  <td className="py-1.5">
                    <Link href={`/invoices/${r.source_id}`} className={`text-accent hover:underline ${ROW_LINK}`}>
                      {r.source_number ?? t('inv.titleInvoice')}
                    </Link>
                  </td>
                  <td>{r.customer_name ?? NO_VALUE}</td>
                  <td className="text-right tabular-nums">{formatMoney(r.gross, r.currency)}</td>
                  <td className="pl-4">{everyLabel(r.every_months, t)}</td>
                  <td>{r.is_active ? shortDate(r.next_run) : <span data-testid="paused">{t('rec.paused')}</span>}</td>
                  <td>{r.end_date ? shortDate(r.end_date) : NO_VALUE}</td>
                  <td className="text-right tabular-nums">
                    {r.last_document_id ? (
                      <Link href={`/invoices/${r.last_document_id}`} className={`text-accent hover:underline ${ROW_ABOVE}`} title={t('rec.latest')}>
                        {r.runs}
                      </Link>
                    ) : (
                      r.runs
                    )}
                  </td>
                  <td className={`space-x-1 text-right ${ROW_ABOVE}`}>
                    <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : INVOICE_EDIT_REASON} onClick={() => setEditing(r)} data-testid="recurring-change">
                      {t('rec.change')}
                    </Button>
                    <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" disabled={!canEdit} title={canEdit ? undefined : INVOICE_EDIT_REASON} onClick={() => void toggle(r)} data-testid="recurring-toggle">
                      {r.is_active ? t('rec.pause') : t('rec.resume')}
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
