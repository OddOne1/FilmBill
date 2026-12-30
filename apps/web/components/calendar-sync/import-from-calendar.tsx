'use client'

import * as React from 'react'
import Link from 'next/link'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import type { CalendarImportEntry, CalendarImportList } from '@/types'

/**
 * Import from calendar (CAL4): the upcoming entries of the person's own
 * connected calendars, read when this opens and shown with their titles, to
 * pick one from. Picking hands the entry to the form that opened this; nothing
 * is created here and the server keeps nothing of what it read.
 *
 * Every state says what it is (CLAUDE.md 17c): no calendar connected (and where
 * to connect one), nothing coming up, a calendar that could not be read.
 */

export function ImportFromCalendar({ onPick }: { onPick: (entry: CalendarImportEntry) => void }) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const [data, setData] = React.useState<CalendarImportList | null>(null)
  const [loading, setLoading] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function look() {
    setOpen(true)
    setLoading(true)
    setError(null)
    try {
      setData(await api.get<CalendarImportList>('/me/calendar/import'))
    } catch (err) {
      setData(null)
      setError(err instanceof ApiError && err.detail ? err.detail : t('cal.import.failed'))
    } finally {
      setLoading(false)
    }
  }

  const when = (entry: CalendarImportEntry) => {
    const days = entry.end_date === entry.start_date ? entry.start_date : `${entry.start_date} – ${entry.end_date}`
    return entry.all_day ? days : `${days} · ${entry.starts_at}–${entry.ends_at}`
  }

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => void look()}
        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-bg-hover"
        data-testid="cal-import-open"
      >
        {t('cal.import.open')}
      </button>
    )
  }

  return (
    <div className="space-y-2 rounded-md border border-border bg-bg-primary p-3 sm:col-span-2" data-testid="cal-import">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-medium text-text-primary">{t('cal.import.title')}</h3>
        <button type="button" onClick={() => setOpen(false)} className="text-sm text-text-secondary">
          {t('cal.import.close')}
        </button>
      </div>
      <p className="text-xs text-text-tertiary">{t('cal.import.help')}</p>
      {loading && (
        <p className="flex items-center gap-2 text-sm text-text-secondary" data-testid="cal-import-loading">
          <Loader2 className="h-4 w-4 animate-spin" /> {t('cal.import.loading')}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-status-error" data-testid="cal-import-error">
          {error}
        </p>
      )}
      {data && !loading && (
        <>
          {data.problems.map((problem) => (
            <p key={problem} className="text-xs text-status-warning" data-testid="cal-import-problem">
              {problem}
            </p>
          ))}
          {data.calendars === 0 && (
            <p className="text-sm text-text-secondary" data-testid="cal-import-none">
              {t('cal.import.noneConnected')}{' '}
              <Link href="/settings/calendars" className="underline">
                {t('cal.import.connectOne')}
              </Link>
            </p>
          )}
          {data.calendars > 0 && data.entries.length === 0 && data.problems.length === 0 && (
            <p className="text-sm text-text-secondary" data-testid="cal-import-empty">
              {t('cal.import.empty')}
            </p>
          )}
          {data.entries.length > 0 && (
            <ul className="max-h-72 divide-y divide-border overflow-y-auto" data-testid="cal-import-list">
              {data.entries.map((entry) => (
                <li key={entry.key} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium text-text-primary">{entry.title || t('cal.import.noTitle')}</div>
                    <div className="text-xs text-text-tertiary">
                      {when(entry)}
                      {entry.location ? ` · ${entry.location}` : ''} · {entry.calendar}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      onPick(entry)
                      setOpen(false)
                    }}
                    className="rounded-md border border-border px-2 py-1 text-xs hover:bg-bg-hover"
                    data-testid="cal-import-pick"
                  >
                    {t('cal.import.use')}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  )
}
