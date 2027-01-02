'use client'

import * as React from 'react'
import Link from 'next/link'
import { Check, Copy, Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import { SettingsPage } from '@/components/settings/settings-page'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { CategoryList } from '@/components/calendar-sync/category-list'
import { CalendarAddresses } from '@/components/calendar-sync/calendar-addresses'
import { ConnectedCalendars } from '@/components/calendar-sync/connected-calendars'
import { CATEGORY_TEXT } from '@/components/calendar-sync/categories'
import type { CalendarCategory, CalendarFeedCreated, CalendarSettings } from '@/types'

/**
 * Settings → Calendars (CAL1): what FilmBill puts in this person's own
 * calendar, the projects that have a choice of their own, and the secret
 * address a calendar app subscribes to.
 *
 * The screen counts nothing and decides nothing: the API says what is on offer
 * for this role, how many entries the feed holds now, and whether an address
 * exists. The address itself is shown once, straight after it is made.
 */
export default function CalendarsPage() {
  const t = useT()
  const [data, setData] = React.useState<CalendarSettings | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [saving, setSaving] = React.useState(false)
  const [saved, setSaved] = React.useState(false)
  const [address, setAddress] = React.useState<CalendarFeedCreated | null>(null)
  const [copied, setCopied] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [confirm, setConfirm] = React.useState<null | 'replace' | 'remove'>(null)

  const load = React.useCallback(async () => {
    try {
      setData(await api.get<CalendarSettings>('/me/calendar'))
      setError(null)
    } catch {
      setError(t('cal.loadFailed'))
    }
  }, [t])

  // `/me/calendar` is answered for one company. On a reload the page can be
  // drawn before the company list has answered, so it waits for it.
  const companiesLoaded = useCompanyStore((state) => state.loaded)
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)
  React.useEffect(() => {
    if (companiesLoaded) void load()
  }, [load, companiesLoaded, activeCompanyId])

  const failure = (err: unknown, fallback: string) => (err instanceof ApiError && err.detail ? err.detail : fallback)

  async function choose(next: CalendarCategory[]) {
    setSaving(true)
    setSaved(false)
    setError(null)
    try {
      setData(await api.put<CalendarSettings>('/me/calendar/categories', { categories: next }))
      setSaved(true)
    } catch (err) {
      setError(failure(err, t('cal.saveFailed')))
    } finally {
      setSaving(false)
    }
  }

  async function makeAddress() {
    setBusy(true)
    setError(null)
    try {
      const made = await api.post<CalendarFeedCreated>('/me/calendar/feed', {})
      setAddress(made)
      setCopied(false)
      await load()
    } catch (err) {
      setError(failure(err, t('cal.feed.failed')))
      throw err
    } finally {
      setBusy(false)
    }
  }

  async function removeAddress() {
    setBusy(true)
    try {
      setData(await api.post<CalendarSettings>('/me/calendar/feed/revoke', {}))
      setAddress(null)
    } catch (err) {
      setError(failure(err, t('cal.saveFailed')))
      throw err
    } finally {
      setBusy(false)
    }
  }

  async function resetProject(projectId: string) {
    try {
      await api.put(`/projects/${projectId}/calendar-sync`, { mode: 'follow', categories: [] })
      await load()
    } catch (err) {
      setError(failure(err, t('cal.saveFailed')))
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

  const list = (categories: CalendarCategory[]) =>
    categories.length ? categories.map((c) => t(CATEGORY_TEXT[c].label)).join(', ') : t('cal.none')

  return (
    <SettingsPage
      title={t('cal.title')}
      intro={t('cal.subtitle')}
      aside={
        <>
          {saving && <Loader2 className="h-4 w-4 animate-spin text-text-tertiary" />}
          {saved && !saving && (
            <span className="text-xs text-text-tertiary" role="status">
              {t('cal.saved')}
            </span>
          )}
        </>
      }
    >
      <div className="space-y-8">
      {error && (
        <p role="alert" className="text-sm text-danger" data-testid="cal-error">
          {error}
        </p>
      )}

      {data === null && !error && <Loader2 className="h-5 w-5 animate-spin text-text-tertiary" />}

      {data && (
        <>
          <section className="space-y-3 rounded-lg border border-border bg-bg-secondary p-4">
            <div>
              <h2 className="text-sm font-semibold text-text-primary">{t('cal.what.title')}</h2>
              <p className="text-xs text-text-tertiary">{t('cal.what.text')}</p>
            </div>
            {data.available.length === 0 ? (
              <p className="text-sm text-text-secondary" data-testid="cal-nothing">
                {t('cal.nothing')}
              </p>
            ) : (
              <CategoryList
                name="global"
                available={data.available}
                chosen={data.categories}
                onChange={(next) => void choose(next)}
                disabled={saving}
              />
            )}
          </section>

          <ConnectedCalendars />

          <CalendarAddresses
            calendars={data.feed_calendars.filter((c) => c !== 'choice')}
            feeds={data.calendar_feeds}
            onChanged={load}
          />

          <section className="space-y-3 rounded-lg border border-border bg-bg-secondary p-4">
            <h2 className="text-sm font-semibold text-text-primary">{t('cal.projects.title')}</h2>
            {data.projects.length === 0 ? (
              <p className="text-xs text-text-tertiary">{t('cal.projects.empty')}</p>
            ) : (
              <ul className="divide-y divide-border">
                {data.projects.map((p) => (
                  <li key={p.project_id} className="flex items-center gap-3 py-2 text-sm">
                    <Link
                      href={`/projects/${p.project_id}?tab=settings`}
                      className="font-medium text-text-primary hover:underline"
                    >
                      {p.project_name}
                    </Link>
                    <span className="flex-1 text-text-secondary">
                      {p.mode === 'none'
                        ? t('cal.projects.none')
                        : t('cal.projects.only', { list: list(p.categories) })}
                    </span>
                    <button
                      type="button"
                      className="text-xs text-accent hover:underline"
                      onClick={() => void resetProject(p.project_id)}
                    >
                      {t('cal.projects.reset')}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="space-y-3 rounded-lg border border-border bg-bg-secondary p-4">
            <div>
              <h2 className="text-sm font-semibold text-text-primary">{t('cal.feed.title')}</h2>
              <p className="text-xs text-text-tertiary">{t('cal.feed.text')}</p>
            </div>

            {address && (
              <div className="space-y-2" data-testid="cal-address">
                <label htmlFor="cal-address-field" className="text-xs font-medium text-text-secondary">
                  {t('cal.feed.address')}
                </label>
                <div className="flex gap-2">
                  <input
                    id="cal-address-field"
                    readOnly
                    value={address.url}
                    onFocus={(e) => e.currentTarget.select()}
                    className="flex-1 rounded-md border border-border bg-bg-tertiary px-3 py-1.5 font-mono text-xs text-text-primary"
                  />
                  <button
                    type="button"
                    onClick={() => void copy()}
                    className="inline-flex items-center gap-1 rounded-md border border-border px-3 py-1.5 text-sm hover:bg-bg-hover"
                  >
                    {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                    {copied ? t('cal.feed.copied') : t('cal.feed.copy')}
                  </button>
                </div>
                <p className="text-xs text-status-warning">{t('cal.feed.once')}</p>
              </div>
            )}

            {data.feed ? (
              <div className="space-y-2">
                <p className="text-xs text-text-secondary">
                  {t('cal.feed.created', { date: new Date(data.feed.created_at).toLocaleString() })}
                  {' · '}
                  {data.feed.last_fetched_at
                    ? t('cal.feed.lastFetched', { date: new Date(data.feed.last_fetched_at).toLocaleString() })
                    : t('cal.feed.neverFetched')}
                </p>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setConfirm('replace')}
                    className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-bg-hover disabled:opacity-50"
                  >
                    {t('cal.feed.replace')}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setConfirm('remove')}
                    className="rounded-md border border-border px-3 py-1.5 text-sm text-status-error hover:bg-bg-hover disabled:opacity-50"
                  >
                    {t('cal.feed.remove')}
                  </button>
                </div>
              </div>
            ) : (
              <div className="space-y-2">
                <p className="text-sm text-text-secondary">{t('cal.feed.none')}</p>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void makeAddress().catch(() => undefined)}
                  className="rounded-md bg-accent px-3 py-1.5 text-sm text-white hover:opacity-90 disabled:opacity-50"
                  data-testid="cal-create"
                >
                  {t('cal.feed.create')}
                </button>
              </div>
            )}

            <div className="space-y-1 border-t border-border pt-3">
              <h3 className="text-xs font-semibold text-text-secondary">{t('cal.how.title')}</h3>
              <ul className="space-y-1 text-xs text-text-tertiary">
                <li>{t('cal.how.apple')}</li>
                <li>{t('cal.how.google')}</li>
                <li>{t('cal.how.outlook')}</li>
              </ul>
            </div>
          </section>

          <section className="rounded-lg border border-border bg-bg-secondary p-4">
            <h2 className="text-sm font-semibold text-text-primary">{t('cal.preview.title')}</h2>
            <p className="mt-1 text-sm text-text-secondary" data-testid="cal-preview">
              {data.total === 0
                ? t('cal.preview.empty')
                : t('cal.preview.total', {
                    count: data.total,
                    list: data.available
                      .filter((c) => (data.preview[c] ?? 0) > 0)
                      .map((c) => `${t(CATEGORY_TEXT[c].label)} ${data.preview[c]}`)
                      .join(', '),
                  })}
            </p>
          </section>
        </>
      )}

      <ConfirmDialog
        open={confirm !== null}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={confirm === 'replace' ? t('cal.feed.replaceTitle') : t('cal.feed.removeTitle')}
        description={confirm === 'replace' ? t('cal.feed.replaceText') : t('cal.feed.removeText')}
        confirmLabel={confirm === 'replace' ? t('cal.feed.replaceConfirm') : t('cal.feed.removeConfirm')}
        cancelLabel={t('cal.feed.cancel')}
        variant={confirm === 'remove' ? 'danger' : 'default'}
        onConfirm={() => (confirm === 'replace' ? makeAddress() : removeAddress())}
      />
      </div>
    </SettingsPage>
  )
}
