'use client'

import * as React from 'react'
import Link from 'next/link'
import * as Dialog from '@radix-ui/react-dialog'
import { Archive, Copy, Loader2, Lock, Plus, RotateCcw, Star } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import type { Budget, Project } from '@/types'
import { BudgetsNoAccess, BudgetsReadOnlyNotice, useProjectAccess } from '../projects-chrome'
import { ROW, ROW_ABOVE, ROW_LINK } from '@/components/shared/row-link'
import { StopCell } from '@/components/stops/stop-picker'
import { matchesStop, STOP_NONE, stopWords, type StopWords } from '@/lib/stops'
import { useT } from '@/components/shared/i18n-provider'
import type { ProjectStop } from '@/types'

/**
 * A project's budgets. Draft-only (D72): no number, no finalize — so the
 * actions here are create, duplicate, mark primary, open, and (UI-3, D198)
 * archive. "Delete" means archive: the budget leaves this list and the
 * project's totals, and comes back under **Show archived** with Restore. The
 * four rules that refuse it are the API's, and its sentence is shown as is.
 */
export function BudgetsTab({
  project,
  stops = [],
  words,
  stopFilter = '',
  onMoved,
}: {
  project: Project
  /** Multi-stop projects: the stops, the word for one, the `?stop=` filter. */
  stops?: ProjectStop[]
  words?: StopWords
  stopFilter?: string
  onMoved?: () => void | Promise<void>
}) {
  const t = useT()
  const stopWord = words ?? stopWords(project, t)
  const { loaded, canViewBudgets, canEditBudgets, budgetsRefused, canEdit: canEditProject } = useProjectAccess()
  const [allBudgets, setBudgets] = React.useState<Budget[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [name, setName] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [showArchived, setShowArchived] = React.useState(false)
  const [archiving, setArchiving] = React.useState<Budget | null>(null)

  const load = React.useCallback(async () => {
    try {
      const suffix = showArchived ? '?include_archived=true' : ''
      setBudgets(await api.get<Budget[]>(`/projects/${project.id}/budgets${suffix}`))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not load the budgets')
    }
  }, [project.id, showArchived])

  React.useEffect(() => {
    if (!loaded || !canViewBudgets) return
    void load()
  }, [loaded, canViewBudgets, load])

  if (budgetsRefused) return <BudgetsNoAccess />

  const budgets = allBudgets && allBudgets.filter((row) => matchesStop(stopFilter, row.stop_id))
  const hasStops = stops.some((stop) => stop.is_active)
  // A budget made while one stop is shown belongs to that stop.
  const newStopId = stopFilter && stopFilter !== STOP_NONE ? stopFilter : undefined

  const act = async (call: () => Promise<unknown>, failure: string) => {
    setBusy(true)
    setError(null)
    try {
      await call()
      await load()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : failure)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-5">
      {loaded && !canEditBudgets && <BudgetsReadOnlyNotice />}

      {canEditBudgets && (
        <div className="mt-2 flex flex-wrap items-end gap-3">
          <form
            onSubmit={(event) => {
              event.preventDefault()
              if (!name.trim()) return
              void act(async () => {
                await api.post(`/projects/${project.id}/budgets`, {
                  name: name.trim(),
                  is_primary: false,
                  ...(newStopId ? { stop_id: newStopId } : {}),
                })
                setName('')
              }, 'The budget could not be created')
            }}
            className="flex items-end gap-2"
          >
            <label className="text-xs text-text-secondary">
              New budget
              <Input
                aria-label="New budget name"
                value={name}
                placeholder="Estimate v1"
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <button
              type="submit"
              disabled={busy || !name.trim()}
              title={!name.trim() ? 'Type a name first' : undefined}
              className="inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" /> Create
            </button>
          </form>
          <button
            type="button"
            data-testid="budget-create-example"
            disabled={busy}
            onClick={() =>
              void act(
                () => api.post(`/projects/${project.id}/budgets/example`),
                'The example could not be created',
              )
            }
            className="rounded-md border border-border px-3 py-1.5 text-sm text-text-primary"
          >
            Create example (S1)
          </button>
        </div>
      )}

      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}

      <label className="mt-4 inline-flex items-center gap-1.5 text-xs text-text-secondary">
        <input
          type="checkbox"
          data-testid="budgets-show-archived"
          checked={showArchived}
          onChange={(event) => setShowArchived(event.target.checked)}
        />
        Show archived
      </label>

      {budgets === null ? (
        !error && (
          <div className="mt-6 flex items-center gap-2 text-sm text-text-secondary">
            <Loader2 className="h-4 w-4 animate-spin" /> Loading budgets…
          </div>
        )
      ) : budgets.length === 0 ? (
        <p data-testid="budgets-empty" className="mt-6 text-sm text-text-secondary">
          No budgets yet.
          {canEditBudgets &&
            ' Create one, or start from the example to see how the sheet works.'}
        </p>
      ) : (
        <ul className="mt-5 divide-y divide-border rounded-md border border-border">
          {budgets.map((budget) => (
            <li
              key={budget.id}
              data-testid="budget-row"
              data-archived={budget.is_active ? undefined : 'true'}
              className={`flex items-center justify-between gap-3 px-3 py-2 ${ROW} ${budget.is_active ? '' : 'opacity-60'}`}
            >
              <div className="flex items-center gap-2">
                <Link
                  href={`/projects/${project.id}/budgets/${budget.id}`}
                  className={`text-sm font-medium text-text-primary hover:underline ${ROW_LINK}`}
                >
                  {budget.name}
                </Link>
                {budget.is_primary && (
                  <span className="inline-flex items-center gap-0.5 rounded bg-bg-secondary px-1.5 py-0.5 text-[11px] text-text-secondary">
                    <Star className="h-3 w-3" /> Primary
                  </span>
                )}
                {budget.is_locked && (
                  <span className="inline-flex items-center gap-0.5 rounded bg-bg-secondary px-1.5 py-0.5 text-[11px] text-text-secondary">
                    <Lock className="h-3 w-3" /> Locked
                  </span>
                )}
                {!budget.is_active && (
                  <span data-testid="budget-archived" className="rounded bg-bg-secondary px-1.5 py-0.5 text-[11px] text-text-secondary">
                    Archived
                  </span>
                )}
                <span className="text-xs text-text-tertiary">
                  {budget.section_count} sections · {budget.line_count} lines
                </span>
                {hasStops && (
                  <StopCell
                    projectId={project.id}
                    kind="budget"
                    ids={[budget.id]}
                    title={budget.name}
                    stopId={budget.stop_id}
                    stops={stops}
                    words={stopWord}
                    canMove={canEditBudgets && canEditProject && budget.is_active}
                    onMoved={async () => {
                      await onMoved?.()
                      await load()
                    }}
                  />
                )}
              </div>
              {canEditBudgets && !budget.is_active && (
                <button
                  type="button"
                  data-testid="budget-restore"
                  disabled={busy}
                  aria-label={`Restore ${budget.name}`}
                  onClick={() =>
                    void act(() => api.post(`/budgets/${budget.id}/restore`), 'The budget could not be restored')
                  }
                  className={`inline-flex items-center gap-1 text-xs text-text-secondary hover:text-text-primary ${ROW_ABOVE}`}
                >
                  <RotateCcw className="h-3 w-3" /> Restore
                </button>
              )}
              {canEditBudgets && budget.is_active && (
                <div className={`flex items-center gap-2 ${ROW_ABOVE}`}>
                  {!budget.is_primary && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        void act(
                          () => api.post(`/budgets/${budget.id}/set-primary`),
                          'Could not mark it primary',
                        )
                      }
                      className="text-xs text-text-secondary hover:text-text-primary"
                    >
                      Make primary
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    aria-label={`Duplicate ${budget.name}`}
                    onClick={() =>
                      void act(
                        () => api.post(`/budgets/${budget.id}/duplicate`, {}),
                        'The budget could not be duplicated',
                      )
                    }
                    className="inline-flex items-center gap-1 text-xs text-text-secondary hover:text-text-primary"
                  >
                    <Copy className="h-3 w-3" /> Duplicate
                  </button>
                  <button
                    type="button"
                    data-testid="budget-archive"
                    disabled={busy}
                    aria-label={`Archive ${budget.name}`}
                    onClick={() => setArchiving(budget)}
                    className="inline-flex items-center gap-1 text-xs text-text-secondary hover:text-text-primary"
                  >
                    <Archive className="h-3 w-3" /> Archive
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {archiving && (
        <ArchiveDialog
          budget={archiving}
          others={(budgets ?? []).filter((row) => row.is_active && row.id !== archiving.id)}
          onClose={() => setArchiving(null)}
          onArchived={async () => {
            setArchiving(null)
            await load()
          }}
        />
      )}
    </div>
  )
}

/**
 * "Archive “Estimate v1”?" — one sentence naming the budget and what
 * happens, the lock named when there is one, and the successor chosen here
 * when the primary goes. Everything the API refuses (cost entries that are
 * not voided, a closed budget, the project's only budget) comes back as its
 * own sentence and stays in the dialog.
 */
export function ArchiveDialog({
  budget,
  others,
  onClose,
  onArchived,
}: {
  budget: Budget
  /** The project's other active budgets: the primary's possible successors. */
  others: Budget[]
  onClose: () => void
  onArchived: () => Promise<void> | void
}) {
  const [successor, setSuccessor] = React.useState(others[0]?.id ?? '')
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const needsSuccessor = budget.is_primary
  const noSuccessor = needsSuccessor && others.length === 0
  // Why Archive is not available, said in a sentence (rule 17c).
  const blocked = noSuccessor
    ? `“${budget.name}” is this project's only budget, so the project would have none. Create another budget first, or keep this one.`
    : null

  const confirm = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.post(`/budgets/${budget.id}/archive`, {
        new_primary_budget_id: needsSuccessor ? successor || null : null,
        confirm_locked: budget.is_locked,
      })
      await onArchived()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'The budget could not be archived')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content
          data-testid="budget-archive-dialog"
          className="fixed left-1/2 top-1/2 z-50 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary p-5 text-sm shadow-xl"
        >
          <Dialog.Title className="font-semibold text-text-primary">Archive “{budget.name}”?</Dialog.Title>
          <Dialog.Description data-testid="budget-archive-sentence" className="mt-2 text-text-secondary">
            It disappears from this list and from the project&rsquo;s totals. You can bring it back under Show archived.
          </Dialog.Description>
          {budget.is_locked && (
            <p data-testid="budget-archive-locked" className="mt-2 text-text-secondary">
              “{budget.name}” is locked: somebody approved it. Archiving keeps the lock, and Restore brings it back locked.
            </p>
          )}
          {needsSuccessor && others.length > 0 && (
            <label className="mt-3 block text-xs text-text-secondary">
              “{budget.name}” is the primary budget. This one becomes primary instead:
              <select
                aria-label="New primary budget"
                data-testid="budget-archive-successor"
                value={successor}
                onChange={(event) => setSuccessor(event.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
              >
                {others.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          {blocked && (
            <p data-testid="budget-archive-blocked" className="mt-3 text-status-warning">
              {blocked}
            </p>
          )}
          {error && (
            <p role="alert" data-testid="budget-archive-error" className="mt-3 text-danger">
              {error}
            </p>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <button type="button" onClick={onClose} className="rounded-md border border-border px-3 py-1.5">
              Cancel
            </button>
            <button
              type="button"
              data-testid="budget-archive-confirm"
              disabled={busy || !!blocked}
              title={blocked ?? undefined}
              onClick={() => void confirm()}
              className="rounded-md bg-accent px-3 py-1.5 font-medium text-white disabled:opacity-50"
            >
              Archive
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
