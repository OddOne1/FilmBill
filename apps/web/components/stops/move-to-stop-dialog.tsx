'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import type { ProjectStop, StopMoveResponse } from '@/types'
import type { StopWords } from '@/lib/stops'

const PROJECT_LEVEL = '__project__'

/**
 * Moving strips, budgets and documents between stops, in every direction.
 *
 * Two requests on purpose: choosing the target asks the API what WOULD move
 * (`confirm: false`, nothing changes) and the window lists it, including what
 * travels along; only the Move button sends `confirm: true`. A finalized
 * document is named as such, and the note says that only the place it is
 * listed under changes. Whatever the API refuses is shown as its own sentence.
 */
export function MoveToStopDialog({
  projectId,
  kind,
  ids,
  title,
  currentStopId,
  stops,
  words,
  onClose,
  onMoved,
}: {
  projectId: string
  kind: 'strip' | 'budget' | 'document'
  ids: string[]
  /** What is being moved, as the person knows it ("Quote AN-2026-0003"). */
  title: string
  currentStopId: string | null
  stops: ProjectStop[]
  words: StopWords
  onClose: () => void
  onMoved: () => void | Promise<void>
}) {
  const t = useT()
  const targets = stops.filter((stop) => stop.is_active && stop.id !== currentStopId)
  const [target, setTarget] = React.useState<string>('')
  const [plan, setPlan] = React.useState<StopMoveResponse | null>(null)
  const [checking, setChecking] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const idsKey = ids.join(',')

  React.useEffect(() => {
    if (!target) {
      setPlan(null)
      return
    }
    let stale = false
    setChecking(true)
    setError(null)
    void (async () => {
      try {
        const preview = await api.post<StopMoveResponse>(`/projects/${projectId}/stops/move`, {
          kind,
          ids,
          to_stop_id: target === PROJECT_LEVEL ? null : target,
          confirm: false,
        })
        if (!stale) setPlan(preview)
      } catch (err) {
        if (!stale) {
          setPlan(null)
          setError(err instanceof ApiError ? err.detail : t('stops.moveFailed'))
        }
      } finally {
        if (!stale) setChecking(false)
      }
    })()
    return () => {
      stale = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target, projectId, kind, idsKey])

  const nothingToMove = plan !== null && plan.changed === 0
  // Why Move is not available, said in a sentence (rule 17c).
  const blocked = !target
    ? t('stops.moveConfirmReason')
    : checking
      ? t('stops.moveChecking')
      : nothingToMove
        ? t('stops.moveNothing')
        : plan === null
          ? (error ?? t('stops.moveChecking'))
          : null

  const confirm = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.post<StopMoveResponse>(`/projects/${projectId}/stops/move`, {
        kind,
        ids,
        to_stop_id: target === PROJECT_LEVEL ? null : target,
        confirm: true,
      })
      await onMoved()
      onClose()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('stops.moveFailed'))
    } finally {
      setBusy(false)
    }
  }

  const nameOf = (id: string | null | undefined) =>
    id ? (stops.find((stop) => stop.id === id)?.name ?? '') : t('stops.projectLevel')

  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content
          data-testid="stop-move-dialog"
          className="fixed left-1/2 top-1/2 z-50 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary p-5 text-sm shadow-xl"
        >
          <Dialog.Title className="font-semibold text-text-primary">{t('stops.moveTitle', { word: words.word })}</Dialog.Title>
          <Dialog.Description className="mt-1 text-text-secondary">
            {title} · {t('stops.listedUnder')}: {nameOf(currentStopId)}
          </Dialog.Description>

          <label className="mt-4 block text-xs text-text-secondary">
            {t('stops.moveTo')}
            <select
              aria-label={t('stops.moveTo')}
              data-testid="stop-move-target"
              value={target}
              onChange={(event) => setTarget(event.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
            >
              <option value="" />
              {currentStopId !== null && <option value={PROJECT_LEVEL}>{t('stops.projectLevel')}</option>}
              {targets.map((stop) => (
                <option key={stop.id} value={stop.id}>
                  {stop.name}
                </option>
              ))}
            </select>
          </label>

          {checking && (
            <p className="mt-3 flex items-center gap-2 text-text-secondary">
              <Loader2 className="h-3.5 w-3.5 animate-spin" /> {t('stops.moveChecking')}
            </p>
          )}

          {plan && (
            <div data-testid="stop-move-plan" className="mt-3 space-y-2">
              <p className="text-xs text-text-tertiary">{t('stops.moveList')}</p>
              <ul className="divide-y divide-border rounded-md border border-border">
                {plan.items.map((item) => (
                  <li key={item.id} data-testid="stop-move-item" className="flex flex-wrap items-center gap-2 px-3 py-1.5">
                    <span className="text-text-primary">{item.label}</span>
                    {item.finalized && (
                      <span className="rounded bg-bg-primary px-1.5 py-0.5 text-[11px] text-text-secondary">
                        {t('stops.moveFinalized')}
                      </span>
                    )}
                    {item.follows && <span className="text-xs text-text-tertiary">{t('stops.moveAlong')}</span>}
                    <span className="ml-auto text-xs text-text-tertiary">
                      {nameOf(item.from_stop_id)} → {nameOf(item.to_stop_id)}
                    </span>
                  </li>
                ))}
              </ul>
              {plan.notes.map((note) => (
                <p key={note} data-testid="stop-move-note" className="text-text-secondary">
                  {note}
                </p>
              ))}
            </div>
          )}

          {error && (
            <p role="alert" data-testid="stop-move-error" className="mt-3 text-danger">
              {error}
            </p>
          )}
          {blocked && target && !checking && !error && (
            <p data-testid="stop-move-blocked" className="mt-3 text-status-warning">
              {blocked}
            </p>
          )}

          <div className="mt-5 flex justify-end gap-2">
            <button type="button" onClick={onClose} className="rounded-md border border-border px-3 py-1.5">
              {t('stops.cancel')}
            </button>
            <button
              type="button"
              data-testid="stop-move-confirm"
              disabled={busy || !!blocked}
              title={blocked ?? undefined}
              onClick={() => void confirm()}
              className="rounded-md bg-accent px-3 py-1.5 font-medium text-white disabled:opacity-50"
            >
              {t('stops.moveConfirm')}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
