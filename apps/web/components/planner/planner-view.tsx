'use client'

import * as React from 'react'
import Link from 'next/link'
import useSWR from 'swr'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { addDays, datesBetween, monthGridFor, shiftMonth, toUtc, todayIso, type IsoDate } from '@/lib/calendar-dates'
import { useUrlParam } from '@/lib/use-url-state'
import { useIsPhone } from '@/hooks/use-is-phone'
import { usePermissions } from '@/hooks/use-permissions'
import { useCompanyStore } from '@/stores/company-store'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { TabStrip } from '@/components/shared/tab-strip'
import type { DashboardCalendarEvent, PlannerEvents, PlannerSetup } from '@/types'
import { byDay, chipsFor, entryDetail, entryIdOf, entryText, projectColour } from './planner-entries'
import { EntryDialog } from './entry-dialog'
import { usePlannerChoice } from './planner-prefs'
import { PlannerSwitches } from './planner-switches'
import { PlannerTasks } from './planner-tasks'
import { PlannerTimeline, rowChoices, type TimelineRows } from './planner-timeline'

type View = 'auto' | 'month' | 'timeline' | 'list'
type Tab = 'calendar' | 'tasks'
const CHIPS_PER_DAY = 3
/** A general task has no page of its own: it is on this one's second tab. */
const TASKS_LINK = '/planner?tab=tasks'

/** The Planner: the calendar, and next to it the task list (PL2). */
export function PlannerView() {
  const t = useT()
  const { can } = usePermissions()
  const [wanted, setTab] = useUrlParam<Tab>('tab', 'calendar', { allowed: ['calendar', 'tasks'] })
  const tasks = can('tasks.view')
  const tab: Tab = tasks ? wanted : 'calendar'

  return (
    <div className="p-4 md:p-8">
      <h1 className="mb-4 text-2xl font-semibold text-text-primary">{t('pn.title')}</h1>
      {tasks && (
        <TabStrip
          className="mb-4"
          label={t('pn.tabs')}
          value={tab}
          onChange={setTab}
          items={[
            { key: 'calendar', label: t('pn.tabCalendar') },
            { key: 'tasks', label: t('pn.tabTasks') },
          ]}
        />
      )}
      {tab === 'tasks' ? <PlannerTasks /> : <PlannerCalendar openTasks={() => setTab('tasks')} />}
    </div>
  )
}

function PlannerCalendar({ openTasks }: { openTasks: () => void }) {
  const t = useT()
  const locale = useIntlLocale()
  const isPhone = useIsPhone()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const { choice, save, failed } = usePlannerChoice()

  const today = todayIso()
  const [wanted, setView] = useUrlParam<View>('view', 'auto', { allowed: ['auto', 'month', 'timeline', 'list'] })
  // A month grid is unreadable on a phone, so a phone opens the list.
  const view = wanted === 'auto' ? (isPhone ? 'list' : 'month') : wanted
  const [rawMonth, setMonth] = useUrlParam<string>('month', today.slice(0, 7))
  const month = /^\d{4}-(0[1-9]|1[0-2])$/.test(rawMonth) ? rawMonth : today.slice(0, 7)
  const [selected, setSelected] = React.useState<IsoDate | null>(today)
  const [wantedRows, setRows] = useUrlParam<TimelineRows>('rows', 'projects', { allowed: ['projects', 'people', 'equipment'] })

  const weeks = monthGridFor(month)
  const start = weeks[0][0]

  const { data: setup, error: setupError, mutate: retrySetup } = useSWR<PlannerSetup>(
    companyId ? ['/planner', companyId] : null,
    ([path]: [string]) => api.get<PlannerSetup>(path),
  )
  const layers = (setup?.layers ?? []).filter((layer) => !choice.off.includes(layer))
  // Only projects that still exist: an old switch must not travel for ever.
  const hidden = choice.hidden.filter((id) => setup?.projects.some((p) => p.id === id))

  const { data, error, mutate } = useSWR<PlannerEvents>(
    companyId && setup && layers.length > 0
      ? ['/planner/events', companyId, start, layers.join(','), hidden.join(',')]
      : null,
    ([path, , from, on, off]: [string, string, string, string, string]) => {
      const query = new URLSearchParams({ start: from, end: addDays(from, 41) })
      for (const layer of on.split(',')) query.append('layer', layer)
      for (const id of off.split(',').filter(Boolean)) query.append('hide', id)
      return api.get<PlannerEvents>(`${path}?${query.toString()}`)
    },
    { keepPreviousData: true },
  )

  const events = layers.length === 0 ? [] : (data?.events ?? [])
  const choices = rowChoices(layers)
  const rows = choices.includes(wantedRows) ? wantedRows : 'projects'
  const days = byDay(events)
  // Which company entry is open (`new` for a new one), in the address so that
  // a link from anywhere can open it.
  const [openEntry, setOpenEntry] = useUrlParam<string>('entry', '')
  const canEditEntries = !!setup?.can_edit_entries
  const monthTitle = new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(toUtc(`${month}-01`))
  const dayTitle = new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' })
  const weekdayShort = new Intl.DateTimeFormat(locale, { weekday: 'short', timeZone: 'UTC' })

  const go = (by: number) => {
    setMonth(shiftMonth(month, by))
    setSelected(null)
  }

  const entries = (list: DashboardCalendarEvent[]) => (
    <ul className="space-y-2">
      {list.map((event, index) => (
        <li
          key={`${event.kind}-${index}`}
          className="border-l-4 pl-2 text-sm"
          style={{ borderLeftColor: projectColour(event.project_id) }}
        >
          {entryIdOf(event.link) ? (
            <button type="button" onClick={() => setOpenEntry(entryIdOf(event.link)!)} className="text-left text-text-primary hover:text-accent">
              {entryText(t, event)}
            </button>
          ) : event.link === TASKS_LINK ? (
            <button type="button" onClick={openTasks} className="text-left text-text-primary hover:text-accent">
              {t('pn.task', { title: event.label })}
            </button>
          ) : event.link ? (
            <Link href={event.link} className="text-text-primary hover:text-accent">
              {event.kind === 'task_due' ? t('pn.task', { title: event.label }) : entryText(t, event)}
            </Link>
          ) : (
            <span className="text-text-primary">{entryText(t, event)}</span>
          )}
          {entryDetail(t, event) && <span className="block text-xs text-text-tertiary">{entryDetail(t, event)}</span>}
        </li>
      ))}
    </ul>
  )

  if (setupError || error) {
    return (
      <div>
        <p role="alert" className="text-sm text-status-error">
          {t('pn.loadFailed')}
        </p>
        <button
          type="button"
          onClick={() => {
            void retrySetup()
            void mutate()
          }}
          className="mt-2 rounded border border-border px-3 py-1.5 text-sm text-text-primary hover:bg-bg-hover"
        >
          {t('pn.retry')}
        </button>
      </div>
    )
  }

  const monthDates = datesBetween(`${month}-01`, addDays(`${shiftMonth(month, 1)}-01`, -1))
  const listDays = Array.from(days.keys()).filter((date) => date.slice(0, 7) === month).sort()
  const loading = layers.length > 0 && !data
  const nothingOn = !!setup && layers.length === 0

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-end gap-2">
        {canEditEntries && (
          <button
            type="button"
            onClick={() => setOpenEntry('new')}
            className="mr-auto rounded border border-border px-3 py-1.5 text-sm text-text-primary hover:bg-bg-hover max-md:py-2.5"
          >
            {t('pn.entry.add')}
          </button>
        )}
        <div className="flex rounded border border-border text-sm" role="group" aria-label={t('pn.view')}>
          {(['month', 'timeline', 'list'] as const).map((name) => (
            <button
              key={name}
              type="button"
              aria-pressed={view === name}
              onClick={() => setView(name)}
              className={cn('px-3 py-1.5', view === name ? 'bg-accent-muted text-text-primary' : 'text-text-secondary hover:bg-bg-hover')}
            >
              {t(name === 'month' ? 'pn.month' : name === 'timeline' ? 'pn.timeline' : 'pn.list')}
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-col gap-4 md:flex-row md:items-start">
        <PlannerSwitches projects={setup?.projects ?? []} layers={setup?.layers ?? []} choice={choice} onChange={save} />

        <div className="min-w-0 flex-1 space-y-3">
          <div className="flex items-center gap-1">
            <h2 className="mr-auto text-lg font-medium text-text-primary" aria-live="polite">
              {monthTitle}
            </h2>
            <button type="button" onClick={() => go(-1)} aria-label={t('pn.previous')} className="flex h-9 w-9 items-center justify-center rounded text-text-secondary hover:bg-bg-hover">
              <ChevronLeft className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => {
                setMonth(today.slice(0, 7))
                setSelected(today)
              }}
              className="rounded px-3 py-2 text-sm text-text-secondary hover:bg-bg-hover"
            >
              {t('pn.today')}
            </button>
            <button type="button" onClick={() => go(1)} aria-label={t('pn.next')} className="flex h-9 w-9 items-center justify-center rounded text-text-secondary hover:bg-bg-hover">
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>

          {failed && (
            <p role="alert" className="text-sm text-status-warning">
              {t('pn.saveFailed')}
            </p>
          )}
          {data?.truncated && !nothingOn && (
            <p role="status" className="text-sm text-status-warning">
              {t('pn.truncated')}
            </p>
          )}
          {nothingOn && <p className="text-sm text-text-tertiary">{t('pn.nothingOn')}</p>}

          {view === 'timeline' ? (
            <>
              {choices.length > 1 && (
                <div className="flex flex-wrap items-center gap-2 text-sm" role="group" aria-label={t('pn.rows')}>
                  {choices.map((name) => (
                    <button
                      key={name}
                      type="button"
                      aria-pressed={rows === name}
                      onClick={() => setRows(name)}
                      className={cn(
                        'rounded-full border px-3 py-1 max-md:py-2.5',
                        rows === name ? 'border-accent bg-accent-muted text-text-primary' : 'border-border text-text-secondary',
                      )}
                    >
                      {t(name === 'people' ? 'pn.layerCrew' : name === 'equipment' ? 'pn.layerGear' : 'pn.projects')}
                    </button>
                  ))}
                </div>
              )}
              {loading ? (
                <p className="text-sm text-text-tertiary">{t('pn.loading')}</p>
              ) : (
                !nothingOn && (
                  <PlannerTimeline
                    key={`${month}-${rows}`}
                    rows={rows}
                    dates={monthDates}
                    events={events}
                    projectNames={new Map((setup?.projects ?? []).map((p) => [p.id, p.name]))}
                    onOpenEntry={setOpenEntry}
                  />
                )
              )}
            </>
          ) : view === 'month' ? (
            <>
              <div className="grid grid-cols-7 gap-px text-center text-xs text-text-tertiary" aria-hidden>
                {weeks[0].map((date) => (
                  <span key={date}>{weekdayShort.format(toUtc(date))}</span>
                ))}
              </div>
              <div className="grid grid-cols-7 gap-px overflow-hidden rounded border border-border bg-border">
                {weeks.flat().map((date) => {
                  const chips = chipsFor(t, days.get(date) ?? [])
                  const inMonth = date.slice(0, 7) === month
                  return (
                    <button
                      key={date}
                      type="button"
                      data-testid={`day-${date}`}
                      onClick={() => setSelected(date)}
                      aria-pressed={selected === date}
                      aria-label={
                        chips.length === 0
                          ? t('dashboard.calDayEmpty', { date: dayTitle.format(toUtc(date)) })
                          : t('dashboard.calDayLabel', { date: dayTitle.format(toUtc(date)), count: (days.get(date) ?? []).length })
                      }
                      className={cn(
                        'flex min-h-24 min-w-0 flex-col gap-0.5 p-1 text-left align-top max-md:min-h-14',
                        selected === date ? 'bg-accent-muted' : 'bg-bg-primary hover:bg-bg-hover',
                      )}
                    >
                      <span
                        className={cn(
                          'text-xs',
                          inMonth ? 'text-text-primary' : 'text-text-tertiary/60',
                          date === today && 'font-bold text-accent',
                        )}
                      >
                        {Number(date.slice(8, 10))}
                      </span>
                      {chips.slice(0, CHIPS_PER_DAY).map((chip) => (
                        <span
                          key={chip.key}
                          className="block truncate border-l-4 pl-1 text-[11px] leading-4 text-text-primary"
                          style={{ borderLeftColor: chip.colour }}
                        >
                          {chip.mark === 'task' && '☐ '}
                          {chip.mark === 'due' && '! '}
                          {chip.label}
                        </span>
                      ))}
                      {chips.length > CHIPS_PER_DAY && (
                        <span className="text-[11px] text-text-tertiary">{t('pn.more', { count: chips.length - CHIPS_PER_DAY })}</span>
                      )}
                    </button>
                  )
                })}
              </div>
              {selected && (
                <section aria-live="polite" className="space-y-2">
                  <h3 className="text-sm font-medium text-text-secondary">{dayTitle.format(toUtc(selected))}</h3>
                  {loading ? null : (days.get(selected) ?? []).length === 0 ? (
                    <p className="text-sm text-text-tertiary">{t('dashboard.calNothing')}</p>
                  ) : (
                    entries(days.get(selected) ?? [])
                  )}
                </section>
              )}
            </>
          ) : loading ? (
            <p className="text-sm text-text-tertiary">{t('pn.loading')}</p>
          ) : listDays.length === 0 ? (
            !nothingOn && <p className="text-sm text-text-tertiary">{t('pn.nothingThisMonth')}</p>
          ) : (
            <div className="space-y-4">
              {listDays.map((date) => (
                <section key={date}>
                  <h3 className={cn('mb-1 text-sm font-medium', date === today ? 'text-accent' : 'text-text-secondary')}>
                    {dayTitle.format(toUtc(date))}
                  </h3>
                  {entries(days.get(date) ?? [])}
                </section>
              ))}
            </div>
          )}
        </div>
      </div>

      {openEntry !== '' && setup && (openEntry !== 'new' || canEditEntries) && (
        <EntryDialog
          key={openEntry}
          entryId={openEntry}
          canEdit={canEditEntries}
          // The day looked at, when it is one of this month's.
          day={selected && selected.slice(0, 7) === month ? selected : month === today.slice(0, 7) ? today : `${month}-01`}
          onClose={() => setOpenEntry('')}
          onChanged={() => void mutate()}
        />
      )}
    </div>
  )
}
