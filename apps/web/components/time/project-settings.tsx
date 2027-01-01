'use client'

import * as React from 'react'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import type { Project } from '@/types'

type Mode = 'allin' | '8' | '10' | '12' | 'other'
const PRESETS: Mode[] = ['8', '10', '12']

/** "9,5" and "9.5" are both a number; anything else is not. */
function toNumber(text: string): number | null {
  const cleaned = text.trim().replace(',', '.')
  if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) return null
  return Number(cleaned)
}

function startMode(project: Project): Mode {
  if (project.overtime_all_in) return 'allin'
  const hours = Number(project.base_hours)
  return PRESETS.includes(String(hours) as Mode) ? (String(hours) as Mode) : 'other'
}

/** Show 10.00 as "10" and 9.50 as "9.5". */
function plain(value: string | number): string {
  return String(Number(value))
}

/**
 * Project → Settings. Today: whether hours are recorded at all, the project's
 * working hours (all-in, 8, 10, 12 or another number), the standard break and
 * the agreed overtime factor. The tracker on the Time tab and the overtime
 * sheet read these; nothing here changes an hour already recorded, the
 * overtime of every day is read against the setting as it is now.
 */
export function ProjectSettings({
  project,
  canEdit,
  onSaved,
}: {
  project: Project
  canEdit: boolean
  onSaved: (project: Project) => void
}) {
  const t = useT()
  const [mode, setMode] = React.useState<Mode>(startMode(project))
  const [other, setOther] = React.useState(plain(project.base_hours))
  const [pause, setPause] = React.useState(String(project.default_break_minutes))
  const [factor, setFactor] = React.useState(plain(project.overtime_factor))
  const [tracking, setTracking] = React.useState(project.time_tracking)
  const [night, setNight] = React.useState(project.charge_night)
  const [weekend, setWeekend] = React.useState(project.charge_weekend)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [saved, setSaved] = React.useState(false)

  React.useEffect(() => {
    setMode(startMode(project))
    setOther(plain(project.base_hours))
    setPause(String(project.default_break_minutes))
    setFactor(plain(project.overtime_factor))
    setTracking(project.time_tracking)
    setNight(project.charge_night)
    setWeekend(project.charge_weekend)
  }, [project.id, project.updated_at]) // eslint-disable-line react-hooks/exhaustive-deps

  const hours = mode === 'allin' ? Number(project.base_hours) : mode === 'other' ? toNumber(other) : Number(mode)
  const hoursBad = mode === 'other' && (hours === null || hours < 0.5 || hours > 24)
  const pauseNumber = /^\d+$/.test(pause.trim()) ? Number(pause) : null
  const pauseBad = pauseNumber === null || pauseNumber > 480
  const factorNumber = toNumber(factor)
  const factorBad = factorNumber === null || factorNumber < 1 || factorNumber > 5

  const unchanged =
    tracking === project.time_tracking &&
    (mode === 'allin') === project.overtime_all_in &&
    (mode === 'allin' || hours === Number(project.base_hours)) &&
    pauseNumber === project.default_break_minutes &&
    factorNumber === Number(project.overtime_factor) &&
    night === project.charge_night &&
    weekend === project.charge_weekend

  // All-in switches the three off together; leaving it switches them back on.
  // Each can still be set on its own afterwards.
  const chooseMode = (next: Mode) => {
    if ((next === 'allin') !== (mode === 'allin')) {
      setNight(next !== 'allin')
      setWeekend(next !== 'allin')
    }
    setMode(next)
  }

  // Overtime is the "all-in" choice seen from the other side. Switching it back
  // on returns to the project's hours and leaves the other two as they are.
  const chooseOvertime = (on: boolean) => setMode(on ? startMode({ ...project, overtime_all_in: false }) : 'allin')

  // Why Save is not available, said in a sentence (rule 17c).
  const blocked = !canEdit
    ? t('ps.readOnly')
    : hoursBad
      ? t('ps.hours.invalid')
      : pauseBad
        ? t('ps.break.invalid')
        : factorBad
          ? t('ps.factor.invalid')
          : unchanged
            ? t('ps.nothingChanged')
            : null

  const save = async () => {
    setBusy(true)
    setError(null)
    setSaved(false)
    try {
      const body: Record<string, unknown> = {
        time_tracking: tracking,
        overtime_all_in: mode === 'allin',
        charge_night: night,
        charge_weekend: weekend,
        default_break_minutes: pauseNumber,
        overtime_factor: String(factorNumber),
      }
      if (mode !== 'allin') body.base_hours = String(hours)
      onSaved(await api.patch<Project>(`/projects/${project.id}`, body))
      setSaved(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('ps.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  const options: { value: Mode; label: string }[] = [
    { value: 'allin', label: t('ps.hours.allIn') },
    ...PRESETS.map((value) => ({ value, label: t('ps.hours.n', { n: value }) })),
    { value: 'other', label: t('ps.hours.other') },
  ]
  const field = 'mt-1 h-9 w-28 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary disabled:opacity-60'

  return (
    <section data-testid="project-settings" className="mt-5 max-w-2xl space-y-6" aria-label={t('ps.title')}>
      <h2 className="text-sm font-semibold text-text-primary">{t('ps.title')}</h2>

      <label className="flex items-start gap-2 text-sm text-text-primary">
        <input
          type="checkbox"
          data-testid="ps-tracking"
          disabled={!canEdit}
          checked={tracking}
          onChange={(event) => setTracking(event.target.checked)}
          className="mt-0.5"
        />
        <span>
          {t('ps.tracking.label')}
          <span className="block text-xs text-text-secondary">{t('ps.tracking.help')}</span>
        </span>
      </label>

      <fieldset disabled={!canEdit || !tracking} className="space-y-3">
        <legend className="text-sm font-medium text-text-primary">{t('ps.hours.title')}</legend>
        <p className="text-xs text-text-secondary">{t('ps.hours.help')}</p>
        <div role="radiogroup" aria-label={t('ps.hours.title')} className="flex flex-wrap gap-2">
          {options.map((option) => (
            <label
              key={option.value}
              className={`cursor-pointer rounded-md border px-3 py-1.5 text-sm ${
                mode === option.value ? 'border-accent bg-accent/10 text-text-primary' : 'border-border text-text-secondary'
              }`}
            >
              <input
                type="radio"
                name="hours-mode"
                value={option.value}
                checked={mode === option.value}
                onChange={() => chooseMode(option.value)}
                className="mr-2"
              />
              {option.label}
            </label>
          ))}
        </div>
        {mode === 'other' && (
          <label className="block text-xs text-text-secondary">
            {t('ps.hours.otherLabel')}
            <input
              data-testid="ps-other-hours" data-plain
              inputMode="decimal"
              value={other}
              onChange={(event) => setOther(event.target.value)}
              aria-invalid={hoursBad}
              className={field}
            />
          </label>
        )}
      </fieldset>

      <fieldset disabled={!canEdit || !tracking} className="space-y-1.5">
        <legend className="text-sm font-medium text-text-primary">{t('ps.charge.title')}</legend>
        <p className="text-xs text-text-secondary">{t('ps.charge.help')}</p>
        {(
          [
            ['ps-charge-overtime', 'ps.charge.overtime', mode !== 'allin', chooseOvertime],
            ['ps-charge-night', 'ps.charge.night', night, setNight],
            ['ps-charge-weekend', 'ps.charge.weekend', weekend, setWeekend],
          ] as const
        ).map(([testId, label, checked, set]) => (
          <label key={testId} className="flex items-center gap-2 text-sm text-text-primary">
            <input type="checkbox" data-testid={testId} checked={checked} onChange={(event) => set(event.target.checked)} />
            {t(label)}
          </label>
        ))}
      </fieldset>

      <label className="block text-sm text-text-primary">
        {t('ps.break.label')}
        <input
          data-testid="ps-break"
          inputMode="numeric"
          disabled={!canEdit}
          value={pause}
          onChange={(event) => setPause(event.target.value)}
          aria-invalid={pauseBad}
          className={field}
        />
        <span className="mt-1 block text-xs text-text-secondary">{t('ps.break.help')}</span>
      </label>

      <label className="block text-sm text-text-primary">
        {t('ps.factor.label')}
        <input
          data-testid="ps-factor" data-plain
          inputMode="decimal"
          disabled={!canEdit || !tracking || mode === 'allin'}
          value={factor}
          onChange={(event) => setFactor(event.target.value)}
          aria-invalid={factorBad}
          className={field}
        />
        <span className="mt-1 block text-xs text-text-secondary">{t('ps.factor.help')}</span>
      </label>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          data-testid="ps-save"
          disabled={busy || !!blocked}
          title={blocked ?? undefined}
          onClick={() => void save()}
          className="inline-flex items-center gap-2 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {busy ? t('ps.saving') : t('ps.save')}
        </button>
        {blocked && (
          <span data-testid="ps-blocked" className="text-xs text-text-secondary">
            {blocked}
          </span>
        )}
        {saved && !error && (
          <span role="status" className="text-xs text-status-success">
            {t('ps.saved')}
          </span>
        )}
        {error && (
          <span role="alert" className="text-xs text-danger">
            {error}
          </span>
        )}
      </div>
    </section>
  )
}
