'use client'

import * as React from 'react'
import Link from 'next/link'
import { Camera, FileText, Loader2, Paperclip, X } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { resolveApiMediaUrl } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import { FileGlyph } from '@/components/vault/vault-bits'
import { vaultApi, type FolderList, type VaultFile } from '@/components/vault/vault-api'
import type { Note } from './note-api'

/**
 * Documents on a note (vault V3b). A note holds a link, never a copy: the
 * document keeps its own folder's access, so somebody who may not open the
 * folder reads "a file you cannot open" and never learns its name.
 */

export type Attached = { id: string; name: string; thumb_url?: string | null; content_type?: string | null }

const CHIP = 'flex min-h-[44px] items-center gap-2 rounded-lg border border-border bg-bg-tertiary px-2 py-1 text-sm text-text-primary'

/** What a note carries, under its text. */
export function NoteAttachmentList({ note, projectId }: { note: Note; projectId: string }) {
  const t = useT()
  if (note.removed || !note.attachments?.length) return null
  return (
    <ul className="mt-2 flex flex-wrap gap-2" aria-label={t('nt.attach.list')} data-testid="note-attachments">
      {note.attachments.map((a) => {
        if (a.status === 'ok' && a.file_id) {
          const href = `/projects/${projectId}?tab=documents&sub=files${a.folder_id ? `&folder=${a.folder_id}` : ''}&file=${a.file_id}`
          return (
            <li key={a.id}>
              <Link href={href} className={`${CHIP} hover:bg-bg-hover`}>
                {a.thumb_url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={resolveApiMediaUrl(a.thumb_url) ?? undefined} alt="" loading="lazy" className="h-10 w-10 shrink-0 rounded object-cover" />
                ) : (
                  <FileGlyph file={{ content_type: a.content_type ?? '' }} />
                )}
                <span className="max-w-[14rem] truncate">{a.name}</span>
              </Link>
            </li>
          )
        }
        return (
          <li key={a.id} className={`${CHIP} text-text-secondary`}>
            <FileText className="h-5 w-5 shrink-0 text-text-tertiary" aria-hidden />
            {a.status === 'removed' ? t('nt.attach.removed') : t('nt.attach.hidden')}
          </li>
        )
      })}
    </ul>
  )
}

/** The documents chosen for a note not yet sent, each with a way to take it off again. */
export function AttachedChips({ items, onRemove }: { items: Attached[]; onRemove: (id: string) => void }) {
  const t = useT()
  if (items.length === 0) return null
  return (
    <ul className="mt-2 flex flex-wrap gap-2" aria-label={t('nt.attach.chosen')}>
      {items.map((a) => (
        <li key={a.id} className={CHIP}>
          {a.thumb_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={resolveApiMediaUrl(a.thumb_url) ?? undefined} alt="" className="h-8 w-8 shrink-0 rounded object-cover" />
          ) : (
            <FileGlyph file={{ content_type: a.content_type ?? '' }} />
          )}
          <span className="max-w-[12rem] truncate">{a.name}</span>
          <button
            type="button"
            onClick={() => onRemove(a.id)}
            aria-label={t('nt.attach.remove', { name: a.name })}
            className="inline-flex h-9 w-9 items-center justify-center rounded text-text-tertiary hover:text-text-primary max-md:h-11 max-md:w-11"
          >
            <X className="h-4 w-4" />
          </button>
        </li>
      ))}
    </ul>
  )
}

const BUTTON =
  'inline-flex h-9 items-center gap-1 rounded-md border border-border px-2 text-sm text-text-secondary hover:text-text-primary max-md:h-11 max-md:px-3'

/**
 * "Document" (pick one that is already stored) and "Photo" (take or choose
 * one, stored in the project's Images folder and attached in one step).
 */
export function AttachButtons({
  projectId,
  chosen,
  onAdd,
  onError,
}: {
  projectId: string
  chosen: Attached[]
  onAdd: (item: Attached) => void
  onError: (message: string | null) => void
}) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const [query, setQuery] = React.useState('')
  const [results, setResults] = React.useState<VaultFile[] | null>(null)
  const [uploading, setUploading] = React.useState(false)
  const photo = React.useRef<HTMLInputElement>(null)

  React.useEffect(() => {
    if (!open) return
    let live = true
    const handle = setTimeout(() => {
      api
        .get<{ files: VaultFile[] }>(`/vault/search?q=${encodeURIComponent(query.trim())}`)
        .then((answer) => live && setResults(answer.files))
        .catch(() => live && setResults([]))
    }, 200)
    return () => {
      live = false
      clearTimeout(handle)
    }
  }, [open, query])

  async function imagesFolder(): Promise<string | null> {
    let list = await api.get<FolderList>(`/projects/${projectId}/vault`)
    if (list.folders.length === 0) list = await vaultApi.openProject(projectId)
    const images = list.folders.find((f) => f.template_key === 'images' && (f.level === 'edit' || f.level === 'manage'))
    return images?.id ?? null
  }

  async function addPhoto(file: File) {
    setUploading(true)
    onError(null)
    try {
      const folderId = await imagesFolder()
      if (!folderId) return onError(t('nt.attach.noImages'))
      const made = await vaultApi.upload(folderId, file, { kind: 'photo' })
      onAdd({ id: made.file.id, name: made.file.name, thumb_url: made.file.thumb_url, content_type: made.file.content_type })
    } catch (e) {
      onError(e instanceof ApiError ? e.detail : t('nt.attach.photoFailed'))
    } finally {
      setUploading(false)
    }
  }

  return (
    <>
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} className={BUTTON}>
        <Paperclip className="h-4 w-4" />
        <span>{t('nt.attach.document')}</span>
      </button>
      <button type="button" onClick={() => photo.current?.click()} disabled={uploading} className={BUTTON}>
        {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Camera className="h-4 w-4" />}
        <span>{uploading ? t('nt.attach.uploading') : t('nt.attach.photo')}</span>
      </button>
      <input
        ref={photo}
        type="file"
        accept="image/*"
        data-testid="note-photo-input"
        className="sr-only"
        tabIndex={-1}
        onChange={(e) => {
          const picked = e.target.files?.[0]
          e.target.value = ''
          if (picked) void addPhoto(picked)
        }}
      />
      {open && (
        <div className="basis-full rounded-lg border border-border bg-bg-primary p-2" data-testid="note-attach-picker">
          <input
            aria-label={t('nt.attach.search')}
            placeholder={t('nt.attach.search')}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="h-10 w-full rounded-md border border-border bg-bg-tertiary px-3 text-base text-text-primary md:text-sm"
          />
          {results && results.length === 0 && <p className="px-1 py-2 text-sm text-text-secondary">{t('nt.attach.none')}</p>}
          <ul className="mt-1 max-h-56 overflow-y-auto">
            {(results ?? [])
              .filter((f) => !chosen.some((c) => c.id === f.id))
              .slice(0, 30)
              .map((f) => (
                <li key={f.id}>
                  <button
                    type="button"
                    onClick={() => {
                      onAdd({ id: f.id, name: f.name, thumb_url: f.thumb_url, content_type: f.content_type })
                      setOpen(false)
                    }}
                    className="flex min-h-11 w-full items-center gap-2 rounded px-2 py-1 text-left text-sm text-text-primary hover:bg-bg-hover"
                  >
                    <FileGlyph file={f} />
                    <span className="min-w-0 flex-1 truncate">{f.name}</span>
                    {f.folder_name && <span className="shrink-0 text-xs text-text-tertiary">{f.folder_name}</span>}
                  </button>
                </li>
              ))}
          </ul>
        </div>
      )}
    </>
  )
}
