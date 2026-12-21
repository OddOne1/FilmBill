'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { ActionDialog } from '@/components/quotes/quote-dialogs'
import { useT } from '@/components/shared/i18n-provider'
import type { AskCompose, CrewAssignment, CrewLinkChip } from '@/types'

type Prepared = { assignment: CrewAssignment; draft: AskCompose | null; failed: boolean }

/**
 * "Ask everyone who is scheduled": one window, each person with their own
 * email and their own link. **Nobody is ticked** — the producer chooses — and a
 * person with no email address is listed with the reason, not hidden.
 * People already asked are left out; ask them again from their own row.
 */
export function AskEveryone({
  projectId,
  assignments,
  chipFor,
  onDone,
}: {
  projectId: string
  assignments: CrewAssignment[]
  chipFor: (assignmentId: string) => CrewLinkChip | null
  onDone: () => void | Promise<void>
}) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const [prepared, setPrepared] = React.useState<Prepared[] | null>(null)
  const [picked, setPicked] = React.useState<Set<string>>(new Set())
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [result, setResult] = React.useState<string | null>(null)

  const candidates = assignments.filter((a) => a.status === 'scheduled' && !chipFor(a.id)?.asked_at && !chipFor(a.id)?.answer)

  React.useEffect(() => {
    if (!open) return
    let live = true
    setPrepared(null)
    setPicked(new Set())
    setError(null)
    Promise.all(
      candidates.map(async (assignment): Promise<Prepared> => {
        try {
          const draft = await api.post<AskCompose>(`/projects/${projectId}/crew/${assignment.id}/ask/compose?kind=ask`, {})
          return { assignment, draft, failed: false }
        } catch {
          return { assignment, draft: null, failed: true }
        }
      }),
    ).then((rows) => live && setPrepared(rows))
    return () => {
      live = false
    }
    // The list is read once when the window opens: ticking boxes must not rebuild it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, projectId])

  if (assignments.every((a) => a.status !== 'scheduled')) return null

  const askable = (row: Prepared) => Boolean(row.draft && row.draft.to.length > 0)
  const chosen = (prepared ?? []).filter((row) => picked.has(row.assignment.id) && askable(row))
  const why =
    prepared === null ? t('cl.dialog.whyLoading') : chosen.length === 0 ? t('cl.all.whyNone') : null

  const send = async () => {
    setBusy(true)
    setError(null)
    const failedNames: string[] = []
    let done = 0
    for (const row of chosen) {
      const draft = row.draft as AskCompose
      try {
        await api.post(`/projects/${projectId}/crew/${row.assignment.id}/ask`, {
          to: draft.to,
          subject: draft.subject,
          body: draft.body,
          kind: 'ask',
        })
        done += 1
      } catch (e) {
        failedNames.push(row.assignment.party_name)
        if (e instanceof ApiError && e.status === 403) break
      }
    }
    setBusy(false)
    await onDone()
    if (failedNames.length === 0) {
      setResult(t('cl.all.done', { count: done }))
      setOpen(false)
    } else {
      setError(t('cl.all.partial', { done, count: chosen.length, names: failedNames.join(', ') }))
    }
  }

  return (
    <>
      <button
        type="button"
        data-testid="crew-link-ask-all"
        onClick={() => {
          setResult(null)
          setOpen(true)
        }}
        className="mt-2 inline-flex min-h-9 items-center rounded-md border border-border px-2.5 text-xs text-text-primary hover:bg-bg-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
      >
        {t('cl.all.button')}
      </button>
      {result && (
        <p role="status" className="mt-1 text-xs text-text-secondary">
          {result}
        </p>
      )}
      <ActionDialog
        open={open}
        onOpenChange={setOpen}
        wide
        title={t('cl.all.title')}
        description={t('cl.all.description')}
        action={chosen.length === 1 ? t('cl.all.sendOne') : t('cl.all.send', { count: chosen.length })}
        busyLabel={t('cl.dialog.sending')}
        why={why}
        onConfirm={() => void send()}
        error={error}
        busy={busy}
      >
        {candidates.length === 0 ? (
          <p className="text-xs text-text-secondary">{t('cl.all.none')}</p>
        ) : (
          <ul className="space-y-1" data-testid="crew-link-all-list">
            {(prepared ?? candidates.map((assignment) => ({ assignment, draft: null, failed: false }))).map((row) => {
              const ok = askable(row)
              return (
                <li key={row.assignment.id} className="flex min-h-9 items-center gap-2 rounded border border-border/60 px-2 py-1 text-sm">
                  <input
                    type="checkbox"
                    aria-label={t('cl.all.pick', { name: row.assignment.party_name })}
                    disabled={!ok}
                    checked={picked.has(row.assignment.id)}
                    onChange={(e) =>
                      setPicked((cur) => {
                        const next = new Set(cur)
                        if (e.target.checked) next.add(row.assignment.id)
                        else next.delete(row.assignment.id)
                        return next
                      })
                    }
                  />
                  <span className="text-text-primary">{row.assignment.party_name}</span>
                  {row.assignment.role_name && <span className="text-xs text-text-secondary">{row.assignment.role_name}</span>}
                  <span className="ml-auto truncate text-xs text-text-tertiary">
                    {prepared === null ? '' : ok ? (row.draft as AskCompose).to.join(', ') : t('cl.all.noAddress')}
                  </span>
                </li>
              )
            })}
          </ul>
        )}
      </ActionDialog>
    </>
  )
}
