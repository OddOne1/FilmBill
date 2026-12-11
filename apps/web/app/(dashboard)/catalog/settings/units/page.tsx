'use client'

import * as React from 'react'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { PeriodUnit, Unit } from '@/types'
import {
  CatalogNoAccess,
  CatalogReadOnlyNotice,
  useCatalogAccess,
} from '../../catalog-chrome'

/**
 * Units of measure.
 *
 * Nine arrive with the company (`seed_catalog`) and are marked
 * `is_system`. A system unit's **key and period are fixed** — the key is
 * what a CSV import matches on and the period is what the engine multiplies
 * by, so renaming `day` to `Tag` must not turn it into something else. The
 * labels are a company's own and can be edited.
 *
 * There is no delete. A unit in use is switched off instead, and the server
 * refuses even that while an active item points at it, naming the items.
 */

const PERIOD_UNITS: PeriodUnit[] = [
  'hour',
  'day',
  'week',
  'month',
  'piece',
  'flat',
]

/** The period's word in the reader's language (the key is what the engine multiplies by). */
function periodWord(period: string, t: (key: MessageKey) => string): string {
  return PERIOD_UNITS.includes(period as PeriodUnit) ? t(`ql.unit.${period}` as MessageKey) : period
}

export default function UnitsPage() {
  const t = useT()
  const { loaded, canEdit, refused } = useCatalogAccess()
  const [units, setUnits] = React.useState<Unit[]>([])
  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [adding, setAdding] = React.useState(false)

  const load = React.useCallback(async () => {
    try {
      setUnits(await api.get<Unit[]>('/catalog/units?include_inactive=true'))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cun.loadFailed'))
    } finally {
      setLoading(false)
    }
  }, [t])

  React.useEffect(() => {
    if (!loaded) return
    void load()
  }, [loaded, load])

  if (refused) return <CatalogNoAccess title={t('cun.title')} />

  return (
    <div className="max-w-4xl py-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-text-primary">{t('cun.title')}</h2>
          <p className="mt-1 text-sm text-text-secondary">
            {t('cun.intro')}
          </p>
        </div>
        {canEdit && (
          <button
            type="button"
            data-testid="unit-new"
            onClick={() => setAdding(true)}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white"
          >
            {t('cun.new')}
          </button>
        )}
      </div>

      {loaded && !canEdit && <CatalogReadOnlyNotice />}

      {adding && (
        <NewUnitForm
          onClose={() => setAdding(false)}
          onCreated={async () => {
            setAdding(false)
            await load()
          }}
          onError={setError}
        />
      )}

      {error && (
        <p role="alert" className="mt-4 text-sm text-danger">
          {error}
        </p>
      )}

      {loading ? (
        <div className="mt-6 flex items-center gap-2 text-sm text-text-secondary">
          <Loader2 className="h-4 w-4 animate-spin" /> {t('common.loading')}
        </div>
      ) : (
        <table className="mt-5 w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-tertiary">
              <th className="py-2 pr-3 font-medium">{t('cun.h.key')}</th>
              <th className="py-2 pr-3 font-medium">{t('cun.h.en')}</th>
              <th className="py-2 pr-3 font-medium">{t('cun.h.de')}</th>
              <th className="py-2 pr-3 font-medium">{t('cun.h.period')}</th>
              <th className="py-2 pr-3 font-medium">{t('cun.h.origin')}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {units.map((unit) => (
              <UnitRow
                key={unit.id}
                unit={unit}
                canEdit={canEdit}
                onChanged={load}
                onError={setError}
              />
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

function UnitRow({
  unit,
  canEdit,
  onChanged,
  onError,
}: {
  unit: Unit
  canEdit: boolean
  onChanged: () => Promise<void>
  onError: (message: string) => void
}) {
  const t = useT()
  const [editing, setEditing] = React.useState(false)
  const [labelEn, setLabelEn] = React.useState(unit.label_en)
  const [labelDe, setLabelDe] = React.useState(unit.label_de ?? '')
  const [busy, setBusy] = React.useState(false)

  const patch = async (body: Record<string, unknown>) => {
    setBusy(true)
    try {
      await api.patch(`/catalog/units/${unit.id}`, body)
      setEditing(false)
      await onChanged()
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : t('cun.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <tr data-testid="unit-row" className="border-b border-border/60">
      <td className="py-2 pr-3 font-mono text-xs text-text-secondary">
        {unit.key}
      </td>
      <td className="py-2 pr-3">
        {editing ? (
          <Input
            aria-label={t('cun.enAria')}
            value={labelEn}
            onChange={(event) => setLabelEn(event.target.value)}
            className="h-8 w-32"
          />
        ) : (
          unit.label_en
        )}
      </td>
      <td className="py-2 pr-3 text-text-secondary">
        {editing ? (
          <Input
            aria-label={t('cun.deAria')}
            value={labelDe}
            onChange={(event) => setLabelDe(event.target.value)}
            className="h-8 w-32"
          />
        ) : (
          /* An em dash, not a fallback to the English: since UI-2 the
             German label is the optional one. */
          unit.label_de ?? '—'
        )}
      </td>
      <td className="py-2 pr-3 text-text-secondary">{periodWord(unit.period_unit, t)}</td>
      <td className="py-2 pr-3 text-xs text-text-tertiary">
        {unit.is_system ? t('cun.system') : t('cun.yours')}
        {unit.is_active ? '' : t('cun.off')}
      </td>
      <td className="py-2 text-right">
        {canEdit && (
          <span className="flex justify-end gap-2">
            {editing ? (
              <>
                <button
                  type="button"
                  disabled={busy || !labelEn.trim()}
                  title={labelEn.trim() ? undefined : t('cun.needsEn')}
                  onClick={() =>
                    void patch({
                      label_en: labelEn.trim(),
                      label_de: labelDe.trim() || null,
                    })
                  }
                  className="rounded bg-accent px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
                >
                  {t('common.save')}
                </button>
                <button
                  type="button"
                  onClick={() => setEditing(false)}
                  className="text-xs text-text-secondary"
                >
                  {t('common.cancel')}
                </button>
                {!labelEn.trim() && (
                  <span className="text-xs text-text-tertiary">{t('cun.needsEn')}</span>
                )}
              </>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => setEditing(true)}
                  className="text-xs text-text-secondary hover:text-accent"
                >
                  {t('cun.rename')}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void patch({ is_active: !unit.is_active })}
                  className="text-xs text-text-secondary hover:text-accent disabled:opacity-50"
                >
                  {unit.is_active ? t('cgp.switchOff') : t('cgp.switchOn')}
                </button>
              </>
            )}
          </span>
        )}
      </td>
    </tr>
  )
}

function NewUnitForm({
  onClose,
  onCreated,
  onError,
}: {
  onClose: () => void
  onCreated: () => Promise<void>
  onError: (message: string) => void
}) {
  const t = useT()
  const [key, setKey] = React.useState('')
  const [labelDe, setLabelDe] = React.useState('')
  const [labelEn, setLabelEn] = React.useState('')
  const [periodUnit, setPeriodUnit] = React.useState<PeriodUnit>('piece')
  const [busy, setBusy] = React.useState(false)

  return (
    <form
      data-testid="unit-new-form"
      onSubmit={async (event) => {
        event.preventDefault()
        setBusy(true)
        try {
          await api.post('/catalog/units', {
            key: key.trim(),
            label_en: labelEn.trim(),
            // Null, not "": the German label is optional (UI-2), unless the
            // company names items in German too — the server says so then.
            label_de: labelDe.trim() || null,
            period_unit: periodUnit,
          })
          await onCreated()
        } catch (err) {
          onError(err instanceof ApiError ? err.detail : t('cun.addFailed'))
        } finally {
          setBusy(false)
        }
      }}
      className="mt-5 rounded-md border border-border bg-bg-secondary p-4"
    >
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs text-text-secondary">
          {t('cun.h.key')}
          <Input
            value={key}
            onChange={(event) => setKey(event.target.value)}
            placeholder="half_day"
            required
            className="mt-1 w-32 font-mono"
          />
        </label>
        <label className="text-xs text-text-secondary">
          {t('cun.enLabel')} <span className="text-text-tertiary">{t('cun.required')}</span>
          <Input
            value={labelEn}
            onChange={(event) => setLabelEn(event.target.value)}
            placeholder="Half day"
            required
            className="mt-1 w-32"
          />
        </label>
        <label className="text-xs text-text-secondary">
          {t('cun.deLabel')} <span className="text-text-tertiary">{t('cun.optional')}</span>
          <Input
            value={labelDe}
            onChange={(event) => setLabelDe(event.target.value)}
            placeholder="Halbtag"
            className="mt-1 w-32"
          />
        </label>
        <label className="text-xs text-text-secondary">
          {t('cun.period')}
          <select
            value={periodUnit}
            onChange={(event) => setPeriodUnit(event.target.value as PeriodUnit)}
            className="mt-1 block rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            {PERIOD_UNITS.map((value) => (
              <option key={value} value={value}>
                {periodWord(value, t)}
              </option>
            ))}
          </select>
        </label>
        <button
          type="submit"
          disabled={busy || !key.trim() || !labelEn.trim()}
          className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {t('cun.add')}
        </button>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-border px-3 py-1.5 text-sm text-text-secondary"
        >
          {t('common.cancel')}
        </button>
      </div>
      <p className="mt-2 text-xs text-text-tertiary">
        {t('cun.keyNote')}
        {(!key.trim() || !labelEn.trim()) && t('cun.fillIn')}
      </p>
    </form>
  )
}
