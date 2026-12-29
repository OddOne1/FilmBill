'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import useSWR from 'swr'
import { X } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'
import type { IsoDate } from '@/lib/calendar-dates'
import { useCompanyStore } from '@/stores/company-store'
import { useT } from '@/components/shared/i18n-provider'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import type { PlannerEntry, PlannerEntryOptions, PlannerEntrySaved } from '@/types'

const FIELD =
  'h-9 w-full rounded-md border border-border bg-bg-tertiary px-2 text-base text-text-primary focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-60 md:text-sm max-md:h-11'

interface Draft {
  title: string
  start: string
  end: string
  note: string
  people: { id: string; name: string }[]
  equipment: { device_id: string; name: string; quantity: number; owned: number }[]
}

/**
 * A company entry (PL4): "Office closed", maintenance, private use. New when
 * `entryId` is `new`. Somebody who may not book sees it and cannot change it,
 * and is told why.
 */
export function EntryDialog({
  entryId,
  canEdit,
  day,
  onClose,
  onChanged,
}: {
  entryId: string
  canEdit: boolean
  /** The day a new entry starts on. */
  day: IsoDate
  onClose: () => void
  onChanged: () => void
}) {
  const t = useT()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const fresh = entryId === 'new'

  // Never revalidated while open: an answer coming in late must not undo typing.
  const once = { revalidateOnFocus: false, revalidateOnReconnect: false }
  const { data: entry, error: loadError } = useSWR<PlannerEntry>(
    !fresh && companyId ? [`/planner/entries/${entryId}`, companyId] : null,
    ([path]: [string]) => api.get<PlannerEntry>(path),
    once,
  )
  const { data: options } = useSWR<PlannerEntryOptions>(
    canEdit && companyId ? ['/planner/entries/options', companyId] : null,
    ([path]: [string]) => api.get<PlannerEntryOptions>(path),
    once,
  )

  const [typed, setTyped] = React.useState<Draft | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [warnings, setWarnings] = React.useState<string[] | null>(null)
  const [confirming, setConfirming] = React.useState(false)

  const saved: Draft | null = fresh
    ? { title: '', start: day, end: day, note: '', people: [], equipment: [] }
    : entry
      ? {
          title: entry.title,
          start: entry.start_date,
          end: entry.end_date,
          note: entry.note ?? '',
          people: entry.people,
          equipment: entry.equipment,
        }
      : null
  const draft = typed ?? saved
  const set = (change: Partial<Draft>) => draft && setTyped({ ...draft, ...change })

  async function save(event: React.FormEvent) {
    event.preventDefault()
    if (!draft) return
    setBusy(true)
    setError(null)
    const body = {
      title: draft.title,
      start_date: draft.start,
      end_date: draft.end,
      note: draft.note.trim() === '' ? null : draft.note,
      people: draft.people.map((p) => p.id),
      equipment: draft.equipment.map((e) => ({ device_id: e.device_id, quantity: e.quantity })),
    }
    try {
      const answer = fresh
        ? await api.post<PlannerEntrySaved>('/planner/entries', body)
        : await api.patch<PlannerEntrySaved>(`/planner/entries/${entryId}`, body)
      onChanged()
      // Saved either way; what clashes is said before the dialog goes.
      if (answer.warnings.length > 0) setWarnings(answer.warnings)
      else onClose()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('pn.entry.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    try {
      await api.post(`/planner/entries/${entryId}/remove`, {})
      onChanged()
      onClose()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('pn.entry.removeFailed'))
      throw err
    }
  }

  const missing = !draft
    ? null
    : draft.title.trim() === ''
      ? t('pn.entry.needsTitle')
      : draft.start === '' || draft.end === ''
        ? t('pn.entry.needsDates')
        : null

  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-full max-w-md -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl border border-border bg-bg-secondary p-5 shadow-xl"
        >
          <div className="mb-3 flex items-center justify-between gap-2">
            <Dialog.Title className="text-base font-semibold text-text-primary">
              {fresh ? t('pn.entry.new') : t('pn.entry.one')}
            </Dialog.Title>
            <Dialog.Close aria-label={t('pn.entry.close')} className="rounded p-2 text-text-tertiary hover:text-text-primary">
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>

          {loadError ? (
            <p role="alert" className="text-sm text-status-error">
              {t('pn.entry.loadFailed')}
            </p>
          ) : !draft ? (
            <p className="text-sm text-text-tertiary">{t('pn.loading')}</p>
          ) : warnings ? (
            <div role="status" className="space-y-3">
              <p className="text-sm text-text-primary">{t('pn.entry.savedBut')}</p>
              <ul className="list-disc space-y-1 pl-5 text-sm text-status-warning">
                {warnings.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
              <div className="flex justify-end">
                <Button size="sm" onClick={onClose}>
                  {t('pn.entry.ok')}
                </Button>
              </div>
            </div>
          ) : (
            <form onSubmit={save} className="space-y-3">
              {!canEdit && <p className="text-xs text-text-tertiary">{t('pn.entry.locked')}</p>}
              <label className="block text-xs text-text-secondary">
                {t('pn.entry.title')}
                <input
                  value={draft.title}
                  onChange={(e) => set({ title: e.target.value })}
                  disabled={!canEdit}
                  maxLength={200}
                  placeholder={t('pn.entry.titleHint')}
                  className={FIELD}
                />
              </label>
              <div className="grid grid-cols-2 gap-3">
                <label className="block text-xs text-text-secondary">
                  {t('pn.entry.from')}
                  <input
                    type="date"
                    value={draft.start}
                    disabled={!canEdit}
                    // Moving the start past the end takes the end with it.
                    onChange={(e) => set({ start: e.target.value, ...(e.target.value > draft.end ? { end: e.target.value } : {}) })}
                    className={FIELD}
                  />
                </label>
                <label className="block text-xs text-text-secondary">
                  {t('pn.entry.to')}
                  <input type="date" value={draft.end} disabled={!canEdit} onChange={(e) => set({ end: e.target.value })} className={FIELD} />
                </label>
              </div>

              {(canEdit || draft.people.length > 0) && (
                <fieldset className="space-y-1">
                  <legend className="text-xs text-text-secondary">{t('pn.layerCrew')}</legend>
                  {draft.people.map((person) => (
                    <div key={person.id} className="flex items-center gap-2 text-sm text-text-primary">
                      <span className="min-w-0 flex-1 truncate">{person.name}</span>
                      {canEdit && (
                        <button
                          type="button"
                          aria-label={t('pn.entry.takeOff', { name: person.name })}
                          onClick={() => set({ people: draft.people.filter((p) => p.id !== person.id) })}
                          className="rounded p-2 text-text-tertiary hover:text-status-error"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      )}
                    </div>
                  ))}
                  {canEdit && (
                    <select
                      aria-label={t('pn.entry.addPerson')}
                      value=""
                      onChange={(e) => {
                        const found = options?.people.find((p) => p.id === e.target.value)
                        if (found) set({ people: [...draft.people, found] })
                      }}
                      className={FIELD}
                    >
                      <option value="">{t('pn.entry.addPerson')}</option>
                      {options?.people
                        .filter((p) => !draft.people.some((on) => on.id === p.id))
                        .map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}
                          </option>
                        ))}
                    </select>
                  )}
                </fieldset>
              )}

              {(canEdit || draft.equipment.length > 0) && (
                <fieldset className="space-y-1">
                  <legend className="text-xs text-text-secondary">{t('pn.layerGear')}</legend>
                  {draft.equipment.map((item) => (
                    <div key={item.device_id} className="flex items-center gap-2 text-sm text-text-primary">
                      <span className="min-w-0 flex-1 truncate">{item.name}</span>
                      <input
                        type="number"
                        min={1}
                        max={item.owned}
                        value={item.quantity}
                        disabled={!canEdit}
                        aria-label={t('pn.entry.howMany', { name: item.name })}
                        onChange={(e) =>
                          set({
                            equipment: draft.equipment.map((x) =>
                              x.device_id === item.device_id ? { ...x, quantity: Math.max(1, Number(e.target.value) || 1) } : x,
                            ),
                          })
                        }
                        className={cn(FIELD, 'w-20')}
                      />
                      <span className="w-14 text-xs text-text-tertiary">{t('pn.entry.of', { count: item.owned })}</span>
                      {canEdit && (
                        <button
                          type="button"
                          aria-label={t('pn.entry.takeOff', { name: item.name })}
                          onClick={() => set({ equipment: draft.equipment.filter((x) => x.device_id !== item.device_id) })}
                          className="rounded p-2 text-text-tertiary hover:text-status-error"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      )}
                    </div>
                  ))}
                  {canEdit && (
                    <select
                      aria-label={t('pn.entry.addGear')}
                      value=""
                      onChange={(e) => {
                        const found = options?.equipment.find((d) => d.id === e.target.value)
                        if (found) {
                          set({ equipment: [...draft.equipment, { device_id: found.id, name: found.name, quantity: 1, owned: found.owned }] })
                        }
                      }}
                      className={FIELD}
                    >
                      <option value="">{t('pn.entry.addGear')}</option>
                      {options?.equipment
                        .filter((d) => d.owned > 0 && !draft.equipment.some((on) => on.device_id === d.id))
                        .map((d) => (
                          <option key={d.id} value={d.id}>
                            {d.name}
                          </option>
                        ))}
                    </select>
                  )}
                </fieldset>
              )}

              <label className="block text-xs text-text-secondary">
                {t('pn.entry.note')}
                <textarea
                  value={draft.note}
                  onChange={(e) => set({ note: e.target.value })}
                  disabled={!canEdit}
                  rows={2}
                  maxLength={4000}
                  className={cn(FIELD, 'h-auto py-2 max-md:h-auto')}
                />
              </label>

              {error && (
                <p role="alert" className="text-sm text-status-error">
                  {error}
                </p>
              )}
              {canEdit && (
                <div className="flex flex-wrap items-center justify-end gap-2">
                  {!fresh && (
                    <Button type="button" variant="secondary" size="sm" className="mr-auto" onClick={() => setConfirming(true)}>
                      {t('pn.entry.remove')}
                    </Button>
                  )}
                  {missing && <span className="text-xs text-text-tertiary">{missing}</span>}
                  <Button type="submit" size="sm" loading={busy} disabled={missing !== null}>
                    {t('pn.entry.save')}
                  </Button>
                </div>
              )}
            </form>
          )}
          <ConfirmDialog
            open={confirming}
            onOpenChange={setConfirming}
            title={t('pn.entry.removeTitle')}
            description={t('pn.entry.removeBody')}
            confirmLabel={t('pn.entry.remove')}
            cancelLabel={t('pn.entry.keep')}
            variant="danger"
            onConfirm={remove}
          />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
