'use client'

import * as React from 'react'
import Link from 'next/link'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { usePermissions } from '@/hooks/use-permissions'
import { addDays, toUtc } from '@/lib/calendar-dates'
import { useProjectLabels } from '../../projects/projects-chrome'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import type { MySchedule, MyScheduleEntry, MyScheduleGroup } from '@/types'

/**
 * R2. My schedule, from the user menu: my OWN booked and scheduled days,
 * upcoming first, grouped by project and strip. Read only. Nothing about
 * other crew, rates, budgets or gear — the API serves none of it.
 *
 * UI-3 part 8 (D206): inside a strip, the days come in the API's groups —
 * consecutive days of one type ("Shoot · Thu 3 – Fri 4 Dec", then "Travel ·
 * Sat 5 Dec"), each day with its call and wrap. A strip of shoot days with
 * a travel day used to read as all shoot. An off day is a gap between two
 * groups, never a group.
 */

/** English keeps the browser's own format; German is `de-AT`. */
function day(value: string, locale: string) {
  return new Date(`${value}T00:00:00`).toLocaleDateString(locale.startsWith('de') ? locale : undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })
}

function hhmm(value?: string | null) {
  return value ? value.slice(0, 5) : null
}

/** "Thu 3" — the weekday and the day of the month. */
function weekdayDay(value: string, locale: string) {
  return toUtc(value).toLocaleDateString(locale, { weekday: 'short', day: 'numeric', timeZone: 'UTC' })
}

function monthOf(value: string, locale: string) {
  return toUtc(value).toLocaleDateString(locale, { month: 'short', timeZone: 'UTC' })
}

/** "Shoot · Thu 3 – Fri 4 Dec", "Travel · Sat 5 Dec", "Prep · Mon 30 Nov – Tue 1 Dec". */
function groupTitle(group: Pick<MyScheduleGroup, 'day_type' | 'first_date' | 'last_date'>, type: string, locale: string) {
  const last = `${weekdayDay(group.last_date, locale)} ${monthOf(group.last_date, locale)}`
  if (group.first_date === group.last_date) return `${type} · ${last}`
  const first =
    monthOf(group.first_date, locale) === monthOf(group.last_date, locale)
      ? weekdayDay(group.first_date, locale)
      : `${weekdayDay(group.first_date, locale)} ${monthOf(group.first_date, locale)}`
  return `${type} · ${first} – ${last}`
}

function groupByProject(entries: MyScheduleEntry[]) {
  const groups: { project: string; projectId: string; canOpen: boolean; entries: MyScheduleEntry[] }[] = []
  for (const entry of entries) {
    const last = groups[groups.length - 1]
    if (last && last.projectId === entry.project_id) last.entries.push(entry)
    else groups.push({ project: entry.project_name, projectId: entry.project_id, canOpen: entry.can_open_project ?? false, entries: [entry] })
  }
  return groups
}

/** E-fixes: the project's calendar with this strip open. Only when the API
 *  says the caller may open the project — otherwise the name is plain text,
 *  never a link that answers 404. */
function stripHref(entry: MyScheduleEntry) {
  return `/projects/${entry.project_id}?tab=calendar&strip=${entry.block_id}`
}

function Entry({ entry }: { entry: MyScheduleEntry }) {
  const t = useT()
  const labels = useProjectLabels()
  const locale = useIntlLocale()
  return (
    <li data-testid="schedule-entry" className="rounded-md border border-border px-3 py-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {entry.can_open_project ? (
          <Link data-testid="schedule-strip-link" href={stripHref(entry)} className="font-medium text-text-primary hover:underline">
            {entry.strip_name}
          </Link>
        ) : (
          <span data-testid="schedule-strip" className="font-medium text-text-primary">
            {entry.strip_name}
          </span>
        )}
        <span className="text-text-secondary">
          {entry.first_date === entry.last_date ? day(entry.first_date, locale) : `${day(entry.first_date, locale)} – ${day(entry.last_date, locale)}`}
        </span>
        {entry.role_name && <span className="text-text-secondary">· {entry.role_name}</span>}
        <span
          data-testid="schedule-status"
          className={
            entry.status === 'booked'
              ? 'rounded bg-status-success/15 px-1.5 py-0.5 text-2xs text-status-success'
              : 'rounded bg-bg-tertiary px-1.5 py-0.5 text-2xs text-text-secondary'
          }
        >
          {entry.status === 'booked' ? t('mys.booked') : t('mys.scheduled')}
        </span>
      </div>
      <ol className="mt-1 text-xs text-text-secondary">
        {(entry.groups ?? []).map((group, index, groups) => {
          // Not the day after the last group's end: a day in between is off
          // or not mine — a gap, shown as space, never as a group.
          const gap = index > 0 && addDays(groups[index - 1].last_date, 1) !== group.first_date
          return (
            <li key={group.first_date} data-testid="schedule-group" data-type={group.day_type} className={gap ? 'mt-3' : 'mt-1'}>
              {gap && <span data-testid="schedule-gap" aria-hidden="true" className="-mt-2 mb-1 block border-t border-dashed border-border" />}
              <span data-testid="schedule-group-title" className="font-medium text-text-primary">
                {groupTitle(group, labels.dayType(group.day_type), locale)}
              </span>
              <ul className="mt-0.5 space-y-0.5 pl-3">
                {group.days.map((d) => {
                  const call = hhmm(d.call_time)
                  const wrap = hhmm(d.wrap_time)
                  return (
                    <li key={d.date} data-testid="schedule-day">
                      {day(d.date, locale)}
                      {call && ` · ${t('mys.call', { time: call })}`}
                      {wrap && ` · ${t('mys.wrap', { time: wrap })}`}
                      {d.location && ` · ${d.location}`}
                    </li>
                  )
                })}
              </ul>
            </li>
          )
        })}
      </ol>
      {entry.note && <p className="mt-1 text-xs text-text-tertiary">{t('mys.note', { note: entry.note })}</p>}
    </li>
  )
}

function Section({ title, entries }: { title: string; entries: MyScheduleEntry[] }) {
  return (
    <section className="mt-6">
      <h2 className="text-sm font-medium text-text-primary">{title}</h2>
      {groupByProject(entries).map((group, index) => (
        <div key={`${group.projectId}-${index}`} className="mt-3">
          <h3 data-testid="schedule-project" className="text-xs font-semibold uppercase tracking-wide text-text-tertiary">
            {group.canOpen ? (
              <Link data-testid="schedule-project-link" href={stripHref(group.entries[0])} className="hover:underline">
                {group.project}
              </Link>
            ) : (
              group.project
            )}
          </h3>
          <ul className="mt-1 space-y-2">
            {group.entries.map((entry) => (
              <Entry key={entry.assignment_id} entry={entry} />
            ))}
          </ul>
        </div>
      ))}
    </section>
  )
}

export default function MySchedulePage() {
  const t = useT()
  const { loaded, active } = usePermissions()
  const [schedule, setSchedule] = React.useState<MySchedule | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (!loaded) return
    let cancelled = false
    api
      .get<MySchedule>('/me/schedule')
      .then((value) => !cancelled && (setSchedule(value), setError(null)))
      .catch((err) => {
        if (cancelled) return
        if (err instanceof ApiError && err.status === 404) setSchedule({ available: false, upcoming: [], past: [] })
        else setError(err instanceof ApiError ? err.detail : t('mys.loadFailed'))
      })
    return () => {
      cancelled = true
    }
  }, [loaded, active?.id, t])

  return (
    <div className="max-w-3xl p-4 md:p-8">
      <h1 className="text-lg font-semibold text-text-primary">{t('mys.title')}</h1>
      <p className="mt-1 text-sm text-text-secondary">
        {t('mys.intro', { company: active?.display_name ?? t('mys.yourCompany') })}
      </p>
      {error ? (
        <p role="alert" className="mt-4 text-sm text-status-error">
          {error}
        </p>
      ) : !schedule ? (
        <div className="mt-6 flex items-center gap-2 text-sm text-text-tertiary">
          <Loader2 className="h-4 w-4 animate-spin" />
          {t('common.loading')}
        </div>
      ) : !schedule.available ? (
        <p data-testid="schedule-unavailable" className="mt-6 text-sm text-text-secondary">
          {t('mys.unavailable1')}{' '}
          <Link href="/my/crew-profile" className="text-accent hover:underline">
            {t('mys.crewProfileLink')}
          </Link>
          .
        </p>
      ) : (schedule.upcoming ?? []).length === 0 && (schedule.past ?? []).length === 0 ? (
        <p data-testid="schedule-empty" className="mt-6 text-sm text-text-secondary">
          {t('mys.empty')}
        </p>
      ) : (
        <>
          {(schedule.upcoming ?? []).length > 0 ? (
            <Section title={t('mys.upcoming')} entries={schedule.upcoming ?? []} />
          ) : (
            <p data-testid="schedule-no-upcoming" className="mt-6 text-sm text-text-secondary">
              {t('mys.noUpcoming')}
            </p>
          )}
          {(schedule.past ?? []).length > 0 && <Section title={t('mys.earlier')} entries={schedule.past ?? []} />}
        </>
      )}
    </div>
  )
}
