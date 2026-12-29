'use client'

import * as React from 'react'
import Link from 'next/link'
import useSWR from 'swr'
import { Check } from 'lucide-react'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'
import { useCompanyStore } from '@/stores/company-store'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { taskApi, type MyTasks } from '@/components/tasks/task-api'
import { WidgetError, WidgetLoading } from '../widget-states'

/** My own open tasks, over every project and without one, overdue first (N2,
 *  PL2). Tick one here; the rest is on the project's Overview or in the
 *  Planner. */
export function MyTasksWidget({ settings }: { settings: Record<string, string | number> }) {
  const t = useT()
  const locale = useIntlLocale()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const rows = typeof settings.rows === 'number' ? settings.rows : 5
  const project = typeof settings.project === 'string' && settings.project !== 'all' ? settings.project : undefined
  const { data, error, mutate } = useSWR<MyTasks>(companyId ? ['/tasks/mine', companyId, rows, project] : null, () =>
    taskApi.mine(rows, project),
  )
  const [failed, setFailed] = React.useState<string | null>(null)

  if (error) return <WidgetError onRetry={() => mutate()} />
  if (!data) return <WidgetLoading />
  if (data.tasks.length === 0) return <p className="text-sm text-text-tertiary">{t('tk.widgetEmpty')}</p>

  async function tick(projectId: string | null, id: string) {
    setFailed(null)
    try {
      await taskApi.done(projectId, id)
      await mutate()
    } catch (err) {
      setFailed(err instanceof ApiError ? err.detail : t('tk.tickFailed'))
    }
  }

  const format = (iso: string) => {
    const [y, m, d] = iso.split('-').map(Number)
    return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' })
  }
  return (
    <div className="space-y-2">
      {data.overdue_count > 0 && (
        <p data-testid="my-tasks-overdue" className="text-xs font-medium text-status-error">
          {t('tk.overdueCount', { count: data.overdue_count })}
        </p>
      )}
      <ul className="divide-y divide-border">
        {data.tasks.map((task) => (
          <li key={task.id} className="flex items-start gap-1">
            <button
              type="button"
              role="checkbox"
              aria-checked={false}
              aria-label={t('tk.tick', { title: task.title })}
              onClick={() => tick(task.project_id ?? null, task.id)}
              className="inline-flex h-11 w-11 shrink-0 items-center justify-center md:h-9 md:w-9"
            >
              <span className="inline-flex h-5 w-5 items-center justify-center rounded border border-border-strong bg-bg-primary">
                <Check className="h-3.5 w-3.5 opacity-0" />
              </span>
            </button>
            <Link href={task.project_id ? `/projects/${task.project_id}` : '/planner?tab=tasks'} className="min-h-11 min-w-0 flex-1 py-1.5 hover:text-accent md:min-h-9">
              <span className="block break-words text-sm text-text-primary">{task.title}</span>
              <span className="block truncate text-xs text-text-secondary">
                <span className={cn(task.overdue && 'font-medium text-status-error')}>
                  {task.due_date ? (task.overdue ? t('tk.overdueOn', { date: format(task.due_date) }) : format(task.due_date)) : t('tk.noDue')}
                </span>
                {` · ${task.project_name ?? t('tk.noProject')}`}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {data.open_count > data.tasks.length && (
        <p className="text-xs text-text-tertiary">{t('tk.widgetMore', { count: data.open_count - data.tasks.length })}</p>
      )}
      {failed && (
        <p role="alert" className="text-xs text-status-error">
          {failed}
        </p>
      )}
    </div>
  )
}
