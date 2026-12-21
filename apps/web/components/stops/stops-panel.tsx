'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Plus } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { StopFiguresTable } from '@/components/stops/stop-figures'
import { useT } from '@/components/shared/i18n-provider'
import { writeUrlParams } from '@/lib/use-url-state'
import type { Party, PartyPage, Project, ProjectStop, ProjectStopList, StopCounts, StopDuplicateResponse } from '@/types'
import type { TranslateFn } from '@/components/shared/i18n-provider'
import type { StopWords } from '@/lib/stops'

const STATUSES = ['planning', 'confirmed', 'done', 'cancelled'] as const

/** "2 budgets · 1 quote · 3 invoices" — only what is there. */
function countsSentence(counts: StopCounts, t: TranslateFn): string {
  const parts: string[] = []
  if (counts.budgets) parts.push(t('stops.counts.budgets', { count: counts.budgets }))
  if (counts.quotes) parts.push(t('stops.counts.quotes', { count: counts.quotes }))
  if (counts.invoices) parts.push(t('stops.counts.invoices', { count: counts.invoices }))
  if (counts.call_sheets) parts.push(t('stops.counts.callSheets', { count: counts.call_sheets }))
  return parts.join(' · ')
}

function dateRange(stop: ProjectStop): string | null {
  if (!stop.start_date) return null
  return stop.end_date && stop.end_date !== stop.start_date ? `${stop.start_date} – ${stop.end_date}` : stop.start_date
}

/**
 * Project → Overview: the stops, Add stop, and what each holds. A stop is only
 * a grouping; opening one filters the project's tabs to it (`?stop=`).
 */
export function StopsPanel({
  project,
  words,
  list,
  failed,
  canEdit,
  canViewParties,
  showRetired,
  onShowRetired,
  reload,
}: {
  project: Project
  words: StopWords
  list: ProjectStopList | null
  failed: boolean
  canEdit: boolean
  canViewParties: boolean
  showRetired: boolean
  onShowRetired: (next: boolean) => void
  reload: () => Promise<void>
}) {
  const t = useT()
  const [adding, setAdding] = React.useState(false)
  const [editing, setEditing] = React.useState<ProjectStop | null>(null)
  const [duplicating, setDuplicating] = React.useState<ProjectStop | null>(null)
  const [info, setInfo] = React.useState<string | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  const stops = list?.stops ?? []
  const retire = async (stop: ProjectStop, action: 'retire' | 'restore') => {
    setError(null)
    try {
      await api.post(`/projects/${project.id}/stops/${stop.id}/${action}`, {})
      await reload()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('stops.moveFailed'))
    }
  }

  return (
    <section aria-label={words.words} data-testid="stops-panel" className="mt-8 max-w-5xl">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-sm font-semibold text-text-primary">{t('stops.title', { words: words.words })}</h2>
        <label className="inline-flex items-center gap-1.5 text-xs text-text-secondary">
          <input type="checkbox" checked={showRetired} onChange={(e) => onShowRetired(e.target.checked)} />
          {t('stops.showRetired')}
        </label>
        {canEdit && (
          <button
            type="button"
            data-testid="stop-add"
            onClick={() => setAdding(true)}
            className="ml-auto inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white"
          >
            <Plus className="h-3.5 w-3.5" /> {t('stops.add', { word: words.word })}
          </button>
        )}
      </div>

      {failed && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {t('stops.loadFailed', { words: words.words })}
        </p>
      )}
      {info && (
        <p role="status" data-testid="stop-info" className="mt-3 text-sm text-text-secondary">
          {info}
        </p>
      )}
      {error && (
        <p role="alert" data-testid="stop-error" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}

      {list && stops.length === 0 && (
        <p data-testid="stops-empty" className="mt-3 text-sm text-text-secondary">
          {t('stops.empty', { words: words.words })}
        </p>
      )}

      {stops.length > 0 && (
        <ul className="mt-3 divide-y divide-border rounded-md border border-border">
          {stops.map((stop) => (
            <li
              key={stop.id}
              data-testid="stop-row"
              className={`flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 ${stop.is_active ? '' : 'opacity-60'}`}
            >
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    data-testid="stop-open"
                    onClick={() => writeUrlParams({ stop: stop.id, tab: 'calendar' })}
                    className="text-sm font-medium text-text-primary hover:underline"
                  >
                    {stop.name}
                  </button>
                  <span className="rounded bg-bg-secondary px-1.5 py-0.5 text-[11px] text-text-secondary">
                    {stop.is_active ? t(`stops.status.${stop.status}` as never) : t('stops.retired')}
                  </span>
                  {stop.client_name && (
                    <span className="text-xs text-text-tertiary">{t('stops.ownCustomer', { name: stop.client_name })}</span>
                  )}
                </div>
                <div className="text-xs text-text-tertiary">
                  {dateRange(stop) ?? t('stops.noDates')}
                  {countsSentence(stop.counts, t) && ` · ${countsSentence(stop.counts, t)}`}
                </div>
              </div>
              {canEdit && stop.is_active && (
                <div className="flex items-center gap-3 text-xs text-text-secondary">
                  <button type="button" data-testid="stop-edit" onClick={() => setEditing(stop)} className="hover:text-text-primary">
                    {t('stops.edit')}
                  </button>
                  <button type="button" data-testid="stop-duplicate" onClick={() => setDuplicating(stop)} className="hover:text-text-primary">
                    {t('stops.duplicate')}
                  </button>
                  <button type="button" data-testid="stop-retire" onClick={() => void retire(stop, 'retire')} className="hover:text-text-primary">
                    {t('stops.retire')}
                  </button>
                </div>
              )}
              {canEdit && !stop.is_active && (
                <button
                  type="button"
                  data-testid="stop-restore"
                  onClick={() => void retire(stop, 'restore')}
                  className="text-xs text-text-secondary hover:text-text-primary"
                >
                  {t('stops.restore')}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      {stops.length > 0 && (
        <StopFiguresTable
          projectId={project.id}
          words={words}
          finishedStopIds={stops.filter((s) => s.status === 'done' || s.status === 'cancelled').map((s) => s.id)}
          reloadKey={JSON.stringify([stops.map((s) => [s.id, s.is_active, s.counts]), list?.project_level])}
        />
      )}

      {adding && list && (
        <AddStopDialog
          project={project}
          words={words}
          projectLevel={list.project_level}
          onClose={() => setAdding(false)}
          onAdded={async () => {
            setAdding(false)
            await reload()
          }}
        />
      )}
      {duplicating && (
        <DuplicateStopDialog
          project={project}
          stop={duplicating}
          words={words}
          onClose={() => setDuplicating(null)}
          onDone={async (message) => {
            setDuplicating(null)
            setInfo(message)
            await reload()
          }}
        />
      )}
      {editing && (
        <EditStopDialog
          project={project}
          stop={editing}
          words={words}
          canViewParties={canViewParties}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            setEditing(null)
            await reload()
          }}
        />
      )}
    </section>
  )
}

type Choice = 'strips' | 'budgets' | 'quotes' | 'invoices'

/**
 * Add a stop. When the project already has strips, budgets, quotes or invoices
 * at project level, the person chooses for each kind whether it moves into the
 * new stop. Defaults: strips and budgets move, quotes stay (the overall quote
 * is usually the project's), invoices stay.
 */
export function AddStopDialog({
  project,
  words,
  projectLevel,
  onClose,
  onAdded,
}: {
  project: Project
  words: StopWords
  projectLevel: StopCounts
  onClose: () => void
  onAdded: () => void | Promise<void>
}) {
  const t = useT()
  const [name, setName] = React.useState('')
  const [move, setMove] = React.useState<Record<Choice, boolean>>({ strips: true, budgets: true, quotes: false, invoices: false })
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const all: { key: Choice; count: number }[] = [
    { key: 'strips', count: projectLevel.strips },
    { key: 'budgets', count: projectLevel.budgets },
    { key: 'quotes', count: projectLevel.quotes },
    { key: 'invoices', count: projectLevel.invoices },
  ]
  const rows = all.filter((row) => row.count > 0)
  const blocked = !name.trim() ? t('stops.nameFirst') : null

  const submit = async () => {
    setBusy(true)
    setError(null)
    try {
      const chosen = Object.fromEntries(rows.map((row) => [row.key, move[row.key]]))
      await api.post(`/projects/${project.id}/stops`, {
        name: name.trim(),
        ...(rows.length > 0 ? { move: chosen } : {}),
      })
      await onAdded()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('stops.moveFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content
          data-testid="stop-add-dialog"
          className="fixed left-1/2 top-1/2 z-50 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary p-5 text-sm shadow-xl"
        >
          <Dialog.Title className="font-semibold text-text-primary">{t('stops.addTitle', { word: words.word })}</Dialog.Title>
          <Dialog.Description className="sr-only">{t('stops.addTitle', { word: words.word })}</Dialog.Description>
          <label className="mt-3 block text-xs text-text-secondary">
            {t('stops.nameLabel')}
            <Input
              aria-label={t('stops.nameLabel')}
              data-testid="stop-name-input"
              value={name}
              placeholder={t('stops.namePlaceholder')}
              onChange={(event) => setName(event.target.value)}
            />
          </label>
          {rows.length > 0 && (
            <fieldset className="mt-4 space-y-1.5">
              <legend className="text-xs text-text-secondary">{t('stops.moveIntro', { word: words.word })}</legend>
              {rows.map((row) => (
                <label key={row.key} className="flex items-center gap-2 text-text-primary">
                  <input
                    type="checkbox"
                    data-testid={`stop-move-${row.key}`}
                    checked={move[row.key]}
                    onChange={(event) => setMove({ ...move, [row.key]: event.target.checked })}
                  />
                  {t(`stops.move.${row.key}` as never, { count: row.count })}
                </label>
              ))}
            </fieldset>
          )}
          {error && (
            <p role="alert" data-testid="stop-add-error" className="mt-3 text-danger">
              {error}
            </p>
          )}
          <div className="mt-5 flex items-center justify-end gap-2">
            {blocked && <span data-testid="stop-add-blocked" className="mr-auto text-xs text-text-tertiary">{blocked}</span>}
            <button type="button" onClick={onClose} className="rounded-md border border-border px-3 py-1.5">
              {t('stops.cancel')}
            </button>
            <button
              type="button"
              data-testid="stop-add-confirm"
              disabled={busy || !!blocked}
              title={blocked ?? undefined}
              onClick={() => void submit()}
              className="rounded-md bg-accent px-3 py-1.5 font-medium text-white disabled:opacity-50"
            >
              {t('stops.create')}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

/** Rename a stop, change its status, notes and (rarely) its own customer. */
export function EditStopDialog({
  project,
  stop,
  words,
  canViewParties,
  onClose,
  onSaved,
}: {
  project: Project
  stop: ProjectStop
  words: StopWords
  canViewParties: boolean
  onClose: () => void
  onSaved: () => void | Promise<void>
}) {
  const t = useT()
  const [name, setName] = React.useState(stop.name)
  const [status, setStatus] = React.useState(stop.status)
  const [notes, setNotes] = React.useState(stop.notes ?? '')
  const [client, setClient] = React.useState(stop.client_party_id ?? '')
  const [customers, setCustomers] = React.useState<Party[]>([])
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const blocked = !name.trim() ? t('stops.nameFirst') : null

  React.useEffect(() => {
    if (!canViewParties) return
    void (async () => {
      try {
        const page = await api.get<PartyPage>('/parties?role=customer&limit=200')
        setCustomers(page?.parties ?? [])
      } catch {
        // Without the list the customer stays as it is.
      }
    })()
  }, [canViewParties])

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.patch(`/projects/${project.id}/stops/${stop.id}`, {
        name: name.trim(),
        status,
        notes: notes.trim() || null,
        ...(canViewParties ? { client_party_id: client || null } : {}),
      })
      await onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('stops.moveFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content
          data-testid="stop-edit-dialog"
          className="fixed left-1/2 top-1/2 z-50 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary p-5 text-sm shadow-xl"
        >
          <Dialog.Title className="font-semibold text-text-primary">{t('stops.editTitle', { name: stop.name })}</Dialog.Title>
          <Dialog.Description className="sr-only">{t('stops.editTitle', { name: stop.name })}</Dialog.Description>
          <div className="mt-3 grid gap-3">
            <label className="text-xs text-text-secondary">
              {t('stops.nameLabel')}
              <Input aria-label={t('stops.nameLabel')} value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label className="text-xs text-text-secondary">
              {t('stops.status')}
              <select
                aria-label={t('stops.status')}
                value={status}
                onChange={(e) => setStatus(e.target.value)}
                className="mt-1 block h-9 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
              >
                {STATUSES.map((value) => (
                  <option key={value} value={value}>
                    {t(`stops.status.${value}` as never)}
                  </option>
                ))}
              </select>
            </label>
            {canViewParties && (
              <label className="text-xs text-text-secondary">
                {t('stops.customer')}
                <select
                  aria-label={t('stops.customer')}
                  data-testid="stop-customer"
                  value={client}
                  onChange={(e) => setClient(e.target.value)}
                  className="mt-1 block h-9 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
                >
                  <option value="">{t('stops.customerSame')}</option>
                  {stop.client_party_id && !customers.some((c) => c.id === stop.client_party_id) && (
                    <option value={stop.client_party_id}>{stop.client_name}</option>
                  )}
                  {customers.map((customer) => (
                    <option key={customer.id} value={customer.id}>
                      {customer.name}
                    </option>
                  ))}
                </select>
                <span className="mt-1 block text-text-tertiary">{t('stops.customerHint', { word: words.word })}</span>
              </label>
            )}
            <label className="text-xs text-text-secondary">
              {t('stops.notes')}
              <textarea
                aria-label={t('stops.notes')}
                rows={3}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className="mt-1 block w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
              />
            </label>
          </div>
          {error && (
            <p role="alert" data-testid="stop-edit-error" className="mt-3 text-danger">
              {error}
            </p>
          )}
          <div className="mt-5 flex items-center justify-end gap-2">
            {blocked && <span className="mr-auto text-xs text-text-tertiary">{blocked}</span>}
            <button type="button" onClick={onClose} className="rounded-md border border-border px-3 py-1.5">
              {t('stops.cancel')}
            </button>
            <button
              type="button"
              data-testid="stop-edit-save"
              disabled={busy || !!blocked}
              title={blocked ?? undefined}
              onClick={() => void save()}
              className="rounded-md bg-accent px-3 py-1.5 font-medium text-white disabled:opacity-50"
            >
              {t('stops.save')}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}


/**
 * Start a new stop from an existing one: the strips move to the new start
 * date, the newest budget is copied. What is not copied is said in the dialog
 * before and in the answer after.
 */
export function DuplicateStopDialog({
  project,
  stop,
  words,
  onClose,
  onDone,
}: {
  project: Project
  stop: ProjectStop
  words: StopWords
  onClose: () => void
  onDone: (message: string) => void | Promise<void>
}) {
  const t = useT()
  const needsDate = stop.counts.strips > 0
  const [name, setName] = React.useState('')
  const [start, setStart] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const blocked = !name.trim()
    ? t('stops.duplicateNameFirst', { word: words.word })
    : needsDate && !start
      ? t('stops.duplicateDateFirst')
      : null

  const go = async () => {
    setBusy(true)
    setError(null)
    try {
      const result = await api.post<StopDuplicateResponse>(`/projects/${project.id}/stops/${stop.id}/duplicate`, {
        name: name.trim(),
        ...(start ? { start_date: start } : {}),
      })
      const done = t('stops.duplicated', {
        name: result.stop.name,
        strips: result.strips,
        budgets: result.budgets,
      })
      await onDone([done, ...result.notes].join(' '))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('stops.moveFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content
          data-testid="stop-duplicate-dialog"
          className="fixed left-1/2 top-1/2 z-50 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary p-5 text-sm shadow-xl"
        >
          <Dialog.Title className="font-semibold text-text-primary">
            {t('stops.duplicateTitle', { word: words.word, name: stop.name })}
          </Dialog.Title>
          <Dialog.Description className="mt-1 text-xs text-text-secondary">{t('stops.duplicateHint')}</Dialog.Description>
          <div className="mt-3 grid gap-3">
            <label className="text-xs text-text-secondary">
              {t('stops.duplicateName', { word: words.word })}
              <Input
                aria-label={t('stops.duplicateName', { word: words.word })}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <label className="text-xs text-text-secondary">
              {t('stops.duplicateStart')}
              <Input
                type="date"
                aria-label={t('stops.duplicateStart')}
                data-testid="stop-duplicate-start"
                value={start}
                onChange={(e) => setStart(e.target.value)}
              />
            </label>
          </div>
          {error && (
            <p role="alert" data-testid="stop-duplicate-error" className="mt-3 text-danger">
              {error}
            </p>
          )}
          <div className="mt-5 flex items-center justify-end gap-2">
            {blocked && <span className="mr-auto text-xs text-text-tertiary">{blocked}</span>}
            <button type="button" onClick={onClose} className="rounded-md border border-border px-3 py-1.5">
              {t('stops.cancel')}
            </button>
            <button
              type="button"
              data-testid="stop-duplicate-go"
              disabled={busy || !!blocked}
              title={blocked ?? undefined}
              onClick={() => void go()}
              className="rounded-md bg-accent px-3 py-1.5 font-medium text-white disabled:opacity-50"
            >
              {t('stops.duplicateGo')}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
