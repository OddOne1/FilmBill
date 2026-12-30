'use client'

import * as React from 'react'
import { useSearchParams } from 'next/navigation'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { AddCaldav } from './add-caldav'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { CalendarConnection, CalendarConnections } from '@/types'

/**
 * Connected calendars (CAL2): where FilmBill writes this person's entries as
 * they change. The screen decides nothing: the API says which calendars exist,
 * whether Google can be connected on this server at all, and in words what is
 * wrong with one. A button that cannot be used says why, in the same place.
 */

const ERROR_TEXT: Record<string, MessageKey> = {
  expired: 'cal.conn.err.expired',
  denied: 'cal.conn.err.denied',
  refused: 'cal.conn.err.refused',
  not_set_up: 'cal.conn.err.notSetUp',
}

export function ConnectedCalendars() {
  const t = useT()
  const params = useSearchParams()
  const [data, setData] = React.useState<CalendarConnections | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [notice, setNotice] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState<string | null>(null)
  const [leaving, setLeaving] = React.useState<string | null>(null)
  const [removeEntries, setRemoveEntries] = React.useState(true)
  const [newPassword, setNewPassword] = React.useState('')

  const load = React.useCallback(async () => {
    try {
      setData(await api.get<CalendarConnections>('/me/calendar/connections'))
    } catch {
      setError(t('cal.conn.loadFailed'))
    }
  }, [t])

  React.useEffect(() => {
    void load()
  }, [load])

  // Coming back from Google: say what happened, then take it out of the address bar.
  const connected = params?.get('calendar_connected')
  const problem = params?.get('calendar_error')
  React.useEffect(() => {
    if (connected) setNotice(t('cal.conn.connected'))
    if (problem) setError(t(ERROR_TEXT[problem] ?? 'cal.conn.err.refused'))
    if ((connected || problem) && typeof window !== 'undefined') {
      window.history.replaceState(null, '', window.location.pathname)
    }
  }, [connected, problem, t])

  const failure = (err: unknown, fallback: string) => (err instanceof ApiError && err.detail ? err.detail : fallback)

  async function connectGoogle() {
    setBusy('google')
    setError(null)
    try {
      const started = await api.post<{ url: string }>('/me/calendar/connections/google/start', {})
      window.location.href = started.url
    } catch (err) {
      setError(failure(err, t('cal.conn.startFailed')))
      setBusy(null)
    }
  }

  async function syncNow(row: CalendarConnection) {
    setBusy(row.id)
    setError(null)
    setNotice(null)
    try {
      await api.post(`/me/calendar/connections/${row.id}/sync`, {})
      setNotice(t('cal.conn.syncQueued'))
      // The run takes a few seconds; look again shortly.
      window.setTimeout(() => void load(), 4000)
    } catch (err) {
      setError(failure(err, t('cal.conn.syncFailed')))
    } finally {
      setBusy(null)
    }
  }

  async function renewPassword(row: CalendarConnection) {
    setBusy(row.id)
    setError(null)
    setNotice(null)
    try {
      await api.post(`/me/calendar/connections/${row.id}/credentials`, { password: newPassword })
      setNewPassword('')
      setNotice(t('cal.conn.renewed'))
      await load()
    } catch (err) {
      setError(failure(err, t('cal.conn.renewFailed')))
    } finally {
      setBusy(null)
    }
  }

  async function chooseBusy(
    row: CalendarConnection,
    change: { use_for_busy?: boolean; all_day_busy?: boolean; tentative_busy?: boolean },
  ) {
    setBusy(row.id)
    setError(null)
    setNotice(null)
    try {
      await api.patch(`/me/calendar/connections/${row.id}`, change)
      await load()
    } catch (err) {
      setError(failure(err, t('cal.busy.saveFailed')))
    } finally {
      setBusy(null)
    }
  }

  async function disconnect(row: CalendarConnection) {
    setBusy(row.id)
    setError(null)
    try {
      await api.delete(`/me/calendar/connections/${row.id}?remove_events=${removeEntries ? 'true' : 'false'}`)
      setLeaving(null)
      await load()
    } catch (err) {
      setError(failure(err, t('cal.conn.disconnectFailed')))
    } finally {
      setBusy(null)
    }
  }

  const statusText = (row: CalendarConnection) =>
    row.status === 'active'
      ? t('cal.conn.status.active')
      : row.status === 'needs_reconnect'
        ? t('cal.conn.status.needsReconnect')
        : t('cal.conn.status.error')

  return (
    <section className="space-y-3 rounded-lg border border-border bg-bg-secondary p-4" data-testid="cal-connections">
      <div>
        <h2 className="text-sm font-semibold text-text-primary">{t('cal.conn.title')}</h2>
        <p className="text-xs text-text-tertiary">{t('cal.conn.text')}</p>
      </div>

      {notice && (
        <p role="status" className="text-sm text-text-secondary" data-testid="cal-conn-notice">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-danger" data-testid="cal-conn-error">
          {error}
        </p>
      )}

      {data === null && !error && <Loader2 className="h-4 w-4 animate-spin text-text-tertiary" />}

      {data && data.connections.length === 0 && (
        <p className="text-sm text-text-secondary">{t('cal.conn.none')}</p>
      )}

      {data && data.connections.length > 0 && (
        <ul className="divide-y divide-border">
          {data.connections.map((row) => (
            <li key={row.id} className="space-y-2 py-3" data-testid={`cal-conn-${row.id}`}>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-medium text-text-primary">
                  {row.provider === 'google' ? t('cal.conn.google') : t('cal.conn.caldav')}
                  {row.label ? ` · ${row.label}` : ''} · {row.account}
                </span>
                <span
                  className={
                    row.status === 'active'
                      ? 'rounded-full bg-bg-tertiary px-2 py-0.5 text-xs text-text-secondary'
                      : 'rounded-full bg-bg-tertiary px-2 py-0.5 text-xs text-status-warning'
                  }
                  data-testid="cal-conn-status"
                >
                  {statusText(row)}
                </span>
              </div>
              <p className="text-xs text-text-tertiary">
                {row.last_synced_at
                  ? t('cal.conn.lastSynced', { date: new Date(row.last_synced_at).toLocaleString(), count: row.entries })
                  : t('cal.conn.neverSynced')}
              </p>
              {row.last_error && (
                <p className="text-xs text-status-warning" data-testid="cal-conn-last-error">
                  {row.last_error}
                </p>
              )}

              <div className="space-y-1 rounded-md bg-bg-tertiary p-2" data-testid="cal-busy">
                <label className="flex items-center gap-2 text-sm text-text-primary">
                  <input
                    type="checkbox"
                    checked={row.use_for_busy}
                    disabled={busy === row.id}
                    onChange={(e) => void chooseBusy(row, { use_for_busy: e.target.checked })}
                    data-testid="cal-busy-use"
                  />
                  {t('cal.busy.use')}
                </label>
                <p className="text-xs text-text-tertiary">{t('cal.busy.help')}</p>
                <div className="ml-6 space-y-1">
                  <label className="flex items-center gap-2 text-sm text-text-primary">
                    <input
                      type="checkbox"
                      checked={row.all_day_busy}
                      disabled={!row.use_for_busy || busy === row.id}
                      onChange={(e) => void chooseBusy(row, { all_day_busy: e.target.checked })}
                      data-testid="cal-busy-allday"
                    />
                    {t('cal.busy.allDay')}
                  </label>
                  <label className="flex items-center gap-2 text-sm text-text-primary">
                    <input
                      type="checkbox"
                      checked={row.tentative_busy}
                      disabled={!row.use_for_busy || busy === row.id}
                      onChange={(e) => void chooseBusy(row, { tentative_busy: e.target.checked })}
                      data-testid="cal-busy-tentative"
                    />
                    {t('cal.busy.tentative')}
                  </label>
                  {!row.use_for_busy && (
                    <p className="text-xs text-text-tertiary" data-testid="cal-busy-needs-on">
                      {t('cal.busy.needsOn')}
                    </p>
                  )}
                </div>
                {row.use_for_busy && row.busy_error && (
                  <p className="text-xs text-status-warning" data-testid="cal-busy-error">
                    {row.busy_error}
                  </p>
                )}
                {row.use_for_busy && !row.busy_error && (
                  <p className="text-xs text-text-tertiary" data-testid="cal-busy-state">
                    {row.busy_synced_at
                      ? t('cal.busy.lastRead', { date: new Date(row.busy_synced_at).toLocaleString(), count: row.busy_entries })
                      : t('cal.busy.notReadYet')}
                  </p>
                )}
              </div>

              {leaving === row.id ? (
                <div className="space-y-2 rounded-md border border-border p-3" data-testid="cal-conn-leave">
                  <label className="flex items-center gap-2 text-sm text-text-primary">
                    <input
                      type="checkbox"
                      checked={removeEntries}
                      onChange={(e) => setRemoveEntries(e.target.checked)}
                    />
                    {t('cal.conn.removeEntries')}
                  </label>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={busy === row.id}
                      onClick={() => void disconnect(row)}
                      className="rounded-md border border-border px-3 py-1.5 text-sm text-status-error hover:bg-bg-hover disabled:opacity-50"
                    >
                      {t('cal.conn.disconnectConfirm')}
                    </button>
                    <button
                      type="button"
                      onClick={() => setLeaving(null)}
                      className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-bg-hover"
                    >
                      {t('cal.feed.cancel')}
                    </button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-wrap gap-2">
                  {row.status === 'needs_reconnect' ? (
                    row.provider === 'caldav' ? (
                      <div className="flex flex-wrap items-center gap-2" data-testid="cal-conn-renew">
                        <input
                          type="password"
                          aria-label={t('cal.conn.newPassword')}
                          placeholder={t('cal.conn.newPassword')}
                          value={newPassword}
                          onChange={(e) => setNewPassword(e.target.value)}
                          autoComplete="new-password"
                          className="rounded-md border border-border bg-bg-tertiary px-3 py-1.5 text-sm text-text-primary"
                        />
                        <button
                          type="button"
                          disabled={busy !== null || newPassword === ''}
                          onClick={() => void renewPassword(row)}
                          className="rounded-md bg-accent px-3 py-1.5 text-sm text-white hover:opacity-90 disabled:opacity-50"
                        >
                          {t('cal.conn.saveNewPassword')}
                        </button>
                        {newPassword === '' && (
                          <span className="text-xs text-text-tertiary">{t('cal.conn.needNewPassword')}</span>
                        )}
                      </div>
                    ) : (
                      <button
                        type="button"
                        disabled={busy !== null || !data.google_available}
                        onClick={() => void connectGoogle()}
                        className="rounded-md bg-accent px-3 py-1.5 text-sm text-white hover:opacity-90 disabled:opacity-50"
                      >
                        {t('cal.conn.reconnect')}
                      </button>
                    )
                  ) : (
                    <button
                      type="button"
                      disabled={busy === row.id}
                      onClick={() => void syncNow(row)}
                      className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-bg-hover disabled:opacity-50"
                    >
                      {t('cal.conn.syncNow')}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setRemoveEntries(true)
                      setLeaving(row.id)
                    }}
                    className="rounded-md border border-border px-3 py-1.5 text-sm text-status-error hover:bg-bg-hover"
                  >
                    {t('cal.conn.disconnect')}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {data && (
        <div className="space-y-3 border-t border-border pt-3">
          <div className="space-y-2">
            <button
              type="button"
              disabled={!data.google_available || busy !== null}
              onClick={() => void connectGoogle()}
              className="rounded-md bg-accent px-3 py-1.5 text-sm text-white hover:opacity-90 disabled:opacity-50"
              data-testid="cal-conn-google"
            >
              {t('cal.conn.connectGoogle')}
            </button>
            {!data.google_available && (
              <p className="text-xs text-text-tertiary" data-testid="cal-conn-google-off">
                {t('cal.conn.googleOff', { uri: data.google_redirect_uri })}
              </p>
            )}
          </div>
          <AddCaldav
            onConnected={() => {
              setNotice(t('cal.conn.caldavConnected'))
              void load()
            }}
          />
        </div>
      )}
    </section>
  )
}
