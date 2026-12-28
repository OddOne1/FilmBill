'use client'

import * as React from 'react'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import { useCalendarWords } from './calendar/shared'
import type { Project, ProjectCalendar, ProjectGear } from '@/types'
import { StripGear } from './calendar/strip-gear'
import { GearDocuments } from './gear-documents'
import type { TranslateFn } from '@/components/shared/i18n-provider'
import { useUrlParam } from '@/lib/use-url-state'
import { cn } from '@/lib/utils'

/**
 * Project → Gear (B2c-2): one card per strip with the same Gear section as
 * the strip's panel on the calendar — the **Add gear** search, one row per
 * booking with a note, a green check and a red cross, quantity and days
 * behind the name, removed bookings under **Not on this strip** (UI-2) —
 * and the strip's **total weight** with "n items without weight". The
 * weights and counts are the API's (`GET /projects/{id}/gear`, with the
 * removed bookings for the fold); nothing is added up here. No prices.
 */
export function weightText(totalKg: string, missing: number, t: TranslateFn): string {
  // The API's string as it is, as the device page shows a weight.
  const total = `${totalKg} kg`
  return missing > 0 ? t('pg.noWeight', { weight: total, count: missing }) : total
}

export function GearTab({
  project,
  canEdit,
  canPickParty = false,
  onOpenStrip,
}: {
  project: Project
  canEdit: boolean
  canPickParty?: boolean
  onOpenStrip: (stripId: string) => void
}) {
  const t = useT()
  const { dayLabel } = useCalendarWords()
  const [gear, setGear] = React.useState<ProjectGear | null>(null)
  const [calendar, setCalendar] = React.useState<ProjectCalendar | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  // UI-3 part 7: `?tab=resources&sub=gear&strip=<id>` (the strip panel's Book gear →)
  // selects that strip's card: outlined, scrolled to, its search focused.
  const [selectedStrip] = useUrlParam<string>('strip', '')
  const selectedCard = React.useRef<HTMLElement>(null)

  const loadGear = React.useCallback(async () => {
    try {
      setGear(await api.get<ProjectGear>(`/projects/${project.id}/gear?include_cancelled=true`))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('pg.loadFailed'))
    }
  }, [project.id, t])

  React.useEffect(() => {
    void loadGear()
    api
      .get<ProjectCalendar>(`/projects/${project.id}/calendar`)
      .then(setCalendar)
      .catch((err) => setError(err instanceof ApiError ? err.detail : t('pc.stripsFailed')))
  }, [project.id, loadGear, t])

  const ready = Boolean(gear && calendar)
  React.useEffect(() => {
    if (ready) selectedCard.current?.scrollIntoView?.({ block: 'start', behavior: 'smooth' })
  }, [ready, selectedStrip])

  if (error) {
    return (
      <p role="alert" className="mt-6 text-sm text-status-error">
        {error}
      </p>
    )
  }
  if (!gear || !calendar) {
    return (
      <p className="mt-6 flex items-center gap-2 text-sm text-text-secondary">
        <Loader2 className="h-4 w-4 animate-spin" /> {t('pg.loading')}
      </p>
    )
  }
  if (gear.strips.length === 0) {
    return (
      <p data-testid="project-gear-empty" className="mt-6 text-sm text-text-secondary">
        {t('pg.empty')}
      </p>
    )
  }

  return (
    <div data-testid="project-gear" className="mt-6 space-y-5">
      <p data-testid="project-gear-total" className="text-sm text-text-secondary">
        {t('pg.total', { weight: weightText(gear.total_weight_kg, gear.items_without_weight, t) })}
      </p>
      <GearDocuments projectId={project.id} strips={gear.strips} canEdit={canEdit} canPickParty={canPickParty} />
      {gear.strips.map((entry) => {
        const strip = calendar.strips.find((candidate) => candidate.kind === 'strip' && candidate.id === entry.block_id)
        return (
          <section
            key={entry.block_id}
            ref={entry.block_id === selectedStrip ? selectedCard : undefined}
            data-testid="project-gear-strip"
            data-selected={entry.block_id === selectedStrip ? 'true' : undefined}
            className={cn('scroll-mt-4 rounded-md border p-3', entry.block_id === selectedStrip ? 'border-accent ring-1 ring-accent' : 'border-border')}
          >
            <div className="flex flex-wrap items-baseline gap-2">
              <h3 className="text-sm font-medium text-text-primary">{entry.strip_name}</h3>
              <span className="text-xs text-text-secondary">
                {dayLabel(entry.start_date, true)} – {dayLabel(entry.end_date, true)}
              </span>
              <span data-testid="project-gear-weight" className="text-xs text-text-tertiary">
                {weightText(entry.total_weight_kg, entry.items_without_weight, t)}
              </span>
              <button
                type="button"
                data-testid="project-gear-open"
                onClick={() => onOpenStrip(entry.block_id)}
                className="ml-auto text-xs text-accent hover:underline"
              >
                {t('pc.open')}
              </button>
            </div>
            {strip ? (
              <StripGear
                embedded
                projectId={project.id}
                strip={strip}
                gear={entry}
                canEdit={canEdit}
                onChanged={loadGear}
                focusPicker={entry.block_id === selectedStrip}
              />
            ) : (
              <p className="mt-2 text-xs text-text-secondary">{t('pc.stripFailed')}</p>
            )}
          </section>
        )
      })}
    </div>
  )
}
