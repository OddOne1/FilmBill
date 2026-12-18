'use client'

import * as React from 'react'
import { fillFrom } from '@/lib/date-fields'
import Link from 'next/link'
import { useParams } from 'next/navigation'
import { ArrowLeft, Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { useCompanyStore } from '@/stores/company-store'
import type { Party, PartyPage, Project, ProjectUpdate } from '@/types'
import {
  ProjectsNoAccess,
  ProjectsReadOnlyNotice,
  STATUS_LABELS,
  useProjectAccess,
  useProjectLabels,
} from '../projects-chrome'
import { DaysTab } from './days-tab'
import { BudgetsTab } from './budgets-tab'
import { CrewTab } from './crew-tab'
import { GearTab } from './gear-tab'
import { LocationsTab } from './locations-tab'
import { DeleteProject } from './delete-project'
import { CallSheetsList } from '@/components/callsheet/call-sheets-list'
import { CreateQuoteButton, QuotesTable } from '@/components/quotes/quotes-list'
import { InvoicesTable, NewInvoiceButton } from '@/components/invoices/invoices-list'
import { DeliverablesTab } from '@/components/deliverables/deliverables-tab'
import { usePermissions } from '@/hooks/use-permissions'
import { TimeTab } from '@/components/time/time-tab'
import { ProjectSettings } from '@/components/time/project-settings'
import { FinanceAccessSection } from '@/components/finance/finance-access'
import { ProjectCalendarSync } from '@/components/calendar-sync/project-calendar-sync'
import { StopsPanel } from '@/components/stops/stops-panel'
import { StopPicker, useStopFilter } from '@/components/stops/stop-picker'
import { useProjectStops } from '@/components/stops/use-project-stops'
import { STOP_WORD_CHOICES, stopWords, type StopWords } from '@/lib/stops'
import type { ProjectStop } from '@/types'
import { useUrlSearch, writeUrlParams } from '@/lib/use-url-state'
import { TabStrip } from '@/components/shared/tab-strip'
import {
  SUB_TABS,
  SUB_TAB_LABEL,
  TOP_TABS,
  TOP_TAB_LABEL,
  resolveProjectTab,
  type SubTab,
  type TopTab,
} from '@/lib/project-tabs'
import { useT } from '@/components/shared/i18n-provider'

/**
 * One project: Overview · Calendar · Crew · Gear · Budgets.
 *
 * UI-3 part 5 (D202): the tab is held in the address (`?tab=calendar`), as
 * is the open strip (`&strip=<id>`), so a reload or a pasted link lands on
 * the same place. The Calendar tab was called Days: `?tab=days` still opens
 * it. The Crew tab is there
 * for a role that may see contacts (D111: staff see the calendar, not the
 * crew); the Gear tab for a role that may see the gear list (staff do).
 *
 * The status has its own control because it has its own endpoint (and its
 * own audit action): "went active on the 3rd" is a different question from
 * "somebody corrected the name".
 */

/** Project → Invoices: this project's invoices and credit notes, and New invoice for it. */
function ProjectInvoices({
  projectId,
  canEdit,
  stops,
  words,
  stopFilter,
  canMove,
  onMoved,
}: {
  projectId: string
  canEdit: boolean
  stops: ProjectStop[]
  words: StopWords
  stopFilter: string
  canMove: boolean
  onMoved: () => void | Promise<void>
}) {
  const t = useT()
  return (
    <section className="mt-5 space-y-6" aria-label={t('projects.invoices')}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-semibold text-text-primary">{t('projects.invoices')}</h2>
          <span className="ml-auto">
            <NewInvoiceButton canEdit={canEdit} projectId={projectId} />
          </span>
        </div>
        <InvoicesTable
          kind="invoice"
          projectId={projectId}
          showProject={false}
          stopColumn={{ stops, words, stopFilter, canMove, onMoved }}
          emptyText={t('projects.noInvoices')}
        />
      </div>
      <div className="space-y-3">
        <h2 className="text-sm font-semibold text-text-primary">{t('projects.creditNotes')}</h2>
        <InvoicesTable
          kind="credit_note"
          projectId={projectId}
          showProject={false}
          stopColumn={{ stops, words, stopFilter, canMove, onMoved }}
          emptyText={t('projects.noCreditNotes')}
        />
      </div>
    </section>
  )
}

export default function ProjectDetailPage() {
  const t = useT()
  const labels = useProjectLabels()
  const params = useParams<{ id: string }>()
  const projectId = params.id
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)
  const access = useProjectAccess()
  const { can } = usePermissions()
  const [project, setProject] = React.useState<Project | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [showRetired, setShowRetired] = React.useState(false)
  const stopList = useProjectStops(projectId, access.loaded && !access.refused, showRetired)
  const [stopFilter, setStopFilter] = useStopFilter()
  const search = useUrlSearch()
  const requested = resolveProjectTab(search.get('tab'), search.get('sub'))
  const tab: TopTab = requested.tab
  // Which sub tabs this person may open: each is the right its own screen
  // already needed as a tab of its own.
  const subAllowed: Record<SubTab, boolean> = {
    crew: access.canViewParties,
    gear: access.canViewDevices,
    callsheets: can('callsheets.view'),
    quotes: can('quotes.view'),
    invoices: can('invoices.view'),
  }
  const subTabs = (SUB_TABS[tab] ?? []).filter((key) => subAllowed[key])
  // A sub tab the person may not open (or none named) is the first they may.
  const sub: SubTab | null =
    requested.sub && subTabs.includes(requested.sub) ? requested.sub : (subTabs[0] ?? null)
  // The tabs drawn: a tab with sub tabs needs at least one of them.
  const visibleTabs = TOP_TABS.filter((key) => {
    if (key === 'locations') return can('locations.view')
    if (key === 'time') return access.canViewParties
    const subs = SUB_TABS[key]
    return !subs || subs.some((s) => subAllowed[s])
  })
  // The Crew and Gear tabs' "Open on the calendar": one history entry, so
  // Back returns to the tab the person came from.
  const openOnCalendar = (stripId: string) => writeUrlParams({ tab: 'calendar', sub: null, strip: stripId })

  const load = React.useCallback(async () => {
    try {
      setProject(await api.get<Project>(`/projects/${projectId}`))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('projects.loadOneFailed'))
    }
  }, [projectId, t])

  React.useEffect(() => {
    if (!access.loaded || access.refused) return
    void load()
  }, [access.loaded, access.refused, activeCompanyId, load])

  if (access.refused) return <ProjectsNoAccess title={t('projects.titleOne')} />

  const stops = stopList.data?.stops ?? []
  const words = project ? stopWords(project, t) : stopWords({ stop_label: null, stop_label_plural: null }, t)
  const hasStops = stops.some((stop) => stop.is_active)
  const reloadStops = async () => {
    await stopList.reload()
    await load()
  }

  return (
    // The calendar takes the full width (B2a): a month of strips in a narrow
    // centred column is the screen Mathias could not work with.
    <div className={tab === 'calendar' ? 'px-8 pb-6 pt-3' : 'max-w-6xl p-8'}>
      {/* UI-3 part 5: the way back and the project's name share one row, so
          the calendar starts higher on the screen. */}
      {(error || !project) && (
        <Link
          href="/projects"
          className="inline-flex items-center gap-1 text-xs text-text-secondary hover:text-text-primary"
        >
          <ArrowLeft className="h-3 w-3" /> {t('projects.title')}
        </Link>
      )}

      {error && (
        <p role="alert" className="mt-4 text-sm text-danger">
          {error}
        </p>
      )}

      {!project ? (
        !error && (
          <div className="mt-8 flex items-center gap-2 text-sm text-text-secondary">
            <Loader2 className="h-4 w-4 animate-spin" /> {t('projects.loadingOne')}
          </div>
        )
      ) : (
        <>
          <div className="flex flex-wrap items-baseline gap-3">
            <Link
              href="/projects"
              className="inline-flex items-center gap-1 self-center text-xs text-text-secondary hover:text-text-primary"
            >
              <ArrowLeft className="h-3 w-3" /> {t('projects.title')}
            </Link>
            <h1 className="text-lg font-semibold text-text-primary">{project.name}</h1>
            <span className="font-mono text-xs text-text-tertiary">
              {project.project_number}
            </span>
            <span
              data-testid="project-status"
              className="rounded bg-bg-secondary px-2 py-0.5 text-xs text-text-secondary"
            >
              {labels.status(project.status)}
            </span>
            {hasStops && <StopPicker stops={stops} words={words} value={stopFilter} onChange={setStopFilter} />}
          </div>

          {access.loaded && !access.canEdit && <ProjectsReadOnlyNotice />}

          <TabStrip
            className="mt-3"
            label={t('projects.tabsLabel')}
            items={visibleTabs.map((key) => ({ key, label: t(TOP_TAB_LABEL[key]) }))}
            value={tab}
            // A tab change drops the strip and the sub tab: they belong to
            // the tab they were opened on.
            onChange={(key) => writeUrlParams({ tab: key === 'overview' ? null : key, sub: null, strip: null })}
          />
          {subTabs.length > 1 && sub && (
            <TabStrip
              variant="sub"
              label={t(TOP_TAB_LABEL[tab])}
              items={subTabs.map((key) => ({ key, label: t(SUB_TAB_LABEL[key]) }))}
              value={sub}
              onChange={(key) => writeUrlParams({ tab, sub: key, strip: null })}
            />
          )}

          {tab === 'overview' && (
            <OverviewTab
              project={project}
              canEdit={access.canEdit}
              canViewParties={access.canViewParties}
              onSaved={setProject}
              words={words}
              stopsPanel={
                <StopsPanel
                  project={project}
                  words={words}
                  list={stopList.data}
                  failed={stopList.failed}
                  canEdit={access.canEdit}
                  canViewParties={access.canViewParties}
                  showRetired={showRetired}
                  onShowRetired={setShowRetired}
                  reload={reloadStops}
                />
              }
            />
          )}
          {tab === 'calendar' && <DaysTab
              project={project}
              canEdit={access.canEdit}
              onChanged={load}
              stops={stops}
              words={words}
              stopFilter={stopFilter}
            />}
          {tab === 'resources' && sub === 'crew' && (
            <CrewTab
              project={project}
              canEdit={access.canEdit}
              onOpenStrip={openOnCalendar}
            />
          )}
          {tab === 'time' && access.canViewParties && <TimeTab project={project} canEdit={access.canEdit} />}
          {tab === 'resources' && sub === 'gear' && (
            <GearTab
              project={project}
              canEdit={access.canEdit}
              onOpenStrip={openOnCalendar}
            />
          )}
          {tab === 'locations' && can('locations.view') && (
            <LocationsTab project={project} canEdit={access.canEdit} />
          )}
          {tab === 'documents' && sub === 'callsheets' && (
            <CallSheetsList projectId={project.id} canEdit={can('callsheets.edit')} stopFilter={stopFilter} />
          )}
          {tab === 'budgets' && (
            <BudgetsTab project={project} stops={stops} words={words} stopFilter={stopFilter} onMoved={reloadStops} />
          )}
          {tab === 'documents' && sub === 'quotes' && (
            <ProjectQuotes
              projectId={project.id}
              canEdit={can('quotes.edit')}
              stops={stops}
              words={words}
              stopFilter={stopFilter}
              onMoved={reloadStops}
            />
          )}
          {tab === 'documents' && sub === 'invoices' && (
            <ProjectInvoices
              projectId={project.id}
              canEdit={can('invoices.edit')}
              stops={stops}
              words={words}
              stopFilter={stopFilter}
              canMove={can('invoices.edit') && access.canEdit}
              onMoved={reloadStops}
            />
          )}
          {tab === 'deliverables' && <DeliverablesTab projectId={project.id} canEdit={access.canEdit} />}
          {tab === 'settings' && (
            <div className="space-y-6">
              <ProjectSettings project={project} canEdit={access.canEdit} onSaved={setProject} />
              <FinanceAccessSection projectId={project.id} />
              <div className="max-w-2xl">
                <ProjectCalendarSync projectId={project.id} />
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}

function OverviewTab({
  project,
  canEdit,
  canViewParties,
  onSaved,
  words,
  stopsPanel,
}: {
  project: Project
  canEdit: boolean
  canViewParties: boolean
  onSaved: (project: Project) => void
  words: StopWords
  stopsPanel: React.ReactNode
}) {
  const t = useT()
  const labels = useProjectLabels()
  const [draft, setDraft] = React.useState<ProjectUpdate>({})
  const [clients, setClients] = React.useState<Party[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  React.useEffect(() => {
    setDraft({})
  }, [project.id, project.updated_at])

  React.useEffect(() => {
    if (!canEdit || !canViewParties) return
    void (async () => {
      try {
        const page = await api.get<PartyPage>('/parties?role=customer&limit=200')
        setClients(page?.parties ?? [])
      } catch {
        // Without the list the client stays as it is.
      }
    })()
  }, [canEdit, canViewParties])

  const value = <K extends keyof ProjectUpdate>(key: K) =>
    (key in draft ? draft[key] : (project as unknown as ProjectUpdate)[key]) ?? ''

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      onSaved(await api.patch<Project>(`/projects/${project.id}`, draft))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('projects.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  const changeStatus = async (status: string) => {
    setError(null)
    try {
      onSaved(await api.post<Project>(`/projects/${project.id}/status`, { status }))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('projects.statusFailed'))
    }
  }

  const dirty = Object.keys(draft).length > 0

  if (!canEdit) {
    return (
      <>
      <dl className="mt-5 grid max-w-2xl grid-cols-[10rem_1fr] gap-y-2 text-sm">
        <dt className="text-text-tertiary">{t('projects.fClient')}</dt>
        <dd className="text-text-primary">{project.client_name ?? '—'}</dd>
        <dt className="text-text-tertiary">{t('projects.colDates')}</dt>
        <dd className="text-text-primary">
          {project.start_date}
          {project.end_date ? ` – ${project.end_date}` : ''}
        </dd>
        <dt className="text-text-tertiary">{t('projects.fDescription')}</dt>
        <dd className="text-text-primary">{project.description || '—'}</dd>
        <dt className="text-text-tertiary">{t('projects.fNotes')}</dt>
        <dd className="whitespace-pre-wrap text-text-primary">{project.notes || '—'}</dd>
      </dl>
        {stopsPanel}
      </>
    )
  }

  return (
    <>
    <div className="mt-5 grid max-w-3xl gap-3 sm:grid-cols-2">
      <label className="text-xs text-text-secondary">
        {t('projects.fName')}
        <Input
          aria-label={t('projects.fName')}
          value={String(value('name'))}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })}
        />
      </label>
      <label className="text-xs text-text-secondary">
        {t('projects.fStatus')}
        <select
          aria-label={t('projects.fStatus')}
          value={project.status}
          onChange={(e) => void changeStatus(e.target.value)}
          className="mt-1 block w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        >
          {Object.keys(STATUS_LABELS).map((status) => (
            <option key={status} value={status}>
              {labels.status(status)}
            </option>
          ))}
        </select>
      </label>
      <label className="text-xs text-text-secondary">
        {t('projects.fClient')}
        {canViewParties ? (
          <select
            aria-label={t('projects.fClient')}
            value={String(value('client_party_id'))}
            onChange={(e) => setDraft({ ...draft, client_party_id: e.target.value || null })}
            className="mt-1 block w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">{t('projects.noClient')}</option>
            {project.client_party_id &&
              !clients.some((client) => client.id === project.client_party_id) && (
                <option value={project.client_party_id}>{project.client_name}</option>
              )}
            {clients.map((client) => (
              <option key={client.id} value={client.id}>
                {client.name}
              </option>
            ))}
          </select>
        ) : (
          <span className="mt-1 block text-sm text-text-primary">
            {project.client_name ?? '—'}{' '}
            <span className="text-xs text-text-tertiary">
              {t('projects.needsContacts')}
            </span>
          </span>
        )}
      </label>
      <div />
      <label className="text-xs text-text-secondary">
        {t('projects.startDate')}
        <Input
          aria-label={t('projects.startDate')}
          type="date"
          value={String(value('start_date'))}
          onChange={(e) => setDraft({ ...draft, start_date: e.target.value })}
        />
      </label>
      <label className="text-xs text-text-secondary">
        {t('projects.endDate')}
        <Input
          aria-label={t('projects.endDate')}
          type="date"
          value={String(value('end_date'))}
          min={String(value('start_date')) || undefined}
          onFocus={fillFrom(String(value('end_date')), String(value('start_date')), (next) =>
            setDraft({ ...draft, end_date: next }),
          )}
          onChange={(e) => setDraft({ ...draft, end_date: e.target.value || null })}
        />
      </label>
      <label className="text-xs text-text-secondary sm:col-span-2">
        {t('projects.fDescription')}
        <Input
          aria-label={t('projects.fDescription')}
          value={String(value('description'))}
          onChange={(e) => setDraft({ ...draft, description: e.target.value })}
        />
      </label>
      <label className="text-xs text-text-secondary sm:col-span-2">
        {t('projects.fNotes')}
        <textarea
          aria-label={t('projects.fNotes')}
          value={String(value('notes'))}
          onChange={(e) => setDraft({ ...draft, notes: e.target.value })}
          rows={4}
          className="mt-1 block w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        />
      </label>
      <fieldset className="grid gap-3 sm:col-span-2 sm:grid-cols-2">
        <legend className="text-xs text-text-secondary">
          {t('stops.wordSetting')} <span className="text-text-tertiary">· {t('stops.wordSettingHint')}</span>
        </legend>
        <label className="text-xs text-text-secondary">
          {t('stops.wordSingular')}
          <Input
            aria-label={t('stops.wordSingular')}
            data-testid="stop-label-singular"
            list="stop-word-choices"
            value={String(value('stop_label'))}
            placeholder={words.word}
            onChange={(e) => {
              const next = e.target.value
              const known = STOP_WORD_CHOICES.find((c) => c.singular === next)
              setDraft({ ...draft, stop_label: next, ...(known ? { stop_label_plural: known.plural } : {}) })
            }}
          />
          <datalist id="stop-word-choices">
            {STOP_WORD_CHOICES.map((c) => (
              <option key={c.singular} value={c.singular} />
            ))}
          </datalist>
        </label>
        <label className="text-xs text-text-secondary">
          {t('stops.wordPlural')}
          <Input
            aria-label={t('stops.wordPlural')}
            data-testid="stop-label-plural"
            value={String(value('stop_label_plural'))}
            placeholder={words.words}
            onChange={(e) => setDraft({ ...draft, stop_label_plural: e.target.value })}
          />
        </label>
      </fieldset>
      <div className="flex items-center gap-3 sm:col-span-2">
        <button
          type="button"
          onClick={() => void save()}
          disabled={!dirty || busy}
          className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {t('common.save')}
        </button>
        {!dirty && <span className="text-xs text-text-tertiary">{t('projects.nothingChanged')}</span>}
        {error && (
          <span role="alert" className="text-xs text-danger">
            {error}
          </span>
        )}
      </div>
      <DeleteProject project={project} onArchive={() => changeStatus('archived')} />
    </div>
    {stopsPanel}
    </>
  )
}


/** Project → Quotes (Q1): this project's quotes and Create quote. */
function ProjectQuotes({
  projectId,
  canEdit,
  stops,
  words,
  stopFilter,
  onMoved,
}: {
  projectId: string
  canEdit: boolean
  stops: ProjectStop[]
  words: StopWords
  stopFilter: string
  onMoved: () => void | Promise<void>
}) {
  const t = useT()
  return (
    <section className="mt-5 space-y-3" aria-label={t('projects.quotes')}>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold text-text-primary">{t('projects.quotes')}</h2>
        <span className="ml-auto">
          <CreateQuoteButton projectId={projectId} canEdit={canEdit} stopChoice={{ stops, words, currentStopId: stopFilter }} />
        </span>
      </div>
      <QuotesTable
        projectId={projectId}
        showProject={false}
        stopColumn={{ stops, words, stopFilter, canMove: canEdit, onMoved }}
        emptyText={t('projects.noQuotes')}
      />
    </section>
  )
}
