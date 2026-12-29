'use client'

import * as React from 'react'
import { cn } from '@/lib/utils'
import { isWeekend, type IsoDate } from '@/lib/calendar-dates'
import { useT } from '@/components/shared/i18n-provider'
import { PlannerGrid } from '@/components/shared/planner-grid'
import type { DashboardCalendarEvent, PlannerLayer } from '@/types'
import { entryDetail, entryIdOf, entryText, projectColour } from './planner-entries'

export type TimelineRows = 'projects' | 'people' | 'equipment'

export interface TimelineRow {
  key: string
  label: string
  colour: string | null
  /** This row's entries, by day. */
  days: Map<IsoDate, DashboardCalendarEvent[]>
}

/** Which row choices there are: a row per person needs the people layer on. */
export function rowChoices(layers: PlannerLayer[]): TimelineRows[] {
  const out: TimelineRows[] = ['projects']
  if (layers.includes('crew')) out.push('people')
  if (layers.includes('gear')) out.push('equipment')
  return out
}

/** The row an entry belongs to, or none for this kind of rows. */
function rowOf(rows: TimelineRows, event: DashboardCalendarEvent, noProject: string): Omit<TimelineRow, 'days'> | null {
  if (rows === 'people') {
    return event.kind === 'crew_day' && event.subject_id
      ? { key: event.subject_id, label: event.person ?? '', colour: null }
      : null
  }
  if (rows === 'equipment') {
    return event.kind === 'gear_day' && event.subject_id ? { key: event.subject_id, label: event.label, colour: null } : null
  }
  const name = event.kind === 'gear_day' || event.kind === 'task_due' ? event.detail : event.label
  if (event.kind === 'invoice_due' || event.kind === 'quote_expires') {
    // A document names its number, not its project: it joins the project's
    // row when there is one (below), and otherwise the row without a name.
    return { key: event.project_id ?? 'none', label: event.project_id ? '' : noProject, colour: null }
  }
  return { key: event.project_id ?? 'none', label: event.project_id ? (name ?? '') : noProject, colour: null }
}

export function timelineRows(
  rows: TimelineRows,
  events: DashboardCalendarEvent[],
  projectNames: Map<string, string>,
  noProject: string,
): TimelineRow[] {
  const out = new Map<string, TimelineRow>()
  for (const event of events) {
    const found = rowOf(rows, event, noProject)
    if (!found) continue
    let row = out.get(found.key)
    if (!row) {
      const project = rows === 'projects' && event.project_id ? event.project_id : null
      row = {
        ...found,
        label: project ? (projectNames.get(project) ?? found.label) : found.label,
        colour: project ? projectColour(project) : null,
        days: new Map(),
      }
      out.set(found.key, row)
    }
    const day = row.days.get(event.date)
    if (day) day.push(event)
    else row.days.set(event.date, [event])
  }
  return Array.from(out.values()).sort((a, b) => a.label.localeCompare(b.label))
}

/** Kinds that take up the day, as against a date that only falls on it. */
const WORK = new Set(['day', 'my_day', 'crew_day', 'gear_day', 'entry'])

/**
 * One cell: a filled block in the colour of each project that has the day.
 * Two colours in one cell of a person or an item is the thing to look at, so
 * they are drawn side by side rather than on top of each other. A day nobody
 * has confirmed is paler. A date that only falls due is a dot.
 */
function Cell({ events, weekend }: { events: DashboardCalendarEvent[] | undefined; weekend: boolean }) {
  const blocks = new Map<string, boolean>()
  let mark = false
  for (const event of events ?? []) {
    if (!WORK.has(event.kind)) {
      mark = true
      continue
    }
    const key = event.project_id ?? ''
    blocks.set(key, (blocks.get(key) ?? false) || event.status !== 'scheduled')
  }
  return (
    <span
      className={cn(
        'flex h-5 w-full min-w-6 items-stretch justify-center gap-px rounded-sm',
        // Faint, so that an empty weekend cannot be read as a booking.
        weekend && blocks.size === 0 && !mark && 'bg-bg-hover opacity-30',
      )}
    >
      {Array.from(blocks).map(([project, confirmed]) => (
        <span
          key={project}
          data-testid="timeline-block"
          className={cn('min-w-0 flex-1 rounded-sm', !confirmed && 'opacity-50')}
          style={{ backgroundColor: projectColour(project || null) }}
        />
      ))}
      {mark && <span data-testid="timeline-mark" className="my-auto h-1.5 w-1.5 shrink-0 rounded-full bg-text-primary" />}
    </span>
  )
}

/**
 * The month as a timeline (PL3): one row per project, person or item, the
 * days across. A cell opens what it holds, written out underneath.
 */
export function PlannerTimeline({
  rows,
  dates,
  events,
  projectNames,
  onOpenEntry,
}: {
  rows: TimelineRows
  dates: IsoDate[]
  events: DashboardCalendarEvent[]
  projectNames: Map<string, string>
  onOpenEntry: (id: string) => void
}) {
  const t = useT()
  const [open, setOpen] = React.useState<{ row: string; date: IsoDate } | null>(null)
  const inMonth = new Set(dates)
  const list = timelineRows(
    rows,
    events.filter((e) => inMonth.has(e.date)),
    projectNames,
    t('tk.noProject'),
  )
  const opened = open ? list.find((row) => row.key === open.row)?.days.get(open.date) : undefined

  if (list.length === 0) return <p className="text-sm text-text-tertiary">{t('pn.nothingThisMonth')}</p>

  return (
    <div>
      <PlannerGrid
        dates={dates}
        rows={list}
        rowKey={(row) => row.key}
        rowTestId="timeline-row"
        rowLabel={t(rows === 'people' ? 'pn.layerCrew' : rows === 'equipment' ? 'pn.layerGear' : 'pn.projects')}
        rowHeader={(row) => (
          <span className="flex items-center gap-1.5 text-text-primary">
            {row.colour && <span aria-hidden className="h-2 w-2 shrink-0 rounded-sm" style={{ backgroundColor: row.colour }} />}
            <span className="truncate" title={row.label}>
              {row.label}
            </span>
          </span>
        )}
        cell={(row, index) => {
          const date = dates[index]
          const found = row.days.get(date)
          if (!found) return <Cell events={undefined} weekend={isWeekend(date)} />
          return (
            <button
              type="button"
              className="block w-full"
              aria-label={t('pn.cell', { name: row.label, day: Number(date.slice(8, 10)) })}
              title={found.map((e) => entryText(t, e)).join('\n')}
              onClick={() => setOpen({ row: row.key, date })}
            >
              <Cell events={found} weekend={isWeekend(date)} />
            </button>
          )
        }}
      />
      {opened && (
        <ul aria-live="polite" className="mt-3 space-y-2">
          {opened.map((event, index) => (
            <li key={index} className="border-l-4 pl-2 text-sm" style={{ borderLeftColor: projectColour(event.project_id) }}>
              {entryIdOf(event.link) ? (
                <button type="button" onClick={() => onOpenEntry(entryIdOf(event.link)!)} className="text-left text-text-primary hover:text-accent">
                  {entryText(t, event)}
                </button>
              ) : (
                <a href={event.link ?? undefined} className="text-text-primary hover:text-accent">
                  {event.kind === 'task_due' ? t('pn.task', { title: event.label }) : entryText(t, event)}
                </a>
              )}
              {entryDetail(t, event) && <span className="block text-xs text-text-tertiary">{entryDetail(t, event)}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
