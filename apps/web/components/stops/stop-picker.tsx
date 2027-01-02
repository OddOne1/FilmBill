'use client'

import * as React from 'react'
import { useT } from '@/components/shared/i18n-provider'
import { STOP_NONE, type StopWords } from '@/lib/stops'
import { useUrlParam } from '@/lib/use-url-state'
import type { ProjectStop } from '@/types'
import { MoveToStopDialog } from './move-to-stop-dialog'

/**
 * The stop in the address (`?stop=`): empty shows every stop, `none` the
 * project level, a stop id that one stop. The project tabs read it and show
 * only what belongs there; nothing is hidden for good, only filtered.
 */
export function useStopFilter(): [string, (next: string) => void] {
  return useUrlParam<string>('stop', '')
}

/** What a documents table needs to show and filter by stop (project tabs only). */
export interface StopColumn {
  stops: ProjectStop[]
  words: StopWords
  stopFilter: string
  canMove: boolean
  onMoved: () => void | Promise<void>
}

export function StopPicker({
  stops,
  words,
  value,
  onChange,
}: {
  stops: ProjectStop[]
  words: StopWords
  value: string
  onChange: (next: string) => void
}) {
  const t = useT()
  return (
    <select
      aria-label={t('stops.pickerLabel')}
      data-testid="stop-picker"
      value={value}
      onChange={(event) => onChange(event.target.value)}
      // It sits beside the project's name and is read with it, so it has the
      // name's size and weight. `!` because the phone rule in globals.css
      // forces every select to 16 px (18 px does not zoom Safari either). A
      // long stop name is cut off rather than pushing the rest off the row.
      className="h-9 min-w-0 max-w-full truncate [contain:paint] rounded-md border border-border bg-bg-primary px-2 !text-lg font-semibold text-text-primary sm:max-w-sm"
    >
      <option value="">{t('stops.allStops', { words: words.words })}</option>
      {stops
        .filter((stop) => stop.is_active)
        .map((stop) => (
          <option key={stop.id} value={stop.id}>
            {stop.name}
          </option>
        ))}
      <option value={STOP_NONE}>{t('stops.projectLevel')}</option>
    </select>
  )
}

/**
 * Where a row is listed, with a Move… button for people who may edit it. The
 * window behind the button previews and confirms (see MoveToStopDialog).
 */
export function StopCell({
  projectId,
  kind,
  ids,
  title,
  stopId,
  stopName,
  stops,
  words,
  canMove,
  onMoved,
  prominent = false,
}: {
  projectId: string
  kind: 'strip' | 'budget' | 'document'
  ids: string[]
  title: string
  stopId: string | null | undefined
  stopName?: string | null
  stops: ProjectStop[]
  words: StopWords
  canMove: boolean
  onMoved: () => void | Promise<void>
  /** A bordered button instead of a link: for panels where the move is the point. */
  prominent?: boolean
}) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const name = stopId ? (stopName ?? stops.find((stop) => stop.id === stopId)?.name ?? '') : t('stops.projectLevel')
  return (
    <span className="inline-flex items-center gap-1.5">
      <span data-testid="stop-name" className="text-xs text-text-secondary">
        {name}
      </span>
      {canMove && (
        <button
          type="button"
          data-testid="stop-move-open"
          aria-label={`${t('stops.moveButton')} ${title}`}
          onClick={() => setOpen(true)}
          className={
            prominent
              ? 'rounded-md border border-border px-2 py-1 text-xs text-text-primary hover:bg-bg-secondary'
              : 'text-xs text-text-secondary underline-offset-2 hover:text-text-primary hover:underline'
          }
        >
          {t('stops.moveButton')}
        </button>
      )}
      {open && (
        <MoveToStopDialog
          projectId={projectId}
          kind={kind}
          ids={ids}
          title={title}
          currentStopId={stopId ?? null}
          stops={stops}
          words={words}
          onClose={() => setOpen(false)}
          onMoved={onMoved}
        />
      )}
    </span>
  )
}
