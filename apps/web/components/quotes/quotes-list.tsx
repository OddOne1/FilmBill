'use client'

import * as React from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import * as Dialog from '@radix-ui/react-dialog'
import { FileText, Plus, Search, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { FormGrid } from '@/components/ui/form-grid'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { api } from '@/lib/api'
import { formatMoney, NO_VALUE } from '@/lib/money'
import { cn } from '@/lib/utils'
import type { PartyPage, ProjectPage, ProjectStop } from '@/types'
import { StopCell, type StopColumn } from '@/components/stops/stop-picker'
import { matchesStop, STOP_NONE, type StopWords } from '@/lib/stops'
import {
  quoteApi,
  quoteNumber,
  useQuoteWords,
  type BudgetOption,
  type Language,
  type QuoteOptions,
  type QuoteSummary,
} from './quote-api'
import { ROW, ROW_LINK } from '@/components/shared/row-link'
import { useT } from '@/components/shared/i18n-provider'
import { useStartingLanguage } from './use-starting-language'

export function StatusBadge({ status, withdrawn }: { status: string; withdrawn?: boolean }) {
  const words = useQuoteWords()
  const t = useT()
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
        {words.status(status)}
      </span>
      {withdrawn && <span className="rounded bg-status-warning/15 px-1.5 py-0.5 text-[11px] text-status-warning">{t('quotes.status.withdrawn')}</span>}
    </span>
  )
}

function shortDate(iso: string | null | undefined): string {
  if (!iso) return NO_VALUE
  const [y, m, d] = iso.split('-')
  return `${d}.${m}.${y}`
}

const FILTERS = ['', 'draft', 'sent', 'accepted', 'declined', 'expired', 'withdrawn'] as const

/** What the list shows where a quote made without a budget has no budget name. */
export const NO_BUDGET = 'No budget'

/**
 * A table of quotes: the company's (Documents → Quotes), one project's
 * (its Quotes tab), or one budget's. Search first, then a status filter.
 */
export function QuotesTable({
  projectId,
  showProject = true,
  emptyText,
  stopColumn,
}: {
  projectId?: string
  showProject?: boolean
  emptyText: string
  /** Multi-stop projects: the Stop column, the stop filter and Move…. */
  stopColumn?: StopColumn
}) {
  const t = useT()
  const words = useQuoteWords()
  const [tick, setTick] = React.useState(0)
  const [allQuotes, setQuotes] = React.useState<QuoteSummary[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [q, setQ] = React.useState('')
  const [status, setStatus] = React.useState<string>('')
  const [withoutBudget, setWithoutBudget] = React.useState(false)

  React.useEffect(() => {
    let live = true
    const timer = setTimeout(() => {
      quoteApi
        .list({ q: q.trim() || undefined, status: status || undefined, project_id: projectId, without_budget: withoutBudget })
        .then((r) => {
          if (!live) return
          setQuotes(r.quotes)
          setError(null)
        })
        .catch((e) => live && setError(errorText(e, t('quotes.loadFailed'))))
    }, q ? 250 : 0)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [projectId, q, status, withoutBudget, t, tick])

  const showStops = !!stopColumn && stopColumn.stops.some((stop) => stop.is_active)
  const quotes = allQuotes && stopColumn ? allQuotes.filter((quote) => matchesStop(stopColumn.stopFilter, quote.stop_id)) : allQuotes
  const filtered = q.trim() !== '' || status !== '' || withoutBudget
  return (
    <div className="space-y-3">
      <FormGrid data-testid="quote-filters">
        <label className="relative block">
          <Search className="pointer-events-none absolute left-2 top-2 h-4 w-4 text-text-tertiary" />
          <input
            aria-label={t('quotes.search')}
            placeholder={t('docs.search')}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className={cn(fieldClass, 'pl-8')}
          />
        </label>
        <select aria-label={t('docs.colStatus')} value={status} onChange={(e) => setStatus(e.target.value)} className={fieldClass}>
          {FILTERS.map((f) => (
            <option key={f} value={f}>
              {f === '' ? t('docs.allStatuses') : words.status(f)}
            </option>
          ))}
        </select>
        <select
          aria-label={t('docs.colBudget')}
          value={withoutBudget ? 'none' : ''}
          onChange={(e) => setWithoutBudget(e.target.value === 'none')}
          className={fieldClass}
        >
          <option value="">{t('quotes.budgetFilter')}</option>
          <option value="none">{t('quotes.onlyNoBudget')}</option>
        </select>
      </FormGrid>
      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      {quotes && quotes.length === 0 && (
        <p className="text-sm text-text-secondary" data-testid="quotes-empty">
          {filtered ? t('quotes.noMatch') : emptyText}
        </p>
      )}
      {quotes && quotes.length > 0 && (
        <div className="overflow-x-auto">
        <table className="phone-cards w-full text-sm" data-testid="quote-list">
          <thead>
            <tr className="border-b border-border text-left text-xs text-text-tertiary">
              <th className="py-1.5">{t('docs.colNumber')}</th>
              <th>{t('docs.colCustomer')}</th>
              {showProject && <th>{t('docs.colProject')}</th>}
              {showStops && <th>{stopColumn!.words.word}</th>}
              <th>{t('docs.colBudget')}</th>
              <th>{t('docs.colStatus')}</th>
              <th className="text-right">{t('docs.colNet')}</th>
              <th className="text-right">{t('docs.colGross')}</th>
              <th className="pl-4">{t('docs.colValidUntil')}</th>
              <th>{t('docs.colVersion')}</th>
            </tr>
          </thead>
          <tbody>
            {quotes.map((quote) => (
              <tr key={quote.id} className={`border-b border-border ${ROW}`} data-testid="quote-row">
                <td data-primary className="py-1.5">
                  <Link href={`/quotes/${quote.id}`} className={`inline-flex items-center gap-1 text-accent hover:underline ${ROW_LINK}`}>
                    <FileText className="h-3.5 w-3.5" /> {quote.number ?? t('docs.draft')}
                  </Link>
                </td>
                <td data-wide>{quote.customer_name ?? NO_VALUE}</td>
                {showProject && <td data-label={t('docs.colProject')}>{quote.project_name ?? NO_VALUE}</td>}
                {showStops && (
                  <td data-label={stopColumn!.words.word}>
                    <StopCell
                      projectId={quote.project_id ?? projectId ?? ''}
                      kind="document"
                      ids={[quote.id]}
                      title={quote.number ?? t('docs.draft')}
                      stopId={quote.stop_id}
                      stopName={quote.stop_name}
                      stops={stopColumn!.stops}
                      words={stopColumn!.words}
                      canMove={stopColumn!.canMove}
                      onMoved={async () => {
                        await stopColumn!.onMoved()
                        setTick((n) => n + 1)
                      }}
                    />
                  </td>
                )}
                <td data-testid="quote-budget" data-label={t('docs.colBudget')}>{quote.budget_id ? quote.budget_name ?? NO_VALUE : <span className="text-text-tertiary">{t('quotes.noBudget')}</span>}</td>
                <td data-label={t('docs.colStatus')}>
                  <StatusBadge status={quote.display_status} withdrawn={quote.withdrawn} />
                </td>
                <td data-label={t('docs.colNet')} className="text-right tabular-nums">{formatMoney(quote.net, quote.currency)}</td>
                <td data-label={t('docs.colGross')} className="text-right tabular-nums">{formatMoney(quote.gross, quote.currency)}</td>
                <td data-label={t('docs.colValidUntil')} className="pl-4">{shortDate(quote.valid_until)}</td>
                <td data-phone-hide>{quote.version}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
    </div>
  )
}

/** "Quotes from this budget: AN-2026-014 (sent), …" on the budget sheet. */
export function BudgetQuotesLine({ budgetId }: { budgetId: string }) {
  const t = useT()
  const words = useQuoteWords()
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
      {t('quotes.fromBudget')}{' '}
      {quotes.map((quote, index) => (
        <React.Fragment key={quote.id}>
          {index > 0 && ', '}
          <Link href={`/quotes/${quote.id}`} className="text-accent hover:underline">
            {quoteNumber(quote)}
          </Link>{' '}
          ({words.status(quote.display_status).toLowerCase()}
          {quote.withdrawn ? t('quotes.withdrawnSuffix') : ''})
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
  stopChoice,
}: {
  projectId: string
  budgetId?: string
  canEdit: boolean
  /** A reason this budget cannot be quoted, said beside the button (17c). */
  disabledReason?: string | null
  /** Multi-stop projects: the stops to choose from, and the one the screen is filtered to. */
  stopChoice?: StopChoice
}) {
  const t = useT()
  const words = useQuoteWords()
  const router = useRouter()
  const [open, setOpen] = React.useState(false)
  const why = !canEdit ? words.editReason : disabledReason ?? null
  return (
    <>
      <span className="inline-flex items-center gap-2">
        {why && <span className="text-xs text-text-tertiary" data-testid="create-quote-reason">{why}</span>}
        <Button size="sm" onClick={() => setOpen(true)} disabled={!!why} title={why ?? undefined} data-testid="create-quote">
          <Plus className="h-3.5 w-3.5" /> {t('quotes.create')}
        </Button>
      </span>
      <CreateQuoteDialog
        open={open}
        onOpenChange={setOpen}
        projectId={projectId}
        budgetId={budgetId}
        stopChoice={stopChoice}
        onCreated={(id) => router.push(`/quotes/${id}`)}
      />
    </>
  )
}

export interface StopChoice {
  stops: ProjectStop[]
  words: StopWords
  /** The stop the project screen is filtered to (a stop id, STOP_NONE or ''). */
  currentStopId?: string
}

export function CreateQuoteDialog({
  open,
  onOpenChange,
  projectId,
  budgetId,
  stopChoice,
  onCreated,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  projectId: string
  budgetId?: string
  stopChoice?: StopChoice
  onCreated: (id: string) => void
}) {
  const t = useT()
  const [options, setOptions] = React.useState<QuoteOptions | null>(null)
  const [customers, setCustomers] = React.useState<{ id: string; name: string }[]>([])
  const [chosenBudget, setChosenBudget] = React.useState('')
  const [partyId, setPartyId] = React.useState('')
  const [language, setLanguage] = useStartingLanguage(open, projectId, partyId)
  const [viewMode, setViewMode] = React.useState<'lines' | 'groups'>('lines')
  const [stopId, setStopId] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const activeStops = (stopChoice?.stops ?? []).filter((stop) => stop.is_active)
  const current = stopChoice?.currentStopId ?? ''

  // The stop the screen is filtered to is the one offered first.
  React.useEffect(() => {
    if (open) setStopId(current && current !== STOP_NONE && activeStops.some((stop) => stop.id === current) ? current : '')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, current])

  React.useEffect(() => {
    if (!open) return
    setError(null)
    let live = true
    quoteApi
      .options(projectId)
      .then((o) => {
        if (!live) return
        setOptions(o)
        setPartyId((current) => current || o.default_party_id || '')
        const preferred = o.budgets.find((b) => b.id === budgetId) ?? o.budgets[0]
        setChosenBudget(preferred?.id ?? '')
      })
      .catch((e) => live && setError(errorText(e, t('quotes.noBudgetsError'))))
    api
      .get<PartyPage>('/parties?role=customer&limit=200')
      .then((page) => live && setCustomers(page.parties.map((p) => ({ id: p.id, name: p.name }))))
      .catch(() => live && setCustomers([]))
    return () => {
      live = false
    }
  }, [open, projectId, budgetId, t])

  const budget: BudgetOption | undefined = options?.budgets.find((b) => b.id === chosenBudget)
  const why = !options
    ? null
    : options.budgets.length === 0
      ? t('quotes.noBudgetToQuote')
      : !budget
        ? t('quotes.chooseBudget')
        : !partyId
          ? t('docs.chooseCustomer')
          : null

  const create = async () => {
    if (!budget || !partyId) return
    setBusy(true)
    setError(null)
    try {
      const quote = await quoteApi.create({
        budget_id: budget.id,
        party_id: partyId,
        language,
        view_mode: viewMode,
        ...(stopId ? { stop_id: stopId } : {}),
      })
      onOpenChange(false)
      onCreated(quote.id)
    } catch (e) {
      setError(errorText(e, t('quotes.makeFailed')))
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
            <Dialog.Title className="text-sm font-semibold text-text-primary">{t('quotes.create')}</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('common.close')}>
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="text-xs text-text-secondary">
            {t('quotes.createText')}
          </Dialog.Description>
          <Field label={t('docs.colBudget')} hint={t('quotes.budgetHint')}>
            <select aria-label={t('docs.colBudget')} className={fieldClass} value={chosenBudget} onChange={(e) => setChosenBudget(e.target.value)} disabled={!options || options.budgets.length === 0}>
              {(options?.budgets ?? []).map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                  {b.is_primary ? t('quotes.primary') : ''}
                  {b.locked ? t('quotes.locked') : ''} · {formatMoney(b.net, b.currency)}
                </option>
              ))}
            </select>
          </Field>
          {budget && budget.extras_count > 0 && (
            <p data-testid="extras-notice" className="rounded-md border border-status-warning/40 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary">
              {t('quotes.extrasNotice', { count: budget.extras_count })}
            </p>
          )}
          {stopChoice && activeStops.length > 0 && (
            <Field label={stopChoice.words.word} hint={t('quotes.stopHint', { word: stopChoice.words.word })}>
              <select aria-label={stopChoice.words.word} data-testid="quote-stop" className={fieldClass} value={stopId} onChange={(e) => setStopId(e.target.value)}>
                <option value="">{t('quotes.stopAsBudget')}</option>
                {activeStops.map((stop) => (
                  <option key={stop.id} value={stop.id}>
                    {stop.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <Field label={t('docs.customer')} hint={t('quotes.customerHint')}>
            <select aria-label={t('docs.customer')} className={fieldClass} value={partyId} onChange={(e) => setPartyId(e.target.value)}>
              <option value="">{t('docs.choose')}</option>
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('docs.language')} hint={t('quotes.languageHint')}>
              <select aria-label={t('docs.language')} className={fieldClass} value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
                <option value="de">{t('docs.german')}</option>
                <option value="en">{t('docs.english')}</option>
              </select>
            </Field>
            <Field label={t('quotes.show')} hint={t('quotes.showHint')}>
              <select aria-label={t('quotes.show')} className={fieldClass} value={viewMode} onChange={(e) => setViewMode(e.target.value as 'lines' | 'groups')}>
                <option value="lines">{t('quotes.showLines')}</option>
                <option value="groups">{t('quotes.showGroups')}</option>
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
              {busy ? t('docs.making') : t('quotes.make')}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

/** "New quote" on Documents → Quotes (Q2 Part 4): a quote without a budget. */
export function NewQuoteButton({ canEdit }: { canEdit: boolean }) {
  const t = useT()
  const words = useQuoteWords()
  const router = useRouter()
  const [open, setOpen] = React.useState(false)
  const why = canEdit ? null : words.editReason
  return (
    <>
      <span className="inline-flex flex-wrap items-center gap-2">
        {why && (
          <span className="text-xs text-text-tertiary" data-testid="new-quote-reason">
            {why}
          </span>
        )}
        <Button size="sm" onClick={() => setOpen(true)} disabled={!!why} title={why ?? undefined} data-testid="new-quote">
          <Plus className="h-3.5 w-3.5" /> {t('quotes.new')}
        </Button>
      </span>
      <NewQuoteDialog open={open} onOpenChange={setOpen} onCreated={(id) => router.push(`/quotes/${id}`)} />
    </>
  )
}

/**
 * A quote from nothing: the customer, a project if there is one, the language
 * and a subject. It starts empty; lines, groups, catalog picks and fees are
 * added on the quote itself. Numbering, finalizing, versions and the PDF are
 * the same as for a quote made from a budget.
 */
export function NewQuoteDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCreated: (id: string) => void
}) {
  const t = useT()
  const [customers, setCustomers] = React.useState<{ id: string; name: string }[] | null>(null)
  const [projects, setProjects] = React.useState<{ id: string; name: string }[]>([])
  const [partyId, setPartyId] = React.useState('')
  const [projectId, setProjectId] = React.useState('')
  const [language, setLanguage] = useStartingLanguage(open, projectId, partyId)
  const [title, setTitle] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (!open) return
    setError(null)
    let live = true
    api
      .get<PartyPage>('/parties?role=customer&limit=200')
      .then((page) => live && setCustomers(page.parties.map((p) => ({ id: p.id, name: p.name }))))
      .catch(() => live && setCustomers([]))
    api
      .get<ProjectPage>('/projects?limit=200')
      .then((page) => live && setProjects(page.projects.map((p) => ({ id: p.id, name: p.name }))))
      .catch(() => live && setProjects([]))
    return () => {
      live = false
    }
  }, [open])

  // The defaults: a project's client and language, else the company's language.
  React.useEffect(() => {
    if (!open) return
    let live = true
    ;(projectId ? quoteApi.options(projectId) : quoteApi.optionsWithoutProject())
      .then((o) => {
        if (!live) return
        if (o.default_party_id) setPartyId((current) => current || o.default_party_id || '')
      })
      .catch(() => undefined)
    return () => {
      live = false
    }
  }, [open, projectId])

  const why = customers !== null && customers.length === 0
    ? t('docs.noCustomer')
    : !partyId
      ? t('docs.chooseCustomer')
      : !title.trim()
        ? t('docs.needSubject')
        : null

  const create = async () => {
    if (why) return
    setBusy(true)
    setError(null)
    try {
      const quote = await quoteApi.create({ party_id: partyId, project_id: projectId || null, language, title: title.trim() })
      onOpenChange(false)
      onCreated(quote.id)
    } catch (e) {
      setError(errorText(e, t('quotes.makeFailed')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-[min(46rem,94vw)] -translate-x-1/2 -translate-y-1/2 space-y-3 overflow-y-auto rounded-lg border border-border bg-bg-primary p-4 shadow-xl">
          <div className="flex items-center gap-2">
            <Dialog.Title className="text-sm font-semibold text-text-primary">{t('quotes.new')}</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('common.close')}>
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="text-xs text-text-secondary">
            {t('quotes.newText')}
          </Dialog.Description>
          <FormGrid data-testid="new-quote-grid">
            <Field label={t('docs.customer')}>
              <select aria-label={t('docs.customer')} className={fieldClass} value={partyId} onChange={(e) => setPartyId(e.target.value)}>
                <option value="">{t('docs.choose')}</option>
                {(customers ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={t('docs.project')} hint={t('quotes.projectHintNew')}>
              <select aria-label={t('docs.project')} className={fieldClass} value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                <option value="">{t('docs.noProject')}</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={t('docs.language')} hint={t('docs.languageHintPdf')}>
              <select aria-label={t('docs.language')} className={fieldClass} value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
                <option value="de">{t('docs.german')}</option>
                <option value="en">{t('docs.english')}</option>
              </select>
            </Field>
            <Field label={t('docs.subject')}>
              <input aria-label={t('docs.subject')} className={fieldClass} value={title} onChange={(e) => setTitle(e.target.value)} />
            </Field>
          </FormGrid>
          {error && (
            <p role="alert" className="text-xs text-status-error">
              {error}
            </p>
          )}
          <div className="flex flex-wrap items-center justify-end gap-2">
            {why && (
              <span className="text-xs text-text-tertiary" data-testid="new-quote-why">
                {why}
              </span>
            )}
            <Button size="sm" onClick={() => void create()} disabled={busy || !!why} title={why ?? undefined}>
              {busy ? t('docs.making') : t('quotes.make')}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
