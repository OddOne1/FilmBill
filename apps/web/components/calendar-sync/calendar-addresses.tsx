'use client'

import * as React from 'react'
import { Check, Copy } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { CHOICE_LABELS } from '@/lib/dashboard/registry'
import type { CalendarFeedCreated, CalendarFeedInfo } from '@/types'

type Calendar = CalendarFeedInfo['calendar']

/**
 * One secret address for each of the dashboard's calendars (COMP2), so a
 * calendar app can show People, Equipment … as calendars of their own. The
 * server says which calendars this person may have an address for and which
 * addresses exist; an address is shown once, straight after it is made, and
 * is not the one that follows the person's own choices (that one is above).
 */
export function CalendarAddresses({
  calendars,
  feeds,
  onChanged,
}: {
  calendars: Calendar[]
  feeds: CalendarFeedInfo[]
  onChanged: () => Promise<void> | void
}) {
  const t = useT()
  const [address, setAddress] = React.useState<{ calendar: Calendar; url: string } | null>(null)
  const [copied, setCopied] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [confirm, setConfirm] = React.useState<null | { calendar: Calendar; action: 'replace' | 'remove' }>(null)

  const nameOf = (calendar: Calendar) => {
    const key = CHOICE_LABELS[calendar]
    return key ? t(key) : calendar
  }
  const failure = (err: unknown) => (err instanceof ApiError && err.detail ? err.detail : t('cal.feed.failed'))

  async function make(calendar: Calendar) {
    setBusy(true)
    setError(null)
    try {
      const made = await api.post<CalendarFeedCreated>(`/me/calendar/feed?calendar=${calendar}`, {})
      setAddress({ calendar, url: made.url })
      setCopied(false)
      await onChanged()
    } catch (err) {
      setError(failure(err))
      throw err
    } finally {
      setBusy(false)
    }
  }

  async function remove(calendar: Calendar) {
    setBusy(true)
    setError(null)
    try {
      await api.post(`/me/calendar/feed/revoke?calendar=${calendar}`, {})
      if (address?.calendar === calendar) setAddress(null)
      await onChanged()
    } catch (err) {
      setError(failure(err))
      throw err
    } finally {
      setBusy(false)
    }
  }

  async function copy() {
    if (!address) return
    try {
      await navigator.clipboard.writeText(address.url)
      setCopied(true)
    } catch {
      // The field stays selectable; copying by hand is the fallback.
    }
  }

  if (calendars.length === 0) return null
  const button = 'rounded-md border border-border px-3 py-1.5 text-sm hover:bg-bg-hover disabled:opacity-50'

  return (
    <section className="space-y-3 rounded-lg border border-border bg-bg-secondary p-4" data-testid="cal-addresses">
      <div>
        <h2 className="text-sm font-semibold text-text-primary">{t('cal.addr.title')}</h2>
        <p className="text-xs text-text-tertiary">{t('cal.addr.text')}</p>
      </div>
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
      <ul className="divide-y divide-border">
        {calendars.map((calendar) => {
          const feed = feeds.find((f) => f.calendar === calendar)
          const shown = address?.calendar === calendar ? address : null
          return (
            <li key={calendar} className="space-y-2 py-3" data-testid={`cal-addr-${calendar}`}>
              <div className="flex flex-wrap items-center gap-3">
                <span className="min-w-28 text-sm font-medium text-text-primary">{nameOf(calendar)}</span>
                <span className="flex-1 text-xs text-text-secondary">
                  {feed
                    ? `${t('cal.feed.created', { date: new Date(feed.created_at).toLocaleString() })} · ${
                        feed.last_fetched_at
                          ? t('cal.feed.lastFetched', { date: new Date(feed.last_fetched_at).toLocaleString() })
                          : t('cal.feed.neverFetched')
                      }`
                    : t('cal.addr.none')}
                </span>
                {feed ? (
                  <>
                    <button type="button" disabled={busy} className={button} onClick={() => setConfirm({ calendar, action: 'replace' })}>
                      {t('cal.feed.replace')}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      className={`${button} text-status-error`}
                      onClick={() => setConfirm({ calendar, action: 'remove' })}
                    >
                      {t('cal.feed.remove')}
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    disabled={busy}
                    className="rounded-md bg-accent px-3 py-1.5 text-sm text-white hover:opacity-90 disabled:opacity-50"
                    onClick={() => void make(calendar).catch(() => undefined)}
                  >
                    {t('cal.addr.create')}
                  </button>
                )}
              </div>
              {shown && (
                <div className="space-y-1">
                  <div className="flex gap-2">
                    <input
                      readOnly
                      aria-label={t('cal.addr.of', { calendar: nameOf(calendar) })}
                      value={shown.url}
                      onFocus={(e) => e.currentTarget.select()}
                      className="flex-1 rounded-md border border-border bg-bg-tertiary px-3 py-1.5 font-mono text-xs text-text-primary"
                    />
                    <button type="button" onClick={() => void copy()} className={`inline-flex items-center gap-1 ${button}`}>
                      {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                      {copied ? t('cal.feed.copied') : t('cal.feed.copy')}
                    </button>
                  </div>
                  <p className="text-xs text-status-warning">{t('cal.addr.once')}</p>
                </div>
              )}
            </li>
          )
        })}
      </ul>
      <ConfirmDialog
        open={confirm !== null}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={confirm?.action === 'replace' ? t('cal.feed.replaceTitle') : t('cal.feed.removeTitle')}
        description={confirm?.action === 'replace' ? t('cal.feed.replaceText') : t('cal.feed.removeText')}
        confirmLabel={confirm?.action === 'replace' ? t('cal.feed.replaceConfirm') : t('cal.feed.removeConfirm')}
        cancelLabel={t('cal.feed.cancel')}
        variant={confirm?.action === 'remove' ? 'danger' : 'default'}
        onConfirm={() => (confirm?.action === 'replace' ? make(confirm.calendar) : remove(confirm!.calendar))}
      />
    </section>
  )
}
