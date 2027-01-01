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
import { useIntlLocale, useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { EmailComposer } from '@/components/quotes/quote-email'
import { PreviewPane } from '@/components/design/preview-pane'
import { useUnsavedGuard } from '@/components/design/themes-tab'
import { designApi, errorText, type Catalog } from '@/components/design/design-api'
import type { Layout } from '@/components/design/layout-ops'
import type { BoundActions } from './bound-data'
import { SheetForm } from './sheet-form'
import { PlaceOverlay } from './place-overlay'
import { hasAdded } from './sheet-form-ops'
import { ApproveDialog } from './approve-dialog'
import { SheetWeatherSettings } from './weather-settings'
import {
  SENT_VIA,
  callSheetApi,
  layoutOfSheet,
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
  type WeatherSettings,
} from './callsheet-api'

/** How often the open editor asks for a newer forecast. The server only goes
 *  to the weather server when what it has is older than half an hour. */
const WEATHER_EVERY_MS = 5 * 60 * 1000

function hasWeatherBlock(rows: unknown): boolean {
  return ((rows as { blocks?: { type?: string; rows?: unknown }[] }[] | undefined) ?? []).some((row) =>
    (row.blocks ?? []).some((b) => b.type === 'weather' || hasWeatherBlock(b.rows)),
  )
}

const EVENT_KINDS = ['created', 'released', 'downloaded', 'marked_sent', 'reopened_draft', 'duplicated', 'approved', 'approval_stopped']

/** How a revision went out, in the reader's language. */
function sentViaLabel(value: string, t: TranslateFn): string {
  const known = SENT_VIA.find((v) => v.value === value)
  return known ? t(`cs.via.${known.value}` as MessageKey) : value
}

function when(iso: string, locale: string): string {
  return new Date(iso).toLocaleString(locale, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/**
 * The call sheet editor (C1): the sheet's sections as a form to fill in
 * (`sheet-form.tsx`), next to the preview with the production's real data,
 * with the warnings, the release and the log. The layout itself is set up in
 * Settings → Design. The preview is always the server's HTML (D165).
 */
export function CallSheetEditor({ sheetId }: { sheetId: string }) {
  const router = useRouter()
  const t = useT()
  const intl = useIntlLocale()
  const NO_EDIT = t('cs.e.noEdit')
  const ARCHIVED = t('cs.e.archived')
  const { can, loaded } = usePermissions()
  const [deleting, setDeleting] = React.useState(false)
  const [sheet, setSheet] = React.useState<CallSheet | null>(null)
  const [resolved, setResolved] = React.useState<Resolved | null>(null)
  const [changes, setChanges] = React.useState<Changes | null>(null)
  const [revisions, setRevisions] = React.useState<Revision[]>([])
  const [events, setEvents] = React.useState<CallSheetEvent[]>([])
  const [catalog, setCatalog] = React.useState<Catalog | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [message, setMessage] = React.useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  // What was typed into the form and not saved yet; null = nothing.
  const [draft, setDraft] = React.useState<Layout | null>(null)
  const [saving, setSaving] = React.useState(false)
  const [stamp, setStamp] = React.useState(0)
  const [selectRequest, setSelectRequest] = React.useState<{ id: string; n: number } | null>(null)
  const [releasing, setReleasing] = React.useState(false)
  const [sendingFor, setSendingFor] = React.useState<number | null>(null)
  const [emailing, setEmailing] = React.useState<number | null>(null)
  const [approving, setApproving] = React.useState<number | null>(null)
  const version = React.useRef(0)
  const placed = React.useRef<Set<string> | null>(null)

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
      .catch((e) => live && setError(errorText(e, t('cs.e.loadFailed'))))
    refreshData().catch((e) => live && setError(errorText(e, t('cs.e.dataFailed'))))
    return () => {
      live = false
    }
  }, [sheetId, refreshData, t])

  // C2: the forecast is fetched only while this editor is open and on screen.
  const [weatherNote, setWeatherNote] = React.useState<string | null>(null)
  const weatherShown = !!sheet && hasWeatherBlock(sheet.rows)
  // Asks again at once when what the weather depends on changes.
  const weatherKey = sheet ? JSON.stringify([sheet.days, sheet.weather_effective, sheet.draft_version]) : ''
  React.useEffect(() => {
    if (!canEdit || !weatherShown) return
    let live = true
    const ask = async () => {
      if (document.visibilityState === 'hidden') return
      try {
        const answer = await callSheetApi.refreshWeather(sheetId)
        if (!live) return
        setWeatherNote(answer.failed ? t('cs.wx.failed') : null)
        if (answer.updated) await refreshData()
      } catch {
        if (live) setWeatherNote(t('cs.wx.failed'))
      }
    }
    void ask()
    const timer = window.setInterval(() => void ask(), WEATHER_EVERY_MS)
    document.addEventListener('visibilitychange', ask)
    return () => {
      live = false
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', ask)
    }
  }, [sheetId, canEdit, weatherShown, weatherKey, refreshData, t])

  const run = async (what: () => Promise<CallSheet>, fallback: string) => {
    setMessage(null)
    try {
      accept(await what())
      await refreshData()
    } catch (e) {
      setMessage({ kind: 'error', text: errorText(e, fallback) })
    }
  }

  const serverLayout = React.useMemo(() => (sheet ? layoutOfSheet(sheet) : null), [sheet])
  const dirty = !!draft && !!serverLayout && JSON.stringify(draft) !== JSON.stringify(serverLayout)
  useUnsavedGuard(dirty && canEdit)
  const change = React.useCallback(
    (make: (current: Layout) => Layout) => setDraft((current) => make(current ?? (serverLayout as Layout))),
    [serverLayout],
  )

  /** Saves the typed rows; false when the server refused them. */
  const save = async (): Promise<boolean> => {
    const sent = draft
    if (!sent || !dirty) return true
    setSaving(true)
    setMessage(null)
    try {
      accept(await callSheetApi.saveRows(sheetId, { page: sent.page, rows: sent.rows, expected_version: version.current }))
      // Anything typed while this was on its way stays a draft.
      setDraft((current) => (current === sent ? null : current))
      setMessage({ kind: 'ok', text: t('cs.e.saved') })
      await refreshData()
      return true
    } catch (e) {
      setMessage({ kind: 'error', text: errorText(e, t('cs.e.changeFailed')) })
      return false
    } finally {
      setSaving(false)
    }
  }

  const patch = (body: Parameters<typeof callSheetApi.update>[1]) =>
    run(() => callSheetApi.update(sheetId, { ...body, expected_version: version.current }), t('cs.e.changeFailed'))

  const actionsFor = (blockId: string): BoundActions => ({
    stored: ((sheet?.overrides ?? {}) as Record<string, any>)[blockId] ?? {},
    override: (key, field, value) => run(() => callSheetApi.override(sheetId, { block_id: blockId, key, field, value }), t('cs.e.overrideFailed')),
    reset: (key, field) => run(() => callSheetApi.reset(sheetId, { block_id: blockId, key, field }), t('cs.e.resetFailed')),
    hide: (key, what, hidden) => run(() => callSheetApi.hide(sheetId, { block_id: blockId, key, what, hidden }), t('cs.e.hideFailed')),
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
    () => Object.fromEntries((changes?.changed_blocks ?? []).map((id) => [id, t('cs.e.changed')])),
    [changes, t],
  )
  const source = React.useMemo(() => previewSource(sheetId), [sheetId])
  const layout = draft ?? serverLayout
  const previewBody = React.useMemo(
    () => (layout ? { page: layout.page, rows: layout.rows, theme_id: sheet?.theme_id ?? null } : null),
    [layout, sheet?.theme_id],
  )

  if (error) {
    return (
      <p role="alert" className="mt-4 text-sm text-status-error">
        {error}
      </p>
    )
  }
  if (!sheet || !catalog || !layout) return <p className="mt-6 text-sm text-text-secondary">{t('cs.e.loading')}</p>

  const latest = revisions[0] ?? null
  const nextNumber = (latest?.number ?? 0) + 1
  const releaseBlocked = !canEdit ? readOnlyReason ?? NO_EDIT : dirty ? t('cs.e.saveFirst') : null

  const jump = (id: string) => setSelectRequest((r) => ({ id, n: (r?.n ?? 0) + 1 }))

  return (
    <div className="mt-4 space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-text-secondary" data-testid="draft-status">
          {latest ? t('cs.e.draftAfter', { number: latest.number }) : t('cs.e.draftNew')}
        </span>
        <div className="ml-auto flex items-center gap-2">
          {releaseBlocked && <span className="text-xs text-text-tertiary">{releaseBlocked}</span>}
          <Button size="sm" onClick={() => setReleasing(true)} disabled={!!releaseBlocked} title={releaseBlocked ?? undefined}>
            {t('cs.e.release', { number: nextNumber })}
          </Button>
          {/* Never released: delete it. Released: the crew may hold a copy, so archive it (and bring it back). */}
          {!latest ? (
            <Button
              size="sm"
              variant="secondary"
              className="text-status-error"
              disabled={!can('callsheets.edit')}
              title={!can('callsheets.edit') ? NO_EDIT : t('cs.e.deleteHint')}
              onClick={() => setDeleting(true)}
              data-testid="delete-call-sheet"
            >
              {t('cs.e.delete')}
            </Button>
          ) : sheet.is_active ? (
            <Button
              size="sm"
              variant="secondary"
              disabled={!can('callsheets.edit')}
              title={!can('callsheets.edit') ? NO_EDIT : t('cs.e.archiveHint')}
              onClick={() => void run(() => callSheetApi.archive(sheetId), t('cs.e.archiveFailed'))}
              data-testid="archive-call-sheet"
            >
              {t('cs.e.archive')}
            </Button>
          ) : (
            <Button
              size="sm"
              variant="secondary"
              disabled={!can('callsheets.edit')}
              title={!can('callsheets.edit') ? NO_EDIT : undefined}
              onClick={() => void run(() => callSheetApi.restore(sheetId), t('cs.e.restoreFailed'))}
              data-testid="restore-call-sheet"
            >
              {t('cs.e.restore')}
            </Button>
          )}
        </div>
      </div>
      {message && (
        <p role={message.kind === 'error' ? 'alert' : 'status'} className={cn('text-xs', message.kind === 'error' ? 'text-status-error' : 'text-status-success')}>
          {message.text}
        </p>
      )}

      {weatherNote && (
        <p role="status" className="text-xs text-status-warning" data-testid="weather-note">
          {weatherNote}
        </p>
      )}
      <Warnings resolved={resolved} onJump={jump} />
      {changes?.base_revision && changes.sentences.length > 0 && (
        <section className="rounded border border-status-warning/40 bg-status-warning/5 p-2 text-xs" aria-label={t('cs.e.changesAria')} data-testid="changes-panel">
          <h3 className="mb-1 font-semibold text-text-primary">{t('cs.e.changesTitle', { number: changes.base_revision })}</h3>
          <ul className="space-y-0.5">
            {changes.sentences.map((sentence, i) => (
              <li key={sentence}>
                {sentence}{' '}
                {changes.changed_blocks[i] && (
                  <button type="button" className="text-accent hover:underline" onClick={() => jump(changes.changed_blocks[i])}>
                    {t('cs.e.show')}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {readOnlyReason && <p className="rounded border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary">{readOnlyReason}</p>}
      <SheetToolbar
        sheet={sheet}
        readOnly={!canEdit}
        onName={(name) => patch({ name })}
        onLanguage={(language) => patch({ language })}
        onIncludeScheduled={(include_scheduled) => patch({ include_scheduled })}
        // New days get their sections from the server, which must have what was typed first.
        onDays={async (days) => {
          if (await save()) await patch({ days })
        }}
        weather={
          weatherShown ? (
            <SheetWeatherSettings
              own={sheet.weather_settings ?? null}
              effective={sheet.weather_effective}
              readOnly={!canEdit}
              onChange={(weather_settings: WeatherSettings | null) => void patch({ weather_settings })}
              onUseForProject={(settings) =>
                void run(async () => {
                  await callSheetApi.setProjectWeather(sheet.project_id, settings)
                  return callSheetApi.update(sheetId, { weather_settings: null, expected_version: version.current })
                }, t('cs.wx.saveFailed'))
              }
            />
          ) : null
        }
      />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-2">
          {canEdit && (
            <div className="sticky top-0 z-10 flex flex-wrap items-center gap-2 bg-bg-primary py-1">
              <Button size="sm" onClick={() => void save()} disabled={saving || !dirty} title={!dirty ? t('cs.fm.allSaved') : undefined}>
                {saving ? t('settings.saving') : t('cs.fm.save')}
              </Button>
              <span className={cn('text-xs', dirty ? 'text-status-warning' : 'text-text-tertiary')} data-testid="dirty-mark">
                {dirty ? t('cs.fm.unsaved') : t('cs.fm.allSaved')}
              </span>
            </div>
          )}
          <SheetForm
            layout={layout}
            onChange={change}
            catalog={catalog}
            data={resolved?.data ?? {}}
            days={sheet.days}
            readOnly={!canEdit}
            canEditAssets={canEdit}
            actionsFor={actionsFor}
            crew={crew}
            marks={marks}
            focus={selectRequest}
          />
        </div>
        <div className="h-[640px] min-w-0 lg:sticky lg:top-2 lg:h-[calc(100vh-8rem)]">
          <PreviewPane
            body={previewBody}
            sampleSize={10}
            showSampleSize={false}
            source={source}
            saidElsewhere={resolved?.warnings.map((w) => w.message)}
            refreshToken={`${sheet.draft_version}:${stamp}`}
            overlay={canEdit && hasAdded(layout) ? (page) => <PlaceOverlay page={page} layout={layout} onChange={change} seen={placed} /> : undefined}
          />
        </div>
      </div>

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
            setMessage({ kind: 'error', text: errorText(e, t('cs.e.pdfFailed')) })
          }
        }}
        onMarkSent={setSendingFor}
        onEmail={setEmailing}
        canApprove={can('callsheets.approve')}
        onApprove={setApproving}
        onStop={async (n) => {
          try {
            await callSheetApi.approveStop(sheetId, n)
            setMessage({ kind: 'ok', text: t('cs.ap.stopped', { number: n }) })
            await refreshData()
          } catch (e) {
            setMessage({ kind: 'error', text: errorText(e, t('cs.ap.stopFailed')) })
          }
        }}
      />
      <Events events={events} />

      <DeleteDialog
        open={deleting}
        onOpenChange={setDeleting}
        title={t('cs.e.deleteTitle', { name: sheet.name })}
        description={t('cs.e.deleteDesc')}
        onConfirm={async () => {
          await callSheetApi.discard(sheetId)
          router.push(`/projects/${sheet.project_id}?tab=documents&sub=callsheets`)
        }}
      />
      <ReleaseDialog
        open={releasing}
        onOpenChange={setReleasing}
        sheetId={sheetId}
        number={nextNumber}
        onReleased={async (n) => {
          setMessage({ kind: 'ok', text: t('cs.e.released', { number: n }) })
          accept(await callSheetApi.get(sheetId))
          await refreshData()
          setEmailing(n)
        }}
      />
      {approving !== null && (
        <ApproveDialog
          key={approving}
          open
          onOpenChange={(o) => !o && setApproving(null)}
          sheetId={sheetId}
          number={approving}
          onApproved={async () => {
            const n = approving
            setApproving(null)
            setMessage({ kind: 'ok', text: t('cs.ap.done', { number: n ?? 0 }) })
            await refreshData()
          }}
        />
      )}
      {emailing !== null && (
        <EmailComposer
          key={emailing}
          quote={{ id: sheetId, number: t('cs.e.emailNumber', { number: emailing }) }}
          open
          onOpenChange={(o) => !o && setEmailing(null)}
          noun="call sheet"
          emailApi={revisionEmailApi(emailing)}
          withCc={false}
          addAll
          toHint={t('cs.e.toHint')}
          onQueued={async () => {
            const n = emailing
            setEmailing(null)
            setMessage({ kind: 'ok', text: t('cs.e.queued', { number: n ?? 0 }) })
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
          setMessage({ kind: 'ok', text: t('cs.e.markedSent', { number: sendingFor ?? 0 }) })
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
  weather,
}: {
  sheet: CallSheet
  readOnly: boolean
  onName: (name: string) => void
  onLanguage: (language: Language) => void
  onIncludeScheduled: (value: boolean) => void
  onDays: (days: string[]) => void
  weather: React.ReactNode
}) {
  const t = useT()
  const intl = useIntlLocale()
  const [name, setName] = React.useState(sheet.name)
  React.useEffect(() => setName(sheet.name), [sheet.name])
  const [days, setDays] = React.useState<string[]>(sheet.days)
  React.useEffect(() => setDays(sheet.days), [sheet.days])
  const daysChanged = JSON.stringify([...days].sort()) !== JSON.stringify(sheet.days)
  return (
    <div className="flex w-full flex-wrap items-end gap-3" data-testid="sheet-toolbar">
      <Field label={t('cs.t.callSheet')} className="min-w-[14rem] flex-1">
        <input
          className={fieldClass}
          value={name}
          disabled={readOnly}
          onChange={(e) => setName(e.target.value)}
          onBlur={() => name.trim() && name.trim() !== sheet.name && onName(name.trim())}
        />
      </Field>
      <Field label={t('cs.t.language')}>
        <select className={cn(fieldClass, 'w-28')} value={sheet.language} disabled={readOnly} onChange={(e) => onLanguage(e.target.value as Language)}>
          <option value="en">{t('cs.lang.en')}</option>
          <option value="de">{t('cs.lang.de')}</option>
        </select>
      </Field>
      <label className="flex h-8 items-center gap-1.5 text-xs text-text-secondary">
        <input type="checkbox" checked={sheet.include_scheduled} disabled={readOnly} onChange={(e) => onIncludeScheduled(e.target.checked)} />
        {t('cs.t.scheduled')}
      </label>
      <details className="text-xs text-text-secondary">
        <summary className="cursor-pointer">
          {t('cs.t.summary', { strip: sheet.strip_name, count: sheet.days.length })}
        </summary>
        <div className="mt-1 flex flex-wrap gap-2">
          {sheet.strip_days.map((d) => (
            <label key={d.date} className="flex items-center gap-1">
              <input
                type="checkbox"
                aria-label={t('cs.t.dayAria', { day: shortDay(d.date, intl) })}
                disabled={readOnly}
                checked={days.includes(d.date)}
                onChange={(e) => setDays(e.target.checked ? [...days, d.date] : days.filter((x) => x !== d.date))}
              />
              {shortDay(d.date, intl)}
              {d.type === 'off' && <span className="text-text-tertiary">{t('cs.t.off')}</span>}
            </label>
          ))}
        </div>
        {!readOnly && (
          <Button
            size="sm"
            variant="secondary"
            className="mt-1 h-7 px-2 text-xs"
            disabled={!daysChanged || days.length === 0}
            title={days.length === 0 ? t('cs.t.tickOne') : !daysChanged ? t('cs.t.tickFirst') : undefined}
            onClick={() => onDays([...days].sort())}
          >
            {t('cs.t.useDays')}
          </Button>
        )}
        <p className="mt-1 text-[11px] text-text-tertiary">{t('cs.t.newDay')}</p>
      </details>
      {weather}
    </div>
  )
}

function Warnings({ resolved, onJump }: { resolved: Resolved | null; onJump: (id: string) => void }) {
  const t = useT()
  const warnings = resolved?.warnings ?? []
  if (warnings.length === 0) return null
  return (
    <section className="rounded border border-status-warning/40 bg-status-warning/5 p-2 text-xs" aria-label={t('cs.w.title')} data-testid="warnings-panel">
      <h3 className="mb-1 flex items-center gap-1 font-semibold text-text-primary">
        <AlertTriangle className="h-3.5 w-3.5 text-status-warning" /> {t('cs.w.check')}
      </h3>
      <ul className="space-y-0.5">
        {warnings.map((w) => (
          <li key={w.message}>
            {w.message}{' '}
            {w.block_id && (
              <button type="button" className="text-accent hover:underline" onClick={() => onJump(w.block_id!)}>
                {t('cs.w.showBlock')}
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

function Revisions({
  revisions,
  canEdit,
  canApprove,
  onDownload,
  onMarkSent,
  onEmail,
  onApprove,
  onStop,
}: {
  revisions: Revision[]
  canEdit: boolean
  canApprove: boolean
  onDownload: (n: number) => void
  onMarkSent: (n: number) => void
  onEmail: (n: number) => void
  onApprove: (n: number) => void
  onStop: (n: number) => void
}) {
  const t = useT()
  const intl = useIntlLocale()
  return (
    <section className="space-y-2" aria-label={t('cs.r.title')}>
      <h3 className="text-sm font-semibold text-text-primary">{t('cs.r.title')}</h3>
      {revisions.length === 0 ? (
        <p className="text-xs text-text-secondary">{t('cs.r.none')}</p>
      ) : (
        <ul className="space-y-2" data-testid="revisions">
          {revisions.map((r) => (
            <li key={r.number} className="rounded border border-border p-2 text-xs" data-testid="revision">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-text-primary">{t('cs.r.revision', { number: r.number })}</span>
                <span className="text-text-secondary">
                  {when(r.released_at, intl)}
                  {r.released_by_name ? ` · ${r.released_by_name}` : ''}
                </span>
                <ApprovalBadge revision={r} />
                <span className="ml-auto flex flex-wrap gap-1">
                  {r.approval?.state === 'pending' && canApprove && (
                    <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => onStop(r.number)} data-testid="approval-stop">
                      {t('cs.ap.stop')}
                    </Button>
                  )}
                  {!r.approval && r.number === revisions[0]?.number && canApprove && (
                    <Button size="sm" className="h-7 px-2 text-xs" onClick={() => onApprove(r.number)} data-testid="approve">
                      {t('cs.ap.approve')}
                    </Button>
                  )}
                  <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => onDownload(r.number)}>
                    <Download className="h-3.5 w-3.5" /> {t('cs.r.download')}
                  </Button>
                  {canEdit && (
                    <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => onEmail(r.number)} data-testid="review-and-send">
                      <Send className="h-3.5 w-3.5" /> {t('cs.r.review')}
                    </Button>
                  )}
                  {canEdit && (
                    <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => onMarkSent(r.number)}>
                      <Send className="h-3.5 w-3.5" /> {t('cs.r.markSent')}
                    </Button>
                  )}
                </span>
              </div>
              {!r.approval && r.number === revisions[0]?.number && !canApprove && (
                <p className="mt-1 text-text-tertiary" data-testid="approve-why">
                  {t('cs.ap.waiting')}. {t('cs.ap.noPermission')}
                </p>
              )}
              {r.approval?.state === 'pending' && r.approval.due_at && (
                <p role="status" className="mt-1 rounded bg-status-warning/10 px-2 py-1 text-text-primary" data-testid="approval-banner">
                  {t('cs.ap.banner', { number: r.number, when: when(r.approval.due_at, intl) })}
                </p>
              )}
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

/** Where a revision stands with its approval; nothing for a revision nobody approved but the newest says it waits. */
function ApprovalBadge({ revision }: { revision: Revision }) {
  const t = useT()
  const intl = useIntlLocale()
  const approval = revision.approval
  if (!approval) return null
  const label =
    approval.state === 'pending'
      ? t('cs.ap.pending', { when: when(approval.due_at ?? approval.approved_at, intl) })
      : approval.send_mode === 'none'
        ? t('cs.ap.approveOnly')
        : t('cs.ap.live')
  const mails = approval.mails_sent + approval.mails_failed + approval.mails_queued
  return (
    <span data-testid="approval-badge" className="inline-flex flex-wrap items-center gap-1">
      <span className="rounded bg-status-success/15 px-1.5 py-0.5 text-2xs text-status-success">{label}</span>
      {mails > 0 && (
        <span className={cn('text-2xs', approval.mails_failed > 0 ? 'text-status-error' : 'text-text-tertiary')}>
          {t('cs.ap.mails', { sent: approval.mails_sent, failed: approval.mails_failed, queued: approval.mails_queued })}
        </span>
      )}
    </span>
  )
}

function Events({ events }: { events: CallSheetEvent[] }) {
  const t = useT()
  const intl = useIntlLocale()
  if (events.length === 0) return null
  return (
    <section className="space-y-1" aria-label={t('cs.ev.title')}>
      <h3 className="text-sm font-semibold text-text-primary">{t('cs.ev.title')}</h3>
      <ul className="space-y-0.5 text-xs text-text-secondary" data-testid="events">
        {events.map((e, i) => (
          <li key={`${e.at}-${i}`}>
            {when(e.at, intl)} · {EVENT_KINDS.includes(e.kind) ? t(`cs.ev.${e.kind}` as MessageKey) : e.kind}
            {e.revision_number ? ` ${t('cs.ev.revisionNo', { number: e.revision_number })}` : ''}
            {e.actor_name ? ` · ${e.actor_name}` : ''}
            {e.kind === 'marked_sent' && (
              <>
                {' '}
                · {t('cs.ev.via', { via: sentViaLabel(String(e.payload.via), t), to: String(e.payload.recipients ?? '') })}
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
  const t = useT()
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
      .catch((e) => setError(errorText(e, t('cs.f.changesFailed'))))
  }, [open, sheetId, t])

  const release = async () => {
    setBusy(true)
    setError(null)
    try {
      const revision = await callSheetApi.release(sheetId, note.trim() || null)
      setNote('')
      onOpenChange(false)
      await onReleased(revision.number)
    } catch (e) {
      setError(errorText(e, t('cs.f.failed')))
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
            <Dialog.Title className="text-sm font-semibold text-text-primary">{t('cs.f.title', { number })}</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('cs.d.close')}>
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="text-xs text-text-secondary">
            {t('cs.f.desc')}
          </Dialog.Description>
          <div className="text-xs" data-testid="release-changes">
            {number === 1 ? (
              <p className="text-text-secondary">{t('cs.f.first')}</p>
            ) : changes === null ? (
              <p className="text-text-tertiary">{t('cs.f.working')}</p>
            ) : (
              <>
                <h4 className="font-semibold text-text-primary">{t('cs.e.changesTitle', { number: number - 1 })}</h4>
                {changes.sentences.length === 0 ? (
                  <p className="text-text-secondary">{t('cs.f.nothing', { number: number - 1 })}</p>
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
          <Field label={t('cs.f.note')}>
            <textarea className="h-16 w-full rounded border border-border bg-bg-primary p-1.5 text-sm" value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          {error && (
            <p role="alert" className="text-xs text-status-error">
              {error}
            </p>
          )}
          <div className="flex justify-end">
            <Button size="sm" onClick={release} disabled={busy}>
              {busy ? t('cs.f.making') : t('cs.f.title', { number })}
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
  const t = useT()
  const [via, setVia] = React.useState<SentVia>('email')
  const [recipients, setRecipients] = React.useState('')
  const [note, setNote] = React.useState('')
  const [error, setError] = React.useState<string | null>(null)
  const why = recipients.trim() ? null : t('cs.m.who')
  return (
    <Dialog.Root open={number !== null} onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(28rem,94vw)] -translate-x-1/2 -translate-y-1/2 space-y-3 rounded-lg border border-border bg-bg-primary p-4 shadow-xl">
          <Dialog.Title className="text-sm font-semibold text-text-primary">{t('cs.m.title', { number: number ?? 0 })}</Dialog.Title>
          <Dialog.Description className="text-xs text-text-secondary">{t('cs.m.desc')}</Dialog.Description>
          <Field label={t('cs.m.via')}>
            <select className={fieldClass} value={via} onChange={(e) => setVia(e.target.value as SentVia)}>
              {SENT_VIA.map((v) => (
                <option key={v.value} value={v.value}>
                  {sentViaLabel(v.value, t)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('cs.m.to')}>
            <input className={fieldClass} value={recipients} placeholder={t('cs.m.toPh')} onChange={(e) => setRecipients(e.target.value)} />
          </Field>
          <Field label={t('cs.m.note')}>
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
                  setError(errorText(e, t('cs.m.failed')))
                }
              }}
            >
              {t('cs.r.markSent')}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
