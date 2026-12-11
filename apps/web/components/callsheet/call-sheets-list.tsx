'use client'

import * as React from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import * as Dialog from '@radix-ui/react-dialog'
import { FileText, Plus, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { Field, fieldClass } from '@/components/design/fields'
import { designApi, errorText, type LayoutSummary } from '@/components/design/design-api'
import { callSheetApi, shortDay, type CallSheetSummary, type Language } from './callsheet-api'
import type { components } from '@/types/api.gen'
import { ROW, ROW_LINK } from '@/components/shared/row-link'
import { api } from '@/lib/api'
import { matchesStop } from '@/lib/stops'

type Strip = components['schemas']['CalendarStripResponse']

const EDIT_REASON = 'Making call sheets needs the call sheet editing permission (owner, admin or producer).'

function datesText(days: string[]): string {
  if (days.length === 0) return '—'
  if (days.length === 1) return shortDay(days[0])
  return `${shortDay(days[0])} – ${shortDay(days[days.length - 1])} (${days.length} days)`
}

function when(iso: string): string {
  const d = new Date(iso)
  return d.toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/**
 * Project → Call sheets (C1): the project's sheets and "New call sheet".
 *
 * A sheet belongs to one strip and covers its working days or a chosen
 * subset; it starts from one of the company's sheet layouts, or from the
 * standard call sheet. Creating one opens the editor.
 */
export function CallSheetsList({
  projectId,
  canEdit,
  stopFilter = '',
}: {
  projectId: string
  canEdit: boolean
  /** Multi-stop projects: show only the sheets of strips listed under this stop (`?stop=`). */
  stopFilter?: string
}) {
  const router = useRouter()
  const [allSheets, setSheets] = React.useState<CallSheetSummary[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [creating, setCreating] = React.useState(false)
  // A sheet belongs to a strip, and a strip to a stop: the stop of each strip.
  const [stripStops, setStripStops] = React.useState<Record<string, string | null> | null>(null)
  React.useEffect(() => {
    if (!stopFilter) return
    let live = true
    api
      .get<{ strips: Strip[] }>(`/projects/${projectId}/calendar`)
      .then((r) => live && setStripStops(Object.fromEntries(r.strips.map((s) => [s.id, s.stop_id ?? null]))))
      .catch((e) => live && setError(errorText(e, 'The call sheets could not be filtered. Reload the page.')))
    return () => {
      live = false
    }
  }, [projectId, stopFilter])
  // While the strips' stops are still loading, nothing is shown rather than the wrong sheets.
  const sheets =
    allSheets && stopFilter
      ? stripStops
        ? allSheets.filter((sheet) => matchesStop(stopFilter, stripStops[sheet.block_id]))
        : null
      : allSheets

  React.useEffect(() => {
    let live = true
    callSheetApi
      .list(projectId)
      .then((r) => live && setSheets(r.call_sheets))
      .catch((e) => live && setError(errorText(e, 'The call sheets could not be loaded. Reload the page.')))
    return () => {
      live = false
    }
  }, [projectId])

  return (
    <section className="mt-5 space-y-3" aria-label="Call sheets">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold text-text-primary">Call sheets</h2>
        <div className="ml-auto flex items-center gap-2">
          {!canEdit && <span className="text-xs text-text-tertiary">{EDIT_REASON}</span>}
          <Button size="sm" onClick={() => setCreating(true)} disabled={!canEdit} title={canEdit ? undefined : EDIT_REASON}>
            <Plus className="h-3.5 w-3.5" /> New call sheet
          </Button>
        </div>
      </div>
      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      {sheets && sheets.length === 0 && (
        <p className="text-sm text-text-secondary">No call sheets yet. A call sheet is made from a strip: its crew, days, places and hotels.</p>
      )}
      {sheets && sheets.length > 0 && (
        <table className="w-full text-sm" data-testid="call-sheet-list">
          <thead>
            <tr className="border-b border-border text-left text-xs text-text-tertiary">
              <th className="py-1.5">Name</th>
              <th>Strip</th>
              <th>Days</th>
              <th>Language</th>
              <th>Latest release</th>
            </tr>
          </thead>
          <tbody>
            {sheets.map((sheet) => (
              <tr key={sheet.id} className={`border-b border-border ${ROW}`} data-testid="call-sheet-row">
                <td className="py-1.5">
                  <Link href={`/projects/${projectId}/call-sheets/${sheet.id}`} className={`inline-flex items-center gap-1 text-accent hover:underline ${ROW_LINK}`}>
                    <FileText className="h-3.5 w-3.5" /> {sheet.name}
                  </Link>
                </td>
                <td>{sheet.strip_name}</td>
                <td>{datesText(sheet.days)}</td>
                <td>{sheet.language === 'de' ? 'German' : 'English'}</td>
                <td>
                  {sheet.latest_revision ? (
                    <>
                      Revision {sheet.latest_revision.number} · {when(sheet.latest_revision.released_at)}
                      {sheet.draft_changed && (
                        <span className="ml-2 rounded bg-status-warning/15 px-1 text-[11px] text-status-warning">Draft changed since</span>
                      )}
                    </>
                  ) : (
                    <span className="text-text-tertiary">Not released yet</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <NewCallSheetDialog
        open={creating}
        onOpenChange={setCreating}
        projectId={projectId}
        onCreated={(id) => router.push(`/projects/${projectId}/call-sheets/${id}`)}
      />
    </section>
  )
}

export function NewCallSheetDialog({
  open,
  onOpenChange,
  projectId,
  onCreated,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  projectId: string
  onCreated: (id: string) => void
}) {
  const [strips, setStrips] = React.useState<Strip[] | null>(null)
  const [layouts, setLayouts] = React.useState<LayoutSummary[]>([])
  const [stripId, setStripId] = React.useState('')
  const [allDays, setAllDays] = React.useState(true)
  const [ticked, setTicked] = React.useState<string[]>([])
  const [layoutId, setLayoutId] = React.useState('')
  const [language, setLanguage] = React.useState<Language>('en')
  const [includeScheduled, setIncludeScheduled] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (!open) return
    setError(null)
    callSheetApi
      .calendar(projectId)
      .then((c) => {
        const real = c.strips.filter((s) => s.kind === 'strip')
        setStrips(real)
        if (real.length > 0) setStripId((current) => current || real[0].id)
      })
      .catch((e) => setError(errorText(e, 'The strips could not be loaded. Close this and try again.')))
    // Only the company's sheet layouts; without them, the standard sheet.
    designApi
      .layouts()
      .then((r) => setLayouts(r.layouts.filter((l) => l.kind === 'sheet')))
      .catch(() => setLayouts([]))
  }, [open, projectId])

  const strip = strips?.find((s) => s.id === stripId)
  const days = strip?.days ?? []
  React.useEffect(() => {
    setTicked(days.filter((d) => d.type !== 'off').map((d) => d.date))
    // A new strip resets the ticks to its working days.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stripId, strips])

  const why = !strip
    ? strips && strips.length === 0
      ? 'This project has no strips yet. Add one on the Calendar tab first.'
      : 'Choose a strip.'
    : !allDays && ticked.length === 0
      ? 'Tick at least one day.'
      : null

  const create = async () => {
    if (!strip) return
    setBusy(true)
    setError(null)
    try {
      const sheet = await callSheetApi.create(projectId, {
        block_id: strip.id,
        days: allDays ? null : [...ticked].sort(),
        layout_id: layoutId || null,
        language,
        include_scheduled: includeScheduled,
      })
      onOpenChange(false)
      onCreated(sheet.id)
    } catch (e) {
      setError(errorText(e, 'The call sheet could not be made. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-[min(34rem,94vw)] -translate-x-1/2 -translate-y-1/2 space-y-3 overflow-y-auto rounded-lg border border-border bg-bg-primary p-4 shadow-xl">
          <div className="flex items-center gap-2">
            <Dialog.Title className="text-sm font-semibold text-text-primary">New call sheet</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label="Close">
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="text-xs text-text-secondary">
            The sheet is made from the strip: its crew, days, places and hotels. Every value can be changed on the sheet afterwards.
          </Dialog.Description>
          <Field label="Strip">
            <select className={fieldClass} value={stripId} onChange={(e) => setStripId(e.target.value)} disabled={!strips || strips.length === 0}>
              {(strips ?? []).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label || s.type} · {shortDay(s.start_date)} – {shortDay(s.end_date)}
                </option>
              ))}
            </select>
          </Field>
          <div className="space-y-1 text-xs text-text-secondary">
            <span className="font-medium">Days</span>
            <label className="flex items-center gap-1.5">
              <input type="radio" name="days" checked={allDays} onChange={() => setAllDays(true)} /> All working days of the strip
            </label>
            <label className="flex items-center gap-1.5">
              <input type="radio" name="days" checked={!allDays} onChange={() => setAllDays(false)} /> Only these days
            </label>
            {!allDays && (
              <div className="flex flex-wrap gap-2 pl-5" data-testid="day-ticks">
                {days.map((d) => (
                  <label key={d.date} className="flex items-center gap-1">
                    <input
                      type="checkbox"
                      aria-label={shortDay(d.date)}
                      checked={ticked.includes(d.date)}
                      onChange={(e) => setTicked(e.target.checked ? [...ticked, d.date] : ticked.filter((x) => x !== d.date))}
                    />
                    {shortDay(d.date)}
                    {d.type !== strip?.type && <span className="text-text-tertiary">({d.type})</span>}
                  </label>
                ))}
              </div>
            )}
          </div>
          <Field label="Layout" hint={layouts.length === 0 ? 'Your company has no sheet layouts yet, so the standard call sheet is used.' : undefined}>
            <select className={fieldClass} value={layoutId} onChange={(e) => setLayoutId(e.target.value)}>
              <option value="">Standard call sheet</option>
              {layouts.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Language" hint="For the words the sheet prints itself: days, months, TBD, column titles.">
            <select className={fieldClass} value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
              <option value="en">English</option>
              <option value="de">German</option>
            </select>
          </Field>
          <label className="flex items-center gap-1.5 text-xs text-text-secondary">
            <input type="checkbox" checked={includeScheduled} onChange={(e) => setIncludeScheduled(e.target.checked)} />
            Include people who are scheduled but not booked yet (marked tentative)
          </label>
          {error && (
            <p role="alert" className="text-xs text-status-error">
              {error}
            </p>
          )}
          <div className="flex items-center justify-end gap-2">
            {why && <span className={cn('text-xs text-text-tertiary')}>{why}</span>}
            <Button size="sm" onClick={create} disabled={busy || !!why} title={why ?? undefined}>
              {busy ? 'Making it…' : 'Make the call sheet'}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
