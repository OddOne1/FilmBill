'use client'

import * as React from 'react'
import { ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import { SaveRow } from '@/components/settings/company-section'
import { taskApi } from './task-api'
import { TimeInput } from '@/components/ui/time-input'

const FIELD =
  'h-9 rounded-md border border-border bg-bg-tertiary px-2 text-base text-text-primary focus:outline-none focus:ring-2 focus:ring-accent md:text-sm max-md:h-11'

function zones(): string[] {
  try {
    const list = (Intl as unknown as { supportedValuesOf?: (key: string) => string[] }).supportedValuesOf?.('timeZone')
    return list ?? []
  } catch {
    return []
  }
}

const hhmm = (value: string | null | undefined) => (value ? value.slice(0, 5) : '')

/**
 * The daily reminder, for the company (`scope="company"`: time and days
 * ahead; the time zone is the company's own) or for one project
 * (`scope="project"`: each of the three may be left empty, which follows the
 * company). Says what applies right now, so an empty field is never a guess.
 */
export function ReminderForm({ scope, projectId }: { scope: 'company' | 'project'; projectId?: string }) {
  const t = useT()
  const [time, setTime] = React.useState('')
  const [zone, setZone] = React.useState('')
  const [lead, setLead] = React.useState('')
  const [effective, setEffective] = React.useState<{ time: string; timezone: string; lead_days: number } | null>(null)
  const [saving, setSaving] = React.useState(false)
  const [saved, setSaved] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [loaded, setLoaded] = React.useState(false)

  React.useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        if (scope === 'company') {
          const r = await taskApi.companyReminder()
          if (cancelled) return
          setTime(hhmm(r.time))
          setLead(String(r.lead_days))
          setEffective(r)
        } else if (projectId) {
          const r = await taskApi.projectReminder(projectId)
          if (cancelled) return
          setTime(hhmm(r.own.time))
          setZone(r.own.timezone ?? '')
          setLead(r.own.lead_days == null ? '' : String(r.own.lead_days))
          setEffective(r.effective)
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof ApiError ? err.detail : t('tk.rem.loadFailed'))
      } finally {
        if (!cancelled) setLoaded(true)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [scope, projectId, t])

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setSaving(true)
    setSaved(false)
    setError(null)
    try {
      if (scope === 'company') {
        const r = await taskApi.saveCompanyReminder({ time: `${time}:00`, lead_days: Number(lead) })
        setEffective(r)
      } else if (projectId) {
        const r = await taskApi.saveProjectReminder(projectId, {
          time: time ? `${time}:00` : null,
          timezone: zone.trim() || null,
          lead_days: lead === '' ? null : Number(lead),
        })
        setEffective(r.effective)
      }
      setSaved(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('tk.rem.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  const list = React.useMemo(zones, [])
  const project = scope === 'project'
  return (
    <form onSubmit={save} data-testid={`reminder-form-${scope}`} className="space-y-3">
      <p className="text-xs text-text-tertiary">{t(project ? 'tk.rem.introProject' : 'tk.rem.introCompany')}</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="block text-xs text-text-secondary">
          {t('tk.rem.time')}
          <TimeInput value={time} onChange={setTime} required={!project} className={`${FIELD} block w-24`} />
        </label>
        {project && (
          <label className="block text-xs text-text-secondary">
            {t('tk.rem.zone')}
            <input
              value={zone}
              onChange={(e) => setZone(e.target.value)}
              list="tk-zones"
              placeholder={effective && !zone ? effective.timezone : 'Europe/Vienna'}
              className={`${FIELD} block w-52`}
            />
            <datalist id="tk-zones">
              {list.map((z) => (
                <option key={z} value={z} />
              ))}
            </datalist>
          </label>
        )}
        <label className="block text-xs text-text-secondary">
          {t('tk.rem.lead')}
          <select value={lead} onChange={(e) => setLead(e.target.value)} required={!project} className={`${FIELD} block`}>
            {project && <option value="">{t('tk.rem.followCompany')}</option>}
            {Array.from({ length: 15 }, (_, n) => (
              <option key={n} value={String(n)}>
                {n}
              </option>
            ))}
          </select>
        </label>
      </div>
      {effective && loaded && (
        <p data-testid="reminder-effective" className="text-xs text-text-secondary">
          {t('tk.rem.effective', { time: hhmm(effective.time), zone: effective.timezone, days: effective.lead_days })}
        </p>
      )}
      <SaveRow saving={saving} saved={saved} error={error} label={t('tk.rem.save')} />
    </form>
  )
}
