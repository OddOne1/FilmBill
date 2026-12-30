'use client'

import * as React from 'react'
import { fillFrom } from '@/lib/date-fields'
import Link from 'next/link'
import { Loader2, Plus, Search } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { useCompanyStore } from '@/stores/company-store'
import type { Party, PartyPage, Project, ProjectCreate, ProjectPage } from '@/types'
import {
  DAY_TYPE_LABELS,
  STATUS_LABELS,
  useProjectLabels,
  ProjectsNoAccess,
  ProjectsReadOnlyNotice,
  useProjectAccess,
} from './projects-chrome'
import { ROW, ROW_LINK } from '@/components/shared/row-link'
import { useT } from '@/components/shared/i18n-provider'
import { ImportFromCalendar } from '@/components/calendar-sync/import-from-calendar'

/**
 * The project list.
 *
 * **The search and the filters are the server's**: every change goes out as a
 * query string and the list renders what comes back, because a client-side
 * filter would only ever search the page it had already loaded.
 */

const STATUSES = Object.keys(STATUS_LABELS)

/** "5 shoot · 2 prep", in the order the day types are listed. The counts are
 *  the API's (`day_counts`); nothing here adds them up. */
function dayCountText(
  counts: Record<string, number> | undefined,
  label: (type: string) => string,
): string {
  if (!counts) return ''
  return Object.keys(DAY_TYPE_LABELS)
    .filter((type) => counts[type])
    .map((type) => `${counts[type]} ${label(type)}`)
    .join(' · ')
}

export default function ProjectsPage() {
  const t = useT()
  const labels = useProjectLabels()
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)
  const { loaded, canEdit, canViewParties, refused } = useProjectAccess()

  const [search, setSearch] = React.useState('')
  const [status, setStatus] = React.useState('')
  const [clientId, setClientId] = React.useState('')
  const [includeArchived, setIncludeArchived] = React.useState(false)
  const [page, setPage] = React.useState<ProjectPage | null>(null)
  const [clients, setClients] = React.useState<Party[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [loading, setLoading] = React.useState(true)
  const [adding, setAdding] = React.useState(false)

  const refresh = React.useCallback(async () => {
    const params = new URLSearchParams()
    if (search.trim()) params.set('search', search.trim())
    if (status) params.set('status', status)
    if (clientId) params.set('client_party_id', clientId)
    if (includeArchived) params.set('include_archived', 'true')
    params.set('limit', '100')
    try {
      setPage(await api.get<ProjectPage>(`/projects?${params.toString()}`))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('projects.loadFailed'))
    } finally {
      setLoading(false)
    }
  }, [search, status, clientId, includeArchived, t])

  React.useEffect(() => {
    if (!loaded || refused) return
    const handle = setTimeout(() => void refresh(), 250)
    return () => clearTimeout(handle)
  }, [loaded, refused, activeCompanyId, refresh])

  React.useEffect(() => {
    if (!loaded || !canViewParties) return
    void (async () => {
      try {
        const loadedClients = await api.get<PartyPage>('/parties?role=customer&limit=200')
        setClients(loadedClients?.parties ?? [])
      } catch {
        // The client filter and picker degrade to "no client"; the list is
        // what this screen is for.
      }
    })()
  }, [loaded, canViewParties, activeCompanyId])

  if (refused) return <ProjectsNoAccess />

  const rows = page?.projects ?? []

  return (
    <div className="max-w-6xl p-4 md:p-8">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-text-primary">{t('projects.title')}</h1>
          <p className="mt-1 text-sm text-text-secondary">
            {t('projects.subtitle')}
          </p>
        </div>
        {canEdit && (
          <button
            type="button"
            data-testid="projects-new"
            onClick={() => setAdding(true)}
            className="inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white"
          >
            <Plus className="h-3.5 w-3.5" /> {t('projects.new')}
          </button>
        )}
      </div>

      {loaded && !canEdit && <ProjectsReadOnlyNotice />}

      {adding && (
        <NewProjectForm
          clients={clients}
          onCancel={() => setAdding(false)}
          onCreated={() => {
            setAdding(false)
            void refresh()
          }}
        />
      )}

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <div className="relative min-w-[16rem] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-text-tertiary" />
          <Input
            aria-label={t('projects.search')}
            value={search}
            placeholder={t('projects.searchPlaceholder')}
            onChange={(event) => setSearch(event.target.value)}
            className="pl-8"
          />
        </div>
        <select
          aria-label={t('projects.filterStatus')}
          value={status}
          onChange={(event) => setStatus(event.target.value)}
          className="rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        >
          <option value="">{t('projects.allOpen')}</option>
          {STATUSES.map((value) => (
            <option key={value} value={value}>
              {labels.status(value)}
            </option>
          ))}
        </select>
        {canViewParties && (
          <select
            aria-label={t('projects.filterClient')}
            value={clientId}
            onChange={(event) => setClientId(event.target.value)}
            className="rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">{t('projects.allClients')}</option>
            {clients.map((client) => (
              <option key={client.id} value={client.id}>
                {client.name}
              </option>
            ))}
          </select>
        )}
        <label className="flex items-center gap-1.5 text-sm text-text-secondary">
          <input
            type="checkbox"
            checked={includeArchived}
            onChange={(event) => setIncludeArchived(event.target.checked)}
          />
          {t('projects.includeArchived')}
        </label>
      </div>

      {error && (
        <p role="alert" className="mt-4 text-sm text-danger">
          {error}
        </p>
      )}

      {loading ? (
        <div className="mt-8 flex items-center gap-2 text-sm text-text-secondary">
          <Loader2 className="h-4 w-4 animate-spin" /> {t('projects.loading')}
        </div>
      ) : rows.length === 0 ? (
        <p data-testid="projects-empty" className="mt-8 text-sm text-text-secondary">
          {search || status || clientId
            ? t('projects.noMatch')
            : canEdit
              ? t('projects.emptyCanEdit')
              : t('projects.empty')}
        </p>
      ) : (
        <table className="phone-cards mt-5 w-full text-sm">
          <thead>
            <tr className="border-b border-border text-left text-xs text-text-tertiary">
              <th className="py-2 pr-3 font-medium">{t('projects.colNumber')}</th>
              <th className="py-2 pr-3 font-medium">{t('projects.colName')}</th>
              <th className="py-2 pr-3 font-medium">{t('projects.colClient')}</th>
              <th className="py-2 pr-3 font-medium">{t('projects.colStatus')}</th>
              <th className="py-2 pr-3 font-medium">{t('projects.colDates')}</th>
              <th className="py-2 pr-3 font-medium">{t('projects.colDays')}</th>
              <th className="py-2 font-medium">{t('projects.colBudgets')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((project: Project) => (
              <tr
                key={project.id}
                data-testid="project-row"
                className={`border-b border-border/60 ${ROW}`}
              >
                <td data-label={t('projects.colNumber')} className="py-2 pr-3 font-mono text-xs text-text-secondary">
                  {project.project_number}
                </td>
                <td data-primary className="py-2 pr-3">
                  <Link
                    href={`/projects/${project.id}`}
                    className={`font-medium text-text-primary hover:underline ${ROW_LINK}`}
                  >
                    {project.name}
                  </Link>
                </td>
                <td data-label={t('projects.colClient')} className="py-2 pr-3 text-text-secondary">{project.client_name ?? '—'}</td>
                <td data-label={t('projects.colStatus')} className="py-2 pr-3 text-text-secondary">
                  {labels.status(project.status)}
                </td>
                <td data-label={t('projects.colDates')} className="py-2 pr-3 text-text-secondary">
                  {project.start_date}
                  {project.end_date ? ` – ${project.end_date}` : ''}
                </td>
                <td data-label={t('projects.colDays')} className="py-2 pr-3 text-text-secondary">
                  {dayCountText(project.day_counts, labels.dayTypeInline) || '—'}
                </td>
                <td data-label={t('projects.colBudgets')} className="py-2 text-text-secondary">{project.budget_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

function NewProjectForm({
  clients,
  onCancel,
  onCreated,
}: {
  clients: Party[]
  onCancel: () => void
  onCreated: (project: Project) => void
}) {
  const t = useT()
  const [name, setName] = React.useState('')
  const [clientId, setClientId] = React.useState('')
  const [startDate, setStartDate] = React.useState('')
  const [endDate, setEndDate] = React.useState('')
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  // Why the button is not live, said next to it (17c). Only what the server
  // would refuse anyway — a name and a start date.
  const missing = !name.trim()
    ? t('projects.needName')
    : !startDate
      ? t('projects.needStart')
      : null

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (missing) return
    setBusy(true)
    setError(null)
    const body: ProjectCreate = {
      name: name.trim(),
      start_date: startDate,
      status: 'planning',
      client_party_id: clientId || null,
      end_date: endDate || null,
    }
    try {
      onCreated(await api.post<Project>('/projects', body))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('projects.createFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form
      data-testid="project-new-form"
      onSubmit={submit}
      className="mt-5 grid gap-3 rounded-md border border-border bg-bg-secondary p-4 sm:grid-cols-2"
    >
      <div className="sm:col-span-2">
        <ImportFromCalendar
          onPick={(entry) => {
            setName(entry.title)
            setStartDate(entry.start_date)
            setEndDate(entry.end_date !== entry.start_date ? entry.end_date : '')
          }}
        />
      </div>
      <label className="text-xs text-text-secondary">
        {t('projects.fName')}
        <Input aria-label={t('projects.newName')} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="text-xs text-text-secondary">
        {t('projects.fClient')}
        <select
          aria-label={t('projects.fClient')}
          value={clientId}
          onChange={(e) => setClientId(e.target.value)}
          className="mt-1 block w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        >
          <option value="">{t('projects.noClientYet')}</option>
          {clients.map((client) => (
            <option key={client.id} value={client.id}>
              {client.name}
            </option>
          ))}
        </select>
      </label>
      <label className="text-xs text-text-secondary">
        {t('projects.startDate')}
        <Input
          aria-label={t('projects.startDate')}
          type="date"
          value={startDate}
          onChange={(e) => setStartDate(e.target.value)}
        />
      </label>
      <label className="text-xs text-text-secondary">
        {t('projects.endDateOptional')}
        <Input
          aria-label={t('projects.endDate')}
          type="date"
          value={endDate}
          min={startDate || undefined}
          onFocus={fillFrom(endDate, startDate, setEndDate)}
          onChange={(e) => setEndDate(e.target.value)}
        />
      </label>
      <div className="flex items-center gap-3 sm:col-span-2">
        <button
          type="submit"
          disabled={busy || missing !== null}
          className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {t('projects.create')}
        </button>
        <button type="button" onClick={onCancel} className="text-sm text-text-secondary">
          {t('common.cancel')}
        </button>
        {missing && (
          <span data-testid="project-new-why" className="text-xs text-text-tertiary">
            {missing}
          </span>
        )}
        {error && (
          <span role="alert" className="text-xs text-danger">
            {error}
          </span>
        )}
      </div>
    </form>
  )
}
