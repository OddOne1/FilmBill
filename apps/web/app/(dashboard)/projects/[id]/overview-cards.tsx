'use client'

import * as React from 'react'
import { api } from '@/lib/api'
import { quoteApi } from '@/components/quotes/quote-api'
import { invoiceApi } from '@/components/invoices/invoice-api'
import { deliverablesApi, type Deliverable } from '@/components/deliverables/deliverable-api'
import { usePermissions } from '@/hooks/use-permissions'
import { useT } from '@/components/shared/i18n-provider'
import { writeUrlParams } from '@/lib/use-url-state'
import { TasksCard as TasksCardBody } from '@/components/tasks/tasks-card'
import { useProjectLabels } from '../projects-chrome'
import { MoneyCard } from '@/components/stops/money-card'
import { NumbersCard } from '@/components/stops/numbers-card'
import type { Project } from '@/types'

/**
 * The cards on a project's Overview (Mathias, 2026-12-18: Overview should be
 * an overview of the project's information, not a form).
 *
 * **How another feature adds its card:** write the component here (or in its
 * own folder) and add ONE entry to `TOP_CARDS` (full width, above everything:
 * the budget feature's money card goes first) or `CARDS` (the two-column grid
 * below). A card gets the project; it fetches its own data, and draws nothing
 * (`null`) when the person has no right to it, so the Overview never shows an
 * empty frame. Nothing else in the page changes.
 */

export interface OverviewCardProps {
  project: Project
}

export function Card({
  title,
  action,
  children,
  testId,
}: {
  title: string
  action?: React.ReactNode
  children: React.ReactNode
  testId?: string
}) {
  return (
    <section data-testid={testId} className="rounded-lg border border-border bg-bg-secondary p-4">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-text-primary">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  )
}

/** A link inside a card that opens one of the project's tabs. */
function TabLink({ tab, sub, children }: { tab: string; sub?: string; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={() => writeUrlParams({ tab, sub: sub ?? null, strip: null })}
      className="text-xs font-medium text-accent hover:underline max-md:py-2"
    >
      {children}
    </button>
  )
}

/** Client, dates, status, description, notes: what the project is. */
export function BasicsCard({ project }: OverviewCardProps) {
  const t = useT()
  const labels = useProjectLabels()
  return (
    <Card title={t('ov.basics')} testId="ov-basics">
      <dl className="grid grid-cols-[6.5rem_1fr] gap-y-1.5 text-sm">
        <dt className="text-text-tertiary">{t('projects.fClient')}</dt>
        <dd className="min-w-0 break-words text-text-primary">{project.client_name ?? '—'}</dd>
        <dt className="text-text-tertiary">{t('projects.fStatus')}</dt>
        <dd className="text-text-primary">{labels.status(project.status)}</dd>
        <dt className="text-text-tertiary">{t('projects.colDates')}</dt>
        <dd className="text-text-primary">
          {project.start_date}
          {project.end_date ? ` – ${project.end_date}` : ''}
        </dd>
        {project.description && (
          <>
            <dt className="text-text-tertiary">{t('projects.fDescription')}</dt>
            <dd className="min-w-0 break-words text-text-primary">{project.description}</dd>
          </>
        )}
        {project.notes && (
          <>
            <dt className="text-text-tertiary">{t('projects.fNotes')}</dt>
            <dd className="min-w-0 whitespace-pre-wrap break-words text-text-primary">{project.notes}</dd>
          </>
        )}
      </dl>
    </Card>
  )
}

interface DayRow {
  id: string
  date: string
  type: string
  location: string | null
  is_active: boolean
}

/** The next production days, so "what is coming up" is the first thing seen. */
export function NextDaysCard({ project }: OverviewCardProps) {
  const t = useT()
  const [days, setDays] = React.useState<DayRow[] | null>(null)
  React.useEffect(() => {
    let cancelled = false
    api
      .get<{ days: DayRow[] }>(`/projects/${project.id}/days`)
      .then((r) => !cancelled && setDays(r?.days ?? []))
      .catch(() => !cancelled && setDays([]))
    return () => {
      cancelled = true
    }
  }, [project.id, project.updated_at])
  const today = new Date().toISOString().slice(0, 10)
  const upcoming = (days ?? []).filter((d) => d.is_active && d.date >= today).slice(0, 5)
  return (
    <Card title={t('ov.nextDays')} testId="ov-days" action={<TabLink tab="calendar">{t('ov.openCalendar')}</TabLink>}>
      {days === null ? null : upcoming.length === 0 ? (
        <p className="text-sm text-text-tertiary">{t('ov.noUpcomingDays')}</p>
      ) : (
        <ul className="space-y-1 text-sm">
          {upcoming.map((d) => (
            <li key={d.id} className="flex flex-wrap items-baseline gap-x-2">
              <span className="font-mono text-xs text-text-secondary">{d.date}</span>
              <span className="text-text-primary">{d.type}</span>
              {d.location && <span className="text-text-tertiary">· {d.location}</span>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

/**
 * Quotes and invoices at a glance, as counts: how many, how many still wait
 * for the customer, how many invoices are open and how many of those are
 * overdue. No amounts: money on the Overview is the budget feature's card.
 */
export function DocumentsCard({ project }: OverviewCardProps) {
  const t = useT()
  const { can } = usePermissions()
  const canQuotes = can('quotes.view')
  const canInvoices = can('invoices.view')
  const [counts, setCounts] = React.useState<{
    quotes: number
    waiting: number
    invoices: number
    open: number
    overdue: number
  } | null>(null)
  React.useEffect(() => {
    if (!canQuotes && !canInvoices) return
    let cancelled = false
    void (async () => {
      const [q, i] = await Promise.all([
        canQuotes ? quoteApi.list({ project_id: project.id }).catch(() => null) : null,
        canInvoices ? invoiceApi.list({ project_id: project.id }).catch(() => null) : null,
      ])
      if (cancelled) return
      const today = new Date().toISOString().slice(0, 10)
      const quotes = q?.quotes ?? []
      const invoices = i?.documents ?? []
      setCounts({
        quotes: quotes.length,
        waiting: quotes.filter((x) => x.display_status === 'sent').length,
        invoices: invoices.length,
        open: invoices.filter((x) => x.open && Number(x.open) > 0).length,
        overdue: invoices.filter((x) => x.open && Number(x.open) > 0 && x.due_date && x.due_date < today).length,
      })
    })()
    return () => {
      cancelled = true
    }
  }, [project.id, canQuotes, canInvoices])
  if (!canQuotes && !canInvoices) return null
  return (
    <Card title={t('ov.documents')} testId="ov-documents" action={<TabLink tab="documents">{t('ov.openDocuments')}</TabLink>}>
      {counts === null ? null : (
        <ul className="space-y-1 text-sm text-text-primary">
          {canQuotes && (
            <li data-testid="ov-quotes">
              {t('ov.quotesLine', { count: counts.quotes, waiting: counts.waiting })}
            </li>
          )}
          {canInvoices && (
            <li data-testid="ov-invoices">
              {t('ov.invoicesLine', { count: counts.invoices, open: counts.open })}
              {counts.overdue > 0 && (
                <span data-testid="ov-overdue" className="ml-1 font-medium text-status-error">
                  {t('ov.overdue', { count: counts.overdue })}
                </span>
              )}
            </li>
          )}
        </ul>
      )}
    </Card>
  )
}

/** What the project still owes the customer. */
export function DeliverablesCard({ project }: OverviewCardProps) {
  const t = useT()
  const [rows, setRows] = React.useState<Deliverable[] | null>(null)
  React.useEffect(() => {
    let cancelled = false
    deliverablesApi
      .list(project.id)
      .then((r) => !cancelled && setRows(r?.deliverables ?? []))
      .catch(() => !cancelled && setRows([]))
    return () => {
      cancelled = true
    }
  }, [project.id])
  if (rows !== null && rows.length === 0) return null
  const active = (rows ?? []).filter((r) => r.is_active)
  const delivered = active.filter((r) => r.status === 'delivered').length
  const late = active.filter((r) => r.late).length
  return (
    <Card title={t('ov.deliverables')} testId="ov-deliverables" action={<TabLink tab="deliverables">{t('ov.openDeliverables')}</TabLink>}>
      {rows === null ? null : (
        <p className="text-sm text-text-primary">
          {t('ov.deliveredLine', { done: delivered, total: active.length })}
          {late > 0 && (
            <span data-testid="ov-late" className="ml-1 font-medium text-status-error">
              {t('ov.late', { count: late })}
            </span>
          )}
        </p>
      )}
    </Card>
  )
}

/** Tasks (N2): the project's to-do list, with a daily reminder. */
export function TasksCard({ project }: OverviewCardProps) {
  return <TasksCardBody project={project} Frame={Card} />
}

/** Full-width cards above everything else (the budget feature's money card goes here). */
export const TOP_CARDS: React.ComponentType<OverviewCardProps>[] = [MoneyCard, NumbersCard]

/** The two-column grid, in reading order (the notes feature's tasks card goes here). */
export const CARDS: React.ComponentType<OverviewCardProps>[] = [
  BasicsCard,
  TasksCard,
  NextDaysCard,
  DocumentsCard,
  DeliverablesCard,
]

