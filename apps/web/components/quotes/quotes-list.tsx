'use client'

import * as React from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import * as Dialog from '@radix-ui/react-dialog'
import { FileText, Plus, Search, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { api } from '@/lib/api'
import { formatMoney, NO_VALUE } from '@/lib/money'
import { cn } from '@/lib/utils'
import type { PartyPage } from '@/types'
import {
  EDIT_REASON,
  quoteApi,
  quoteNumber,
  STATUS_LABELS,
  type BudgetOption,
  type Language,
  type QuoteOptions,
  type QuoteSummary,
} from './quote-api'

export function StatusBadge({ status, withdrawn }: { status: string; withdrawn?: boolean }) {
  const tone =
    status === 'accepted'
      ? 'bg-status-success/15 text-status-success'
      : status === 'declined' || status === 'expired'
        ? 'bg-status-error/10 text-status-error'
        : status === 'draft' || status === 'superseded'
          ? 'bg-bg-secondary text-text-secondary'
          : 'bg-accent/10 text-accent'
  return (
    <span className="inline-flex items-center gap-1">
      <span data-testid="quote-status" className={cn('rounded px-1.5 py-0.5 text-[11px] font-medium', tone)}>
        {STATUS_LABELS[status] ?? status}
      </span>
      {withdrawn && <span className="rounded bg-status-warning/15 px-1.5 py-0.5 text-[11px] text-status-warning">Withdrawn</span>}
    </span>
  )
}

function shortDate(iso: string | null | undefined): string {
  if (!iso) return NO_VALUE
  const [y, m, d] = iso.split('-')
  return `${d}.${m}.${y}`
}

const FILTERS = ['', 'draft', 'sent', 'accepted', 'declined', 'expired', 'withdrawn'] as const

/**
 * A table of quotes: the company's (Documents → Quotes), one project's
 * (its Quotes tab), or one budget's. Search first, then a status filter.
 */
export function QuotesTable({
  projectId,
  showProject = true,
  emptyText,
}: {
  projectId?: string
  showProject?: boolean
  emptyText: string
}) {
  const [quotes, setQuotes] = React.useState<QuoteSummary[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [q, setQ] = React.useState('')
  const [status, setStatus] = React.useState<string>('')

  React.useEffect(() => {
    let live = true
    const timer = setTimeout(() => {
      quoteApi
        .list({ q: q.trim() || undefined, status: status || undefined, project_id: projectId })
        .then((r) => {
          if (!live) return
          setQuotes(r.quotes)
          setError(null)
        })
        .catch((e) => live && setError(errorText(e, 'The quotes could not be loaded. Reload the page.')))
    }, q ? 250 : 0)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [projectId, q, status])

  const filtered = q.trim() !== '' || status !== ''
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <label className="relative">
          <Search className="pointer-events-none absolute left-2 top-2 h-4 w-4 text-text-tertiary" />
          <input
            aria-label="Search quotes"
            placeholder="Search number, customer, project"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className={cn(fieldClass, 'w-72 pl-8')}
          />
        </label>
        <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className={cn(fieldClass, 'w-40')}>
          {FILTERS.map((f) => (
            <option key={f} value={f}>
              {f === '' ? 'All statuses' : f === 'withdrawn' ? 'Withdrawn' : STATUS_LABELS[f]}
            </option>
          ))}
        </select>
      </div>
      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      {quotes && quotes.length === 0 && (
        <p className="text-sm text-text-secondary" data-testid="quotes-empty">
          {filtered ? 'No quote matches. Clear the search or the status filter.' : emptyText}
        </p>
      )}
      {quotes && quotes.length > 0 && (
        <table className="w-full text-sm" data-testid="quote-list">
          <thead>
            <tr className="border-b border-border text-left text-xs text-text-tertiary">
              <th className="py-1.5">Number</th>
              <th>Customer</th>
              {showProject && <th>Project</th>}
              <th>Status</th>
              <th className="text-right">Net</th>
              <th className="text-right">Gross</th>
              <th className="pl-4">Valid until</th>
              <th>Version</th>
            </tr>
          </thead>
          <tbody>
            {quotes.map((quote) => (
              <tr key={quote.id} className="border-b border-border" data-testid="quote-row">
                <td className="py-1.5">
                  <Link href={`/quotes/${quote.id}`} className="inline-flex items-center gap-1 text-accent hover:underline">
                    <FileText className="h-3.5 w-3.5" /> {quote.number ?? 'Draft'}
                  </Link>
                </td>
                <td>{quote.customer_name ?? NO_VALUE}</td>
                {showProject && <td>{quote.project_name ?? NO_VALUE}</td>}
                <td>
                  <StatusBadge status={quote.display_status} withdrawn={quote.withdrawn} />
                </td>
                <td className="text-right tabular-nums">{formatMoney(quote.net, quote.currency)}</td>
                <td className="text-right tabular-nums">{formatMoney(quote.gross, quote.currency)}</td>
                <td className="pl-4">{shortDate(quote.valid_until)}</td>
                <td>{quote.version}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

/** "Quotes from this budget: AN-2026-014 (sent), …" on the budget sheet. */
export function BudgetQuotesLine({ budgetId }: { budgetId: string }) {
  const [quotes, setQuotes] = React.useState<QuoteSummary[] | null>(null)
  React.useEffect(() => {
    let live = true
    quoteApi
      .list({ budget_id: budgetId })
      .then((r) => live && setQuotes(r.quotes))
      .catch(() => live && setQuotes(null))
    return () => {
      live = false
    }
  }, [budgetId])
  if (!quotes || quotes.length === 0) return null
  return (
    <p className="mt-3 text-sm text-text-secondary" data-testid="budget-quotes">
      Quotes from this budget:{' '}
      {quotes.map((quote, index) => (
        <React.Fragment key={quote.id}>
          {index > 0 && ', '}
          <Link href={`/quotes/${quote.id}`} className="text-accent hover:underline">
            {quoteNumber(quote)}
          </Link>{' '}
          ({(STATUS_LABELS[quote.display_status] ?? quote.display_status).toLowerCase()}
          {quote.withdrawn ? ', withdrawn' : ''})
        </React.Fragment>
      ))}
    </p>
  )
}

/** The "Create quote" button with its dialog, for a project or one budget. */
export function CreateQuoteButton({
  projectId,
  budgetId,
  canEdit,
  disabledReason,
}: {
  projectId: string
  budgetId?: string
  canEdit: boolean
  /** A reason this budget cannot be quoted, said beside the button (17c). */
  disabledReason?: string | null
}) {
  const router = useRouter()
  const [open, setOpen] = React.useState(false)
  const why = !canEdit ? EDIT_REASON : disabledReason ?? null
  return (
    <>
      <span className="inline-flex items-center gap-2">
        {why && <span className="text-xs text-text-tertiary" data-testid="create-quote-reason">{why}</span>}
        <Button size="sm" onClick={() => setOpen(true)} disabled={!!why} title={why ?? undefined} data-testid="create-quote">
          <Plus className="h-3.5 w-3.5" /> Create quote
        </Button>
      </span>
      <CreateQuoteDialog
        open={open}
        onOpenChange={setOpen}
        projectId={projectId}
        budgetId={budgetId}
        onCreated={(id) => router.push(`/quotes/${id}`)}
      />
    </>
  )
}

export function CreateQuoteDialog({
  open,
  onOpenChange,
  projectId,
  budgetId,
  onCreated,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  projectId: string
  budgetId?: string
  onCreated: (id: string) => void
}) {
  const [options, setOptions] = React.useState<QuoteOptions | null>(null)
  const [customers, setCustomers] = React.useState<{ id: string; name: string }[]>([])
  const [chosenBudget, setChosenBudget] = React.useState('')
  const [partyId, setPartyId] = React.useState('')
  const [language, setLanguage] = React.useState<Language>('de')
  const [viewMode, setViewMode] = React.useState<'lines' | 'groups'>('lines')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (!open) return
    setError(null)
    let live = true
    quoteApi
      .options(projectId)
      .then((o) => {
        if (!live) return
        setOptions(o)
        setLanguage(o.default_language)
        setPartyId((current) => current || o.default_party_id || '')
        const preferred = o.budgets.find((b) => b.id === budgetId) ?? o.budgets[0]
        setChosenBudget(preferred?.id ?? '')
      })
      .catch((e) => live && setError(errorText(e, 'The budgets could not be loaded. Close this and try again.')))
    api
      .get<PartyPage>('/parties?role=customer&limit=200')
      .then((page) => live && setCustomers(page.parties.map((p) => ({ id: p.id, name: p.name }))))
      .catch(() => live && setCustomers([]))
    return () => {
      live = false
    }
  }, [open, projectId, budgetId])

  const budget: BudgetOption | undefined = options?.budgets.find((b) => b.id === chosenBudget)
  const why = !options
    ? null
    : options.budgets.length === 0
      ? 'This project has no budget a quote can be made from. Make a budget primary or lock one first.'
      : !budget
        ? 'Choose a budget.'
        : !partyId
          ? 'Choose the customer.'
          : null

  const create = async () => {
    if (!budget || !partyId) return
    setBusy(true)
    setError(null)
    try {
      const quote = await quoteApi.create({ budget_id: budget.id, party_id: partyId, language, view_mode: viewMode })
      onOpenChange(false)
      onCreated(quote.id)
    } catch (e) {
      setError(errorText(e, 'The quote could not be made. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-[min(34rem,94vw)] -translate-x-1/2 -translate-y-1/2 space-y-3 overflow-y-auto rounded-lg border border-border bg-bg-primary p-4 shadow-xl">
          <div className="flex items-center gap-2">
            <Dialog.Title className="text-sm font-semibold text-text-primary">Create quote</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label="Close">
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="text-xs text-text-secondary">
            The quote copies the budget&rsquo;s prices, groups and discounts. It does not copy costs. After that it is a document of its own: change it freely while it is a draft.
          </Dialog.Description>
          <Field label="Budget" hint="The primary budget, or a locked one.">
            <select aria-label="Budget" className={fieldClass} value={chosenBudget} onChange={(e) => setChosenBudget(e.target.value)} disabled={!options || options.budgets.length === 0}>
              {(options?.budgets ?? []).map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                  {b.is_primary ? ' (primary)' : ''}
                  {b.locked ? ' (locked)' : ''} · {formatMoney(b.net, b.currency)}
                </option>
              ))}
            </select>
          </Field>
          {budget && budget.extras_count > 0 && (
            <p data-testid="extras-notice" className="rounded-md border border-status-warning/40 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary">
              This budget has {budget.extras_count} {budget.extras_count === 1 ? 'extra' : 'extras'} that {budget.extras_count === 1 ? 'is' : 'are'} not on the quote. Extras are charged on the invoice.
            </p>
          )}
          <Field label="Customer" hint="The project's client is chosen for you.">
            <select aria-label="Customer" className={fieldClass} value={partyId} onChange={(e) => setPartyId(e.target.value)}>
              <option value="">Choose…</option>
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Language" hint="The customer's language, else your company's.">
              <select aria-label="Language" className={fieldClass} value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
                <option value="de">German</option>
                <option value="en">English</option>
              </select>
            </Field>
            <Field label="Show" hint="Every line, or one line per group.">
              <select aria-label="Show" className={fieldClass} value={viewMode} onChange={(e) => setViewMode(e.target.value as 'lines' | 'groups')}>
                <option value="lines">Lines</option>
                <option value="groups">Groups only</option>
              </select>
            </Field>
          </div>
          {error && (
            <p role="alert" className="text-xs text-status-error">
              {error}
            </p>
          )}
          <div className="flex items-center justify-end gap-2">
            {why && <span className="text-xs text-text-tertiary" data-testid="create-why">{why}</span>}
            <Button size="sm" onClick={create} disabled={busy || !options || !!why} title={why ?? undefined}>
              {busy ? 'Making it…' : 'Make the quote'}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
