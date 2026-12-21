'use client'

import * as React from 'react'
import useSWR from 'swr'
import { Check, ChevronDown, ChevronRight, ListPlus } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'
import { usePermissions } from '@/hooks/use-permissions'
import { useCompanyStore } from '@/stores/company-store'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import type { Project, ProjectStop } from '@/types'
import { taskApi, type Task } from './task-api'
import { TaskEditor } from './task-editor'
import { ReminderForm } from './reminder-form'

const REFRESH_MS = 30_000

/** "12 Jul" in the reader's language. A due date is a calendar day: no time zone. */
function dayLabel(iso: string, locale: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' })
}

/**
 * The tasks of a project, on its Overview (N2). Everybody who may open the
 * project reads them and adds one; anybody ticks any task, and the row says
 * who did. A task has one owner and at most one due date; one without a date
 * is never overdue and is still in its owner's daily reminder.
 *
 * Draws nothing without the right to read tasks, so the Overview never shows
 * an empty frame. Lives in the card slot so the Overview needs no change but
 * the one list entry.
 */
export function TasksCard({ project, Frame }: { project: Project; Frame: React.ComponentType<{ title: string; action?: React.ReactNode; children: React.ReactNode; testId?: string }> }) {
  const t = useT()
  const locale = useIntlLocale()
  const { can } = usePermissions()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const allowed = can('tasks.view')
  const canWrite = can('tasks.edit')
  const key = allowed && companyId ? ['tasks', project.id, companyId] : null
  const { data, error, mutate } = useSWR(key, () => taskApi.list(project.id), { refreshInterval: REFRESH_MS })
  const { data: peopleData } = useSWR(key && canWrite ? ['task-people', project.id, companyId] : null, () => taskApi.people(project.id))
  const { data: stopData } = useSWR(key ? `/projects/${project.id}/stops` : null, (p: string) => api.get<{ stops: ProjectStop[] }>(p))
  const [title, setTitle] = React.useState('')
  const [adding, setAdding] = React.useState(false)
  const [message, setMessage] = React.useState<string | null>(null)
  const [openId, setOpenId] = React.useState<string | null>(null)
  const [showDone, setShowDone] = React.useState(false)
  const [reminders, setReminders] = React.useState(false)
  const [starting, setStarting] = React.useState(false)

  if (!allowed) return null

  const tasks = data?.tasks ?? []
  const open = tasks.filter((x) => x.status === 'open')
  const done = tasks.filter((x) => x.status === 'done')
  const stops = (stopData?.stops ?? []).filter((s) => s.is_active)

  async function add(event: React.FormEvent) {
    event.preventDefault()
    if (title.trim() === '') {
      setMessage(t('tk.titleFirst'))
      return
    }
    setAdding(true)
    setMessage(null)
    try {
      await taskApi.create(project.id, { title })
      setTitle('')
      await mutate()
    } catch (err) {
      setMessage(err instanceof ApiError ? err.detail : t('tk.addFailed'))
    } finally {
      setAdding(false)
    }
  }

  async function tick(task: Task) {
    setMessage(null)
    try {
      await (task.status === 'open' ? taskApi.done(project.id, task.id) : taskApi.reopen(project.id, task.id))
      await mutate()
    } catch (err) {
      setMessage(err instanceof ApiError ? err.detail : t('tk.tickFailed'))
    }
  }

  async function starter() {
    setStarting(true)
    setMessage(null)
    try {
      const result = await taskApi.starter(project.id)
      setMessage(result.added.length ? t('tk.starterAdded', { count: result.added.length }) : t('tk.starterNone'))
      await mutate()
    } catch (err) {
      setMessage(err instanceof ApiError ? err.detail : t('tk.starterFailed'))
    } finally {
      setStarting(false)
    }
  }

  const row = (task: Task) => {
    const mine = task.owner?.name
    return (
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
              {task.due_date ? (
                <span className={cn(task.overdue && 'font-medium text-status-error')} data-testid={task.overdue ? 'task-overdue' : undefined}>
                  {task.overdue ? t('tk.overdueOn', { date: dayLabel(task.due_date, locale) }) : dayLabel(task.due_date, locale)}
                </span>
              ) : (
                <span className="text-text-tertiary">{t('tk.noDue')}</span>
              )}
              {mine && <span>{mine}</span>}
              {task.stop_name && <span>{task.stop_name}</span>}
              {task.status === 'done' && task.done_by && <span>{t('tk.doneBy', { name: task.done_by.name })}</span>}
            </span>
          </button>
        </div>
        {openId === task.id && (
          <div className="pb-3 pl-1 md:pl-9">
            <TaskEditor
              key={`${task.id}-${task.status}-${task.title}`}
              projectId={project.id}
              task={task}
              people={peopleData?.people ?? []}
              stops={stops}
              onSaved={() => {
                setOpenId(null)
                void mutate()
              }}
              onRemoved={() => {
                setOpenId(null)
                void mutate()
              }}
              onClose={() => setOpenId(null)}
            />
          </div>
        )}
      </li>
    )
  }

  return (
    <Frame
      title={t('tk.title')}
      testId="ov-tasks"
      action={
        data && data.overdue_count > 0 ? (
          <span data-testid="tasks-overdue-count" className="rounded-full bg-status-error/15 px-2 py-0.5 text-xs font-medium text-status-error">
            {t('tk.overdueCount', { count: data.overdue_count })}
          </span>
        ) : undefined
      }
    >
      {canWrite && (
        <form onSubmit={add} className="mb-2 flex gap-2">
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={255}
            aria-label={t('tk.newAria')}
            placeholder={t('tk.newPlaceholder')}
            className="h-9 min-w-0 flex-1 rounded-md border border-border bg-bg-tertiary px-3 text-base text-text-primary placeholder:text-text-tertiary focus:outline-none focus:ring-2 focus:ring-accent md:text-sm max-md:h-11"
          />
          <button
            type="submit"
            disabled={adding}
            className="inline-flex h-9 items-center rounded-md bg-accent px-4 text-sm font-medium text-accent-foreground disabled:opacity-50 max-md:h-11"
          >
            {t('tk.add')}
          </button>
        </form>
      )}
      {message && (
        <p role="status" className="mb-2 text-sm text-text-secondary">
          {message}
        </p>
      )}
      {error && !data ? (
        <p role="alert" className="text-sm text-text-secondary">
          {t('tk.loadFailed')}
        </p>
      ) : !data ? null : open.length === 0 ? (
        <p className="py-2 text-sm text-text-tertiary">{t(done.length ? 'tk.allDone' : 'tk.empty')}</p>
      ) : (
        <ul>{open.map(row)}</ul>
      )}
      {done.length > 0 && (
        <div className="mt-1">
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
        </div>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-border pt-2">
        {canWrite && (
          <button
            type="button"
            onClick={starter}
            disabled={starting}
            className="inline-flex min-h-9 items-center gap-1 text-xs font-medium text-accent hover:underline disabled:opacity-50 max-md:min-h-11"
          >
            <ListPlus className="h-3.5 w-3.5" />
            {t('tk.starter')}
          </button>
        )}
        {can('projects.edit') && (
          <button
            type="button"
            onClick={() => setReminders((v) => !v)}
            aria-expanded={reminders}
            className="inline-flex min-h-9 items-center text-xs font-medium text-text-secondary hover:text-text-primary max-md:min-h-11"
          >
            {t('tk.reminders')}
          </button>
        )}
      </div>
      {reminders && (
        <div className="mt-2 rounded-md border border-border bg-bg-primary p-3">
          <ReminderForm scope="project" projectId={project.id} />
        </div>
      )}
    </Frame>
  )
}
