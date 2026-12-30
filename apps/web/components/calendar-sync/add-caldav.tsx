'use client'

import * as React from 'react'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import type { CalendarConnection, CaldavCalendar, CaldavDiscovered } from '@/types'

/**
 * Add an iCloud, Nextcloud or other CalDAV calendar (CAL2b): the server's
 * address (iCloud's is known), a user name and an app password, then FilmBill
 * lists the calendars it finds and the person picks one. The password is sent
 * to FilmBill's server, which keeps it encrypted; nothing here stores it.
 *
 * A button that cannot be used says why in the same place (CLAUDE.md 17c); a
 * refusal is the server's own sentence.
 */

type Preset = 'icloud' | 'nextcloud' | 'other'
const ICLOUD_SERVER = 'https://caldav.icloud.com'

export function AddCaldav({ onConnected }: { onConnected: (made: CalendarConnection) => void }) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const [preset, setPreset] = React.useState<Preset>('icloud')
  const [server, setServer] = React.useState('')
  const [username, setUsername] = React.useState('')
  const [password, setPassword] = React.useState('')
  const [found, setFound] = React.useState<CaldavCalendar[] | null>(null)
  const [chosen, setChosen] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const address = preset === 'icloud' ? ICLOUD_SERVER : server.trim()
  const missing =
    address === '' ? t('cal.caldav.needServer') : username.trim() === '' ? t('cal.caldav.needUser') : password === '' ? t('cal.caldav.needPassword') : null

  const failure = (err: unknown, fallback: string) => (err instanceof ApiError && err.detail ? err.detail : fallback)

  function reset(next: Preset) {
    setPreset(next)
    setFound(null)
    setChosen(null)
    setError(null)
  }

  async function find() {
    setBusy(true)
    setError(null)
    try {
      const out = await api.post<CaldavDiscovered>('/me/calendar/connections/caldav/discover', {
        server_url: address,
        username: username.trim(),
        password,
      })
      setFound(out.calendars)
      setChosen(out.calendars.length === 1 ? out.calendars[0].url : null)
    } catch (err) {
      setFound(null)
      setError(failure(err, t('cal.caldav.findFailed')))
    } finally {
      setBusy(false)
    }
  }

  async function connect() {
    const calendar = found?.find((c) => c.url === chosen)
    if (!calendar) return
    setBusy(true)
    setError(null)
    try {
      const made = await api.post<CalendarConnection>('/me/calendar/connections/caldav', {
        username: username.trim(),
        password,
        calendar_url: calendar.url,
        name: calendar.name,
      })
      setPassword('')
      setFound(null)
      setChosen(null)
      setOpen(false)
      onConnected(made)
    } catch (err) {
      setError(failure(err, t('cal.caldav.connectFailed')))
    } finally {
      setBusy(false)
    }
  }

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-bg-hover"
        data-testid="cal-caldav-open"
      >
        {t('cal.caldav.open')}
      </button>
    )
  }

  return (
    <div className="space-y-3 rounded-md border border-border p-3" data-testid="cal-caldav-form">
      <h3 className="text-sm font-semibold text-text-primary">{t('cal.caldav.title')}</h3>

      <div className="flex gap-4 text-sm" role="radiogroup" aria-label={t('cal.caldav.kind')}>
        {(['icloud', 'nextcloud', 'other'] as const).map((p) => (
          <label key={p} className="flex items-center gap-1">
            <input type="radio" name="cal-caldav-kind" checked={preset === p} onChange={() => reset(p)} />
            {t(`cal.caldav.kind.${p}`)}
          </label>
        ))}
      </div>

      <p className="text-xs text-text-tertiary" data-testid="cal-caldav-help">
        {t(`cal.caldav.help.${preset}`)}
      </p>

      {preset !== 'icloud' && (
        <div className="space-y-1">
          <label htmlFor="cal-caldav-server" className="text-xs font-medium text-text-secondary">
            {t('cal.caldav.server')}
          </label>
          <input
            id="cal-caldav-server"
            value={server}
            onChange={(e) => {
              setServer(e.target.value)
              setFound(null)
            }}
            placeholder={preset === 'nextcloud' ? 'https://cloud.example.com' : 'https://'}
            autoComplete="off"
            className="w-full rounded-md border border-border bg-bg-tertiary px-3 py-1.5 text-sm text-text-primary"
          />
        </div>
      )}
      <div className="space-y-1">
        <label htmlFor="cal-caldav-user" className="text-xs font-medium text-text-secondary">
          {preset === 'icloud' ? t('cal.caldav.userIcloud') : t('cal.caldav.user')}
        </label>
        <input
          id="cal-caldav-user"
          value={username}
          onChange={(e) => {
            setUsername(e.target.value)
            setFound(null)
          }}
          autoComplete="off"
          className="w-full rounded-md border border-border bg-bg-tertiary px-3 py-1.5 text-sm text-text-primary"
        />
      </div>
      <div className="space-y-1">
        <label htmlFor="cal-caldav-password" className="text-xs font-medium text-text-secondary">
          {t('cal.caldav.password')}
        </label>
        <input
          id="cal-caldav-password"
          type="password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value)
            setFound(null)
          }}
          autoComplete="new-password"
          className="w-full rounded-md border border-border bg-bg-tertiary px-3 py-1.5 text-sm text-text-primary"
        />
      </div>

      {error && (
        <p role="alert" className="text-sm text-danger" data-testid="cal-caldav-error">
          {error}
        </p>
      )}

      {found === null && (
        <div className="space-y-1">
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy || missing !== null}
              onClick={() => void find()}
              className="inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1.5 text-sm text-white hover:opacity-90 disabled:opacity-50"
              data-testid="cal-caldav-find"
            >
              {busy && <Loader2 className="h-4 w-4 animate-spin" />}
              {t('cal.caldav.find')}
            </button>
            <button
              type="button"
              onClick={() => {
                setOpen(false)
                setError(null)
              }}
              className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-bg-hover"
            >
              {t('cal.feed.cancel')}
            </button>
          </div>
          {missing && (
            <p className="text-xs text-text-tertiary" data-testid="cal-caldav-missing">
              {missing}
            </p>
          )}
        </div>
      )}

      {found !== null && (
        <div className="space-y-2" data-testid="cal-caldav-found">
          <p className="text-sm text-text-secondary">{t('cal.caldav.pick')}</p>
          <ul className="space-y-1">
            {found.map((c) => (
              <li key={c.url}>
                <label className="flex items-center gap-2 text-sm text-text-primary">
                  <input type="radio" name="cal-caldav-calendar" checked={chosen === c.url} onChange={() => setChosen(c.url)} />
                  {c.name}
                </label>
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy || chosen === null}
              onClick={() => void connect()}
              className="rounded-md bg-accent px-3 py-1.5 text-sm text-white hover:opacity-90 disabled:opacity-50"
              data-testid="cal-caldav-connect"
            >
              {t('cal.caldav.connect')}
            </button>
            <button
              type="button"
              onClick={() => {
                setFound(null)
                setChosen(null)
              }}
              className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-bg-hover"
            >
              {t('cal.caldav.back')}
            </button>
          </div>
          {chosen === null && <p className="text-xs text-text-tertiary">{t('cal.caldav.chooseOne')}</p>}
        </div>
      )}
    </div>
  )
}
