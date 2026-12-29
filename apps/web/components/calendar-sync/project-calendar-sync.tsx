'use client'

import * as React from 'react'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import type { CalendarCategory, ProjectCalendarSync as Sync } from '@/types'
import { CATEGORY_TEXT } from './categories'
import { CategoryList } from './category-list'

type Mode = Sync['mode']

/**
 * Project → Settings → Calendar: what THIS project puts in MY calendar.
 *
 * Three answers: follow my global choice (Settings → Calendars), nothing from
 * this project, or only some categories. The choice is the signed-in person's
 * own and is stored per person; nobody else's calendar changes. The API says
 * what is on offer for the role, what the project puts in the feed right now
 * and refuses an empty "only" in a sentence.
 */
export function ProjectCalendarSync({ projectId }: { projectId: string }) {
  const t = useT()
  const [data, setData] = React.useState<Sync | null>(null)
  const [mode, setMode] = React.useState<Mode>('follow')
  const [chosen, setChosen] = React.useState<CalendarCategory[]>([])
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [saved, setSaved] = React.useState(false)

  const apply = React.useCallback((next: Sync) => {
    setData(next)
    setMode(next.mode)
    setChosen(next.categories)
  }, [])

  React.useEffect(() => {
    let cancelled = false
    api
      .get<Sync>(`/projects/${projectId}/calendar-sync`)
      .then((next) => !cancelled && apply(next))
      .catch(() => !cancelled && setError(t('cal.loadFailed')))
    return () => {
      cancelled = true
    }
  }, [projectId, apply, t])

  if (error && !data) {
    return (
      <p role="alert" className="text-sm text-danger">
        {error}
      </p>
    )
  }
  if (!data) return <Loader2 className="h-4 w-4 animate-spin text-text-tertiary" />

  const nothingToChoose = data.available.length === 0
  const names = (categories: CalendarCategory[]) =>
    categories.length ? categories.map((c) => t(CATEGORY_TEXT[c].label)).join(', ') : t('cal.none')
  const count = Object.values(data.preview).reduce((sum, n) => sum + n, 0)
  const onlyEmpty = mode === 'only' && chosen.length === 0
  const unchanged = mode === data.mode && (mode !== 'only' || chosen.join() === data.categories.join())

  async function save() {
    setBusy(true)
    setError(null)
    setSaved(false)
    try {
      apply(
        await api.put<Sync>(`/projects/${projectId}/calendar-sync`, {
          mode,
          categories: mode === 'only' ? chosen : [],
        }),
      )
      setSaved(true)
    } catch (err) {
      setError(err instanceof ApiError && err.detail ? err.detail : t('cal.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="space-y-3 rounded-lg border border-border bg-bg-secondary p-4" data-testid="project-calendar-sync">
      <div>
        <h3 className="text-sm font-semibold text-text-primary">{t('cal.project.title')}</h3>
        <p className="text-xs text-text-tertiary">{t('cal.project.text')}</p>
      </div>

      {nothingToChoose ? (
        <p className="text-sm text-text-secondary">{t('cal.project.nothingToChoose')}</p>
      ) : (
        <>
          <div role="radiogroup" className="space-y-2 text-sm">
            <label className="flex items-start gap-2">
              <input
                type="radio"
                name="cal-project-mode"
                checked={mode === 'follow'}
                onChange={() => setMode('follow')}
                className="mt-1 accent-accent"
              />
              <span>
                {t('cal.project.follow')}
                <span className="block text-xs text-text-tertiary">
                  {t('cal.project.followNow', { list: names(data.global_categories) })}
                </span>
              </span>
            </label>
            <label className="flex items-start gap-2">
              <input
                type="radio"
                name="cal-project-mode"
                checked={mode === 'none'}
                onChange={() => setMode('none')}
                className="mt-1 accent-accent"
              />
              <span>{t('cal.project.none')}</span>
            </label>
            <label className="flex items-start gap-2">
              <input
                type="radio"
                name="cal-project-mode"
                checked={mode === 'only'}
                onChange={() => setMode('only')}
                className="mt-1 accent-accent"
                data-testid="cal-project-only"
              />
              <span>{t('cal.project.only')}</span>
            </label>
          </div>

          {mode === 'only' && (
            <div className="ml-6">
              <CategoryList name="project" available={data.available.filter((c) => c !== 'entries')} chosen={chosen} onChange={setChosen} disabled={busy} />
            </div>
          )}

          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => void save()}
              disabled={busy || onlyEmpty || unchanged}
              className="rounded-md bg-accent px-3 py-1.5 text-sm text-white hover:opacity-90 disabled:opacity-50"
              data-testid="cal-project-save"
            >
              {t('cal.project.save')}
            </button>
            {/* A dead button always says why (CLAUDE.md 17c). */}
            {onlyEmpty && <span className="text-xs text-text-tertiary">{t('cal.project.onlyEmpty')}</span>}
            {!onlyEmpty && unchanged && saved && <span className="text-xs text-text-tertiary">{t('cal.saved')}</span>}
          </div>
        </>
      )}

      {error && (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      )}
      <p className="text-xs text-text-tertiary">
        {count === 0 ? t('cal.project.entriesNone') : t('cal.project.entries', { count })}
      </p>
    </section>
  )
}
