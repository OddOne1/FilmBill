'use client'

import * as React from 'react'
import { Button } from '@/components/ui/button'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { callSheetApi, type ProjectWeather, type WeatherSettings } from './callsheet-api'

/**
 * How much weather a call sheet prints (C2): the project's default, and a
 * sheet's own. The server fetches, formats and applies it; this is only the
 * choice.
 */

const DETAILS: WeatherSettings['detail'][] = ['day', '3h', '1h']
const SHOW: WeatherSettings['show'] = ['sky', 'temp', 'rain', 'wind', 'sun']
const OUTLOOK = Array.from({ length: 16 }, (_, n) => n)

export function WeatherFields({ value, onChange, disabled }: { value: WeatherSettings; onChange: (next: WeatherSettings) => void; disabled: boolean }) {
  const t = useT()
  return (
    <div className="flex flex-wrap items-start gap-3">
      <Field label={t('cs.wx.detail')}>
        <select className={fieldClass} value={value.detail} disabled={disabled} onChange={(e) => onChange({ ...value, detail: e.target.value as WeatherSettings['detail'] })}>
          {DETAILS.map((d) => (
            <option key={d} value={d}>
              {t(`cs.wx.detail.${d}` as MessageKey)}
            </option>
          ))}
        </select>
      </Field>
      <Field label={t('cs.wx.outlook')}>
        <select className={fieldClass} value={value.outlook_days} disabled={disabled} onChange={(e) => onChange({ ...value, outlook_days: Number(e.target.value) })}>
          {OUTLOOK.map((n) => (
            <option key={n} value={n}>
              {n === 0 ? t('cs.wx.outlookNone') : t('cs.wx.outlookDays', { count: n })}
            </option>
          ))}
        </select>
      </Field>
      <fieldset className="flex flex-wrap items-center gap-2 text-xs text-text-secondary">
        <legend className="mb-1 font-medium">{t('cs.wx.show')}</legend>
        {SHOW.map((key) => {
          const on = value.show.includes(key)
          const last = on && value.show.length === 1
          return (
            <label key={key} className="flex items-center gap-1" title={last ? t('cs.wx.keepOne') : undefined}>
              <input
                type="checkbox"
                checked={on}
                disabled={disabled || last}
                onChange={() => onChange({ ...value, show: SHOW.filter((k) => (k === key ? !on : value.show.includes(k))) })}
              />
              {t(`cs.wx.show.${key}` as MessageKey)}
              {last && !disabled && <span className="text-text-tertiary">({t('cs.wx.keepOne')})</span>}
            </label>
          )
        })}
      </fieldset>
    </div>
  )
}

/** Project → Call sheets: the default every call sheet of the project follows. */
export function ProjectWeatherDefault({ projectId, canEdit }: { projectId: string; canEdit: boolean }) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const [weather, setWeather] = React.useState<ProjectWeather | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (!open) return
    let live = true
    callSheetApi
      .projectWeather(projectId)
      .then((w) => live && setWeather(w))
      .catch((e) => live && setError(errorText(e, t('cs.wx.loadFailed'))))
    return () => {
      live = false
    }
  }, [open, projectId, t])

  const save = async (settings: WeatherSettings | null) => {
    setError(null)
    try {
      setWeather(await callSheetApi.setProjectWeather(projectId, settings))
    } catch (e) {
      setError(errorText(e, t('cs.wx.saveFailed')))
    }
  }

  return (
    <details className="rounded border border-border p-2 text-xs" data-testid="project-weather" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="cursor-pointer font-medium text-text-secondary">{t('cs.wx.projectTitle')}</summary>
      {weather && (
        <div className="mt-2 space-y-2">
          {!weather.configured && <p className="text-status-warning">{t('cs.wx.notSetUp')}</p>}
          <WeatherFields value={weather.effective} disabled={!canEdit} onChange={(next) => void save(next)} />
          {!canEdit && <p className="text-text-tertiary">{t('cs.editReason')}</p>}
          <p className="text-text-tertiary">{t('cs.wx.projectHint')}</p>
          {canEdit && weather.own && (
            <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => void save(null)}>
              {t('cs.wx.standard')}
            </Button>
          )}
        </div>
      )}
      {error && (
        <p role="alert" className="mt-1 text-status-error">
          {error}
        </p>
      )}
    </details>
  )
}

/** In the call sheet editor: follow the project, or choose for this sheet. */
export function SheetWeatherSettings({
  own,
  effective,
  readOnly,
  onChange,
  onUseForProject,
}: {
  own: WeatherSettings | null
  effective: WeatherSettings
  readOnly: boolean
  onChange: (next: WeatherSettings | null) => void
  onUseForProject: (settings: WeatherSettings) => void
}) {
  const t = useT()
  return (
    <details className="w-full text-xs text-text-secondary" data-testid="sheet-weather">
      <summary className="cursor-pointer">{t('cs.wx.sheetTitle', { which: own ? t('cs.wx.ownShort') : t('cs.wx.projectShort') })}</summary>
      <div className="mt-2 space-y-2">
        <label className="flex items-center gap-1.5">
          <input type="checkbox" checked={!own} disabled={readOnly} onChange={(e) => onChange(e.target.checked ? null : effective)} />
          {t('cs.wx.follow')}
        </label>
        <WeatherFields value={effective} disabled={readOnly || !own} onChange={onChange} />
        {!readOnly && own && (
          <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => onUseForProject(own)}>
            {t('cs.wx.useForProject')}
          </Button>
        )}
        <p className="text-[11px] text-text-tertiary">{t('cs.wx.when')}</p>
      </div>
    </details>
  )
}
