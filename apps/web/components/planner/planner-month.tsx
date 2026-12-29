'use client'

import * as React from 'react'
import {
  DndContext,
  KeyboardSensor,
  MouseSensor,
  pointerWithin,
  rectIntersection,
  TouchSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type CollisionDetection,
  type DragEndEvent,
} from '@dnd-kit/core'
import { cn } from '@/lib/utils'
import { toUtc, type IsoDate } from '@/lib/calendar-dates'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import type { DashboardCalendarEvent } from '@/types'
import { chipsFor, type Chip } from './planner-entries'

const CHIPS_PER_DAY = 3
const TRAY_SHOWN = 20

/** What can be dragged: a task (its due date moves) or a company entry (the
 *  whole of it moves). Project days and bookings are moved on the project. */
export interface Movable {
  type: 'task' | 'entry'
  id: string
  /** The day it was picked up from; none for a task without a date. */
  from: IsoDate | null
}

export interface TrayTask {
  id: string
  title: string
}

/** Days from `from` to `to`, on the calendar. */
export function daysBetween(from: IsoDate, to: IsoDate): number {
  return Math.round((toUtc(to).getTime() - toUtc(from).getTime()) / 86_400_000)
}

/** The day under the pointer, not the one the bar overlaps most: a wide bar
 *  would otherwise land on the neighbour. A keyboard has no pointer. */
const underPointer: CollisionDetection = (args) => {
  const hits = pointerWithin(args)
  return hits.length > 0 ? hits : rectIntersection(args)
}

function Bar({ chip, day, movable }: { chip: Chip; day: IsoDate; movable: boolean }) {
  const drag = useDraggable({
    id: `${day}:${chip.key}`,
    data: chip.drag ? ({ ...chip.drag, from: day } satisfies Movable) : undefined,
    disabled: !movable,
  })
  return (
    <span
      ref={drag.setNodeRef}
      {...(movable ? { ...drag.attributes, ...drag.listeners } : {})}
      className={cn(
        'block truncate border-l-4 pl-1 text-[11px] leading-4 text-text-primary',
        movable && 'cursor-grab touch-manipulation select-none',
        drag.isDragging && 'relative z-20 bg-bg-secondary shadow',
      )}
      style={{
        borderLeftColor: chip.colour,
        transform: drag.transform ? `translate(${drag.transform.x}px, ${drag.transform.y}px)` : undefined,
      }}
    >
      {chip.mark === 'task' && '☐ '}
      {chip.mark === 'due' && '! '}
      {chip.label}
    </span>
  )
}

function Day({
  date,
  inMonth,
  today,
  selected,
  count,
  label,
  onSelect,
  children,
}: {
  date: IsoDate
  inMonth: boolean
  today: boolean
  selected: boolean
  count: number
  label: string
  onSelect: () => void
  children: React.ReactNode
}) {
  const drop = useDroppable({ id: date })
  return (
    // The whole cell takes a click; the number is the button a keyboard and a
    // screen reader get, so that nothing draggable sits inside a button.
    <div
      ref={drop.setNodeRef}
      data-testid={`day-${date}`}
      data-count={count}
      onClick={onSelect}
      className={cn(
        'flex min-h-24 min-w-0 cursor-pointer flex-col gap-0.5 p-1 max-md:min-h-14',
        selected ? 'bg-accent-muted' : 'bg-bg-primary hover:bg-bg-hover',
        drop.isOver && 'outline outline-2 -outline-offset-2 outline-accent',
      )}
    >
      <button
        type="button"
        aria-pressed={selected}
        aria-label={label}
        className={cn(
          'self-start text-xs',
          inMonth ? 'text-text-primary' : 'text-text-tertiary/60',
          today && 'font-bold text-accent',
        )}
      >
        {Number(date.slice(8, 10))}
      </button>
      {children}
    </div>
  )
}

function TrayItem({ task }: { task: TrayTask }) {
  const drag = useDraggable({ id: `tray:${task.id}`, data: { type: 'task', id: task.id, from: null } satisfies Movable })
  return (
    <span
      ref={drag.setNodeRef}
      {...drag.attributes}
      {...drag.listeners}
      className={cn(
        'max-w-full cursor-grab touch-manipulation select-none truncate rounded-full border border-border bg-bg-secondary px-3 py-1 text-xs text-text-primary max-md:py-2.5',
        drag.isDragging && 'relative z-20 shadow',
      )}
      style={{ transform: drag.transform ? `translate(${drag.transform.x}px, ${drag.transform.y}px)` : undefined }}
    >
      ☐ {task.title}
    </span>
  )
}

/**
 * The month grid. A task or a company entry can be dragged to another day
 * (PL5), and a task without a date from the tray onto one. Both can also be
 * opened and given a date by hand.
 */
export function PlannerMonth({
  weeks,
  month,
  today,
  selected,
  days,
  tray,
  canMove,
  onSelect,
  onMove,
}: {
  weeks: IsoDate[][]
  month: string
  today: IsoDate
  selected: IsoDate | null
  days: Map<IsoDate, DashboardCalendarEvent[]>
  /** Open tasks without a date that this person may change. */
  tray: TrayTask[]
  canMove: (what: { type: 'task' | 'entry'; id: string }) => boolean
  onSelect: (date: IsoDate) => void
  onMove: (what: Movable, to: IsoDate) => void
}) {
  const t = useT()
  const locale = useIntlLocale()
  const dayTitle = new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' })
  const weekdayShort = new Intl.DateTimeFormat(locale, { weekday: 'short', timeZone: 'UTC' })
  // A few pixels before a mouse drags, and a held finger before a touch does:
  // a click still opens the day, and a swipe still scrolls the page.
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 250, tolerance: 8 } }),
    useSensor(KeyboardSensor),
  )

  function end({ active, over }: DragEndEvent) {
    const what = active.data.current as Movable | undefined
    if (!what || !over) return
    const to = String(over.id)
    if (to !== what.from) onMove(what, to)
  }

  return (
    <DndContext sensors={sensors} collisionDetection={underPointer} onDragEnd={end}>
      {tray.length > 0 && (
        <section aria-label={t('pn.tray')} className="space-y-1 pb-2">
          <h3 className="text-sm font-medium text-text-secondary">{t('pn.tray')}</h3>
          <p className="text-xs text-text-tertiary">{t('pn.trayHint')}</p>
          <div className="flex flex-wrap gap-2">
            {tray.slice(0, TRAY_SHOWN).map((task) => (
              <TrayItem key={task.id} task={task} />
            ))}
            {tray.length > TRAY_SHOWN && (
              <span className="self-center text-xs text-text-tertiary">{t('pn.more', { count: tray.length - TRAY_SHOWN })}</span>
            )}
          </div>
        </section>
      )}
      <div className="grid grid-cols-7 gap-px text-center text-xs text-text-tertiary" aria-hidden>
        {weeks[0].map((date) => (
          <span key={date}>{weekdayShort.format(toUtc(date))}</span>
        ))}
      </div>
      <div className="grid grid-cols-7 gap-px overflow-hidden rounded border border-border bg-border">
        {weeks.flat().map((date) => {
          const found = days.get(date) ?? []
          const chips = chipsFor(t, found)
          return (
            <Day
              key={date}
              date={date}
              inMonth={date.slice(0, 7) === month}
              today={date === today}
              selected={selected === date}
              count={found.length}
              label={
                chips.length === 0
                  ? t('dashboard.calDayEmpty', { date: dayTitle.format(toUtc(date)) })
                  : t('dashboard.calDayLabel', { date: dayTitle.format(toUtc(date)), count: found.length })
              }
              onSelect={() => onSelect(date)}
            >
              {chips.slice(0, CHIPS_PER_DAY).map((chip) => (
                <Bar key={chip.key} chip={chip} day={date} movable={!!chip.drag && canMove(chip.drag)} />
              ))}
              {chips.length > CHIPS_PER_DAY && (
                <span className="text-[11px] text-text-tertiary">{t('pn.more', { count: chips.length - CHIPS_PER_DAY })}</span>
              )}
            </Day>
          )
        })}
      </div>
    </DndContext>
  )
}
