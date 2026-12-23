'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { ActionDialog } from '@/components/quotes/quote-dialogs'
import { useT } from '@/components/shared/i18n-provider'
import type { AskCompose, CrewAssignment, CrewLinkChip } from '@/types'
import { outcomeFor, type Outcome } from './outcome'

type Kind = 'ask' | Outcome
type Candidate = { assignment: CrewAssignment; kind: Kind }
type Prepared = Candidate & { draft: AskCompose | null; failed: boolean }

const WORDS = {
  ask: {
    button: 'cl.all.button', title: 'cl.all.title', description: 'cl.all.description', none: 'cl.all.none',
    send: 'cl.all.send', sendOne: 'cl.all.sendOne', partial: 'cl.all.partial', pick: 'cl.all.pick',
  },
  outcome: {
    button: 'cl.out.button', title: 'cl.out.title', description: 'cl.out.description', none: 'cl.out.none',
    send: 'cl.out.send', sendOne: 'cl.out.sendOne', partial: 'cl.out.partial', pick: 'cl.out.pick',
  },
} as const

/**
 * One window, several people, each with their own email and their own link.
 * **Nobody is ticked** — the producer chooses — and a person with no email
 * address is listed with the reason, not hidden. Each message can be read
 * before it is sent.
 *
 * `ask` lists the scheduled people not asked yet. `outcome` lists, after the
 * producer has booked whom they wanted, who has not been told yet: "you're
 * booked" or "not this time", as the row says. Only people who came through a
 * link are listed there; anybody booked can also be told from their own row.
 */
export function AskEveryone({
  projectId,
  assignments,
  chipFor,
  onDone,
  mode = 'ask',
}: {
  projectId: string
  assignments: CrewAssignment[]
  chipFor: (assignmentId: string) => CrewLinkChip | null
  onDone: () => void | Promise<void>
  mode?: 'ask' | 'outcome'
}) {
  const t = useT()
  const words = WORDS[mode]
  const [open, setOpen] = React.useState(false)
  const [prepared, setPrepared] = React.useState<Prepared[] | null>(null)
  const [picked, setPicked] = React.useState<Set<string>>(new Set())
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [result, setResult] = React.useState<string | null>(null)

  const candidates: Candidate[] = assignments.flatMap((assignment): Candidate[] => {
    const chip = chipFor(assignment.id)
    if (mode === 'ask') {
      return assignment.status === 'scheduled' && !chip?.asked_at && !chip?.answer ? [{ assignment, kind: 'ask' }] : []
    }
    const kind = chip?.asked_at || chip?.answer ? outcomeFor(assignment, chip) : null
    return kind ? [{ assignment, kind }] : []
  })

  React.useEffect(() => {
    if (!open) return
    let live = true
    setPrepared(null)
    setPicked(new Set())
    setError(null)
    Promise.all(
      candidates.map(async ({ assignment, kind }): Promise<Prepared> => {
        try {
          const draft = await api.post<AskCompose>(`/projects/${projectId}/crew/${assignment.id}/ask/compose?kind=${kind}`, {})
          return { assignment, kind, draft, failed: false }
        } catch {
          return { assignment, kind, draft: null, failed: true }
        }
      }),
    ).then((rows) => live && setPrepared(rows))
    return () => {
      live = false
    }
    // The list is read once when the window opens: ticking boxes must not rebuild it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, projectId])

  // Nothing to offer: no scheduled people to ask, or nobody left to tell.
  if (mode === 'ask' ? assignments.every((a) => a.status !== 'scheduled') : candidates.length === 0 && !open && !result) return null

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
          kind: row.kind,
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
      setError(t(words.partial, { done, count: chosen.length, names: failedNames.join(', ') }))
    }
  }

  return (
    <>
      <button
        type="button"
        data-testid={mode === 'ask' ? 'crew-link-ask-all' : 'crew-link-tell-all'}
        onClick={() => {
          setResult(null)
          setOpen(true)
        }}
        className="mt-2 inline-flex min-h-9 items-center rounded-md border border-border px-2.5 text-xs text-text-primary hover:bg-bg-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
      >
        {t(words.button)}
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
        title={t(words.title)}
        description={t(words.description)}
        action={chosen.length === 1 ? t(words.sendOne) : t(words.send, { count: chosen.length })}
        busyLabel={t('cl.dialog.sending')}
        why={why}
        onConfirm={() => void send()}
        error={error}
        busy={busy}
      >
        {candidates.length === 0 ? (
          <p className="text-xs text-text-secondary">{t(words.none)}</p>
        ) : (
          <ul className="space-y-1" data-testid="crew-link-all-list">
            {(prepared ?? candidates.map((c) => ({ ...c, draft: null, failed: false }))).map((row) => {
              const ok = askable(row)
              return (
                <li key={row.assignment.id} className="flex min-h-9 flex-wrap items-center gap-2 rounded border border-border/60 px-2 py-1 text-sm">
                  <input
                    type="checkbox"
                    aria-label={t(words.pick, { name: row.assignment.party_name })}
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
                  {mode === 'outcome' && (
                    <span className="rounded bg-bg-tertiary px-1.5 py-0.5 text-2xs text-text-secondary">
                      {t(row.kind === 'booked' ? 'cl.out.booked' : 'cl.out.filled')}
                    </span>
                  )}
                  <span className="ml-auto truncate text-xs text-text-tertiary">
                    {prepared === null ? '' : ok ? (row.draft as AskCompose).to.join(', ') : t('cl.all.noAddress')}
                  </span>
                  {row.draft && (
                    <details className="basis-full text-xs">
                      <summary className="cursor-pointer py-1 text-accent">{t('cl.all.showText')}</summary>
                      <p className="font-medium text-text-primary">{row.draft.subject}</p>
                      <p className="whitespace-pre-wrap break-words text-text-secondary">{row.draft.body}</p>
                    </details>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </ActionDialog>
    </>
  )
}
