'use client'

import * as React from 'react'
import useSWR from 'swr'
import { Check, ChevronDown, ChevronRight } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'
import { addDays, toUtc, todayIso } from '@/lib/calendar-dates'
import { useUrlParam } from '@/lib/use-url-state'
import { usePermissions } from '@/hooks/use-permissions'
import { useAuthStore } from '@/stores/auth-store'
import { useCompanyStore } from '@/stores/company-store'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { PlannerSetup, ProjectStop } from '@/types'
import { taskApi, type Task, type TaskPerson } from '@/components/tasks/task-api'
import { TaskEditor } from '@/components/tasks/task-editor'
import { projectColour } from './planner-entries'

const REFRESH_MS = 30_000
/** The value of the project filter and select for "no project". */
const NONE = 'none'
const FIELD =
  'h-9 rounded-md border border-border bg-bg-tertiary px-2 text-base text-text-primary focus:outline-none focus:ring-2 focus:ring-accent md:text-sm max-md:h-11'

type Group = 'overdue' | 'today' | 'week' | 'later' | 'nodate'
const GROUPS: { key: Group; label: MessageKey }[] = [
  { key: 'overdue', label: 'pn.overdue' },
  { key: 'today', label: 'pn.today' },
  { key: 'week', label: 'pn.thisWeek' },
  { key: 'later', label: 'pn.later' },
  { key: 'nodate', label: 'tk.noDue' },
]

function groupOf(task: Task, today: string): Group {
  if (!task.due_date) return 'nodate'
  if (task.overdue) return 'overdue'
  // A due date before today that is not overdue yet: another time zone.
  if (task.due_date <= today) return 'today'
  return task.due_date <= addDays(today, 7) ? 'week' : 'later'
}

/** One open task opened for change; its project's stops come with it. */
function OpenTask({ task, people, onDone, onClose }: { task: Task; people: TaskPerson[]; onDone: () => void; onClose: () => void }) {
  const { data } = useSWR(task.project_id ? `/projects/${task.project_id}/stops` : null, (p: string) =>
    api.get<{ stops: ProjectStop[] }>(p),
  )
  return (
    <TaskEditor
      projectId={null}
      task={task}
      people={people}
      stops={(data?.stops ?? []).filter((s) => s.is_active)}
      onSaved={onDone}
      onRemoved={onDone}
      onClose={onClose}
    />
  )
}

/**
 * Every task of the company in one list (PL2): the projects' and the ones
 * that belong to none. Who may see and tick them is the API's decision, the
 * same as on a project.
 */
export function PlannerTasks() {
  const t = useT()
  const locale = useIntlLocale()
  const { can } = usePermissions()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const me = useAuthStore((s) => s.user?.id)
  const canWrite = can('tasks.edit')

  const [who, setWho] = useUrlParam<'mine' | 'all'>('who', 'mine', { allowed: ['mine', 'all'] })
  const [project, setProject] = useUrlParam<string>('project', 'all')
  const [openId, setOpenId] = React.useState<string | null>(null)
  const [showDone, setShowDone] = React.useState(false)
  const [title, setTitle] = React.useState('')
  const [newProject, setNewProject] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [message, setMessage] = React.useState<string | null>(null)

  const { data, error, mutate } = useSWR(companyId ? ['/tasks', companyId] : null, () => taskApi.all(), {
    refreshInterval: REFRESH_MS,
  })
  const { data: peopleData } = useSWR(companyId && canWrite ? ['/tasks/people', companyId] : null, () => taskApi.allPeople())
  const { data: setup } = useSWR<PlannerSetup>(companyId ? ['/planner', companyId] : null, ([path]: [string]) =>
    api.get<PlannerSetup>(path),
  )
  const projects = setup?.projects ?? []
  // A new task goes where the list is looking, unless somebody chose.
  const target = newProject ?? (project === 'all' ? NONE : project)
  const today = todayIso()

  const shown = (data?.tasks ?? []).filter(
    (task) =>
      (who === 'all' || task.owner?.id === me) &&
      (project === 'all' || (project === NONE ? !task.project_id : task.project_id === project)),
  )
  const open = shown.filter((task) => task.status === 'open')
  const done = shown.filter((task) => task.status === 'done')

  const day = (iso: string) => new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(toUtc(iso))

  async function add(event: React.FormEvent) {
    event.preventDefault()
    if (title.trim() === '') {
      setMessage(t('tk.titleFirst'))
      return
    }
    setBusy(true)
    setMessage(null)
    try {
      await taskApi.createAny({ title, project_id: target === NONE ? null : target })
      setTitle('')
      await mutate()
    } catch (err) {
      setMessage(err instanceof ApiError ? err.detail : t('tk.addFailed'))
    } finally {
      setBusy(false)
    }
  }

  async function tick(task: Task) {
    setMessage(null)
    try {
      await (task.status === 'open' ? taskApi.done(null, task.id) : taskApi.reopen(null, task.id))
      await mutate()
    } catch (err) {
      setMessage(err instanceof ApiError ? err.detail : t('tk.tickFailed'))
    }
  }

  const close = () => {
    setOpenId(null)
    void mutate()
  }

  const row = (task: Task) => (
    <li key={task.id} data-testid="task-row" className="border-t border-border first:border-t-0">
      <div className="flex items-start gap-1">
        <button
          type="button"
          role="checkbox"
          aria-checked={task.status === 'done'}
          disabled={!canWrite}
          title={!canWrite ? t('tk.readOnly') : undefined}
          aria-label={t(task.status === 'done' ? 'tk.untick' : 'tk.tick', { title: task.title })}
          onClick={() => tick(task)}
          className="inline-flex h-11 w-11 shrink-0 items-center justify-center md:h-9 md:w-9"
        >
          <span
            className={cn(
              'inline-flex h-5 w-5 items-center justify-center rounded border',
              task.status === 'done' ? 'border-accent bg-accent text-accent-foreground' : 'border-border-strong bg-bg-primary',
            )}
          >
            {task.status === 'done' && <Check className="h-3.5 w-3.5" />}
          </span>
        </button>
        <button
          type="button"
          onClick={() => setOpenId(openId === task.id ? null : task.id)}
          aria-expanded={openId === task.id}
          className="min-h-11 min-w-0 flex-1 py-1.5 text-left md:min-h-9"
        >
          <span className={cn('block break-words text-sm', task.status === 'done' ? 'text-text-tertiary line-through' : 'text-text-primary')}>
            {task.title}
          </span>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-text-secondary">
            {task.due_date && (
              <span className={cn(task.overdue && 'font-medium text-status-error')}>
                {task.overdue ? t('tk.overdueOn', { date: day(task.due_date) }) : day(task.due_date)}
              </span>
            )}
            <span className="inline-flex items-center gap-1">
              <span aria-hidden className="h-2 w-2 rounded-sm" style={{ backgroundColor: projectColour(task.project_id) }} />
              {task.project_name ?? t('tk.noProject')}
            </span>
            {task.stop_name && <span>{task.stop_name}</span>}
            {task.owner?.name && <span>{task.owner.name}</span>}
            {task.status === 'done' && task.done_by && <span>{t('tk.doneBy', { name: task.done_by.name })}</span>}
          </span>
        </button>
      </div>
      {openId === task.id && (
        <div className="pb-3 pl-1 md:pl-9">
          <OpenTask
            key={`${task.id}-${task.status}-${task.title}`}
            task={task}
            people={peopleData?.people ?? []}
            onDone={close}
            onClose={() => setOpenId(null)}
          />
        </div>
      )}
    </li>
  )

  return (
    <div className="max-w-3xl space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex rounded border border-border text-sm" role="group" aria-label={t('pn.whose')}>
          {(['mine', 'all'] as const).map((name) => (
            <button
              key={name}
              type="button"
              aria-pressed={who === name}
              onClick={() => setWho(name)}
              className={cn('px-3 py-1.5 max-md:py-2.5', who === name ? 'bg-accent-muted text-text-primary' : 'text-text-secondary hover:bg-bg-hover')}
            >
              {t(name === 'mine' ? 'pn.mine' : 'pn.everybody')}
            </button>
          ))}
        </div>
        <select value={project} onChange={(e) => setProject(e.target.value)} aria-label={t('pn.filterProject')} className={cn(FIELD, 'max-w-full')}>
          <option value="all">{t('pn.allProjects')}</option>
          <option value={NONE}>{t('tk.noProject')}</option>
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </div>

      {canWrite && (
        <form onSubmit={add} className="flex flex-wrap gap-2">
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={255}
            aria-label={t('tk.newAria')}
            placeholder={t('tk.newPlaceholder')}
            className={cn(FIELD, 'min-w-48 flex-1 px-3 placeholder:text-text-tertiary')}
          />
          <select value={target} onChange={(e) => setNewProject(e.target.value)} aria-label={t('pn.newProject')} className={cn(FIELD, 'max-w-full')}>
            <option value={NONE}>{t('tk.noProject')}</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={busy}
            className="inline-flex h-9 items-center rounded-md bg-accent px-4 text-sm font-medium text-accent-foreground disabled:opacity-50 max-md:h-11"
          >
            {t('tk.add')}
          </button>
        </form>
      )}
      {message && (
        <p role="status" className="text-sm text-text-secondary">
          {message}
        </p>
      )}

      {error && !data ? (
        <p role="alert" className="text-sm text-status-error">
          {t('tk.loadFailed')}
        </p>
      ) : !data ? (
        <p className="text-sm text-text-tertiary">{t('pn.loading')}</p>
      ) : open.length === 0 ? (
        <p className="py-2 text-sm text-text-tertiary">{t('pn.noTasks')}</p>
      ) : (
        GROUPS.map((group) => {
          const rows = open.filter((task) => groupOf(task, today) === group.key)
          if (rows.length === 0) return null
          return (
            <section key={group.key} data-testid={`group-${group.key}`}>
              <h2 className={cn('mb-1 text-sm font-medium', group.key === 'overdue' ? 'text-status-error' : 'text-text-secondary')}>
                {t(group.label)}
              </h2>
              <ul>{rows.map(row)}</ul>
            </section>
          )
        })
      )}

      {done.length > 0 && (
        <div>
          <button
            type="button"
            onClick={() => setShowDone((v) => !v)}
            aria-expanded={showDone}
            className="inline-flex min-h-9 items-center gap-1 text-xs font-medium text-text-secondary hover:text-text-primary max-md:min-h-11"
          >
            {showDone ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            {t('tk.showDone', { count: done.length })}
          </button>
          {showDone && <ul>{done.map(row)}</ul>}
          {showDone && data?.more_done && <p className="text-xs text-text-tertiary">{t('pn.moreDone')}</p>}
        </div>
      )}
    </div>
  )
}
