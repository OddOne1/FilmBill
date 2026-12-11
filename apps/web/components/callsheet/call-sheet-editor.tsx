'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { useRouter } from 'next/navigation'
import { AlertTriangle, Download, Send, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { DeleteDialog } from '@/components/ui/delete-dialog'
import { cn, resolveApiMediaUrl } from '@/lib/utils'
import { usePermissions } from '@/hooks/use-permissions'
import { Field, fieldClass } from '@/components/design/fields'
import { EmailComposer } from '@/components/quotes/quote-email'
import { LayoutEditor, type SheetMode } from '@/components/design/layout-editor'
import { designApi, errorText, type Catalog, type ThemeResponse } from '@/components/design/design-api'
import type { Layout } from '@/components/design/layout-ops'
import { BoundData, type BoundActions } from './bound-data'
import {
  SENT_VIA,
  asLayout,
  callSheetApi,
  previewSource,
  revisionEmailApi,
  shortDay,
  type CallSheet,
  type CallSheetEvent,
  type Changes,
  type Language,
  type Resolved,
  type Revision,
  type SentVia,
} from './callsheet-api'

const NO_EDIT =
  'You can look at this call sheet but not change it: changing call sheets needs the call sheet editing permission (owner, admin or producer).'
const ARCHIVED = 'This call sheet is archived. Restore it to change it.'

const EVENT_WORDS: Record<string, string> = {
  created: 'Created',
  released: 'Released',
  downloaded: 'PDF downloaded',
  marked_sent: 'Marked as sent',
  reopened_draft: 'Draft reopened',
  duplicated: 'Duplicated',
}

function when(iso: string): string {
  return new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/**
 * The call sheet editor (C1): D1's layout editor in sheet mode — the sheet's
 * own copy of a layout, previewed with the production's real data — with the
 * data-bound controls under each block, the warnings, the release and the
 * log. The preview is always the server's HTML (D165).
 */
export function CallSheetEditor({ sheetId }: { sheetId: string }) {
  const router = useRouter()
  const { can, loaded } = usePermissions()
  const [deleting, setDeleting] = React.useState(false)
  const [sheet, setSheet] = React.useState<CallSheet | null>(null)
  const [resolved, setResolved] = React.useState<Resolved | null>(null)
  const [changes, setChanges] = React.useState<Changes | null>(null)
  const [revisions, setRevisions] = React.useState<Revision[]>([])
  const [events, setEvents] = React.useState<CallSheetEvent[]>([])
  const [catalog, setCatalog] = React.useState<Catalog | null>(null)
  const [themes, setThemes] = React.useState<ThemeResponse[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [message, setMessage] = React.useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [dirty, setDirty] = React.useState(false)
  const [stamp, setStamp] = React.useState(0)
  const [selectRequest, setSelectRequest] = React.useState<{ id: string; n: number } | null>(null)
  const [releasing, setReleasing] = React.useState(false)
  const [sendingFor, setSendingFor] = React.useState<number | null>(null)
  const [emailing, setEmailing] = React.useState<number | null>(null)
  const version = React.useRef(0)

  const canEdit = loaded && can('callsheets.edit') && !!sheet?.is_active
  const readOnlyReason = !sheet ? undefined : !can('callsheets.edit') ? NO_EDIT : !sheet.is_active ? ARCHIVED : undefined

  const accept = (next: CallSheet) => {
    version.current = next.draft_version
    setSheet(next)
  }

  /** What the system says now: the data, the change sentences, the log. */
  const refreshData = React.useCallback(async () => {
    const [r, c, revs, evs] = await Promise.all([
      callSheetApi.resolved(sheetId),
      callSheetApi.changes(sheetId),
      callSheetApi.revisions(sheetId),
      callSheetApi.events(sheetId),
    ])
    setResolved(r)
    setChanges(c)
    setRevisions(revs.revisions)
    setEvents(evs.events)
    setStamp((n) => n + 1)
  }, [sheetId])

  React.useEffect(() => {
    let live = true
    Promise.all([callSheetApi.get(sheetId), designApi.catalog()])
      .then(([s, cat]) => {
        if (!live) return
        accept(s)
        setCatalog(cat)
      })
      .catch((e) => live && setError(errorText(e, 'The call sheet could not be loaded. Reload the page.')))
    designApi
      .themes()
      .then((t) => live && setThemes(t.themes))
      .catch(() => undefined)
    refreshData().catch((e) => live && setError(errorText(e, "The call sheet's data could not be loaded. Reload the page.")))
    return () => {
      live = false
    }
  }, [sheetId, refreshData])

  const run = async (what: () => Promise<CallSheet>, fallback: string) => {
    setMessage(null)
    try {
      accept(await what())
      await refreshData()
    } catch (e) {
      setMessage({ kind: 'error', text: errorText(e, fallback) })
    }
  }

  const patch = (body: Parameters<typeof callSheetApi.update>[1]) =>
    run(() => callSheetApi.update(sheetId, { ...body, expected_version: version.current }), 'The call sheet could not be changed. Try again.')

  const actionsFor = (blockId: string): BoundActions => ({
    stored: ((sheet?.overrides ?? {}) as Record<string, any>)[blockId] ?? {},
    override: (key, field, value) => run(() => callSheetApi.override(sheetId, { block_id: blockId, key, field, value }), 'That value could not be saved. Try again.'),
    reset: (key, field) => run(() => callSheetApi.reset(sheetId, { block_id: blockId, key, field }), 'That value could not be reset. Try again.'),
    hide: (key, what, hidden) => run(() => callSheetApi.hide(sheetId, { block_id: blockId, key, what, hidden }), 'That could not be hidden. Try again.'),
  })

  const crew = React.useMemo(() => {
    const seen = new Map<string, string>()
    for (const data of Object.values(resolved?.data ?? {})) {
      for (const group of ((data as any).groups ?? []) as any[]) {
        for (const row of group.rows ?? []) if (row.kind === 'crew' && !seen.has(row.key)) seen.set(row.key, row.name)
      }
    }
    return Array.from(seen.entries()).map(([key, name]) => ({ key, name }))
  }, [resolved])

  const marks = React.useMemo(
    () => Object.fromEntries((changes?.changed_blocks ?? []).map((id) => [id, 'Changed'])),
    [changes],
  )
  const source = React.useMemo(() => previewSource(sheetId), [sheetId])

  if (error) {
    return (
      <p role="alert" className="mt-4 text-sm text-status-error">
        {error}
      </p>
    )
  }
  if (!sheet || !catalog) return <p className="mt-6 text-sm text-text-secondary">Loading the call sheet…</p>

  const latest = revisions[0] ?? null
  const nextNumber = (latest?.number ?? 0) + 1
  const releaseBlocked = !canEdit ? readOnlyReason ?? NO_EDIT : dirty ? 'Save the layout first: a release prints the saved sheet.' : null

  const mode: SheetMode = {
    toolbar: (
      <SheetToolbar
        sheet={sheet}
        readOnly={!canEdit}
        onName={(name) => patch({ name })}
        onLanguage={(language) => patch({ language })}
        onIncludeScheduled={(include_scheduled) => patch({ include_scheduled })}
        onDays={(days) => patch({ days })}
      />
    ),
    save: async (layout: Layout) => {
      const saved = await callSheetApi.saveRows(sheetId, { page: layout.page, rows: layout.rows, expected_version: version.current })
      accept(saved)
      await refreshData()
      return asLayout(saved)
    },
    previewSource: source,
    refreshToken: `${sheet.draft_version}:${stamp}`,
    readOnlyReason,
    dayOptions: sheet.days.map((d) => ({ value: d, label: shortDay(d) })),
    marks,
    selectRequest,
    blockExtras: (block, edit) => (
      <BoundData block={block} data={resolved?.data?.[block.id]} act={actionsFor(block.id)} readOnly={!canEdit} edit={edit} crew={crew} />
    ),
  }
  const jump = (id: string) => setSelectRequest((r) => ({ id, n: (r?.n ?? 0) + 1 }))

  return (
    <div className="mt-4 space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-text-secondary" data-testid="draft-status">
          {latest ? `Draft after revision ${latest.number}` : 'Draft — not released yet'}
        </span>
        <div className="ml-auto flex items-center gap-2">
          {releaseBlocked && <span className="text-xs text-text-tertiary">{releaseBlocked}</span>}
          <Button size="sm" onClick={() => setReleasing(true)} disabled={!!releaseBlocked} title={releaseBlocked ?? undefined}>
            Release revision {nextNumber}
          </Button>
          {/* Never released: delete it. Released: the crew may hold a copy, so archive it (and bring it back). */}
          {!latest ? (
            <Button
              size="sm"
              variant="secondary"
              className="text-status-error"
              disabled={!can('callsheets.edit')}
              title={!can('callsheets.edit') ? NO_EDIT : 'Delete this call sheet. It was never released, so nobody has a copy.'}
              onClick={() => setDeleting(true)}
              data-testid="delete-call-sheet"
            >
              Delete call sheet…
            </Button>
          ) : sheet.is_active ? (
            <Button
              size="sm"
              variant="secondary"
              disabled={!can('callsheets.edit')}
              title={!can('callsheets.edit') ? NO_EDIT : 'It leaves the list and can be restored. A released call sheet is not deleted, because the crew may hold a copy.'}
              onClick={() => void run(() => callSheetApi.archive(sheetId), 'The call sheet could not be archived. Try again.')}
              data-testid="archive-call-sheet"
            >
              Archive
            </Button>
          ) : (
            <Button
              size="sm"
              variant="secondary"
              disabled={!can('callsheets.edit')}
              title={!can('callsheets.edit') ? NO_EDIT : undefined}
              onClick={() => void run(() => callSheetApi.restore(sheetId), 'The call sheet could not be restored. Try again.')}
              data-testid="restore-call-sheet"
            >
              Restore
            </Button>
          )}
        </div>
      </div>
      {message && (
        <p role={message.kind === 'error' ? 'alert' : 'status'} className={cn('text-xs', message.kind === 'error' ? 'text-status-error' : 'text-status-success')}>
          {message.text}
        </p>
      )}

      <Warnings resolved={resolved} onJump={jump} />
      {changes?.base_revision && changes.sentences.length > 0 && (
        <section className="rounded border border-status-warning/40 bg-status-warning/5 p-2 text-xs" aria-label="Changes since the last release" data-testid="changes-panel">
          <h3 className="mb-1 font-semibold text-text-primary">What changed since revision {changes.base_revision}</h3>
          <ul className="space-y-0.5">
            {changes.sentences.map((sentence, i) => (
              <li key={sentence}>
                {sentence}{' '}
                {changes.changed_blocks[i] && (
                  <button type="button" className="text-accent hover:underline" onClick={() => jump(changes.changed_blocks[i])}>
                    Show
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <LayoutEditor
        key={sheet.id}
        saved={asLayout(sheet)}
        catalog={catalog}
        themes={themes}
        canEdit={canEdit}
        onSaved={() => setMessage({ kind: 'ok', text: 'Layout saved.' })}
        onDirtyChange={setDirty}
        sheet={mode}
      />

      <Revisions
        revisions={revisions}
        canEdit={canEdit}
        onDownload={async (n) => {
          setMessage(null)
          // Opened first, filled after: a window opened after an await is blocked.
          const target = window.open('', '_blank')
          try {
            const link = await callSheetApi.pdfLink(sheetId, n)
            // The API hands out a path on itself (`/files/object/...`), so the
            // same link works on the LAN and through the tunnel.
            const url = resolveApiMediaUrl(link.url) ?? link.url
            if (target) target.location.href = url
            else window.location.assign(url)
            await refreshData()
          } catch (e) {
            target?.close()
            setMessage({ kind: 'error', text: errorText(e, 'The PDF could not be opened. Try again.') })
          }
        }}
        onMarkSent={setSendingFor}
        onEmail={setEmailing}
      />
      <Events events={events} />

      <DeleteDialog
        open={deleting}
        onOpenChange={setDeleting}
        title={`Delete “${sheet.name}”?`}
        description="This call sheet was never released, so nobody has a copy. It is deleted for good; the crew, days and places it shows stay in the project. The deletion is recorded in the audit log."
        onConfirm={async () => {
          await callSheetApi.discard(sheetId)
          router.push(`/projects/${sheet.project_id}?tab=callsheets`)
        }}
      />
      <ReleaseDialog
        open={releasing}
        onOpenChange={setReleasing}
        sheetId={sheetId}
        number={nextNumber}
        onReleased={async (n) => {
          setMessage({ kind: 'ok', text: `Revision ${n} released. Review and send it, or download it below and mark it as sent once it has gone out.` })
          accept(await callSheetApi.get(sheetId))
          await refreshData()
          setEmailing(n)
        }}
      />
      {emailing !== null && (
        <EmailComposer
          key={emailing}
          quote={{ id: sheetId, number: `revision ${emailing}` }}
          open
          onOpenChange={(o) => !o && setEmailing(null)}
          noun="call sheet"
          emailApi={revisionEmailApi(emailing)}
          withCc={false}
          addAll
          toHint="Each address gets its own message; nobody sees who else received it. Type an address and press Enter to add it; click × to remove one."
          onQueued={async () => {
            const n = emailing
            setEmailing(null)
            setMessage({ kind: 'ok', text: `Revision ${n} is queued for sending. The Events list shows it once the mail server has accepted it.` })
            await refreshData()
          }}
        />
      )}
      <MarkSentDialog
        number={sendingFor}
        onClose={() => setSendingFor(null)}
        onSend={async (body) => {
          await callSheetApi.markSent(sheetId, sendingFor!, body)
          setSendingFor(null)
          setMessage({ kind: 'ok', text: `Revision ${sendingFor} marked as sent.` })
          await refreshData()
        }}
      />
    </div>
  )
}

function SheetToolbar({
  sheet,
  readOnly,
  onName,
  onLanguage,
  onIncludeScheduled,
  onDays,
}: {
  sheet: CallSheet
  readOnly: boolean
  onName: (name: string) => void
  onLanguage: (language: Language) => void
  onIncludeScheduled: (value: boolean) => void
  onDays: (days: string[]) => void
}) {
  const [name, setName] = React.useState(sheet.name)
  React.useEffect(() => setName(sheet.name), [sheet.name])
  const [days, setDays] = React.useState<string[]>(sheet.days)
  React.useEffect(() => setDays(sheet.days), [sheet.days])
  const daysChanged = JSON.stringify([...days].sort()) !== JSON.stringify(sheet.days)
  return (
    <div className="flex w-full flex-wrap items-end gap-3" data-testid="sheet-toolbar">
      <Field label="Call sheet" className="min-w-[14rem] flex-1">
        <input
          className={fieldClass}
          value={name}
          disabled={readOnly}
          onChange={(e) => setName(e.target.value)}
          onBlur={() => name.trim() && name.trim() !== sheet.name && onName(name.trim())}
        />
      </Field>
      <Field label="Language">
        <select className={cn(fieldClass, 'w-28')} value={sheet.language} disabled={readOnly} onChange={(e) => onLanguage(e.target.value as Language)}>
          <option value="en">English</option>
          <option value="de">German</option>
        </select>
      </Field>
      <label className="flex h-8 items-center gap-1.5 text-xs text-text-secondary">
        <input type="checkbox" checked={sheet.include_scheduled} disabled={readOnly} onChange={(e) => onIncludeScheduled(e.target.checked)} />
        Include scheduled (tentative)
      </label>
      <details className="text-xs text-text-secondary">
        <summary className="cursor-pointer">
          {sheet.strip_name}: {sheet.days.length} day{sheet.days.length === 1 ? '' : 's'}
        </summary>
        <div className="mt-1 flex flex-wrap gap-2">
          {sheet.strip_days.map((d) => (
            <label key={d.date} className="flex items-center gap-1">
              <input
                type="checkbox"
                aria-label={`Day ${shortDay(d.date)}`}
                disabled={readOnly}
                checked={days.includes(d.date)}
                onChange={(e) => setDays(e.target.checked ? [...days, d.date] : days.filter((x) => x !== d.date))}
              />
              {shortDay(d.date)}
              {d.type === 'off' && <span className="text-text-tertiary">(off)</span>}
            </label>
          ))}
        </div>
        {!readOnly && (
          <Button
            size="sm"
            variant="secondary"
            className="mt-1 h-7 px-2 text-xs"
            disabled={!daysChanged || days.length === 0}
            title={days.length === 0 ? 'Tick at least one day.' : !daysChanged ? 'Tick or untick a day first.' : undefined}
            onClick={() => onDays([...days].sort())}
          >
            Use these days
          </Button>
        )}
        <p className="mt-1 text-[11px] text-text-tertiary">A new day gets no section by itself: add a container bound to it, or make a new sheet.</p>
      </details>
    </div>
  )
}

function Warnings({ resolved, onJump }: { resolved: Resolved | null; onJump: (id: string) => void }) {
  const warnings = resolved?.warnings ?? []
  if (warnings.length === 0) return null
  return (
    <section className="rounded border border-status-warning/40 bg-status-warning/5 p-2 text-xs" aria-label="Warnings" data-testid="warnings-panel">
      <h3 className="mb-1 flex items-center gap-1 font-semibold text-text-primary">
        <AlertTriangle className="h-3.5 w-3.5 text-status-warning" /> Check before you release
      </h3>
      <ul className="space-y-0.5">
        {warnings.map((w) => (
          <li key={w.message}>
            {w.message}{' '}
            {w.block_id && (
              <button type="button" className="text-accent hover:underline" onClick={() => onJump(w.block_id!)}>
                Show the block
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

function Revisions({ revisions, canEdit, onDownload, onMarkSent, onEmail }: { revisions: Revision[]; canEdit: boolean; onDownload: (n: number) => void; onMarkSent: (n: number) => void; onEmail: (n: number) => void }) {
  return (
    <section className="space-y-2" aria-label="Revisions">
      <h3 className="text-sm font-semibold text-text-primary">Revisions</h3>
      {revisions.length === 0 ? (
        <p className="text-xs text-text-secondary">Nothing released yet. Releasing makes revision 1: a PDF that is kept as it went out.</p>
      ) : (
        <ul className="space-y-2" data-testid="revisions">
          {revisions.map((r) => (
            <li key={r.number} className="rounded border border-border p-2 text-xs" data-testid="revision">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-text-primary">Revision {r.number}</span>
                <span className="text-text-secondary">
                  {when(r.released_at)}
                  {r.released_by_name ? ` · ${r.released_by_name}` : ''}
                </span>
                <span className="ml-auto flex gap-1">
                  <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => onDownload(r.number)}>
                    <Download className="h-3.5 w-3.5" /> Download PDF
                  </Button>
                  {canEdit && (
                    <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => onEmail(r.number)} data-testid="review-and-send">
                      <Send className="h-3.5 w-3.5" /> Review and send…
                    </Button>
                  )}
                  {canEdit && (
                    <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => onMarkSent(r.number)}>
                      <Send className="h-3.5 w-3.5" /> Mark as sent
                    </Button>
                  )}
                </span>
              </div>
              {r.note && <p className="mt-1 text-text-secondary">{r.note}</p>}
              {r.changes.length > 0 && (
                <ul className="mt-1 list-disc pl-4 text-text-secondary">
                  {r.changes.map((c) => (
                    <li key={c}>{c}</li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function Events({ events }: { events: CallSheetEvent[] }) {
  if (events.length === 0) return null
  return (
    <section className="space-y-1" aria-label="Events">
      <h3 className="text-sm font-semibold text-text-primary">Events</h3>
      <ul className="space-y-0.5 text-xs text-text-secondary" data-testid="events">
        {events.map((e, i) => (
          <li key={`${e.at}-${i}`}>
            {when(e.at)} · {EVENT_WORDS[e.kind] ?? e.kind}
            {e.revision_number ? ` (revision ${e.revision_number})` : ''}
            {e.actor_name ? ` · ${e.actor_name}` : ''}
            {e.kind === 'marked_sent' && (
              <>
                {' '}
                · via {SENT_VIA.find((v) => v.value === e.payload.via)?.label ?? String(e.payload.via)} to {String(e.payload.recipients ?? '')}
                {e.payload.note ? ` — ${String(e.payload.note)}` : ''}
              </>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

function ReleaseDialog({
  open,
  onOpenChange,
  sheetId,
  number,
  onReleased,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  sheetId: string
  number: number
  onReleased: (n: number) => Promise<void>
}) {
  const [changes, setChanges] = React.useState<Changes | null>(null)
  const [note, setNote] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  React.useEffect(() => {
    if (!open) return
    setChanges(null)
    setError(null)
    callSheetApi
      .changes(sheetId)
      .then(setChanges)
      .catch((e) => setError(errorText(e, 'What changed could not be worked out. You can still release.')))
  }, [open, sheetId])

  const release = async () => {
    setBusy(true)
    setError(null)
    try {
      const revision = await callSheetApi.release(sheetId, note.trim() || null)
      setNote('')
      onOpenChange(false)
      await onReleased(revision.number)
    } catch (e) {
      setError(errorText(e, 'The revision could not be released. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(34rem,94vw)] -translate-x-1/2 -translate-y-1/2 space-y-3 rounded-lg border border-border bg-bg-primary p-4 shadow-xl">
          <div className="flex items-center gap-2">
            <Dialog.Title className="text-sm font-semibold text-text-primary">Release revision {number}</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label="Close">
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="text-xs text-text-secondary">
            The PDF is made now and kept exactly as it is; later changes go into the next revision.
          </Dialog.Description>
          <div className="text-xs" data-testid="release-changes">
            {number === 1 ? (
              <p className="text-text-secondary">This is the first release.</p>
            ) : changes === null ? (
              <p className="text-text-tertiary">Working out what changed…</p>
            ) : (
              <>
                <h4 className="font-semibold text-text-primary">What changed since revision {number - 1}</h4>
                {changes.sentences.length === 0 ? (
                  <p className="text-text-secondary">Nothing has changed since revision {number - 1}.</p>
                ) : (
                  <ul className="list-disc pl-4 text-text-secondary">
                    {changes.sentences.map((s) => (
                      <li key={s}>{s}</li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </div>
          <Field label="Note (optional)">
            <textarea className="h-16 w-full rounded border border-border bg-bg-primary p-1.5 text-sm" value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          {error && (
            <p role="alert" className="text-xs text-status-error">
              {error}
            </p>
          )}
          <div className="flex justify-end">
            <Button size="sm" onClick={release} disabled={busy}>
              {busy ? 'Making the PDF…' : `Release revision ${number}`}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

function MarkSentDialog({
  number,
  onClose,
  onSend,
}: {
  number: number | null
  onClose: () => void
  onSend: (body: { via: SentVia; recipients: string; note: string | null }) => Promise<void>
}) {
  const [via, setVia] = React.useState<SentVia>('email')
  const [recipients, setRecipients] = React.useState('')
  const [note, setNote] = React.useState('')
  const [error, setError] = React.useState<string | null>(null)
  const why = recipients.trim() ? null : 'Say who it was sent to.'
  return (
    <Dialog.Root open={number !== null} onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(28rem,94vw)] -translate-x-1/2 -translate-y-1/2 space-y-3 rounded-lg border border-border bg-bg-primary p-4 shadow-xl">
          <Dialog.Title className="text-sm font-semibold text-text-primary">Mark revision {number} as sent</Dialog.Title>
          <Dialog.Description className="text-xs text-text-secondary">FilmBill sends nothing itself; this records how you sent it.</Dialog.Description>
          <Field label="Sent via">
            <select className={fieldClass} value={via} onChange={(e) => setVia(e.target.value as SentVia)}>
              {SENT_VIA.map((v) => (
                <option key={v.value} value={v.value}>
                  {v.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="To">
            <input className={fieldClass} value={recipients} placeholder="Crew group, Anna, Ben" onChange={(e) => setRecipients(e.target.value)} />
          </Field>
          <Field label="Note (optional)">
            <input className={fieldClass} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          {error && (
            <p role="alert" className="text-xs text-status-error">
              {error}
            </p>
          )}
          <div className="flex items-center justify-end gap-2">
            {why && <span className="text-xs text-text-tertiary">{why}</span>}
            <Button
              size="sm"
              disabled={!!why}
              title={why ?? undefined}
              onClick={async () => {
                setError(null)
                try {
                  await onSend({ via, recipients: recipients.trim(), note: note.trim() || null })
                  setRecipients('')
                  setNote('')
                } catch (e) {
                  setError(errorText(e, 'It could not be marked as sent. Try again.'))
                }
              }}
            >
              Mark as sent
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
