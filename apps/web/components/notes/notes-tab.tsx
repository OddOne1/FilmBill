'use client'

import * as React from 'react'
import useSWR from 'swr'
import { Lock, MessageSquare, Pencil, Reply, Trash2 } from 'lucide-react'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'
import { useCompanyStore } from '@/stores/company-store'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { useUrlSearch } from '@/lib/use-url-state'
import type { Project, ProjectStop } from '@/types'
import type { StopWords } from '@/lib/stops'
import { fromParts, noteApi, type Note } from './note-api'
import { NoteComposer, type ScopeChoice } from './note-composer'
import { NoteAttachmentList } from './note-attachments'

const MANAGEMENT_ROLES = ['owner', 'admin', 'accountant', 'producer']
const REFRESH_MS = 30_000

/** Make `http(s)://…` in a text part clickable; the rest stays text. */
function Linked({ text }: { text: string }) {
  const pieces = text.split(/(https?:\/\/[^\s<>"']+)/g)
  return (
    <>
      {pieces.map((piece, i) =>
        /^https?:\/\//.test(piece) ? (
          <a key={i} href={piece} target="_blank" rel="noopener noreferrer" className="break-all text-accent underline">
            {piece}
          </a>
        ) : (
          <React.Fragment key={i}>{piece}</React.Fragment>
        ),
      )}
    </>
  )
}

function NoteBody({ note }: { note: Note }) {
  const t = useT()
  if (note.removed) return <p className="text-sm italic text-text-tertiary">{t('nt.removed')}</p>
  if (note.parts.length === 0) return null
  return (
    <p className="whitespace-pre-wrap break-words text-sm text-text-primary">
      {note.parts.map((part, i) =>
        part.kind === 'mention' ? (
          <span
            key={i}
            title={part.former ? t('nt.former') : undefined}
            className={cn('rounded bg-accent-muted px-1 font-medium text-accent', part.former && 'opacity-70')}
          >
            @{part.text}
          </span>
        ) : (
          <Linked key={i} text={part.text} />
        ),
      )}
    </p>
  )
}

interface Props {
  project: Project
  stops: ProjectStop[]
  words: StopWords
  /** The stop the project page is filtered to, if any: the tab opens on it. */
  stopFilter: string
}

/**
 * Project → Documents → Notes (N1). One conversation list, newest at the
 * bottom, with the box fixed under it. Chips narrow it to the whole project, a
 * stop (with its days' notes) or a day. Notes refresh every 30 seconds and when
 * the tab is shown again; there is no chat server, no typing indicator.
 */
export function NotesTab({ project, stops, words, stopFilter }: Props) {
  const t = useT()
  const intl = useIntlLocale()
  const role = useCompanyStore((s) => s.companies.find((c) => c.id === s.activeCompanyId)?.role ?? null)
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const wanted = useUrlSearch().get('note')
  const canWriteManagement = role !== null && MANAGEMENT_ROLES.includes(role)

  const [scopeKey, setScopeKey] = React.useState<string>(
    stopFilter && stopFilter !== 'none' ? `stop:${stopFilter}` : stopFilter === 'none' ? 'project' : 'all',
  )
  const { data, error, mutate } = useSWR(
    companyId ? ['/notes', companyId, project.id] : null,
    () => noteApi.list(project.id),
    { refreshInterval: REFRESH_MS, revalidateOnFocus: true },
  )
  const [replyTo, setReplyTo] = React.useState<Note | null>(null)
  const [editing, setEditing] = React.useState<string | null>(null)
  const [removing, setRemoving] = React.useState<Note | null>(null)
  const [actionError, setActionError] = React.useState<string | null>(null)
  const endRef = React.useRef<HTMLDivElement>(null)
  const scrolled = React.useRef(false)

  const notes = React.useMemo(() => data?.notes ?? [], [data])
  const stopName = (id: string | null | undefined) => stops.find((s) => s.id === id)?.name ?? ''
  const dayLabel = (date: string | null | undefined) =>
    date ? new Intl.DateTimeFormat(intl, { day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(`${date}T12:00:00`)) : ''

  // Days that have a note get their own chip; a day with no note needs none.
  const dayChips = React.useMemo(() => {
    const seen = new Map<string, string>()
    for (const n of notes) if (n.day_id && n.day_date && !seen.has(n.day_id)) seen.set(n.day_id, n.day_date)
    return Array.from(seen.entries()).sort((a, b) => a[1].localeCompare(b[1]))
  }, [notes])

  const activeStops = stops.filter((s) => s.is_active)
  const scopes: ScopeChoice[] = [
    { key: 'project', label: t('nt.scopeProject'), target: { kind: 'project' } },
    ...activeStops.map((s) => ({ key: `stop:${s.id}`, label: `${words.word}: ${s.name}`, target: { kind: 'stop' as const, id: s.id } })),
    ...dayChips.map(([id, date]) => ({ key: `day:${id}`, label: t('nt.day', { date: dayLabel(date) }), target: { kind: 'day' as const, id } })),
  ]
  const composerScope = scopes.some((s) => s.key === scopeKey) ? scopeKey : 'project'

  const dayStop = (n: Note) => n.stop_id ?? n.day_stop_id ?? null
  const inScope = (n: Note) => {
    if (scopeKey === 'all') return true
    if (scopeKey === 'project') return !n.stop_id && !n.day_id
    if (scopeKey.startsWith('stop:')) return dayStop(n) === scopeKey.slice(5)
    if (scopeKey.startsWith('day:')) return n.day_id === scopeKey.slice(4)
    return true
  }
  const shown = notes.filter(inScope)
  const threads = shown.filter((n) => !n.parent_id)
  const repliesOf = (id: string) => shown.filter((n) => n.parent_id === id)

  React.useEffect(() => {
    if (!data || scrolled.current) return
    scrolled.current = true
    const target = wanted ? document.getElementById(`note-${wanted}`) : null
    if (target && typeof target.scrollIntoView === 'function') target.scrollIntoView({ block: 'center' })
    else if (endRef.current && typeof endRef.current.scrollIntoView === 'function') endRef.current.scrollIntoView({ block: 'end' })
  }, [data, wanted])

  const when = (iso: string) =>
    new Intl.DateTimeFormat(intl, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(iso))

  const tag = (n: Note) => {
    if (n.stop_id) return `${words.word}: ${stopName(n.stop_id)}`
    if (n.day_id || n.day_removed) {
      const base = t(n.day_removed ? 'nt.dayGone' : 'nt.day', { date: dayLabel(n.day_date) })
      const sid = n.day_stop_id
      return sid ? `${base} · ${stopName(sid)}` : base
    }
    return null
  }

  const remove = async () => {
    if (!removing) return
    try {
      await noteApi.remove(project.id, removing.id)
      await mutate()
    } catch (err) {
      setActionError(err instanceof ApiError ? err.detail : t('nt.removeFailed'))
    }
  }

  const card = (n: Note, reply = false) => (
    <article
      key={n.id}
      id={`note-${n.id}`}
      data-testid="note"
      className={cn(
        'rounded-lg border border-border bg-bg-secondary p-3',
        reply && 'ml-4 border-l-2 border-l-accent/40 md:ml-8',
        wanted === n.id && 'ring-2 ring-accent',
      )}
    >
      <header className="mb-1 flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-xs text-text-tertiary">
        <span className="text-sm font-medium text-text-primary">
          {n.author ? n.author.name : t('nt.former')}
          {n.author?.former ? ` (${t('nt.former')})` : ''}
        </span>
        <time dateTime={n.created_at}>{when(n.created_at)}</time>
        {n.edited_at && !n.removed && <span>· {t('nt.edited')}</span>}
        {n.management_only && !n.removed && (
          <span className="inline-flex items-center gap-1 rounded bg-bg-tertiary px-1.5 py-0.5 text-text-secondary">
            <Lock className="h-3 w-3" />
            {t('nt.managementOnly')}
          </span>
        )}
        {!reply && tag(n) && <span className="rounded bg-bg-tertiary px-1.5 py-0.5 text-text-secondary">{tag(n)}</span>}
      </header>
      {editing === n.id ? (
        (() => {
          const start = fromParts(n.parts)
          return (
            <NoteComposer
              projectId={project.id}
              scopes={scopes}
              scopeKey={composerScope}
              onScopeKey={setScopeKey}
              canWriteManagement={false}
              onPosted={() => undefined}
              initialText={start.text}
              initialMentions={start.mentions}
              initialManagementOnly={n.management_only}
              initialAttachments={(n.attachments ?? [])
                .filter((a) => a.status === 'ok' && a.file_id)
                .map((a) => ({ id: a.file_id as string, name: a.name ?? '', thumb_url: a.thumb_url, content_type: a.content_type }))}
              editing
              onSubmitEdit={async (body, attachmentIds) => {
                await noteApi.update(project.id, n.id, { body, attachment_ids: attachmentIds })
                setEditing(null)
                await mutate()
              }}
              onCancelEdit={() => setEditing(null)}
            />
          )
        })()
      ) : (
        <>
          <NoteBody note={n} />
          <NoteAttachmentList note={n} projectId={project.id} />
        </>
      )}
      {!n.removed && editing !== n.id && (
        <div className="mt-1 flex flex-wrap gap-1 text-xs">
          {!reply && (
            <button
              type="button"
              onClick={() => setReplyTo(n)}
              className="inline-flex min-h-8 items-center gap-1 rounded px-2 text-text-secondary hover:text-text-primary max-md:min-h-11"
            >
              <Reply className="h-3.5 w-3.5" />
              {t('nt.reply')}
            </button>
          )}
          {n.can_edit && (
            <button
              type="button"
              onClick={() => setEditing(n.id)}
              className="inline-flex min-h-8 items-center gap-1 rounded px-2 text-text-secondary hover:text-text-primary max-md:min-h-11"
            >
              <Pencil className="h-3.5 w-3.5" />
              {t('nt.edit')}
            </button>
          )}
          {n.can_remove && (
            <button
              type="button"
              onClick={() => setRemoving(n)}
              className="inline-flex min-h-8 items-center gap-1 rounded px-2 text-text-secondary hover:text-red-400 max-md:min-h-11"
            >
              <Trash2 className="h-3.5 w-3.5" />
              {t('nt.remove')}
            </button>
          )}
        </div>
      )}
    </article>
  )

  const chip = (key: string, label: string) => (
    <button
      key={key}
      type="button"
      aria-pressed={scopeKey === key}
      onClick={() => setScopeKey(key)}
      className={cn(
        'inline-flex h-8 shrink-0 items-center whitespace-nowrap rounded-full border px-3 text-sm max-md:h-11',
        scopeKey === key ? 'border-accent bg-accent-muted text-accent' : 'border-border text-text-secondary hover:text-text-primary',
      )}
    >
      {label}
    </button>
  )

  return (
    <section className="mt-5 flex min-h-[60vh] flex-col" aria-label={t('nt.title')} data-testid="notes-tab">
      <div className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-2" role="group" aria-label={t('nt.scopeLabel')}>
        {chip('all', t('nt.scopeAll'))}
        {chip('project', t('nt.scopeProject'))}
        {activeStops.map((s) => chip(`stop:${s.id}`, s.name))}
        {dayChips.map(([id, date]) => chip(`day:${id}`, dayLabel(date)))}
      </div>

      {error && !data && <p role="alert" className="py-6 text-sm text-red-400">{t('nt.loadFailed')}</p>}
      {actionError && <p role="alert" className="py-2 text-sm text-red-400">{actionError}</p>}

      <div className="flex-1 space-y-3">
        {data && threads.length === 0 && (
          <div className="flex flex-col items-center gap-2 py-10 text-center text-sm text-text-secondary">
            <MessageSquare className="h-6 w-6 text-text-tertiary" />
            <p className="max-w-sm">{t('nt.emptyList')}</p>
          </div>
        )}
        {threads.map((n) => (
          <div key={n.id} className="space-y-2">
            {card(n)}
            {repliesOf(n.id).map((r) => card(r, true))}
          </div>
        ))}
        <div ref={endRef} />
      </div>

      <NoteComposer
        key={replyTo?.id ?? 'new'}
        projectId={project.id}
        scopes={scopes}
        scopeKey={composerScope}
        onScopeKey={setScopeKey}
        replyTo={replyTo ? { id: replyTo.id, name: replyTo.author?.name ?? t('nt.former'), managementOnly: replyTo.management_only } : null}
        onCancelReply={() => setReplyTo(null)}
        canWriteManagement={canWriteManagement}
        onPosted={async () => {
          setReplyTo(null)
          await mutate()
          requestAnimationFrame(() => endRef.current?.scrollIntoView?.({ block: 'end' }))
        }}
      />

      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(open) => {
          if (!open) setRemoving(null)
        }}
        title={t('nt.removeTitle')}
        description={t('nt.removeText')}
        confirmLabel={t('nt.remove')}
        cancelLabel={t('nt.cancel')}
        variant="danger"
        onConfirm={remove}
      />
    </section>
  )
}
