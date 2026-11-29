'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Trash2, Upload, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { resolveApiMediaUrl } from '@/lib/utils'
import { designApi, errorText, type AssetResponse } from './design-api'

/**
 * The company's images for sheets: upload (PNG, JPEG or WebP, up to 2 MB —
 * the server decides and says why when it refuses, an SVG included), choose,
 * remove (refused while a layout uses it, naming the layout).
 */
export function AssetLibrary({
  open,
  onOpenChange,
  assets,
  onAssetsChanged,
  onChoose,
  canEdit,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  assets: AssetResponse[]
  onAssetsChanged: () => void | Promise<void>
  /** Absent = the library is only managed, not chosen from. */
  onChoose?: (asset: AssetResponse) => void
  canEdit: boolean
}) {
  const input = React.useRef<HTMLInputElement>(null)
  const [busy, setBusy] = React.useState(false)
  const [message, setMessage] = React.useState<string | null>(null)

  const upload = async (file: File) => {
    setBusy(true)
    setMessage(null)
    try {
      await designApi.uploadAsset(file)
      await onAssetsChanged()
    } catch (e) {
      setMessage(errorText(e, 'The image could not be uploaded. Use a PNG, JPEG or WebP file of at most 2 MB.'))
    } finally {
      setBusy(false)
      if (input.current) input.current.value = ''
    }
  }

  const remove = async (asset: AssetResponse) => {
    setMessage(null)
    try {
      await designApi.removeAsset(asset.id)
      await onAssetsChanged()
    } catch (e) {
      setMessage(errorText(e, 'The image could not be removed. Try again.'))
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(42rem,94vw)] -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-bg-primary p-4 shadow-xl">
          <div className="mb-3 flex items-center gap-2">
            <Dialog.Title className="text-sm font-semibold text-text-primary">Images for sheets</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label="Close">
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="mb-3 text-xs text-text-secondary">
            PNG, JPEG or WebP, at most 2 MB. SVG files are refused, because an SVG can load things from other websites.
          </Dialog.Description>
          {canEdit ? (
            <div className="mb-3">
              <input
                ref={input}
                type="file"
                accept="image/png,image/jpeg,image/webp"
                aria-label="Upload an image"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  if (file) void upload(file)
                }}
              />
              <Button size="sm" variant="secondary" disabled={busy} onClick={() => input.current?.click()}>
                <Upload className="h-3.5 w-3.5" /> {busy ? 'Uploading…' : 'Upload an image'}
              </Button>
            </div>
          ) : (
            <p className="mb-3 text-xs text-text-tertiary">Uploading needs the design editing permission.</p>
          )}
          {message && (
            <p role="alert" className="mb-3 rounded border border-status-error/40 bg-status-error/10 px-2 py-1 text-xs text-status-error">
              {message}
            </p>
          )}
          {assets.length === 0 ? (
            <p className="text-xs text-text-tertiary">No images yet.</p>
          ) : (
            <ul className="grid max-h-[50vh] grid-cols-3 gap-2 overflow-y-auto sm:grid-cols-4">
              {assets.map((asset) => (
                <li key={asset.id} className="flex flex-col gap-1 rounded border border-border p-1.5">
                  <div className="flex h-20 items-center justify-center bg-bg-secondary">
                    {asset.url && (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={resolveApiMediaUrl(asset.url) ?? ''} alt={asset.alt_text ?? ''} className="max-h-20 max-w-full object-contain" />
                    )}
                  </div>
                  <span className="truncate text-[11px] text-text-secondary" title={asset.original_name ?? ''}>
                    {asset.original_name || `${asset.width}×${asset.height}`}
                  </span>
                  {asset.used_by.length > 0 && (
                    <span className="truncate text-[11px] text-text-tertiary" title={asset.used_by.join(', ')}>
                      Used by {asset.used_by.join(', ')}
                    </span>
                  )}
                  <div className="flex gap-1">
                    {onChoose && (
                      <Button
                        size="sm"
                        className="h-6 flex-1 px-2 text-xs"
                        onClick={() => {
                          onChoose(asset)
                          onOpenChange(false)
                        }}
                      >
                        Choose
                      </Button>
                    )}
                    {canEdit && (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="h-6 px-1.5"
                        aria-label={`Remove ${asset.original_name || 'image'}`}
                        onClick={() => remove(asset)}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
