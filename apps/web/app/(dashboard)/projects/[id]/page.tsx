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
import { ProjectDetailsForm } from './details-form'
import { ProjectOverview } from './overview-tab'
import { CallSheetsList } from '@/components/callsheet/call-sheets-list'
import { CreateQuoteButton, QuotesTable } from '@/components/quotes/quotes-list'
import { InvoicesTable, NewInvoiceButton } from '@/components/invoices/invoices-list'
import { DeliverablesTab } from '@/components/deliverables/deliverables-tab'
import { NotesTab } from '@/components/notes/notes-tab'
import { VaultBrowser } from '@/components/vault/vault-browser'
import { ReceiptsList } from '@/components/receipts/receipts-list'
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
    receipts: can('receipts.view'),
    notes: can('notes.view'),
    files: can('vault.view'),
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
    <div className={tab === 'calendar' ? 'px-4 md:px-8 pb-6 pt-3' : 'max-w-6xl p-4 md:p-8'}>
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
          {/* Name, stop, status, and the number at the far end. The stop
              belongs to the name: it decides what every tab below shows. On a
              wide screen it is one row (a long name wraps inside itself, a
              long stop name is cut off); below that the row wraps. */}
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-2 lg:flex-nowrap">
            <Link
              href="/projects"
              className="inline-flex shrink-0 items-center gap-1 self-center text-xs text-text-secondary hover:text-text-primary"
            >
              <ArrowLeft className="h-3 w-3" /> {t('projects.title')}
            </Link>
            <h1 className="min-w-0 break-words text-lg font-semibold text-text-primary">{project.name}</h1>
            {hasStops && <StopPicker stops={stops} words={words} value={stopFilter} onChange={setStopFilter} />}
            <span
              data-testid="project-status"
              className="shrink-0 rounded bg-bg-secondary px-2 py-0.5 text-xs text-text-secondary"
            >
              {labels.status(project.status)}
            </span>
            <span data-testid="project-number" className="ml-auto shrink-0 font-mono text-xs text-text-tertiary">
              {project.project_number}
            </span>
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
            <ProjectOverview
              project={project}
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
              canPickParty={access.canViewParties}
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
          {tab === 'documents' && sub === 'notes' && (
            <NotesTab project={project} stops={stops} words={words} stopFilter={stopFilter} />
          )}
          {tab === 'documents' && sub === 'receipts' && <ReceiptsList projectId={project.id} />}
          {tab === 'documents' && sub === 'files' && <VaultBrowser projectId={project.id} />}
          {tab === 'deliverables' && <DeliverablesTab projectId={project.id} canEdit={access.canEdit} />}
          {tab === 'settings' && (
            <div className="space-y-6">
              <ProjectDetailsForm
                project={project}
                canEdit={access.canEdit}
                canViewParties={access.canViewParties}
                onSaved={setProject}
                words={words}
              />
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
