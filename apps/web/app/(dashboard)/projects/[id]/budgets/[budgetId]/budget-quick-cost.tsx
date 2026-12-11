'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { formatAmount } from '@/lib/money'
import type {
  BudgetActual,
  BudgetActualCreated,
  BudgetCommitment,
  BudgetCommitmentCreated,
  BudgetLine,
} from '@/types'
import type { EntryKind } from './budget-costs'
import { useT } from '@/components/shared/i18n-provider'

/**
 * UI-3 part 2 (D199): a cost in one step, on the line it belongs to.
 *
 * On the Ordered and Spent views of the sheet, a line's cell is a button.
 * Click it, type the amount (net, company currency), press Enter: an order
 * (or a spent amount) is added **for this line**, dated today, and the
 * sheet reloads its totals from the API. Escape cancels. No section or line
 * dropdown and no date field on this path — the line is the one you
 * clicked. "+ details" opens three optional fields (payee, description,
 * PO / agreement no.), which forget themselves after each entry.
 *
 * Correcting stays D84: a new entry plus a void. The cell's "n entries"
 * link lists what is on the line with a Void button; there is no "set the
 * total to X". Anything this path cannot do — no line, a section-level
 * cost, a past date, a cost not on a line — is the old dialog, behind
 * "Add another cost…" at the top of the sheet.
 *
 * **Nothing here computes money.** The number in the cell is the API's
 * tracking row; the count of entries is a count of the ledger's rows.
 */

const today = () => new Date().toISOString().slice(0, 10)

/** "1.234,56" → "1234.56". String handling for the API's decimal form. */
function apiAmount(typed: string): string {
  const text = typed.trim().replace(/\s/g, '')
  if (text.includes(',')) return text.replace(/\./g, '').replace(',', '.')
  return text
}

export type LineEntry = (BudgetCommitment | BudgetActual) & { kind: EntryKind; date: string }

/** The ledger's non-voided entries of one kind, by line id. A grouping of
 *  rows, not arithmetic. */
export function entriesByLine(
  commitments: BudgetCommitment[],
  actuals: BudgetActual[],
  kind: EntryKind,
): Map<string, LineEntry[]> {
  const map = new Map<string, LineEntry[]>()
  const rows: LineEntry[] =
    kind === 'commitment'
      ? commitments.map((row) => ({ ...row, kind: 'commitment' as const, date: row.commitment_date }))
      : actuals.map((row) => ({ ...row, kind: 'actual' as const, date: row.incurred_on }))
  for (const row of rows) {
    if (row.is_voided || !row.line_id) continue
    map.set(row.line_id, [...(map.get(row.line_id) ?? []), row])
  }
  return map
}

export function QuickCostCell({
  budgetId,
  line,
  kind,
  value,
  entries,
  canEdit,
  onSaved,
}: {
  budgetId: string
  line: BudgetLine
  kind: EntryKind
  /** The cell's text: the API's amount, already formatted by the caller. */
  value: string
  entries: LineEntry[]
  canEdit: boolean
  onSaved: () => Promise<void> | void
}) {
  const t = useT()
  const [editing, setEditing] = React.useState(false)
  const [listOpen, setListOpen] = React.useState(false)
  const word = kind === 'commitment' ? t('qc.ordered') : t('qc.spent')

  return (
    <div className="relative inline-flex flex-col items-end" onClick={(event) => event.stopPropagation()}>
      {editing ? (
        <QuickCostForm
          budgetId={budgetId}
          line={line}
          kind={kind}
          onDone={async (saved) => {
            setEditing(false)
            if (saved) await onSaved()
          }}
        />
      ) : canEdit ? (
        <button
          type="button"
          data-testid="quick-cost-cell"
          data-kind={kind}
          aria-label={t('qc.cellAria', { word, name: line.description, value })}
          onClick={() => setEditing(true)}
          className="rounded px-1 tabular-nums hover:bg-accent/10 hover:underline focus:outline-none focus-visible:ring-1 focus-visible:ring-accent"
        >
          {value}
        </button>
      ) : (
        <span data-testid="quick-cost-value" className="tabular-nums">
          {value}
        </span>
      )}
      {entries.length > 0 && !editing && (
        <button
          type="button"
          data-testid="quick-cost-entries-link"
          aria-expanded={listOpen}
          onClick={() => setListOpen(!listOpen)}
          className="text-[10px] text-text-tertiary hover:text-text-primary hover:underline"
        >
          {t('qc.entries', { count: entries.length })}
        </button>
      )}
      {listOpen && (
        <LineEntries
          budgetId={budgetId}
          line={line}
          entries={entries}
          canEdit={canEdit}
          onClose={() => setListOpen(false)}
          onChanged={onSaved}
        />
      )}
    </div>
  )
}

function QuickCostForm({
  budgetId,
  line,
  kind,
  onDone,
}: {
  budgetId: string
  line: BudgetLine
  kind: EntryKind
  onDone: (saved: boolean) => Promise<void> | void
}) {
  const t = useT()
  const [amount, setAmount] = React.useState('')
  const [details, setDetails] = React.useState(false)
  const [payee, setPayee] = React.useState('')
  const [description, setDescription] = React.useState('')
  const [reference, setReference] = React.useState('')
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const input = React.useRef<HTMLInputElement>(null)
  React.useEffect(() => input.current?.focus(), [])

  const save = async () => {
    if (!amount.trim()) {
      setError(t('qc.needAmount'))
      return
    }
    setBusy(true)
    setError(null)
    const body = {
      section_id: line.section_id,
      line_id: line.id,
      payee_text: payee.trim() || null,
      description: description.trim() || null,
      reference: reference.trim() || null,
      amount: apiAmount(amount),
      ...(kind === 'commitment' ? { commitment_date: today() } : { incurred_on: today() }),
    }
    try {
      await api.post<BudgetCommitmentCreated | BudgetActualCreated>(
        `/budgets/${budgetId}/${kind === 'commitment' ? 'commitments' : 'actuals'}`,
        body,
      )
      await onDone(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('qc.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Enter') {
      event.preventDefault()
      void save()
    } else if (event.key === 'Escape') {
      event.preventDefault()
      void onDone(false)
    }
  }

  return (
    <div data-testid="quick-cost-form" className="flex w-56 flex-col items-end gap-1 text-left">
      <div className="flex items-center gap-1">
        <input
          ref={input}
          aria-label={kind === 'commitment' ? t('qc.amountAria.commitment', { name: line.description }) : t('qc.amountAria.actual', { name: line.description })}
          data-testid="quick-cost-amount"
          inputMode="decimal"
          value={amount}
          disabled={busy}
          placeholder={t('qc.amountPh')}
          onChange={(event) => setAmount(event.target.value)}
          onKeyDown={onKeyDown}
          className="h-7 w-28 rounded border border-accent bg-bg-primary px-1.5 text-right text-xs tabular-nums"
        />
        <button
          type="button"
          data-testid="quick-cost-details-toggle"
          aria-expanded={details}
          onClick={() => setDetails(!details)}
          className="whitespace-nowrap text-[11px] text-text-tertiary hover:text-text-primary"
        >
          {details ? t('qc.lessDetails') : t('qc.moreDetails')}
        </button>
      </div>
      {details && (
        <div className="flex w-full flex-col gap-1">
          {(
            [
              [t('qc.payee'), payee, setPayee, 'quick-cost-payee'],
              [t('qc.description'), description, setDescription, 'quick-cost-description'],
              [t('qc.reference'), reference, setReference, 'quick-cost-reference'],
            ] as const
          ).map(([label, value, set, testId]) => (
            <input
              key={label}
              aria-label={label}
              data-testid={testId}
              placeholder={t('qc.optional', { label })}
              value={value}
              onChange={(event) => set(event.target.value)}
              onKeyDown={onKeyDown}
              className="h-7 rounded border border-border bg-bg-primary px-1.5 text-xs"
            />
          ))}
        </div>
      )}
      <span className="text-[10px] text-text-tertiary">{t('qc.hint')}</span>
      {error && (
        <span role="alert" data-testid="quick-cost-error" className="text-[11px] text-danger">
          {error}
        </span>
      )}
    </div>
  )
}

/** The entries on one line, with Void. A correction is a new entry plus a
 *  void (D84); the void always says why, as everywhere else. */
function LineEntries({
  budgetId,
  line,
  entries,
  canEdit,
  onClose,
  onChanged,
}: {
  budgetId: string
  line: BudgetLine
  entries: LineEntry[]
  canEdit: boolean
  onClose: () => void
  onChanged: () => Promise<void> | void
}) {
  const t = useT()
  const [voiding, setVoiding] = React.useState<string | null>(null)
  const [reason, setReason] = React.useState('')
  const [error, setError] = React.useState<string | null>(null)

  const confirmVoid = async (entry: LineEntry) => {
    if (!reason.trim()) {
      setError(t('qc.needReason'))
      return
    }
    setError(null)
    try {
      await api.post(`/budgets/${budgetId}/${entry.kind === 'commitment' ? 'commitments' : 'actuals'}/${entry.id}/void`, {
        reason: reason.trim(),
      })
      setVoiding(null)
      setReason('')
      await onChanged()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('qc.voidFailed'))
    }
  }

  return (
    <div
      data-testid="quick-cost-entries"
      role="dialog"
      aria-label={t('qc.entriesAria', { name: line.description })}
      onKeyDown={(event) => event.key === 'Escape' && onClose()}
      className="absolute right-0 top-full z-30 mt-1 w-80 rounded-md border border-border bg-bg-primary p-2 text-left text-xs shadow-lg"
    >
      <div className="mb-1 flex items-center justify-between">
        <span className="font-medium text-text-primary">{line.description}</span>
        <button type="button" onClick={onClose} className="text-text-tertiary hover:text-text-primary">
          {t('qc.close')}
        </button>
      </div>
      <ul className="divide-y divide-border/60">
        {entries.map((entry) => (
          <li key={entry.id} data-testid="quick-cost-entry" className="py-1">
            <div className="flex items-center gap-2">
              <span className="tabular-nums text-text-secondary">{entry.date}</span>
              <span className="min-w-0 flex-1 truncate">{entry.payee ?? '—'}</span>
              <span className="tabular-nums">{formatAmount(entry.amount)}</span>
              {canEdit && voiding !== entry.id && (
                <button
                  type="button"
                  data-testid="quick-cost-void"
                  onClick={() => {
                    setVoiding(entry.id)
                    setReason('')
                    setError(null)
                  }}
                  className="text-danger hover:underline"
                >
                  {t('qc.void')}
                </button>
              )}
            </div>
            {voiding === entry.id && (
              <div className="mt-1 flex items-center gap-1">
                <input
                  aria-label={t('qc.reasonAria')}
                  data-testid="quick-cost-void-reason"
                  autoFocus
                  value={reason}
                  placeholder={t('qc.reasonPh')}
                  onChange={(event) => setReason(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') void confirmVoid(entry)
                  }}
                  className="h-7 flex-1 rounded border border-border bg-bg-primary px-1.5"
                />
                <button
                  type="button"
                  data-testid="quick-cost-void-confirm"
                  onClick={() => void confirmVoid(entry)}
                  className="rounded border border-danger/50 px-1.5 py-0.5 text-danger"
                >
                  {t('qc.voidIt')}
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {error && (
        <p role="alert" className="mt-1 text-danger">
          {error}
        </p>
      )}
    </div>
  )
}
