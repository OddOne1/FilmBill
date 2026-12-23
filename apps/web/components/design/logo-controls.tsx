'use client'

import * as React from 'react'
import { Button } from '@/components/ui/button'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { AssetLibrary } from './asset-library'
import { designApi, errorText, type AssetResponse } from './design-api'
import type { LogoSettings } from './letter-ops'

export const CROP_SIDES = ['left', 'top', 'right', 'bottom'] as const
export const CROP_MAX = 45

/**
 * What goes into the letterhead's logo box (DD2). The box itself has one size;
 * only its content changes: which picture, how it fills the box, and how much
 * of the file is cut off each side.
 */
export function LogoControls({
  settings,
  canEdit,
  onChange,
}: {
  settings: LogoSettings
  canEdit: boolean
  onChange: (change: LogoSettings) => void
}) {
  const t = useT()
  const [assets, setAssets] = React.useState<AssetResponse[]>([])
  const [open, setOpen] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const chosen = settings.logo_asset_id

  const load = React.useCallback(async () => {
    try {
      setAssets((await designApi.assets()).assets)
      setError(null)
    } catch (e) {
      setError(errorText(e, t('dz.doc.logo.loadFailed')))
    }
  }, [t])

  // The pictures are asked for only when one is in use or the library is open.
  const wanted = open || !!chosen
  React.useEffect(() => {
    if (wanted) void load()
  }, [wanted, load])

  const name = assets.find((a) => a.id === chosen)?.original_name

  return (
    <fieldset className="space-y-1 text-xs text-text-secondary">
      <legend className="mb-1">{t('dz.doc.logo.title')}</legend>
      <div className="flex flex-wrap items-center gap-2">
        <span data-testid="logo-picture">{chosen ? name || t('dz.doc.logo.other') : t('dz.doc.logo.main')}</span>
        {canEdit && (
          <>
            <Button type="button" size="sm" variant="secondary" onClick={() => setOpen(true)}>
              {t('dz.doc.logo.choose')}
            </Button>
            {chosen && (
              <Button type="button" size="sm" variant="ghost" onClick={() => onChange({ logo_asset_id: undefined })}>
                {t('dz.doc.logo.useMain')}
              </Button>
            )}
          </>
        )}
      </div>
      <div role="radiogroup" aria-label={t('dz.doc.logo.fit')} className="flex flex-wrap gap-x-4">
        {(['contain', 'stretch'] as const).map((fit) => (
          <label key={fit} className="flex items-center gap-1">
            <input
              type="radio"
              name="logo-fit"
              checked={(settings.logo_fit ?? 'contain') === fit}
              disabled={!canEdit}
              onChange={() => onChange({ logo_fit: fit === 'contain' ? undefined : fit })}
            />
            {t(`dz.doc.logo.fit.${fit}` as MessageKey)}
          </label>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span>{t('dz.doc.logo.crop')}</span>
        {CROP_SIDES.map((side) => {
          const key = `logo_crop_${side}` as const
          const value = settings[key] ?? 0
          return (
            <label key={side} className="flex items-center gap-1">
              {t(`dz.doc.logo.side.${side}` as MessageKey)}
              <input
                type="range"
                min={0}
                max={CROP_MAX}
                value={value}
                disabled={!canEdit}
                aria-label={t(`dz.doc.logo.cropSide.${side}` as MessageKey)}
                className="w-24"
                onChange={(e) => onChange({ [key]: Number(e.target.value) || undefined })}
              />
              <span className="w-8 tabular-nums">{value} %</span>
            </label>
          )
        })}
      </div>
      <p className="text-[11px] text-text-tertiary">{t('dz.doc.logo.note')}</p>
      {error && (
        <p role="alert" className="text-status-error">
          {error}
        </p>
      )}
      <AssetLibrary
        open={open}
        onOpenChange={setOpen}
        assets={assets}
        onAssetsChanged={load}
        onChoose={(asset) => onChange({ logo_asset_id: asset.id })}
        canEdit={canEdit}
      />
    </fieldset>
  )
}
