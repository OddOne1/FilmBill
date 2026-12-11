'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { resolveApiMediaUrl } from '@/lib/utils'
import type { Item } from '@/types'
import { useT } from '@/components/shared/i18n-provider'

/**
 * UI-2: the item's ONE picture, on its Details tab — for every item, owned
 * or rented in, a camera or a studio or a crew role. It used to sit on the
 * Ownership tab, so a rented-in item had nowhere to put one.
 *
 * The API decides whether a file is a picture — by its content, not its
 * name — and answers with a sentence when it is not; this control only
 * shows that sentence. An Upload button and a drop target, the allowed
 * types and size said before anyone tries.
 */
export function ItemPicture({
  item,
  canEdit,
  onChanged,
}: {
  item: Item
  canEdit: boolean
  onChanged: (next: Item, message: string) => void
}) {
  const t = useT()
  const input = React.useRef<HTMLInputElement>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [dragging, setDragging] = React.useState(false)
  const name = item.display_name

  const upload = async (file: File) => {
    setBusy(true)
    setError(null)
    const form = new FormData()
    form.append('file', file)
    try {
      onChanged(await api.upload<Item>(`/catalog/items/${item.id}/image`, form), t('cip.saved'))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cip.uploadFailed'))
    } finally {
      setBusy(false)
      if (input.current) input.current.value = ''
    }
  }

  const remove = async () => {
    setBusy(true)
    setError(null)
    try {
      onChanged(await api.post<Item>(`/catalog/items/${item.id}/image/remove`, {}), t('cip.removed'))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cip.removeFailed'))
    } finally {
      setBusy(false)
    }
  }

  const picture = item.image_url ? (
    // eslint-disable-next-line @next/next/no-img-element -- an API-proxied object, not a static asset
    <img
      data-testid="item-picture-image"
      src={resolveApiMediaUrl(item.image_url) ?? undefined}
      alt={name}
      className="h-32 w-32 rounded-md border border-border object-cover"
    />
  ) : (
    <div
      data-testid="item-picture-placeholder"
      className="flex h-32 w-32 items-center justify-center rounded-md border border-dashed border-border text-center text-xs text-text-tertiary"
    >
      {canEdit ? t('cip.drop') : t('cip.noPicture')}
    </div>
  )

  return (
    <section data-testid="item-picture" aria-label={t('cip.aria')} className="flex flex-col gap-2">
      {canEdit ? (
        <div
          data-testid="item-picture-drop"
          onDragOver={(event) => {
            event.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault()
            setDragging(false)
            const file = event.dataTransfer.files?.[0]
            if (file && !busy) void upload(file)
          }}
          className={dragging ? 'rounded-md ring-2 ring-accent' : undefined}
        >
          {picture}
        </div>
      ) : (
        picture
      )}
      {canEdit && (
        <div className="flex flex-col gap-1 text-xs">
          <input
            ref={input}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            data-testid="item-picture-input"
            className="sr-only"
            tabIndex={-1}
            aria-hidden="true"
            onChange={(event) => {
              const file = event.target.files?.[0]
              if (file) void upload(file)
            }}
          />
          <button
            type="button"
            data-testid="item-picture-upload"
            disabled={busy}
            onClick={() => input.current?.click()}
            className="self-start rounded-md border border-border px-2.5 py-1 text-sm text-text-primary hover:border-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50"
          >
            {busy ? t('cip.uploading') : item.image_url ? t('cip.replace') : t('cip.upload')}
          </button>
          <span className="text-text-tertiary">{t('cip.hint')}</span>
          {item.image_url && (
            <button
              type="button"
              data-testid="item-picture-remove"
              disabled={busy}
              onClick={() => void remove()}
              className="self-start text-text-secondary underline disabled:opacity-50"
            >
              {t('cip.remove')}
            </button>
          )}
        </div>
      )}
      {error && (
        <p role="alert" data-testid="item-picture-error" className="max-w-[12rem] text-sm text-danger">
          {error}
        </p>
      )}
    </section>
  )
}
