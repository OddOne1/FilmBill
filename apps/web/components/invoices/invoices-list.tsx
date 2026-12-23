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
import type { PartyPage, ProjectPage } from '@/types'
import { ROW, ROW_LINK } from '@/components/shared/row-link'
import { useT } from '@/components/shared/i18n-provider'
import { useStartingLanguage } from '@/components/quotes/use-starting-language'
import { StopCell, type StopColumn } from '@/components/stops/stop-picker'
import { matchesStop } from '@/lib/stops'
import {
  creditNoteApi,
  INVOICE_FILTERS,
  invoiceApi,
  shortDate,
  useInvoiceWords,
  type DocKind,
  type InvoiceSummary,
} from './invoice-api'

export function InvoiceStatusBadge({ status }: { status: string }) {
  const words = useInvoiceWords()
  const tone =
    status === 'paid'
      ? 'bg-status-success/15 text-status-success'
      : status === 'overdue'
        ? 'bg-status-error/10 text-status-error'
        : status === 'draft' || status === 'cancelled' || status === 'superseded'
          ? 'bg-bg-secondary text-text-secondary'
          : status === 'partially_paid'
            ? 'bg-status-warning/15 text-status-warning'
            : 'bg-accent/10 text-accent'
  return (
    <span data-testid="invoice-status" className={cn('rounded px-1.5 py-0.5 text-[11px] font-medium', tone)}>
      {words.status(status)}
    </span>
  )
}

/**
 * The company's invoices or credit notes: search, then a status filter. The
 * payment state in the Status column is derived by the server from the
 * payments and credit notes; nothing here works it out (rule 2).
 */
export function InvoicesTable({
  kind,
  projectId,
  showProject = true,
  emptyText,
  stopColumn,
}: {
  kind: DocKind
  /** Only this project's documents (the project's Invoices tab). */
  projectId?: string
  showProject?: boolean
  emptyText?: string
  /** Multi-stop projects: the Stop column, the stop filter and Move…. */
  stopColumn?: StopColumn
}) {
  const t = useT()
  const words = useInvoiceWords()
  const [tick, setTick] = React.useState(0)
  const [allDocuments, setDocuments] = React.useState<InvoiceSummary[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [q, setQ] = React.useState('')
  const [status, setStatus] = React.useState('')
  const credit = kind === 'credit_note'
  const base = credit ? '/credit-notes' : '/invoices'

  React.useEffect(() => {
    let live = true
    const timer = setTimeout(() => {
      const list = credit ? creditNoteApi.list : invoiceApi.list
      list({ q: q.trim() || undefined, status: status || undefined, project_id: projectId })
        .then((r) => {
          if (!live) return
          setDocuments(r.documents)
          setError(null)
        })
        .catch((e) => live && setError(errorText(e, credit ? t('invoices.loadFailedCreditNotes') : t('invoices.loadFailedInvoices'))))
    }, q ? 250 : 0)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [credit, q, status, projectId, t, tick])

  const showStops = !!stopColumn && stopColumn.stops.some((stop) => stop.is_active)
  const documents =
    allDocuments && stopColumn ? allDocuments.filter((d) => matchesStop(stopColumn.stopFilter, d.stop_id)) : allDocuments

  const filtered = q.trim() !== '' || status !== ''
  const filters = credit ? (['', 'draft', 'finalized', 'sent'] as const) : INVOICE_FILTERS
  return (
    <div className="space-y-3">
      <FormGrid data-testid="invoice-filters">
        <label className="relative block">
          <Search className="pointer-events-none absolute left-2 top-2 h-4 w-4 text-text-tertiary" />
          <input
            aria-label={credit ? t('invoices.searchCreditNotes') : t('invoices.searchInvoices')}
            placeholder={t('docs.search')}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className={cn(fieldClass, 'pl-8')}
          />
        </label>
        <select aria-label={t('docs.colStatus')} value={status} onChange={(e) => setStatus(e.target.value)} className={fieldClass}>
          {filters.map((f) => (
            <option key={f} value={f}>
              {f === '' ? t('docs.allStatuses') : words.status(f)}
            </option>
          ))}
        </select>
      </FormGrid>
      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      {documents && documents.length === 0 && (
        <p className="text-sm text-text-secondary" data-testid="invoices-empty">
          {filtered
            ? credit
              ? t('invoices.noMatchCreditNotes')
              : t('invoices.noMatchInvoices')
            : emptyText
              ? emptyText
              : credit
              ? t('invoices.emptyCreditNotes')
              : t('invoices.emptyInvoices')}
        </p>
      )}
      {documents && documents.length > 0 && (
        <div className="overflow-x-auto">
          <table className="phone-cards w-full text-sm" data-testid="invoice-list">
            <thead>
              <tr className="border-b border-border text-left text-xs text-text-tertiary">
                <th className="py-1.5">{t('docs.colNumber')}</th>
                <th>{t('docs.colCustomer')}</th>
                {showProject && <th>{t('docs.colProject')}</th>}
                {showStops && <th>{stopColumn!.words.word}</th>}
                <th>{t('docs.colStatus')}</th>
                <th className="text-right">{t('docs.colGross')}</th>
                {!credit && <th className="text-right">{t('docs.colOpen')}</th>}
                <th className="pl-4">{t('docs.colDate')}</th>
                {!credit && <th>{t('docs.colDue')}</th>}
              </tr>
            </thead>
            <tbody>
              {documents.map((d) => (
                <tr key={d.id} className={`border-b border-border ${ROW}`} data-testid="invoice-row">
                  <td data-primary className="py-1.5">
                    <Link href={`${base}/${d.id}`} className={`inline-flex items-center gap-1 text-accent hover:underline ${ROW_LINK}`}>
                      <FileText className="h-3.5 w-3.5" /> {d.number ?? t('docs.draft')}
                    </Link>
                  </td>
                  <td data-wide>{d.customer_name ?? NO_VALUE}</td>
                  {showProject && <td data-label={t('docs.colProject')}>{d.project_name ?? NO_VALUE}</td>}
                  {showStops && (
                    <td data-label={stopColumn!.words.word}>
                      <StopCell
                        projectId={d.project_id ?? projectId ?? ''}
                        kind="document"
                        ids={[d.id]}
                        title={d.number ?? t('docs.draft')}
                        stopId={d.stop_id}
                        stopName={d.stop_name}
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
                  <td data-label={t('docs.colStatus')}>
                    <InvoiceStatusBadge status={d.display_status} />
                  </td>
                  <td data-label={t('docs.colGross')} className="text-right tabular-nums">{formatMoney(d.gross, d.currency)}</td>
                  {!credit && <td data-label={t('docs.colOpen')} className="text-right tabular-nums">{d.status === 'draft' ? NO_VALUE : formatMoney(d.open, d.currency)}</td>}
                  <td data-label={t('docs.colDate')} className="pl-4">{shortDate(d.document_date)}</td>
                  {!credit && <td data-label={t('docs.colDue')}>{shortDate(d.due_date)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export function NewInvoiceButton({ canEdit, projectId }: { canEdit: boolean; projectId?: string }) {
  const t = useT()
  const words = useInvoiceWords()
  const router = useRouter()
  const [open, setOpen] = React.useState(false)
  const why = canEdit ? null : words.editReason
  return (
    <>
      <span className="inline-flex flex-wrap items-center gap-2">
        {why && (
          <span className="text-xs text-text-tertiary" data-testid="new-invoice-reason">
            {why}
          </span>
        )}
        <Button size="sm" onClick={() => setOpen(true)} disabled={!!why} title={why ?? undefined} data-testid="new-invoice">
          <Plus className="h-3.5 w-3.5" /> {t('invoices.new')}
        </Button>
      </span>
      <NewInvoiceDialog open={open} onOpenChange={setOpen} presetProjectId={projectId} onCreated={(id) => router.push(`/invoices/${id}`)} />
    </>
  )
}

/**
 * An invoice from nothing: the customer, a project if there is one, the
 * language and a subject. It starts empty; lines are added on the invoice
 * itself. To invoice a quote, use “Create invoice” on the quote.
 */
export function NewInvoiceDialog({
  open,
  onOpenChange,
  onCreated,
  presetProjectId,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCreated: (id: string) => void
  /** Opened from a project: that project is already chosen. */
  presetProjectId?: string
}) {
  const t = useT()
  const [customers, setCustomers] = React.useState<{ id: string; name: string }[] | null>(null)
  const [projects, setProjects] = React.useState<{ id: string; name: string }[]>([])
  const [partyId, setPartyId] = React.useState('')
  const [projectId, setProjectId] = React.useState(presetProjectId ?? '')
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

  const why =
    customers !== null && customers.length === 0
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
      const doc = await invoiceApi.create({ party_id: partyId, project_id: projectId || null, language, title: title.trim() })
      onOpenChange(false)
      onCreated(doc.id)
    } catch (e) {
      setError(errorText(e, t('invoices.makeFailed')))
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
            <Dialog.Title className="text-sm font-semibold text-text-primary">{t('invoices.new')}</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('common.close')}>
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="text-xs text-text-secondary">
            {t('invoices.newText')}
          </Dialog.Description>
          <FormGrid data-testid="new-invoice-grid">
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
            <Field label={t('docs.project')} hint={t('docs.optional')}>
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
              <select aria-label={t('docs.language')} className={fieldClass} value={language} onChange={(e) => setLanguage(e.target.value as 'de' | 'en')}>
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
              <span className="text-xs text-text-tertiary" data-testid="new-invoice-why">
                {why}
              </span>
            )}
            <Button size="sm" onClick={() => void create()} disabled={busy || !!why} title={why ?? undefined}>
              {busy ? t('docs.making') : t('invoices.make')}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
