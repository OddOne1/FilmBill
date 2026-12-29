'use client'

import * as React from 'react'
import { AtSign, Loader2, Lock, Send, X } from 'lucide-react'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import { AutoGrowTextarea } from '@/components/ui/auto-grow-textarea'
import { noteApi, toStoredBody, type Mention, type NotePerson } from './note-api'
import { AttachButtons, AttachedChips, type Attached } from './note-attachments'

/**
 * Where a new note goes, as the composer's scope picker offers it.
 * `kind: 'project'` is the whole project; a stop or a day names its id.
 */
export interface NoteTarget {
  kind: 'project' | 'stop' | 'day'
  id?: string
}

export interface ScopeChoice {
  key: string
  label: string
  target: NoteTarget
}

/** `@` followed by letters right before the caret: the word being typed. */
function typedMention(text: string, caret: number): { start: number; query: string } | null {
  const before = text.slice(0, caret)
  const at = before.lastIndexOf('@')
  if (at < 0) return null
  if (at > 0 && !/\s/.test(before[at - 1])) return null
  const query = before.slice(at + 1)
  if (/[\n]/.test(query) || query.length > 40) return null
  return { start: at, query }
}

/**
 * The box under the list: a note, an @ button and the picker for it, a scope
 * choice, "management only", Send. On a phone it is stuck to the bottom of the
 * scroll area above the home bar; the text is 16 px so Safari does not zoom
 * the page when it is focused; every control is at least 44 px high.
 *
 * Picking a colleague writes `@Name` into the box and remembers who it was;
 * the API receives `@[id]` for each (see `toStoredBody`). The API refuses a
 * mention of somebody who cannot read the note, and its sentence is shown.
 */
export function NoteComposer({
  projectId,
  scopes,
  scopeKey,
  onScopeKey,
  replyTo,
  onCancelReply,
  canWriteManagement,
  onPosted,
  initialText = '',
  initialMentions = [],
  initialManagementOnly = false,
  initialAttachments = [],
  editing = false,
  onSubmitEdit,
  onCancelEdit,
}: {
  projectId: string
  scopes: ScopeChoice[]
  scopeKey: string
  onScopeKey: (key: string) => void
  replyTo?: { id: string; name: string; managementOnly: boolean } | null
  onCancelReply?: () => void
  canWriteManagement: boolean
  onPosted: () => void | Promise<void>
  initialText?: string
  initialMentions?: Mention[]
  initialManagementOnly?: boolean
  initialAttachments?: Attached[]
  editing?: boolean
  onSubmitEdit?: (body: string, attachmentIds: string[]) => Promise<void>
  onCancelEdit?: () => void
}) {
  const t = useT()
  const [text, setText] = React.useState(initialText)
  const [mentions, setMentions] = React.useState<Mention[]>(initialMentions)
  const [managementOnly, setManagementOnly] = React.useState(initialManagementOnly)
  const [attached, setAttached] = React.useState<Attached[]>(initialAttachments)
  const [people, setPeople] = React.useState<NotePerson[]>([])
  const [peopleFailed, setPeopleFailed] = React.useState(false)
  const [caret, setCaret] = React.useState(0)
  const [pickerOpen, setPickerOpen] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const box = React.useRef<HTMLTextAreaElement>(null)
  // Who may be mentioned depends on who can read the note: a reply takes its parent's visibility.
  const mgmt = editing ? initialManagementOnly : replyTo ? Boolean(replyTo.managementOnly) : managementOnly

  React.useEffect(() => {
    let cancelled = false
    noteApi
      .people(projectId, mgmt)
      .then((answer) => {
        if (!cancelled) {
          setPeople(answer.people)
          setPeopleFailed(false)
        }
      })
      .catch(() => {
        if (!cancelled) setPeopleFailed(true)
      })
    return () => {
      cancelled = true
    }
  }, [projectId, mgmt])

  const typing = typedMention(text, caret)
  const showList = pickerOpen || typing !== null
  const query = (typing?.query ?? '').toLowerCase()
  const matches = people.filter((p) => p.name.toLowerCase().includes(query)).slice(0, 8)

  // The caret is put back as soon as the new text is in the box (before the browser
  // paints), not a frame later: typing straight after picking a name must land after it.
  const pendingCaret = React.useRef<number | null>(null)
  const placeCaret = (position: number) => {
    pendingCaret.current = position
    setCaret(position)
  }
  React.useLayoutEffect(() => {
    const position = pendingCaret.current
    if (position === null) return
    pendingCaret.current = null
    box.current?.focus()
    box.current?.setSelectionRange(position, position)
  }, [text])

  const pick = (person: NotePerson) => {
    const start = typing ? typing.start : caret
    const end = typing ? caret : caret
    const insert = `@${person.name} `
    const next = text.slice(0, start) + insert + text.slice(end)
    setText(next)
    setMentions((current) => (current.some((m) => m.id === person.id) ? current : [...current, { id: person.id, name: person.name }]))
    setPickerOpen(false)
    placeCaret(start + insert.length)
  }

  const openPicker = () => {
    // The @ button: insert an "@" at the caret (so the list filters as the person types) and open it.
    const el = box.current
    const position = el ? el.selectionStart : text.length
    const needsSpace = position > 0 && !/\s/.test(text[position - 1])
    const insert = needsSpace ? ' @' : '@'
    setText(text.slice(0, position) + insert + text.slice(position))
    setPickerOpen(true)
    placeCaret(position + insert.length)
  }

  const send = async () => {
    setError(null)
    if (!text.trim() && attached.length === 0) {
      setError(t('nt.empty'))
      box.current?.focus()
      return
    }
    setBusy(true)
    try {
      const body = toStoredBody(text, mentions)
      if (editing && onSubmitEdit) {
        await onSubmitEdit(body, attached.map((a) => a.id))
      } else {
        const choice = scopes.find((s) => s.key === scopeKey) ?? scopes[0]
        await noteApi.create(projectId, {
          body,
          stop_id: replyTo ? null : choice.target.kind === 'stop' ? choice.target.id : null,
          day_id: replyTo ? null : choice.target.kind === 'day' ? choice.target.id : null,
          parent_id: replyTo?.id ?? null,
          management_only: replyTo ? false : managementOnly,
          attachment_ids: attached.map((a) => a.id),
        })
        setText('')
        setAttached([])
        setMentions([])
        setManagementOnly(false)
        await onPosted()
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('nt.sendFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      data-testid="note-composer"
      className={cn(
        'rounded-lg border border-border bg-bg-secondary p-2',
        !editing && 'sticky bottom-0 z-10 mt-4 pb-[max(0.5rem,env(safe-area-inset-bottom))] shadow-[0_-8px_16px_-12px_rgba(0,0,0,0.4)]',
      )}
    >
      {replyTo && !editing && (
        <div className="mb-1 flex items-center gap-2 text-xs text-text-secondary">
          <span className="min-w-0 truncate">{t('nt.replyingTo', { name: replyTo.name })}</span>
          <button
            type="button"
            onClick={onCancelReply}
            aria-label={t('nt.cancel')}
            className="ml-auto inline-flex h-8 w-8 items-center justify-center rounded text-text-tertiary hover:text-text-primary max-md:h-11 max-md:w-11"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}
      <div className="relative">
        {showList && (
          <div
            role="listbox"
            aria-label={t('nt.mention')}
            className="absolute bottom-full left-0 right-0 z-20 mb-1 max-h-60 overflow-y-auto rounded-lg border border-border bg-bg-secondary shadow-lg"
          >
            {peopleFailed ? (
              <p className="px-3 py-3 text-sm text-text-secondary">{t('nt.peopleFailed')}</p>
            ) : matches.length === 0 ? (
              <p className="px-3 py-3 text-sm text-text-secondary">{t('nt.mentionNone')}</p>
            ) : (
              matches.map((person) => (
                <button
                  key={person.id}
                  type="button"
                  role="option"
                  aria-selected="false"
                  // mousedown, not click: the box must not lose its caret before the pick.
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => pick(person)}
                  className="flex min-h-11 w-full items-center px-3 py-2 text-left text-sm text-text-primary hover:bg-bg-tertiary"
                >
                  {person.name}
                </button>
              ))
            )}
          </div>
        )}
        <AutoGrowTextarea
          ref={box}
          value={text}
          rows={2}
          maxLength={4000}
          aria-label={t('nt.placeholder')}
          placeholder={t('nt.placeholder')}
          onChange={(e) => {
            setText(e.target.value)
            setCaret(e.target.selectionStart)
            setPickerOpen(false)
          }}
          onSelect={(e) => setCaret((e.target as HTMLTextAreaElement).selectionStart)}
          onKeyDown={(e) => {
            if (e.key === 'Escape') setPickerOpen(false)
            if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) void send()
          }}
          className="max-h-48 min-h-[3rem] w-full resize-none rounded-md border border-border bg-bg-tertiary px-3 py-2 text-base text-text-primary placeholder:text-text-tertiary focus:outline-none focus:ring-2 focus:ring-accent md:text-sm"
        />
      </div>
      <AttachedChips items={attached} onRemove={(id) => setAttached((list) => list.filter((a) => a.id !== id))} />
      {error && (
        <p role="alert" className="mt-1 text-sm text-red-400">
          {error}
        </p>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={openPicker}
          className="inline-flex h-9 items-center gap-1 rounded-md border border-border px-2 text-sm text-text-secondary hover:text-text-primary max-md:h-11 max-md:px-3"
        >
          <AtSign className="h-4 w-4" />
          <span>{t('nt.mention')}</span>
        </button>
        <AttachButtons
          projectId={projectId}
          chosen={attached}
          onAdd={(item) => setAttached((list) => (list.some((a) => a.id === item.id) ? list : [...list, item]))}
          onError={setError}
        />
        {!editing && !replyTo && scopes.length > 1 && (
          <label className="flex items-center gap-1 text-sm text-text-secondary">
            <span className="sr-only md:not-sr-only">{t('nt.addTo')}</span>
            <select
              value={scopeKey}
              onChange={(e) => onScopeKey(e.target.value)}
              className="h-9 max-w-[11rem] rounded-md border border-border bg-bg-tertiary px-2 text-base text-text-primary md:text-sm max-md:h-11"
            >
              {scopes.map((s) => (
                <option key={s.key} value={s.key}>
                  {s.label}
                </option>
              ))}
            </select>
          </label>
        )}
        {!editing && !replyTo && canWriteManagement && (
          <label className="flex min-h-9 items-center gap-1.5 text-sm text-text-secondary max-md:min-h-11">
            <input
              type="checkbox"
              checked={managementOnly}
              onChange={(e) => setManagementOnly(e.target.checked)}
              className="h-4 w-4 max-md:h-5 max-md:w-5"
            />
            <Lock className="h-3.5 w-3.5" />
            <span>{t('nt.managementOnly')}</span>
          </label>
        )}
        <span className="ml-auto flex items-center gap-2">
          {editing && (
            <button
              type="button"
              onClick={onCancelEdit}
              className="h-9 rounded-md px-3 text-sm text-text-secondary hover:text-text-primary max-md:h-11"
            >
              {t('nt.cancel')}
            </button>
          )}
          <button
            type="button"
            onClick={() => void send()}
            disabled={busy}
            className="inline-flex h-9 items-center gap-1.5 rounded-md bg-accent px-3 text-sm font-medium text-white hover:opacity-90 disabled:opacity-60 max-md:h-11 max-md:px-4"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
            {busy ? t('nt.sending') : editing ? t('nt.save') : t('nt.send')}
          </button>
        </span>
      </div>
    </div>
  )
}
