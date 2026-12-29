'use client'

import * as React from 'react'
import { ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import type { ProjectStop } from '@/types'
import { dateChips, taskApi, type Task, type TaskPerson } from './task-api'

const FIELD =
  'h-9 w-full rounded-md border border-border bg-bg-tertiary px-2 text-base text-text-primary focus:outline-none focus:ring-2 focus:ring-accent md:text-sm max-md:h-11'

/**
 * One task opened for change: title, details, owner, due date, stop.
 * Everybody can open it; the fields are changeable only where the server
 * allows (`can_edit`), and the screen says so instead of a dead form.
 */
export function TaskEditor({
  projectId,
  task,
  people,
  stops,
  onSaved,
  onRemoved,
  onClose,
}: {
  /** null in the planner, where a task is changed by its own id. */
  projectId: string | null
  task: Task
  people: TaskPerson[]
  stops: ProjectStop[]
  onSaved: () => void
  onRemoved: () => void
  onClose: () => void
}) {
  const t = useT()
  const [title, setTitle] = React.useState(task.title)
  const [details, setDetails] = React.useState(task.details ?? '')
  const [owner, setOwner] = React.useState(task.owner?.id ?? '')
  const [due, setDue] = React.useState(task.due_date ?? '')
  const [stop, setStop] = React.useState(task.stop_id ?? '')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [confirming, setConfirming] = React.useState(false)
  const locked = !task.can_edit

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await taskApi.update(projectId, task.id, {
        title,
        details: details.trim() === '' ? null : details,
        ...(owner ? { owner_id: owner } : {}),
        due_date: due === '' ? null : due,
        stop_id: stop === '' ? null : stop,
      })
      onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('tk.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    setBusy(true)
    try {
      await taskApi.remove(projectId, task.id)
      onRemoved()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('tk.removeFailed'))
      throw err
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={save} data-testid="task-editor" className="mt-2 space-y-3 rounded-md border border-border bg-bg-primary p-3">
      {locked && <p className="text-xs text-text-tertiary">{t('tk.lockedNote', { name: task.created_by?.name ?? '—' })}</p>}
      <label className="block text-xs text-text-secondary">
        {t('tk.fTitle')}
        <input value={title} onChange={(e) => setTitle(e.target.value)} disabled={locked} maxLength={255} className={FIELD} />
      </label>
      <label className="block text-xs text-text-secondary">
        {t('tk.fDetails')}
        <textarea
          value={details}
          onChange={(e) => setDetails(e.target.value)}
          disabled={locked}
          rows={3}
          className="w-full rounded-md border border-border bg-bg-tertiary px-2 py-2 text-base text-text-primary focus:outline-none focus:ring-2 focus:ring-accent md:text-sm"
        />
      </label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block text-xs text-text-secondary">
          {t('tk.fOwner')}
          <select value={owner} onChange={(e) => setOwner(e.target.value)} disabled={locked} className={FIELD}>
            {task.owner && !people.some((p) => p.id === task.owner?.id) && <option value={task.owner.id}>{task.owner.name}</option>}
            {people.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        {stops.length > 0 && (
          <label className="block text-xs text-text-secondary">
            {t('tk.fStop')}
            <select value={stop} onChange={(e) => setStop(e.target.value)} disabled={locked} className={FIELD}>
              <option value="">{t('tk.noStop')}</option>
              {stops.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <div>
        <label className="block text-xs text-text-secondary">
          {t('tk.fDue')}
          <input type="date" value={due} onChange={(e) => setDue(e.target.value)} disabled={locked} className={FIELD} />
        </label>
        {!locked && (
          <div className="mt-2 flex flex-wrap gap-2">
            {dateChips().map((chip) => (
              <button
                key={chip.key}
                type="button"
                onClick={() => setDue(chip.value)}
                className="inline-flex h-8 items-center rounded-full border border-border px-3 text-xs text-text-secondary hover:text-text-primary max-md:h-11 max-md:px-4"
              >
                {t(`tk.chip.${chip.key}` as const)}
              </button>
            ))}
            {due !== '' && (
              <button
                type="button"
                onClick={() => setDue('')}
                className="inline-flex h-8 items-center rounded-full border border-border px-3 text-xs text-text-secondary hover:text-text-primary max-md:h-11 max-md:px-4"
              >
                {t('tk.noDue')}
              </button>
            )}
          </div>
        )}
        <p className="mt-1 text-xs text-text-tertiary">{t('tk.dueHint')}</p>
      </div>
      {error && (
        <p role="alert" className="text-sm text-red-400">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {!locked && (
          <button
            type="submit"
            disabled={busy}
            className="inline-flex h-9 items-center rounded-md bg-accent px-4 text-sm font-medium text-accent-foreground disabled:opacity-50 max-md:h-11"
          >
            {t('tk.save')}
          </button>
        )}
        <button
          type="button"
          onClick={onClose}
          className="inline-flex h-9 items-center rounded-md border border-border px-4 text-sm text-text-secondary hover:text-text-primary max-md:h-11"
        >
          {t('tk.close')}
        </button>
        {task.can_remove && (
          <button
            type="button"
            onClick={() => setConfirming(true)}
            className="ml-auto inline-flex h-9 items-center rounded-md px-3 text-sm text-red-400 hover:underline max-md:h-11"
          >
            {t('tk.remove')}
          </button>
        )}
      </div>
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={t('tk.removeTitle')}
        description={t('tk.removeText', { title: task.title })}
        confirmLabel={t('tk.remove')}
        cancelLabel={t('tk.cancel')}
        variant="danger"
        loading={busy}
        onConfirm={remove}
      />
    </form>
  )
}
