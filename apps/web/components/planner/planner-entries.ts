import { eventDetail, eventText } from '@/components/dashboard/widgets/calendar'
import type { TranslateFn } from '@/components/shared/i18n-provider'
import type { DashboardCalendarEvent } from '@/types'

/** The colours a project can have. The same project keeps the same one. */
export const PROJECT_COLOURS = [
  '#3b82f6',
  '#f59e0b',
  '#10b981',
  '#ef4444',
  '#8b5cf6',
  '#ec4899',
  '#14b8a6',
  '#a3a322',
]

/** The colour of an entry without a project. */
export const NO_PROJECT_COLOUR = '#8a8f98'

export function projectColour(projectId: string | null | undefined): string {
  if (!projectId) return NO_PROJECT_COLOUR
  let hash = 0
  for (const char of projectId) hash = (hash * 31 + char.charCodeAt(0)) >>> 0
  return PROJECT_COLOURS[hash % PROJECT_COLOURS.length]
}

export function entryText(t: TranslateFn, event: DashboardCalendarEvent): string {
  return eventText(t, event)
}

export function entryDetail(t: TranslateFn, event: DashboardCalendarEvent): string | null {
  if (event.kind !== 'task_due') return eventDetail(t, event)
  return [event.detail, event.person, event.status === 'overdue' ? t('pn.overdue') : null]
    .filter(Boolean)
    .join(' · ')
}

const ENTRY_LINK = '/planner?entry='

/** The company entry an event is part of, if it is part of one: it opens here
 *  instead of leading anywhere. */
export function entryIdOf(link: string | null | undefined): string | null {
  return link?.startsWith(ENTRY_LINK) ? link.slice(ENTRY_LINK.length) : null
}

/** One bar in a day of the month grid. */
export interface Chip {
  key: string
  label: string
  colour: string
  /** A task or a due date, drawn with a mark in front. */
  mark: 'task' | 'due' | null
  /** What dragging the bar moves (PL5); none for a project's own bar. */
  drag?: { type: 'task' | 'entry'; id: string }
}

/**
 * The bars of one day. A project's days, people and equipment are **one**
 * bar per project, or a shoot with fifteen people would fill the month; a
 * task or a due date is its own bar, because each needs doing.
 */
export function chipsFor(t: TranslateFn, events: DashboardCalendarEvent[]): Chip[] {
  const projects = new Map<string, Chip>()
  const single: Chip[] = []
  events.forEach((event, index) => {
    const colour = projectColour(event.project_id)
    if (event.kind === 'task_due') {
      const drag = event.subject_id ? { type: 'task' as const, id: event.subject_id } : undefined
      single.push({ key: `task-${event.subject_id ?? index}`, label: event.label, colour, mark: 'task', drag })
    } else if (event.kind === 'invoice_due' || event.kind === 'quote_expires') {
      single.push({ key: `due-${index}`, label: entryText(t, event), colour, mark: 'due' })
    } else {
      // Equipment names its project in `detail`, everything else in `label`.
      // A company entry and its people and equipment are one bar too.
      const name = event.kind === 'gear_day' ? (event.detail ?? '') : event.label
      const entry = entryIdOf(event.link)
      const key = event.project_id ?? entry ?? name
      // An entry's bar is named after the entry, whichever of its events came first.
      const drag = entry ? { type: 'entry' as const, id: entry } : undefined
      if (!projects.has(key)) projects.set(key, { key, label: name, colour, mark: null, drag })
    }
  })
  return [...Array.from(projects.values()).sort((a, b) => a.label.localeCompare(b.label)), ...single]
}

export function byDay(events: DashboardCalendarEvent[]): Map<string, DashboardCalendarEvent[]> {
  const out = new Map<string, DashboardCalendarEvent[]>()
  for (const event of events) {
    const day = out.get(event.date)
    if (day) day.push(event)
    else out.set(event.date, [event])
  }
  return out
}
