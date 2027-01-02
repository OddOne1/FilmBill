'use client'

import * as React from 'react'
import { Button } from '@/components/ui/button'
import { useT } from '@/components/shared/i18n-provider'
import { designApi, errorText, type AssetResponse } from './design-api'
import { LogoDialog } from './logo-dialog'
import type { LogoSettings } from './letter-ops'

/**
 * The letterhead's logo box (DD2): which picture is in it, and the button to
 * change it. The box itself has one size; everything about its content is in
 * the popup.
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

  // The pictures are asked for only when one is in use or the popup is open.
  const wanted = open || !!chosen
  React.useEffect(() => {
    if (wanted) void load()
  }, [wanted, load])

  const name = assets.find((a) => a.id === chosen)?.original_name

  return (
    <div className="space-y-1 text-xs text-text-secondary">
      <div className="flex flex-wrap items-center gap-2">
        <span>{t('dz.doc.logo.title')}:</span>
        <span data-testid="logo-picture">{chosen ? name || t('dz.doc.logo.other') : t('dz.doc.logo.main')}</span>
        {canEdit && (
          <Button type="button" size="sm" variant="secondary" className="h-7 px-2.5 text-xs" onClick={() => setOpen(true)}>
            {t('dz.doc.logo.change')}
          </Button>
        )}
      </div>
      {error && (
        <p role="alert" className="text-status-error">
          {error}
        </p>
      )}
      <LogoDialog
        open={open}
        onOpenChange={setOpen}
        settings={settings}
        assets={assets}
        onAssetsChanged={load}
        onApply={onChange}
      />
    </div>
  )
}
