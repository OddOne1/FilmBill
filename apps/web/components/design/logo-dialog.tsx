'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import { ReactCrop } from 'react-image-crop'
import 'react-image-crop/dist/ReactCrop.css'
import { Button } from '@/components/ui/button'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { resolveApiMediaUrl } from '@/lib/utils'
import { AssetLibrary } from './asset-library'
import { designApi, errorText, type AssetResponse } from './design-api'
import { cutOf, maxZoom, WHOLE, windowOf, zoomed, zoomOf, type CropWindow } from './logo-crop'
import type { LogoSettings } from './letter-ops'

/** The logo box on the page: 60 × 25 mm. */
const BOX = 60 / 25

const HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'] as const

type Props = {
  settings: LogoSettings
  assets: AssetResponse[]
  onAssetsChanged: () => void | Promise<void>
  /** Every logo setting at once; one left standard is undefined. */
  onApply: (settings: LogoSettings) => void
}

/**
 * Everything about the letterhead's logo: which picture, what of it is kept
 * (a window dragged on the picture itself, and a zoom slider), and how that
 * fills the box. Nothing changes the layout until it is applied.
 */
export function LogoDialog({ open, onOpenChange, ...props }: Props & { open: boolean; onOpenChange: (open: boolean) => void }) {
  const t = useT()
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[94vh] w-[min(36rem,94vw)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-lg border border-border bg-bg-primary p-4 shadow-xl">
          <div className="mb-2 flex items-center gap-2">
            <Dialog.Title className="text-sm font-semibold text-text-primary">{t('dz.doc.logo.title')}</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('common.close')}>
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="mb-3 text-xs text-text-secondary">{t('dz.doc.logo.note')}</Dialog.Description>
          {/* Mounted while open, so each opening starts from the layout. */}
          <LogoEditor {...props} close={() => onOpenChange(false)} />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

function LogoEditor({ settings, assets, onAssetsChanged, onApply, close }: Props & { close: () => void }) {
  const t = useT()
  const [asset, setAsset] = React.useState(settings.logo_asset_id)
  const [fit, setFit] = React.useState(settings.logo_fit ?? 'contain')
  const [crop, setCrop] = React.useState<CropWindow>(() => windowOf(settings))
  const [library, setLibrary] = React.useState(false)
  // The company's logo: undefined while asked for, null when there is none.
  const [company, setCompany] = React.useState<string | null | undefined>(undefined)
  const [error, setError] = React.useState<string | null>(null)
  // The picture's width ÷ height, and its size on screen.
  const [ratio, setRatio] = React.useState<number | null>(null)
  const [shown, setShown] = React.useState({ width: 0, height: 0 })
  const image = React.useRef<HTMLImageElement>(null)

  React.useEffect(() => {
    if (asset || company !== undefined) return
    designApi.companyLogo().then(
      (logo) => setCompany(logo.url ?? null),
      (e) => {
        setCompany(null)
        setError(errorText(e, t('dz.doc.logo.loadFailed')))
      },
    )
  }, [asset, company, t])

  const path = asset ? assets.find((a) => a.id === asset)?.url : company
  const url = path ? resolveApiMediaUrl(path) : null

  React.useEffect(() => setRatio(null), [url])
  React.useLayoutEffect(() => {
    setShown({ width: image.current?.clientWidth ?? 0, height: image.current?.clientHeight ?? 0 })
  }, [ratio])

  /** A cut made for one picture means nothing on another. */
  const take = (id: string | undefined) => {
    if (id !== asset) setCrop(WHOLE)
    setAsset(id)
  }

  const apply = () => {
    onApply({ logo_asset_id: asset, logo_fit: fit === 'contain' ? undefined : fit, ...cutOf(crop) })
    close()
  }

  const labels = Object.fromEntries(HANDLES.map((h) => [`${h}DragHandle`, t(`dz.doc.logo.handle.${h}` as MessageKey)]))

  return (
    <div className="space-y-3 text-xs text-text-secondary">
      {url ? (
        <>
          <div className="flex justify-center rounded border border-border bg-bg-secondary p-3">
            <ReactCrop
              crop={{ unit: '%', ...crop }}
              onChange={(_, percent) => setCrop({ x: percent.x, y: percent.y, width: percent.width, height: percent.height })}
              keepSelection
              minWidth={shown.width / 10}
              minHeight={shown.height / 10}
              ariaLabels={{ cropArea: t('dz.doc.logo.window'), ...(labels as Record<`${(typeof HANDLES)[number]}DragHandle`, string>) }}
              style={ratio ? { width: `min(100%, ${(45 * ratio).toFixed(2)}vh)` } : undefined}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                ref={image}
                src={url}
                alt={t('dz.doc.logo.picture')}
                className="block w-full bg-white"
                onLoad={(e) => setRatio(e.currentTarget.naturalWidth / e.currentTarget.naturalHeight || 1)}
              />
            </ReactCrop>
          </div>
          <p className="text-[11px] text-text-tertiary">{t('dz.doc.logo.hint')}</p>
          <label className="flex items-center gap-2">
            {t('dz.doc.logo.zoom')}
            <input
              type="range"
              min={100}
              max={maxZoom(crop)}
              value={zoomOf(crop)}
              className="min-w-0 flex-1"
              onChange={(e) => setCrop((c) => zoomed(c, Number(e.target.value)))}
            />
            <span className="w-12 text-right tabular-nums">{zoomOf(crop)} %</span>
          </label>
          <div className="flex flex-wrap items-end gap-x-6 gap-y-2">
            <div>
              <div className="mb-1">{t('dz.doc.logo.result')}</div>
              <LogoResult url={url} crop={crop} ratio={ratio} fit={fit} />
            </div>
            <div role="radiogroup" aria-label={t('dz.doc.logo.fit')} className="space-y-1">
              {(['contain', 'stretch'] as const).map((value) => (
                <label key={value} className="flex items-center gap-1">
                  <input type="radio" name="logo-fit" checked={fit === value} onChange={() => setFit(value)} />
                  {t(`dz.doc.logo.fit.${value}` as MessageKey)}
                </label>
              ))}
            </div>
            <Button type="button" size="sm" variant="ghost" className="h-7 px-2.5 text-xs" onClick={() => setCrop(WHOLE)}>
              {t('dz.doc.logo.reset')}
            </Button>
          </div>
        </>
      ) : (
        <p className="rounded border border-border bg-bg-secondary p-3">
          {path === undefined && !asset ? t('common.loading') : t('dz.doc.logo.noPicture')}
        </p>
      )}
      {error && (
        <p role="alert" className="text-status-error">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
        <Button type="button" size="sm" variant="secondary" className="h-7 px-2.5 text-xs" onClick={() => setLibrary(true)}>
          {t('dz.doc.logo.choose')}
        </Button>
        {asset && (
          <Button type="button" size="sm" variant="ghost" className="h-7 px-2.5 text-xs" onClick={() => take(undefined)}>
            {t('dz.doc.logo.useMain')}
          </Button>
        )}
        <Button type="button" size="sm" variant="ghost" className="ml-auto" onClick={close}>
          {t('common.cancel')}
        </Button>
        <Button type="button" size="sm" onClick={apply}>
          {t('dz.doc.logo.apply')}
        </Button>
      </div>
      <AssetLibrary
        open={library}
        onOpenChange={setLibrary}
        assets={assets}
        onAssetsChanged={onAssetsChanged}
        onChoose={(picked) => take(picked.id)}
        canEdit
      />
    </div>
  )
}

/** The kept part in the logo box, as the page prints it: top right. */
function LogoResult({ url, crop, ratio, fit }: { url: string; crop: CropWindow; ratio: number | null; fit: 'contain' | 'stretch' }) {
  const t = useT()
  const kept = ((ratio ?? BOX) * crop.width) / crop.height
  const size =
    fit === 'stretch'
      ? { width: '100%', height: '100%' }
      : kept >= BOX
        ? { width: '100%', height: `${(BOX / kept) * 100}%` }
        : { width: `${(kept / BOX) * 100}%`, height: '100%' }
  return (
    <div
      role="img"
      aria-label={t('dz.doc.logo.result')}
      data-testid="logo-result"
      className="relative h-20 w-48 rounded border border-border bg-white"
    >
      <div className="absolute right-0 top-0 overflow-hidden" style={size}>
        {ratio && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={url}
            alt=""
            className="absolute max-w-none"
            style={{
              width: `${(100 / crop.width) * 100}%`,
              height: `${(100 / crop.height) * 100}%`,
              left: `${(-crop.x / crop.width) * 100}%`,
              top: `${(-crop.y / crop.height) * 100}%`,
            }}
          />
        )}
      </div>
    </div>
  )
}
